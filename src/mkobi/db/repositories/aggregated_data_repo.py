"""Repository for aggregated data operations.

Provides methods for managing dashboard aggregated data.
All methods use contextual session management and handle errors.

Stored row order
----------------
``AggregationService._apply_chart_sorting`` is the pipeline's ordering decision:
Plotly stacked-bar trace order determines what a chart renders, so the
aggregated frame is sorted (colour total descending, then x ascending) and
``workers/data_worker.py::_store_aggregates`` inserts in that order. That order
is a *presentation contract*, not an incidental side effect.

The three read methods below pin it with ``ORDER BY id``. The ``id`` is an
autoincrement ``BigInteger`` with no ``ordinal`` column, so this is an
**interim** guarantee with a known limitation:

- **Overwrite mode** -- correct. ``save_aggregates(clear_old=True)`` deletes the
  dashboard's rows before re-inserting, so the ``id`` sequence regenerates and
  matches the chart order.
- **Append mode** -- best effort, and wrong at the edges. ``_bulk_upsert``
  updates existing ``(dashboard_id, graph_id, dims)`` rows in place while
  keeping their old ``id``, and new rows take fresh, larger ids. A monotonic
  ``id`` therefore no longer reproduces the freshly computed chart order:
  updated rows keep a stale position and new rows sort after all existing ones.

Closing the append divergence needs a dedicated ``aggregated_data.ordinal``
column populated from the chart order and read back by these methods. That is
**phase-14 DDL** (hand-over ``C05-5``), not a phase-05 change -- this phase
authors no Alembic migration. Until the column lands, the append case is
covered by an explicit test
(``tests/test_repositories.py::TestAggregatedDataReadOrder::test_append_mode_upsert_keeps_stale_id_order``)
that makes the divergence visible, so phase 14 has a test that tells it when
the behaviour changed.

Filter identity
---------------
``_graph_filter_conditions`` renders every filter value through
:func:`mkobi.utils.dimension_identity.render_dimension_scalar` -- the same
function the write path canonicalises a dimension with -- so a filter spelled
``1``, ``1.0`` or ``"1"`` matches the one identity that was stored (DP-205).
A value that renders to ``None`` (``None`` itself, or a non-finite float)
addresses the JSON-null identity through the null arm.
"""

import logging
from collections.abc import Awaitable, Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Date,
    Text,
    bindparam,
    cast,
    column,
    delete,
    false,
    func,
    insert,
    literal,
    literal_column,
    null,
    or_,
    select,
    table,
    text,
    true,
    union_all,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only, noload

from mkobi.db.models import (
    aggregated_data as aggregated_data_model,
    graphs as graph_model,
)
from mkobi.interfaces.repository_interfaces import IAggregatedDataRepository
from mkobi.models.enums import ErrorCode
from mkobi.utils.dimension_identity import render_dimension_scalar
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)


def _render_filter_value(value: Any) -> str | None:
    """Render one filter value to the stored dimension identity's spelling.

    Delegates the numeric and null arms to
    :func:`mkobi.utils.dimension_identity.render_dimension_scalar` -- the same
    function the write path uses (DP-205) -- so a filter spelled ``1``, ``1.0``
    or ``"1"`` matches the single identity that was stored, and ``None`` or a
    non-finite float addresses the null identity.

    A non-numeric object (anything the renderer returns unchanged) falls back to
    ``str()``, which is the read path's only rule for values that are not
    numbers. An empty string stays the empty string: it is a concrete identity,
    distinct from ``None``.

    Args:
        value: One scalar filter value from the request.

    Returns:
        The stored spelling to compare against, or ``None`` for the null identity.
    """
    rendered = render_dimension_scalar(value)
    if rendered is None or isinstance(rendered, str):
        return rendered
    return str(rendered)


#: Bounded document size for the overlap probe. One statement carries one typed
#: ``jsonb_to_recordset`` document, mirroring the storage writer's shape.
OVERLAP_ROWS_PER_STATEMENT: int = 4000

#: The ``ON COMMIT DROP`` scratch relation the temporary-table shape fills.
_OVERLAP_TEMP_TABLE = "_append_overlap_incoming"

#: The two measured materialisation shapes. ``chunked`` ships (it measured no
#: slower than the temporary table and needs no DDL); ``temporary_table`` stays
#: selectable so the measured comparison is reproducible.
OVERLAP_SHAPES: tuple[str, ...] = ("temporary_table", "chunked")

_IncomingRecord = tuple[UUID, dict[str, Any], dict[str, Any]]


@dataclass(frozen=True)
class GraphKeyOverlap:
    """Aggregate-row counts of one incoming segment graph against the store.

    The unit is the **stored aggregate row**, never a source fact: one fact
    appears in up to six segment graphs and counts once in each. ``identical``
    is exact JSONB equality of the whole ``metrics`` document, including the
    coverage object; a missing coverage document on either side is a difference,
    never an unknown that counts as equal.
    """

    graph_id: UUID
    incoming_rows: int
    matching_rows: int
    identical_rows: int


def _overlap_chunks(
    records: Iterable[_IncomingRecord],
) -> Iterator[list[dict[str, Any]]]:
    """Bound the probe document without materialising the whole incoming set."""
    chunk: list[dict[str, Any]] = []
    for graph_id, dims, metrics in records:
        chunk.append({"graph_id": str(graph_id), "dims": dims, "metrics": metrics})
        if len(chunk) >= OVERLAP_ROWS_PER_STATEMENT:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _overlap_incoming_relation() -> Any:
    """The scratch relation the temporary-table shape fills and probes."""
    return table(
        _OVERLAP_TEMP_TABLE,
        column("graph_id", PG_UUID(as_uuid=True)),
        column("dims", JSONB),
        column("metrics", JSONB),
    )


def _overlap_recordset() -> Any:
    """One bounded typed document expanded by ``jsonb_to_recordset``.

    Mirrors the storage writer's shape: a single ``JSONB`` bind parameter carries
    the document, so a statement holds two parameters whatever its row count.
    """
    return (
        func
        .jsonb_to_recordset(bindparam("document", type_=JSONB))
        .table_valued(
            column("graph_id", PG_UUID(as_uuid=True)),
            column("dims", JSONB),
            column("metrics", JSONB),
        )
        .render_derived(with_types=True)
    )


def _overlap_counts_statement(incoming: Any, dashboard_id: UUID) -> Any:
    """Count incoming/matching/identical aggregate rows per incoming graph.

    The lateral ``LIMIT 1`` is the uniqueness probe: the conflict target's unique
    index guarantees at most one stored row per ``(dashboard_id, graph_id,
    (dims)::text)``, so one index-scoped lookup per incoming key answers both
    "does it match" and "is it identical". The base graph and G11 are excluded by
    the caller's record selection, not by this statement.
    """
    model = aggregated_data_model.AggregatedData
    match = (
        select(
            model.id.label("id"),
            (model.metrics == incoming.c.metrics).label("identical"),
        )
        .where(
            model.dashboard_id == dashboard_id,
            model.graph_id == incoming.c.graph_id,
            cast(model.dims, Text) == cast(incoming.c.dims, Text),
        )
        .limit(1)
        .lateral("match")
    )
    return (
        select(
            incoming.c.graph_id,
            func.count().label("incoming_rows"),
            func.count(match.c.id).label("matching_rows"),
            func.count().filter(match.c.identical).label("identical_rows"),
        )
        .select_from(incoming.outerjoin(match, true()))
        .group_by(incoming.c.graph_id)
    )


def _response_columns_only() -> list[Any]:
    """Loader options that load only what the aggregate response serialises.

    The aggregate read feeds ``ProcessingResultData``, which is built solely
    from ``dims``, ``metrics`` and ``dashboard_id`` (the ``id`` is the sort key).
    ``AggregatedData.dashboard`` and ``AggregatedData.graph`` are
    ``lazy="selectin"`` at the model level, so reading the entity cascades into
    ``Dashboard``'s nine ``selectin`` relationships -- 14 of the read path's 17
    statements -- none of which the response uses. These options de-emphasise
    both relationships **for this query only** (the model-level defaults are
    untouched, so the config and admin read paths keep them) and restrict the
    loaded scalar columns to the ones the response consumes.

    ``Dashboard``/``Graph`` are not loaded here at all: the endpoint serialises
    the graph's ``id``, ``type``, ``name`` and ``config`` from
    ``GraphRepository``, not from this entity's ``graph`` relationship.

    Returns:
        list[Any]: Loader options to pass to ``Query.options``.
    """
    return [
        load_only(
            aggregated_data_model.AggregatedData.id,
            aggregated_data_model.AggregatedData.dashboard_id,
            aggregated_data_model.AggregatedData.graph_id,
            aggregated_data_model.AggregatedData.dims,
            aggregated_data_model.AggregatedData.metrics,
        ),
        noload(aggregated_data_model.AggregatedData.dashboard),
        noload(aggregated_data_model.AggregatedData.graph),
    ]


class AggregatedDataRepository(IAggregatedDataRepository):
    """Repository for aggregated data reads and deletes.

    Each method runs on the caller's :class:`AsyncSession` and neither opens a
    session of its own nor commits, rolls back or otherwise manages the
    transaction -- that is the caller's responsibility. Read methods pin the
    stored chart order with ``ORDER BY id`` (see the module docstring). The
    repository is not a write surface for aggregates: ``bulk_insert`` refuses
    so no caller reaches an un-canonicalising write (DP-110); the canonical
    write path is :class:`mkobi.data.storage.manager.StorageManager`.
    Implements IAggregatedDataRepository interface.
    """

    async def represented_dates_for_graph(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
        incoming_dates: tuple[date, ...],
    ) -> set[date]:
        """Return the incoming dates already represented in one graph.

        The ``date`` KEY is a module constant, so it is rendered as a SQL literal
        and the shipped expression index ``idx_aggregated_data_dashboard_graph_date``
        on ``(dims ->> 'date')`` matches it even under a generic prepared plan; a
        bound key matches no index expression. The date VALUES stay bind
        parameters, and the bounded range is intersected with the incoming set,
        so a span with internal gaps is still answered exactly. The result is a
        set of distinct dates, never row-limited.
        """
        if not incoming_dates:
            return set()
        model = aggregated_data_model.AggregatedData
        value = literal_column("dims ->> 'date'")
        ordered = sorted(incoming_dates)
        rows = await db.scalars(
            select(value)
            .where(
                model.dashboard_id == dashboard_id,
                model.graph_id == graph_id,
                value >= ordered[0].isoformat(),
                value <= ordered[-1].isoformat(),
            )
            .distinct()
        )
        wanted = set(incoming_dates)
        return {date.fromisoformat(row) for row in rows} & wanted

    async def stored_period_bounds(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
    ) -> tuple[date | None, date | None]:
        """Return the inclusive stored date bounds of one graph.

        One scalar aggregate reads the stored ISO-8601 text key
        (``dims ->> 'date'``) and casts only the two returned scalars to
        ``date``, the same index-compatible shape the dashboard query repository
        uses for observed bounds: the row-level ``(dims ->> 'date')::date`` cast
        is STABLE and matches no index expression, while the text minimum and
        maximum order chronologically because the write path stores
        ``date.isoformat()``. An empty graph returns ``(None, None)``;
        malformed extremal values fail the scalar cast rather than producing an
        approximate bound.
        """
        model = aggregated_data_model.AggregatedData
        key = literal_column("dims ->> 'date'")
        row = (
            await db.execute(
                select(
                    cast(func.min(key), Date),
                    cast(func.max(key), Date),
                ).where(
                    model.dashboard_id == dashboard_id,
                    model.graph_id == graph_id,
                )
            )
        ).one()
        return row[0], row[1]

    async def represented_dates_in_range(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
        start: date,
        end: date,
        incoming_dates: tuple[date, ...],
    ) -> set[date]:
        """Return represented dates inside ``[start, end]`` that are also incoming.

        The range is the stored/incoming bounds intersection, not the whole
        incoming span, so a disjoint represented set stays an empty result.
        The date key is rendered as a SQL literal to keep the shipped expression
        index ``idx_aggregated_data_dashboard_graph_date`` usable, while the two
        range values stay bind parameters. The returned set is intersected with
        ``incoming_dates`` in Python and never contains a date outside it.
        """
        if not incoming_dates or start > end:
            return set()
        model = aggregated_data_model.AggregatedData
        value = literal_column("dims ->> 'date'")
        rows = await db.scalars(
            select(value)
            .where(
                model.dashboard_id == dashboard_id,
                model.graph_id == graph_id,
                value >= start.isoformat(),
                value <= end.isoformat(),
            )
            .distinct()
        )
        wanted = set(incoming_dates)
        return {date.fromisoformat(row) for row in rows} & wanted

    async def segment_key_overlap(
        self,
        dashboard_id: UUID,
        records: Iterable[_IncomingRecord],
        db: AsyncSession,
        *,
        shape: str = "chunked",
        on_chunk: Callable[[], Awaitable[None]] | None = None,
    ) -> list[GraphKeyOverlap]:
        """Count how incoming segment-graph keys meet the stored aggregate rows.

        One set-based statement (per bounded document) materialises the incoming
        ``(graph_id, dims, metrics)`` records and joins them to
        ``aggregated_data`` on ``(dashboard_id, graph_id, (dims)::text)`` against
        ``uq_aggregated_data_dashboard_graph_dims``. The lateral uniqueness probe
        is scoped by that unique index, so the plan is an index lookup per
        incoming key and never a scan of the store.

        ``matching`` counts incoming aggregate rows whose key already exists;
        ``identical`` counts those whose whole ``metrics`` document equals the
        stored one exactly (including ``__mkobi_coverage``: a missing coverage
        object on either side is a difference). Counts are aggregate rows, never
        source facts.

        ``shape`` selects the measured materialisation: the shipped ``chunked``
        (one join per bounded document, summed here) or the ``temporary_table``
        alternative (one ``ON COMMIT DROP`` relation, one join). The chunked shape
        measured faster on the fixture because it skips the scratch-table writes.

        ``on_chunk`` is awaited once per bounded document, before that document's
        statement. The publication passes its execution-lease renewal through it,
        so a pass over the whole stream is renewed at every document boundary
        instead of running unobserved to the end. It contributes nothing to the
        answer: the counts are the same with or without it.
        """
        if shape not in OVERLAP_SHAPES:
            raise ValueError(f"Unknown overlap shape: {shape!r}")
        if shape == "temporary_table":
            return await self._segment_overlap_temp_table(
                dashboard_id, records, db, on_chunk=on_chunk
            )
        return await self._segment_overlap_chunked(
            dashboard_id, records, db, on_chunk=on_chunk
        )

    async def _segment_overlap_temp_table(
        self,
        dashboard_id: UUID,
        records: Iterable[_IncomingRecord],
        db: AsyncSession,
        *,
        on_chunk: Callable[[], Awaitable[None]] | None = None,
    ) -> list[GraphKeyOverlap]:
        await db.execute(
            text(
                f"CREATE TEMPORARY TABLE IF NOT EXISTS {_OVERLAP_TEMP_TABLE} ("
                "graph_id uuid NOT NULL, dims jsonb NOT NULL, metrics jsonb NOT NULL"
                ") ON COMMIT DROP"
            )
        )
        await db.execute(text(f"TRUNCATE {_OVERLAP_TEMP_TABLE}"))
        incoming = _overlap_incoming_relation()
        for chunk in _overlap_chunks(records):
            if on_chunk is not None:
                await on_chunk()
            recordset = _overlap_recordset()
            await db.execute(
                insert(incoming).from_select(
                    ["graph_id", "dims", "metrics"],
                    select(
                        recordset.c.graph_id,
                        recordset.c.dims,
                        recordset.c.metrics,
                    ),
                ),
                {"document": chunk},
            )
        rows = (
            await db.execute(_overlap_counts_statement(incoming, dashboard_id))
        ).all()
        return [
            GraphKeyOverlap(
                graph_id=row.graph_id,
                incoming_rows=row.incoming_rows,
                matching_rows=row.matching_rows,
                identical_rows=row.identical_rows,
            )
            for row in rows
        ]

    async def _segment_overlap_chunked(
        self,
        dashboard_id: UUID,
        records: Iterable[_IncomingRecord],
        db: AsyncSession,
        *,
        on_chunk: Callable[[], Awaitable[None]] | None = None,
    ) -> list[GraphKeyOverlap]:
        totals: dict[UUID, list[int]] = {}
        for chunk in _overlap_chunks(records):
            if on_chunk is not None:
                await on_chunk()
            rows = (
                await db.execute(
                    _overlap_counts_statement(_overlap_recordset(), dashboard_id),
                    {"document": chunk},
                )
            ).all()
            for row in rows:
                accumulated = totals.setdefault(row.graph_id, [0, 0, 0])
                accumulated[0] += row.incoming_rows
                accumulated[1] += row.matching_rows
                accumulated[2] += row.identical_rows
        return [
            GraphKeyOverlap(
                graph_id=graph_id,
                incoming_rows=counts[0],
                matching_rows=counts[1],
                identical_rows=counts[2],
            )
            for graph_id, counts in totals.items()
        ]

    async def bulk_insert(
        self,
        db: AsyncSession,
        dashboard_id: UUID,
        records: list[dict[str, Any]],
        clear_old: bool = True,
    ) -> int:
        """Refuse: aggregated writes must go through the canonical store.

        This method is a declared part of the interface contract but is not a
        supported write surface and never writes anything. It previously
        performed a raw ``INSERT`` that passed each item's ``dims`` through
        untouched -- no canonicalisation and no ``ON CONFLICT`` -- so a caller
        reaching it would have stored a second identity for a category the
        canonical write path already stores as one (DP-110). No production code
        calls it; the danger is that it is the discoverable name, on the
        interface, that bypasses canonicalisation.

        The canonical write surface is
        :class:`mkobi.data.storage.manager.StorageManager`: it applies
        ``_canonicalize_dims`` at every write (so a missing dimension is a real
        JSON ``null`` and the conflict target ``((dims)::text)`` matches) and
        owns the ``ON CONFLICT`` behaviour. Routing this repository method to it
        would invert the layering -- the persistence layer would depend on the
        storage service built on top of it -- so the method refuses instead,
        with a pointer to the correct surface, and the interface declaration is
        kept intact.

        Args:
            db: Async database session (unused; the call never proceeds).
            dashboard_id: Dashboard identifier (unused).
            records: Aggregated data that the caller wanted written (unused).
            clear_old: Whether the caller wanted old data deleted (unused).

        Raises:
            AppException: Always. The detail names ``StorageManager`` as the
                canonical write path.
        """
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail=(
                "AggregatedDataRepository.bulk_insert is not a write surface. "
                "Write aggregated data through the canonical "
                "StorageManager.save_aggregates so dimensions are "
                "canonicalised and the conflict target matches (DP-110)."
            ),
        )

    async def get_by_dashboard_id(
        self, dashboard_id: UUID, db: AsyncSession
    ) -> list[aggregated_data_model.AggregatedData]:
        """Get aggregated data for dashboard, in stored chart order.

        Rows are returned by ascending ``id`` -- the interim stored-order
        guarantee described in the module docstring. Under overwrite mode this
        reproduces the chart order; under append mode it diverges (phase-14
        hand-over ``C05-5``).

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.

        Returns:
            List of aggregated data for dashboard, ordered by ascending id.
        """
        try:
            result = await db.execute(
                select(aggregated_data_model.AggregatedData)
                .options(*_response_columns_only())
                .where(
                    aggregated_data_model.AggregatedData.dashboard_id == dashboard_id
                )
                .order_by(aggregated_data_model.AggregatedData.id)
            )
            data = list(result.scalars().all())
            logger.info(
                "Data retrieved for dashboard_id=%s, count=%s",
                dashboard_id,
                len(data),
            )
            return data
        except SQLAlchemyError as e:
            logger.error(
                "Error getting data dashboard_id=%s: %s",
                dashboard_id,
                e,
            )
            raise

    @staticmethod
    def _dashboard_filter_conditions(
        dashboard_id: UUID | None,
        filters: dict[str, Any] | None,
        *,
        graph_id: UUID | None = None,
    ) -> list[Any]:
        """Build the shared dashboard-scoped WHERE conditions for aggregate rows.

        This is the single predicate builder behind every filtered aggregate
        read: the dashboard-scoped grouped count, the bounded per-graph page
        statement and the per-graph count/read methods all construct their
        conditions here, so the grouped totals can never disagree with the rows
        the same request is allowed to return. ``dashboard_id`` scopes the rows
        to one dashboard when supplied; ``graph_id`` narrows the predicate to one
        chart when supplied.

        Every filter value is rendered **first**, through the same
        :func:`mkobi.utils.dimension_identity.render_dimension_scalar` the write
        path uses (DP-205), and only then matched. Without that, a filter
        spelled ``1`` or ``1.0`` would look for ``"1"`` / ``"1.0"`` while the
        writer stored the single canonical spelling and the read would silently
        return nothing.

        A ``list`` value produces a membership predicate over the **same**
        ``->>`` operator the scalar branch uses, so a ``select`` and a
        ``multiselect`` over one dimension can never disagree; each item is
        rendered by that same rule. An empty list is treated as no constraint
        (an empty multi-select expresses no constraint); ``in_([])`` would
        compile to an always-false predicate and blank every chart with no
        visible cause. The ``->>`` form leaves ``idx_aggregated_data_dims_gin``
        unreached, and the read continues to be served by
        ``idx_aggregated_data_dashboard_graph``.

        Each predicate carries a **null arm** when the filter selects the
        "missing" category: ``->>`` on a JSON ``null`` yields SQL ``NULL``, and
        ``NULL = x`` / ``NULL IN (...)`` never match, so a filter for the missing
        category would otherwise silently drop every null-identity row (DP-103).
        ``dims[key].astext.is_(None)`` selects the JSON-null rows. The null arm
        is selected by a filter value that **renders** to ``None`` -- ``None``
        itself and a non-finite float, which share that identity -- in the
        scalar case as the only predicate and in the list case alongside the
        rendered concrete members. A filter for a concrete value -- including
        the empty string ``""`` -- must match exactly that value and not the
        null identity, so ``""`` and ``null`` stay distinct on the read path
        too, and a stored text ``"None"`` is no longer mistaken for the missing
        category.

        Args:
            dashboard_id: Optional dashboard identifier.
            filters: Optional dictionary of filters for JSONB field dims.
            graph_id: Optional graph identifier to narrow the predicate.

        Returns:
            list[Any]: SQLAlchemy boolean expressions to pass to ``where``.
        """
        conditions: list[Any] = []
        if dashboard_id is not None:
            conditions.append(
                aggregated_data_model.AggregatedData.dashboard_id == dashboard_id
            )
        if graph_id is not None:
            conditions.append(aggregated_data_model.AggregatedData.graph_id == graph_id)
        if filters:
            for key, value in filters.items():
                value_expr = aggregated_data_model.AggregatedData.dims[key].astext
                if isinstance(value, list):
                    if not value:
                        continue
                    rendered = [_render_filter_value(item) for item in value]
                    concrete = [item for item in rendered if item is not None]
                    selects_null = len(concrete) < len(rendered)
                    if not concrete:
                        # Every member renders to the null identity.
                        conditions.append(value_expr.is_(None))
                        continue
                    predicate = value_expr.in_(concrete)
                    if selects_null:
                        predicate = or_(predicate, value_expr.is_(None))
                    conditions.append(predicate)
                else:
                    rendered_value = _render_filter_value(value)
                    if rendered_value is None:
                        conditions.append(value_expr.is_(None))
                    else:
                        conditions.append(value_expr == rendered_value)
        return conditions

    @staticmethod
    def _graph_filter_conditions(
        graph_id: UUID,
        dashboard_id: UUID | None,
        filters: dict[str, Any] | None,
    ) -> list[Any]:
        """Build the shared WHERE conditions for a graph's aggregate read/count.

        The bounded row select and its ``COUNT(*)`` companion filter on the same
        predicates, so the reported total can never disagree with the rows the
        same request is allowed to return. The dashboard/filter predicate is the
        single :meth:`_dashboard_filter_conditions` builder, so the grouped
        all-graphs count and every per-graph read share one predicate text.

        Args:
            graph_id: Graph identifier (UUID).
            dashboard_id: Optional dashboard identifier for additional filtering.
            filters: Optional dictionary of filters for JSONB field dims.

        Returns:
            list[Any]: SQLAlchemy boolean expressions to pass to ``where``.
        """
        return AggregatedDataRepository._dashboard_filter_conditions(
            dashboard_id, filters, graph_id=graph_id
        )

    async def get_by_graph_id(
        self,
        graph_id: UUID,
        db: AsyncSession,
        dashboard_id: UUID | None = None,
        filters: dict[str, Any] | None = None,
    ) -> list[aggregated_data_model.AggregatedData]:
        """Get aggregated data for graph, in stored chart order.

        Rows are returned by ascending ``id`` -- the interim stored-order
        guarantee described in the module docstring. Under overwrite mode this
        reproduces the chart order; under append mode it diverges (phase-14
        hand-over ``C05-5``).

        Args:
            graph_id: Graph identifier (UUID).
            db: Async database session.
            dashboard_id: Optional dashboard identifier for additional filtering.
            filters: Optional dictionary of filters for JSONB field dims.

        Returns:
            List of data points for graph, ordered by ascending id.
        """
        try:
            query = (
                select(aggregated_data_model.AggregatedData)
                .where(*self._graph_filter_conditions(graph_id, dashboard_id, filters))
                .order_by(aggregated_data_model.AggregatedData.id)
                .options(*_response_columns_only())
            )

            result = await db.execute(query)
            data = list(result.scalars().all())
            logger.info(
                "Data retrieved for graph_id=%s, count=%s",
                graph_id,
                len(data),
            )
            return data
        except SQLAlchemyError as e:
            logger.error(
                "Error getting data graph_id=%s: %s",
                graph_id,
                e,
            )
            raise

    async def get_by_graph_id_limited(
        self,
        graph_id: UUID,
        db: AsyncSession,
        max_rows: int,
        dashboard_id: UUID | None = None,
        filters: dict[str, Any] | None = None,
    ) -> list[aggregated_data_model.AggregatedData]:
        """Get at most ``max_rows`` aggregated rows for a graph, in chart order.

        Identical to ``get_by_graph_id`` except for the ``LIMIT``. The
        ``ORDER BY id`` guarantee is preserved, so which rows a capped read
        returns is stable across identical requests -- a truncation that varied
        per call would be worse than no bound.

        Args:
            graph_id: Graph identifier (UUID).
            db: Async database session.
            max_rows: Hard ceiling on returned rows.
            dashboard_id: Optional dashboard identifier for additional filtering.
            filters: Optional dictionary of filters for JSONB field dims.

        Returns:
            List of at most ``max_rows`` data points, ordered by ascending id.
        """
        try:
            query = (
                select(aggregated_data_model.AggregatedData)
                .where(*self._graph_filter_conditions(graph_id, dashboard_id, filters))
                .order_by(aggregated_data_model.AggregatedData.id)
                .limit(max_rows)
                .options(*_response_columns_only())
            )

            result = await db.execute(query)
            data = list(result.scalars().all())
            logger.info(
                "Data retrieved (bounded) for graph_id=%s, count=%s, limit=%s",
                graph_id,
                len(data),
                max_rows,
            )
            return data
        except SQLAlchemyError as e:
            logger.error(
                "Error getting bounded data graph_id=%s: %s",
                graph_id,
                e,
            )
            raise

    async def count_by_graph_id(
        self,
        graph_id: UUID,
        db: AsyncSession,
        dashboard_id: UUID | None = None,
        filters: dict[str, Any] | None = None,
    ) -> int:
        """Return the true, untruncated row count for a graph.

        A single index-only ``COUNT(*)`` over the same predicates as the row
        read -- rows are never loaded to be counted, and the count is never
        taken over a truncated page.

        Args:
            graph_id: Graph identifier (UUID).
            db: Async database session.
            dashboard_id: Optional dashboard identifier for additional filtering.
            filters: Optional dictionary of filters for JSONB field dims.

        Returns:
            int: The number of stored rows matching the graph's predicates.
        """
        try:
            result = await db.execute(
                select(func.count())
                .select_from(aggregated_data_model.AggregatedData)
                .where(*self._graph_filter_conditions(graph_id, dashboard_id, filters))
            )
            return int(result.scalar_one())
        except SQLAlchemyError as e:
            logger.error(
                "Error counting data graph_id=%s: %s",
                graph_id,
                e,
            )
            raise

    async def count_by_dashboard_id(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Return the true, untruncated row count for a whole dashboard.

        A single index-only ``COUNT(*)``, used for the response's grand total.

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.

        Returns:
            int: The number of stored rows for the dashboard.
        """
        try:
            result = await db.execute(
                select(func.count())
                .select_from(aggregated_data_model.AggregatedData)
                .where(
                    aggregated_data_model.AggregatedData.dashboard_id == dashboard_id
                )
            )
            return int(result.scalar_one())
        except SQLAlchemyError as e:
            logger.error(
                "Error counting data dashboard_id=%s: %s",
                dashboard_id,
                e,
            )
            raise

    async def dimension_presence(
        self,
        dashboard_id: UUID,
        field: str,
        db: AsyncSession,
        *,
        legacy_fields: Sequence[str] = (),
    ) -> tuple[bool, bool, bool]:
        """Answer ``(has_rows, key_present, legacy_key_present)`` in one statement.

        This is the readiness predicate's degraded arm: it runs once for each
        field the request's single grouped vocabulary statement left silent. One
        statement answers all three questions with three ``EXISTS`` subqueries, so
        a filtered read pays one presence statement per vocabulary-silent field
        and nothing more:

        * ``has_rows`` -- the dashboard stores any aggregate row at all;
          ``False`` is the ordinary zero-row answer, never an unavailability.
        * ``key_present`` -- the canonical ``field`` key exists on a stored row.
          A present key whose value is JSON ``null`` counts: the null identity
          is a real stored answer, so the field is addressable.
        * ``legacy_key_present`` -- a pre-cutover bound-name key from
          ``legacy_fields`` still exists on a stored row. Only meaningful where
          the old key is knowable; both keys present is a mixed generation.

        The key tests use the JSONB ``?`` operator (bind-typed as text), so the
        planner can reach the existing ``idx_aggregated_data_dims_gin`` jsonb_ops
        index for the predicate. Which of the three answers uses it depends on
        the key's distribution across the whole store, and each path below was
        measured on the delivery store at the reachable shape - a standalone
        dashboard holding 100,000 rows as a minority of a 777,349-row table, the
        677,349-row managed corpus being the rest - at the planner's defaults
        (``EXPLAIN (ANALYZE, BUFFERS)``, 2026-12-14, decision `PERF-R10`):

        * ``has_rows`` and a key present on this dashboard are bounded by the
          ``dashboard_id`` prefix: an index-only scan on
          ``idx_aggregated_data_dashboard_id`` returns one row, and the key test
          is decided on it - 2 tuples examined, 0.017-0.031 ms. Where the
          dashboard is the whole table the planner instead answers the present
          ``EXISTS`` with an early-stopping scan that examines the same 2 tuples,
          so this answer never scales with the stored slice.
        * a key absent from this dashboard but carried by rows elsewhere in the
          store is a **scan of the whole table** - 777,350 tuples, 3.6-4.2 s at
          777,349 rows - because the GIN's candidate set there is every row that
          carries the key elsewhere, and the planner prices the scan below it.
        * a key absent from the store entirely is the GIN's **empty bitmap**: a
          Bitmap Index Scan with 0 index tuples decides ``key_present`` without
          touching the table - 1 tuple, 0.034 ms. Without that index this answer
          becomes the same whole-table scan as the case above, which is why the
          index is kept (`PERF-R10`).

        ``legacy_key_present`` is ``false()`` when ``legacy_fields`` is empty and
        costs no scan; with legacy keys it is tested the same way as the
        canonical key and shares its two shapes.

        Args:
            dashboard_id: Dashboard identifier.
            field: Canonical filter field to probe.
            db: Async database session.
            legacy_fields: Pre-cutover bound-name keys for this field, if known.

        Returns:
            tuple[bool, bool, bool]: ``(has_rows, key_present, legacy_key_present)``.
        """
        try:
            row = (
                await db.execute(
                    self.dimension_presence_statement(
                        dashboard_id, field, legacy_fields=legacy_fields
                    )
                )
            ).one()
        except SQLAlchemyError as e:
            logger.error(
                "Error probing dimension presence: dashboard_id=%s, field=%s: %s",
                dashboard_id,
                field,
                e,
            )
            raise
        has_rows, key_present, legacy_key_present = (bool(value) for value in row)
        return has_rows, key_present, legacy_key_present

    @staticmethod
    def dimension_presence_statement(
        dashboard_id: UUID,
        field: str,
        *,
        legacy_fields: Sequence[str] = (),
    ) -> Any:
        """Build the exact presence statement ``dimension_presence`` executes.

        Kept separate so the real-PostgreSQL plan check explains the statement
        the readiness predicate actually runs.

        The access path is measured, not assumed, and it differs per answer:
        :meth:`dimension_presence` records the three paths observed on the
        delivery store at the reachable shape (dashboard prefix for a present
        key, a whole-table scan for a key that is absent here but common
        elsewhere, the GIN's empty bitmap for a key absent from the store), and
        decision `PERF-R10` rests on that measurement.
        """
        model = aggregated_data_model.AggregatedData
        scoped = model.dashboard_id == dashboard_id

        def key_present(key: str) -> Any:
            # ``?`` with a text-typed bind: the jsonb key-existence operator the
            # existing jsonb_ops GIN index serves. ``JSONB.has_key`` would bind
            # the key as jsonb (``jsonb ? jsonb`` is not an operator).
            return model.dims.op("?")(literal(key, Text))

        legacy_predicate = (
            or_(*(key_present(key) for key in legacy_fields))
            if legacy_fields
            else false()
        )
        return select(
            select(literal(1)).where(scoped).exists().label("has_rows"),
            select(literal(1))
            .where(scoped, key_present(field))
            .exists()
            .label("key_present"),
            select(literal(1))
            .where(scoped, legacy_predicate)
            .exists()
            .label("legacy_key_present"),
        )

    async def get_dashboard_page(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        *,
        per_graph_rows: int,
        max_rows_total: int,
        filters: dict[str, Any] | None = None,
        graph_id: UUID | None = None,
    ) -> list[Any]:
        """Read one bounded page for every chart of a dashboard in one statement.

        The page is a single CTE statement so the grouped filtered counts and the
        rows they bound come from **one snapshot**: under ``READ COMMITTED`` two
        statements take two snapshots, and a total from one snapshot bounding
        rows from another is exactly the skew this shape removes. The statement:

        1. ``counted`` groups the dashboard's filtered rows per ``graph_id``, using
           :meth:`_dashboard_filter_conditions` -- the same predicate the
           per-graph reads use, so a total can never disagree with its rows;
        2. ``graph_totals`` left-joins every graph of the dashboard (ordered by
           ``Graph.id``, i.e. uuid byte order) onto those counts, so a chart with
           no stored rows still contributes ``total = 0``;
        3. ``allocated`` derives each chart's allocation with window functions in
           ``Graph.id`` order:
           ``allocation = greatest(0, least(per_graph, max_total - sum(least(total, per_graph)) over preceding rows))``.
           Consumption is the allocated-and-returned bound (``least(total, cap)``),
           never the bare cap, so a chart holding fewer rows than its cap does not
           reserve the difference. ``greatest(0, ...)`` makes a negative
           allocation unrepresentable;
        4. one materialised ``numbered_rows`` CTE numbers each chart's filtered
           rows by ``id`` with ``row_number() over (partition by graph_id order
           by id)``. The bound is ``row_number <= allocation`` -- there is **no
           ``LIMIT``** anywhere in this statement (PostgreSQL rejects a variable
           in ``LIMIT``). Materialising the window is what keeps the whole
           dashboard slice sorted **once** instead of once per chart;
        5. two disjoint branches in one statement: kept rows join the numbered set
           on ``graph_id`` and the row bound; charts that keep nothing (a zero
           allocation or zero filtered rows) contribute one metadata-only row
           carrying their true ``total`` and ``allocation``. Every chart appears,
           with no ``ON``-clause pruning claimed: the numbered set is scanned
           per positive-allocation chart and only the row predicate removes rows.

        The flat rowset (``graph_id``, ``total``, ``allocation``, ``id``,
        ``dims``, ``metrics``) lets the service group in Python and keep the
        numeric JSON types exactly as stored; no JSON aggregation is involved.
        Orphan aggregate rows whose ``graph_id`` is not a graph of this dashboard
        appear in ``counted`` but join no ``graph_totals`` row, so they are
        ignored by the page (the dashboard-wide unfiltered total still counts
        them, as it always has).

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.
            per_graph_rows: Per-chart row cap (``data.max_rows_per_graph``).
            max_rows_total: Shared row budget across the returned page.
            filters: Optional dictionary of filters for JSONB field dims.
            graph_id: Optional single chart to read instead of the whole dashboard.

        Returns:
            list[Any]: Flat result rows ordered by ``graph_id`` then ``id``.
        """
        statement = self.dashboard_page_statement(
            dashboard_id=dashboard_id,
            per_graph_rows=per_graph_rows,
            max_rows_total=max_rows_total,
            filters=filters,
            graph_id=graph_id,
        )
        try:
            result = await db.execute(statement)
            rows = list(result.all())
            logger.info(
                "Aggregate page retrieved: dashboard_id=%s, graphs=%s, rows=%s",
                dashboard_id,
                len({row.graph_id for row in rows}),
                len(rows),
            )
            return rows
        except SQLAlchemyError as e:
            logger.error(
                "Error reading aggregate page dashboard_id=%s: %s",
                dashboard_id,
                e,
            )
            raise

    @staticmethod
    def dashboard_page_statement(
        *,
        dashboard_id: UUID,
        per_graph_rows: int,
        max_rows_total: int,
        filters: dict[str, Any] | None = None,
        graph_id: UUID | None = None,
    ) -> Any:
        """Build the single bounded page statement described on the read method.

        Kept separate so plan-shape assertions and ``EXPLAIN (ANALYZE, BUFFERS)``
        evidence compile exactly the statement the read executes. It has no
        ``LIMIT`` anywhere and bounds rows with ``row_number <= allocation``.
        """
        model = aggregated_data_model.AggregatedData
        graph = graph_model.Graph

        counted = (
            select(model.graph_id.label("graph_id"), func.count().label("total"))
            .where(
                *AggregatedDataRepository._dashboard_filter_conditions(
                    dashboard_id, filters, graph_id=graph_id
                )
            )
            .group_by(model.graph_id)
            .cte("counted")
        )

        totals_query = (
            select(
                graph.id.label("graph_id"),
                func.coalesce(counted.c.total, literal(0)).label("total"),
            )
            .select_from(
                graph_model.Graph.__table__.outerjoin(
                    counted, counted.c.graph_id == graph.id
                )
            )
            .where(graph.dashboard_id == dashboard_id)
        )
        if graph_id is not None:
            totals_query = totals_query.where(graph.id == graph_id)
        graph_totals = totals_query.cte("graph_totals")

        consumed = func.coalesce(
            func.sum(func.least(graph_totals.c.total, literal(per_graph_rows))).over(
                order_by=graph_totals.c.graph_id,
                rows=(None, -1),
            ),
            literal(0),
        )
        allocated = select(
            graph_totals.c.graph_id.label("graph_id"),
            graph_totals.c.total.label("total"),
            func.greatest(
                literal(0),
                func.least(
                    literal(per_graph_rows),
                    literal(max_rows_total) - consumed,
                ),
            ).label("allocation"),
        ).cte("allocated")

        numbered_rows = (
            select(
                model.graph_id.label("graph_id"),
                model.id.label("id"),
                model.dims.label("dims"),
                model.metrics.label("metrics"),
                func
                .row_number()
                .over(partition_by=model.graph_id, order_by=model.id)
                .label("row_number"),
            )
            .where(
                *AggregatedDataRepository._dashboard_filter_conditions(
                    dashboard_id, filters, graph_id=graph_id
                )
            )
            .cte("numbered_rows")
            # PostgreSQL materialises the window once instead of re-running it
            # per outer chart; without this fence the planner pulls the window
            # into the join and sorts the whole dashboard slice per chart.
            .prefix_with("MATERIALIZED")
        )

        # Two disjoint branches in one statement (D7's escalation option): kept
        # rows join the materialised numbered set on ``graph_id`` once; charts
        # that keep nothing (zero allocation or zero filtered rows) contribute a
        # single metadata-only row. An inner join here lets the planner reuse the
        # numbered set instead of re-scanning it per chart.
        kept = (
            select(
                allocated.c.graph_id.label("graph_id"),
                allocated.c.total.label("total"),
                allocated.c.allocation.label("allocation"),
                numbered_rows.c.id.label("id"),
                numbered_rows.c.dims.label("dims"),
                numbered_rows.c.metrics.label("metrics"),
            )
            .select_from(
                allocated.join(
                    numbered_rows,
                    numbered_rows.c.graph_id == allocated.c.graph_id,
                )
            )
            .where(
                allocated.c.allocation > literal(0),
                allocated.c.total > literal(0),
                numbered_rows.c.row_number <= allocated.c.allocation,
            )
        )
        degenerate = select(
            allocated.c.graph_id.label("graph_id"),
            allocated.c.total.label("total"),
            allocated.c.allocation.label("allocation"),
            null().label("id"),
            null().label("dims"),
            null().label("metrics"),
        ).where(
            or_(
                allocated.c.allocation == literal(0),
                allocated.c.total == literal(0),
            )
        )

        page = union_all(kept, degenerate).subquery("page")
        return select(
            page.c.graph_id,
            page.c.total,
            page.c.allocation,
            page.c.id,
            page.c.dims,
            page.c.metrics,
        ).order_by(page.c.graph_id, page.c.id)

    async def delete_by_graph_id(
        self,
        graph_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Delete aggregated data for graph.

        Args:
            graph_id: Graph identifier.
            db: Async database session.

        Returns:
            Number of deleted records.
        """
        try:
            result = await db.execute(
                delete(aggregated_data_model.AggregatedData).where(
                    aggregated_data_model.AggregatedData.graph_id == graph_id
                )
            )
            count = result.rowcount if hasattr(result, "rowcount") else 0
            logger.info(
                "Data deleted: graph_id=%s, count=%s",
                graph_id,
                count,
            )
            return count
        except SQLAlchemyError as e:
            logger.error(
                "Error deleting data graph_id=%s: %s",
                graph_id,
                e,
            )
            raise

    async def delete_by_dashboard_id(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Delete all aggregated data for dashboard.

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.

        Returns:
            Number of deleted records.
        """
        try:
            result = await db.execute(
                delete(aggregated_data_model.AggregatedData).where(
                    aggregated_data_model.AggregatedData.dashboard_id == dashboard_id
                )
            )
            count = result.rowcount if hasattr(result, "rowcount") else 0
            logger.info(
                "Data deleted: dashboard_id=%s, count=%s",
                dashboard_id,
                count,
            )
            return count
        except SQLAlchemyError as e:
            logger.error(
                "Error deleting data dashboard_id=%s: %s",
                dashboard_id,
                e,
            )
            raise

    async def get_dims_values(
        self,
        graph_id: UUID,
        dim_name: str,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[str]:
        """Get unique dimension values for graph, in stored chart order.

        Used to get filter value lists.
        Extracts unique values from JSONB field dims.

        Values are deduplicated and ordered by the smallest ``id`` of the rows
        carrying them, i.e. the position of each value's first occurrence in the
        stored row order. This keeps the uniqueness the previous ``DISTINCT``
        gave (a graph's rows can share a ``dim_name`` value across different
        composite ``dims``) while making the result deterministic -- the same
        interim guarantee as the other read methods (module docstring): under
        overwrite mode it tracks the chart order, under append mode it diverges
        (phase-14 hand-over ``C05-5``).

        Null identities are excluded from the returned list by design: the
        group-by text extraction renders a JSON ``null`` as SQL ``NULL`` (it
        groups under ``NULL``), and the trailing ``if row[0] is not None`` guard
        drops that group. This stays consistent with
        :meth:`_graph_filter_conditions`, whose null arms select null rows only
        when a filter is supplied; here the caller wants the concrete value
        labels, not the "missing" label, and ``sorted()`` over a list mixing
        ``None`` and ``str`` would raise ``TypeError`` (DP-103).

        Args:
            graph_id: Graph identifier.
            dim_name: Dimension name (field in JSONB dims).
            db: Async database session.
            limit: Optional maximum number of distinct values; ``None`` returns
                all.
            skip: Number of distinct values to skip (offset).

        Returns:
            List of unique dimension values, in stored row order (JSON-null
            identities excluded).
        """
        try:
            # One row per distinct value, carrying the smallest id that holds
            # it; ordering by that id fixes each value's first-seen position.
            value_expr = aggregated_data_model.AggregatedData.dims[dim_name].astext
            first_seen = (
                select(
                    value_expr.label("value_name"),
                    func.min(aggregated_data_model.AggregatedData.id).label("first_id"),
                )
                .where(aggregated_data_model.AggregatedData.graph_id == graph_id)
                .group_by(value_expr)
                .subquery()
            )
            query = select(first_seen.c.value_name).order_by(first_seen.c.first_id)
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            values = [row[0] for row in result if row[0] is not None]
            logger.info(
                "Dimension values retrieved: graph_id=%s, dim_name=%s, count=%s",
                graph_id,
                dim_name,
                len(values),
            )
            return values
        except SQLAlchemyError as e:
            logger.error(
                "Error getting dimension values graph_id=%s: %s",
                graph_id,
                e,
            )
            raise

    async def count_dims_values(
        self,
        graph_id: UUID,
        dim_name: str,
        db: AsyncSession,
    ) -> int:
        """Return the true, untruncated count of distinct dimension values.

        A single ``COUNT(DISTINCT ...)`` over the same predicate as
        ``get_dims_values``, so the reported total can never disagree with the
        values the same request is allowed to return.

        The null identity is counted the way ``COUNT(DISTINCT ...)`` already
        treats it: all JSON-``null`` rows render to SQL ``NULL`` and collapse to
        a single distinct value, and it is not exposed as a filter label here --
        coherent with :meth:`get_dims_values`, which excludes null from its
        returned value list by design (DP-103).

        Args:
            graph_id: Graph identifier.
            dim_name: Dimension name (field in JSONB dims).
            db: Async database session.

        Returns:
            int: The number of distinct values for the dimension.
        """
        try:
            value_expr = aggregated_data_model.AggregatedData.dims[dim_name].astext
            result = await db.execute(
                select(func.count(func.distinct(value_expr))).where(
                    aggregated_data_model.AggregatedData.graph_id == graph_id
                )
            )
            return int(result.scalar_one())
        except SQLAlchemyError as e:
            logger.error(
                "Error counting dimension values graph_id=%s: %s",
                graph_id,
                e,
            )
            raise
