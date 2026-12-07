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
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only, noload

from mkobi.db.models import aggregated_data as aggregated_data_model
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
        self, dashboard_id: UUID, graph_id: UUID, db: AsyncSession,
        incoming_dates: tuple[date, ...],
    ) -> set[date]:
        """Query all candidate dates in bounded predicates without display limits."""
        model = aggregated_data_model.AggregatedData
        value = model.dims["date"].astext
        represented: set[date] = set()
        for offset in range(0, len(incoming_dates), 1000):
            rows = await db.scalars(select(value).where(
                model.dashboard_id == dashboard_id, model.graph_id == graph_id,
                value.in_([d.isoformat() for d in incoming_dates[offset:offset + 1000]]),
            ).distinct())
            represented.update(date.fromisoformat(row) for row in rows)
        return represented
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
                .where(aggregated_data_model.AggregatedData.dashboard_id == dashboard_id)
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
    def _graph_filter_conditions(
        graph_id: UUID,
        dashboard_id: UUID | None,
        filters: dict[str, Any] | None,
    ) -> list[Any]:
        """Build the shared WHERE conditions for a graph's aggregate read/count.

        Both the bounded row select and its ``COUNT(*)`` companion filter on the
        same predicates, so the reported total can never disagree with the rows
        the same request is allowed to return.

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
            graph_id: Graph identifier (UUID).
            dashboard_id: Optional dashboard identifier for additional filtering.
            filters: Optional dictionary of filters for JSONB field dims.

        Returns:
            list[Any]: SQLAlchemy boolean expressions to pass to ``where``.
        """
        conditions: list[Any] = [
            aggregated_data_model.AggregatedData.graph_id == graph_id
        ]
        if dashboard_id is not None:
            conditions.append(
                aggregated_data_model.AggregatedData.dashboard_id == dashboard_id
            )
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
                delete(aggregated_data_model.AggregatedData)
                .where(aggregated_data_model.AggregatedData.graph_id == graph_id)
            )
            count = result.rowcount if hasattr(result, 'rowcount') else 0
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
                delete(aggregated_data_model.AggregatedData)
                .where(aggregated_data_model.AggregatedData.dashboard_id == dashboard_id)
            )
            count = result.rowcount if hasattr(result, 'rowcount') else 0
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
                .where(
                    aggregated_data_model.AggregatedData.graph_id == graph_id
                )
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
