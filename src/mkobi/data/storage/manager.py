"""Storage manager for aggregated data.

Implements operations for saving, updating, deleting and retrieving
aggregated data for dashboards in PostgreSQL.

Features:
- Uses PostgreSQL UPSERT (ON CONFLICT DO UPDATE)
- Supports batch insert/upsert
- Does not manage transactions (commit/rollback is external)
- Uses SQLAlchemy Core
- No race condition

Dimension identity
------------------
``_canonicalize_dims`` is applied at every write surface (``_bulk_insert``,
``_bulk_upsert`` and ``upsert_aggregate``) so a dimension value is stored as
its canonical form and the conflict target ``((dims)::text)`` matches. The
canonical form is injective: a missing value or a non-finite float becomes a
real JSON ``null`` (a distinct identity from the empty string ``""``), and a
finite scalar becomes its canonical text spelling. See
:func:`_canonicalize_dim_scalar` for the rule (DP-103, refined by DP-205).

The numeric half of that rule is **shared with the read path**: both this
module and ``db/repositories/aggregated_data_repo.py`` render through
:func:`mkobi.utils.dimension_identity.render_dimension_scalar`, so an equal
``int`` and ``float`` value (``1`` and ``1.0``) store as one identity and a
filter spelled either way finds the row that was written. A writer-only
normalisation would split the category on the next append or stop the filter
from matching.

Dimension width
---------------
Every row's ``dims`` document is the ``((dims)::text)`` unique-index key, so an
unbounded document inflates the index and every upsert touching it. The
canonical text is measured at the write boundary and a document wider than
:data:`MAX_CANONICAL_DIMS_BYTES` is refused before any delete or upsert, leaving
prior rows intact. Reads are unaffected, so pre-existing oversized rows stay
readable until an operator remediates the board (see the census query in
``docs/09-database/schema-processing.md``).
"""

from __future__ import annotations

import json
import logging
import warnings
from collections.abc import Mapping, Set as AbstractSet
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from sqlalchemy import (
    Text,
    and_,
    bindparam,
    cast as sa_cast,
    column,
    delete,
    func,
    select,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID, insert

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.models.enums import AggregateMergePolicy, ErrorCode, UploadMode
from mkobi.models.ingestion_batch import (
    COVERAGE_KEY,
    merge_validated_additive_metrics,
    validate_additive_metrics,
)
from mkobi.utils.dimension_identity import render_dimension_scalar
from mkobi.utils.exceptions import AppException

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


def _normalize_json_keys(data: Any) -> Any:
    """Recursively sort dictionary keys for deterministic JSON serialization.

    Ensures that semantically identical JSON objects produce the same text
    representation regardless of original key ordering. Two tests assert this
    key-sort contract. Note that jsonb canonicalises key order itself, so this
    sort is cosmetic for index identity -- it is not what makes the conflict
    target stable.

    Args:
        data: Any JSON-serializable data structure.

    Returns:
        The same data with all dict keys sorted recursively.
    """
    if isinstance(data, dict):
        return {k: _normalize_json_keys(v) for k, v in sorted(data.items())}
    if isinstance(data, list):
        return [_normalize_json_keys(item) for item in data]
    return data


def _canonicalize_dim_scalar(value: Any) -> str | None:
    """Canonicalise a single dimension value to its stored form -- injectively.

    Row identity on ``aggregated_data`` is the unique index
    ``uq_aggregated_data_dashboard_graph_dims`` on
    ``(dashboard_id, graph_id, dims::text)``, and every write surface names the
    conflict target ``text("((dims)::text)")``. The same logical value renders
    differently with its native type -- ``{"region": "1"}`` under a ``Utf8``
    column and ``{"region": 1}`` under an ``Int64`` column -- so no conflict
    match occurs and one category becomes two rows, doubling every chart total.

    The canonical form must also be **injective**: two logically distinct
    categories may never share one stored identity (DP-103). The numeric and
    null arms are delegated to the shared renderer
    :func:`mkobi.utils.dimension_identity.render_dimension_scalar`, which the
    read path (``AggregatedDataRepository._graph_filter_conditions``) uses as
    well, so a filter value renders exactly as the identity that was stored
    (DP-205). Its rule, and the ``2**53`` boundary above which an equal ``int``
    and ``float`` value deliberately diverge, are documented there. Applied at
    this layer:

    - ``None`` -> ``None`` (a real JSON ``null``). This is a distinct identity
      from the empty string ``""``: "the dimension is missing" and "the
      dimension's value is the empty string" are different categories, and
      collapsing them onto one row let an APPEND upsert silently replace one
      group's aggregate with the other's.
    - A non-finite ``float`` (``nan``, ``inf``, ``-inf``) -> ``None``. A
      non-finite number is not a meaningful category, so it shares the ``null``
      identity instead of the string ``"nan"``, which belongs to a literal
      ``"nan"`` text dimension. This guard is defense-in-depth for dimension
      columns the validator does not cover (DP-102 covers metrics only).
    - A ``bool`` -> ``"True"`` / ``"False"``; a finite ``int`` -> exact decimal
      text; a finite ``float`` -> ``"0"`` for signed zero, the integer spelling
      when integral and within the exactly-representable range, otherwise its
      shortest ``repr`` (``'1e-07'``, ``'1e+22'``). Storing ``1e-07`` as a JSON
      string keeps ``->>`` returning ``'1e-07'``; native storage would render it
      through ``numeric`` as ``0.0000001`` and no reader could reproduce it.
    - A value with ``isoformat`` (``date``, ``datetime``) -> its ISO string,
      keeping the ``T`` separator. A blanket ``str()`` would give
      ``'2024-01-01 00:00:00'`` and silently re-space every stored datetime.
    - Anything else -> ``str(value)``.

    ``metrics`` are deliberately NOT canonicalised -- numbers there are the data.
    """
    if value is None or isinstance(value, (int, float)):
        # ``bool`` is an ``int`` subclass and is handled by the shared rule's
        # boolean arm, which is checked first there.
        return cast("str | None", render_dimension_scalar(value))
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


def _canonicalize_dims(data: Any) -> dict[str, Any]:
    """Canonicalise a ``dims`` mapping so one logical category is one row.

    Delegates the key-sort contract to :func:`_normalize_json_keys` and maps
    every scalar value through :func:`_canonicalize_dim_scalar`, so the value
    PostgreSQL serialises into the index key is the exact same bytes for every
    write surface. Nested dicts and lists are canonicalised recursively so the
    key-sort contract is preserved at every level. This lives in the storage
    layer -- not in ``AggregationService._coerce_dim_value`` -- because the
    conflict target ``((dims)::text)`` is evaluated by PostgreSQL on the value
    about to be inserted, so this is the only placement where the index key and
    the stored value are provably identical, and the only one that covers all
    three write surfaces including a hand-built ``save_aggregates`` call that
    bypasses the service.

    The numeric spelling this produces is the same one the read path applies to
    a filter value, both coming from
    :func:`mkobi.utils.dimension_identity.render_dimension_scalar` (DP-205).

    Args:
        data: A ``dims`` mapping (already validated as a dict).

    Returns:
        The same structure with keys sorted and scalar values canonicalised.
    """
    return {
        key: _canonicalize_dims_value(nested)
        for key, nested in _normalize_json_keys(data).items()
    }


def _canonicalize_dims_value(value: Any) -> Any:
    """Recursively canonicalise a dims value: scalars canonicalised, containers kept.

    Args:
        value: A scalar, dict or list from a ``dims`` mapping.

    Returns:
        Scalars mapped through :func:`_canonicalize_dim_scalar` (so a missing or
        non-finite scalar becomes ``None``, a real JSON ``null``); dicts and
        lists rebuilt recursively with their keys sorted.
    """
    if isinstance(value, dict):
        return {
            key: _canonicalize_dims_value(nested)
            for key, nested in _normalize_json_keys(value).items()
        }
    if isinstance(value, list):
        return [_canonicalize_dims_value(item) for item in value]
    return _canonicalize_dim_scalar(value)


#: Maximum UTF-8 byte length of one row's canonical ``dims`` JSONB text.
#:
#: Row identity is the unique index ``uq_aggregated_data_dashboard_graph_dims``
#: on ``(dashboard_id, graph_id, dims::text)``, so every stored dimension is
#: copied into an index key. A single unbounded ``dims`` document therefore
#: inflates the index and every upsert that touches it. This budget bounds that
#: key. 1,024 bytes is the conservative start point from plan 11 (PERF-203)
#: against an 8 KiB block; it is a module constant rather than a setting because
#: it is an engineering bound on the storage format, not deployment policy.
MAX_CANONICAL_DIMS_BYTES: int = 1024


class DimensionWidthExceededError(AppException):
    """Refusal for an aggregate whose canonical ``dims`` text is too wide.

    Raised at the storage write boundary before any destructive delete or
    upsert, so an over-budget overwrite leaves the previous rows intact and
    readable. It is an ``AppException`` because the failure surfaces as a
    processing (aggregation) failure: the worker classifies it by its
    ``ErrorCode`` and records the fixed ``detail`` sentence durably.

    The constructor accepts only the byte budget and builds a fixed sentence
    from it. The dimension keys, their values and the observed size never enter
    the message, so no row content can leak into a processing log or an API
    error response.
    """

    def __init__(self, limit_bytes: int) -> None:
        if (
            not isinstance(limit_bytes, int)
            or isinstance(limit_bytes, bool)
            or limit_bytes <= 0
        ):
            raise ValueError("limit_bytes must be a positive integer")
        self.limit_bytes = limit_bytes
        super().__init__(
            code=ErrorCode.VALIDATION_ERROR,
            detail=(
                "A single row's dimensions exceed the "
                f"{limit_bytes}-byte canonical limit. Reduce the number or "
                "length of the dimension values for this chart."
            ),
        )


def _canonical_dims_text(dims: dict[str, Any]) -> str:
    """Render canonical ``dims`` as PostgreSQL's JSONB ``::text`` output.

    The ``((dims)::text)`` unique index is evaluated by PostgreSQL on the
    stored JSONB value, so the byte bound must be measured on exactly that
    text. Canonical scalarisation (:func:`_canonicalize_dims`) reduces every
    leaf to a JSON string or ``null``, and PostgreSQL renders such a document
    with one space after each ``:`` and ``,`` and raw UTF-8 for non-ASCII
    bytes -- exactly ``json.dumps(..., ensure_ascii=False, separators=(", ",
    ": "))``. The only remaining difference is object key ordering, which
    PostgreSQL sorts by length then bytes while this keeps the canonicalised
    insertion order; key order does not change the byte count, so the measured
    length equals ``octet_length(canonical_json::jsonb::text)``.

    Args:
        dims: A raw ``dims`` mapping (validated as a dict by the caller).

    Returns:
        The canonical JSON text whose UTF-8 length bounds the index key.
    """
    return json.dumps(
        _canonicalize_dims(dims),
        ensure_ascii=False,
        separators=(", ", ": "),
    )


def _enforce_dims_byte_budget(dims: dict[str, Any]) -> None:
    """Refuse a ``dims`` document wider than the canonical byte budget.

    Args:
        dims: A raw ``dims`` mapping (already known to be a dict).

    Raises:
        DimensionWidthExceededError: When the canonical JSON text is wider
            than :data:`MAX_CANONICAL_DIMS_BYTES`.
    """
    if len(_canonical_dims_text(dims).encode("utf-8")) > MAX_CANONICAL_DIMS_BYTES:
        raise DimensionWidthExceededError(MAX_CANONICAL_DIMS_BYTES)


# Per-row stored measure-key subquery behind the APPEND contract probe (DP-212).
# ``jsonb_object_keys`` enumerates one row's stored measure names and the managed
# coverage key is dropped: it is publication bookkeeping, not a measure, and a
# naive key-set comparison would refuse every append on a dashboard that a
# managed batch has ever published to. ``coalesce`` maps "no remaining key" --
# an empty ``metrics`` object, or one holding only the coverage key -- onto an
# empty array, so a stored row with no measure still takes part in the
# comparison instead of disappearing from it.
_STORED_MEASURE_KEYS_SQL = (
    "SELECT coalesce(jsonb_agg(measure_key), '[]'::jsonb) AS measure_keys "
    "FROM jsonb_object_keys(aggregated_data.metrics) AS measure_key "
    "WHERE measure_key <> :coverage_key"
)

# The APPEND contract probe. Containment is tested in BOTH directions (``@>``
# and ``<@``) over JSONB arrays, so the comparison is set equality and never
# depends on key order or collation. ``LIMIT 1`` makes it an existence probe on
# the ``(dashboard_id, graph_id)`` index: a refusal stops at the first offending
# row and no row payload is read into Python. A graph with no stored row matches
# nothing at all, which is what keeps an initial append allowed.
_MEASURE_KEY_MISMATCH_PROBE_SQL = " ".join((
    "SELECT 1 FROM aggregated_data, LATERAL (",
    _STORED_MEASURE_KEYS_SQL,
    ") AS stored",
    "WHERE aggregated_data.dashboard_id = :dashboard_id",
    "AND aggregated_data.graph_id = :graph_id",
    "AND NOT (stored.measure_keys @> :expected_keys",
    "AND stored.measure_keys <@ :expected_keys)",
    "LIMIT 1",
))


class StorageManager:
    """Storage manager for aggregated data.

    Writes are set-based. The chunk size is derived from the store's
    bind-parameter limit rather than an arbitrary constant, so the statement
    count for a save is ``ceil(N / ROWS_PER_STATEMENT)`` and is bounded by a
    protocol limit, not by a magic number.
    """

    # PostgreSQL's protocol limit on bind parameters in a single statement
    # (``MaxBindParams`` in the backend). It is a property of the store, not a
    # tuning choice.
    MAX_BIND_PARAMS: int = 65535

    # Columns written per row by ``_write_set_based`` for ``aggregated_data``:
    # ``dashboard_id``, ``graph_id``, ``dims``, ``metrics``.
    COLUMNS_PER_ROW: int = 4

    # Largest number of rows a statement may carry before it would exceed the
    # bind-parameter ceiling in the equally bounded row-per-parameter form. With
    # the four columns above this is 65535 // 4 = 16383. A statement actually
    # binds two parameters -- one dashboard UUID and one JSON document expanded
    # by ``jsonb_to_recordset`` -- whatever its row count, so this bound is the
    # conservative chunk size that keeps one document from growing without
    # limit while still making the statement count a small fraction of the old
    # per-1000-row chunking.
    ROWS_PER_STATEMENT: int = MAX_BIND_PARAMS // COLUMNS_PER_ROW

    def __init__(self, db: AsyncSession) -> None:
        """Initialize manager.

        Args:
            db: Async SQLAlchemy session.
        """
        self.db = db

    # =========================================================================
    # Public API
    # =========================================================================

    async def save_aggregates(
        self,
        dashboard_id: UUID,
        aggregates: list[dict[str, Any]],
        clear_old: bool = False,
        *,
        merge: AggregateMergePolicy = AggregateMergePolicy.REPLACE,
        graphs_empty_at_start: AbstractSet[UUID] = frozenset(),
    ) -> int:
        """Save aggregated data.

        When clear_old=True:
        - deletes old dashboard data
        - performs bulk insert

        When clear_old=False:
        - performs bulk upsert

        ``merge`` selects how an incoming row combines with a stored row of the
        same ``(graph_id, dims)`` key on the APPEND (upsert) path. ``REPLACE`` is
        the default and today's behaviour for every generic and legacy caller:
        the stored ``metrics`` is overwritten. ``ADDITIVE`` is selected only by
        the managed package publication path, whose rows store additive
        components that combine exactly by addition (see
        :func:`mkobi.models.ingestion_batch.merge_additive_metrics`). An
        OVERWRITE (``clear_old=True``) always replaces and cannot be additive.

        ``graphs_empty_at_start`` carries the managed publication's per-graph
        proof that a graph held no stored rows when the publishing transaction
        began. It is computed once per publication inside the advisory-locked
        transaction (``publish_prepared``), never here: this manager is
        constructed per flush, so a check at this layer would be falsified by the
        graph's own first flush. For a graph in this set the additive stored-row
        probe is skipped because it is a provable no-op. The default empty set
        means "no proof" and probes every graph exactly as before, so every
        generic and legacy caller is unchanged. It has no effect on ``REPLACE``.

        Args:
            dashboard_id: Dashboard ID.
            aggregates: Aggregated data.
            clear_old: Delete old data.
            merge: How a conflicting row's ``metrics`` combine on the upsert path.
            graphs_empty_at_start: Graphs the publication proved held no stored
                rows at its start, so their additive probe is skipped.

        Returns:
            int: Number of aggregate rows stored by this call, one row per
            ``(graph_id, dims)`` group written. This is the authoritative
            "rows processed" figure for a run (DP-106); it is 0 for an empty
            ``aggregates`` list.

        Raises:
            ValueError: Validation error, or an additive merge on an OVERWRITE.
            SQLAlchemyError: Database error.
        """
        if clear_old and merge is not AggregateMergePolicy.REPLACE:
            raise ValueError("An OVERWRITE write always replaces; it cannot merge")
        # The empty-list check must not short-circuit a clear_old=True call
        # before its own delete. Returning early here while the caller's
        # separate clear_dashboard_values still ran produced a torn state: the
        # old aggregate rows survived, the filter-value list was wiped, and the
        # run reported success (DP-004). An empty list with clear_old=True
        # therefore still performs the clear -- no rows are inserted and the
        # method returns 0, but the clear is not skipped. Callers that must
        # preserve the previous rows (the worker's empty-selection guard) fail
        # before reaching this method.
        if not aggregates:
            logger.info(
                "Empty aggregates list for dashboard_id=%s",
                dashboard_id,
            )

            if clear_old:
                deleted = await self.delete_by_dashboard(dashboard_id)

                logger.info(
                    "Deleted %d old records for dashboard_id=%s",
                    deleted,
                    dashboard_id,
                )

            return 0

        self._validate_aggregates(aggregates)

        graph_ids = {agg["graph_id"] for agg in aggregates}

        await self._validate_graphs_exist(
            graph_ids=graph_ids,
            dashboard_id=dashboard_id,
        )

        if clear_old:
            # OVERWRITE is an exact replacement: delete the dashboard's rows and
            # insert these, never merge. ``_bulk_insert`` pins ``REPLACE``, and
            # the guard above already refused any additive policy on this path.
            deleted = await self.delete_by_dashboard(dashboard_id)

            logger.info(
                "Deleted %d old records for dashboard_id=%s",
                deleted,
                dashboard_id,
            )

            inserted = await self._bulk_insert(
                dashboard_id=dashboard_id,
                aggregates=aggregates,
                table_model=AggregatedData,
            )

            logger.info(
                "Inserted %d aggregates for dashboard_id=%s",
                inserted,
                dashboard_id,
            )

            return inserted

        processed = await self._bulk_upsert(
            dashboard_id=dashboard_id,
            aggregates=aggregates,
            table_model=AggregatedData,
            merge=merge,
            graphs_empty_at_start=graphs_empty_at_start,
        )

        logger.info(
            "Upserted %d aggregates for dashboard_id=%s",
            processed,
            dashboard_id,
        )

        return processed

    async def upsert_aggregate(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        dims: dict[str, Any],
        metrics: dict[str, Any],
    ) -> bool:
        """Perform UPSERT for a single aggregate.

        Returns:
            True if a new record was inserted.
            False if an existing record was updated.
        """
        self._validate_single_aggregate(dims, metrics)

        await self._validate_graphs_exist(
            graph_ids={graph_id},
            dashboard_id=dashboard_id,
        )

        normalized_dims = _canonicalize_dims(dims)

        stmt = insert(AggregatedData).values(
            dashboard_id=dashboard_id,
            graph_id=graph_id,
            dims=normalized_dims,
            metrics=metrics,
        )

        stmt = stmt.on_conflict_do_update(
            index_elements=[
                AggregatedData.dashboard_id,
                AggregatedData.graph_id,
                text("((dims)::text)"),
            ],
            set_={
                "metrics": stmt.excluded.metrics,
            },
        ).returning(AggregatedData.id)

        result = await self.db.execute(stmt)

        inserted = result.scalar_one_or_none() is not None

        logger.debug(
            "UPSERT aggregate dashboard_id=%s graph_id=%s",
            dashboard_id,
            graph_id,
        )

        return inserted

    async def get_aggregates(
        self,
        dashboard_id: UUID,
        graph_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve aggregated data."""
        query = select(
            AggregatedData.id,
            AggregatedData.graph_id,
            AggregatedData.dims,
            AggregatedData.metrics,
        ).where(
            AggregatedData.dashboard_id == dashboard_id,
        )

        if graph_id:
            query = query.where(
                AggregatedData.graph_id == graph_id,
            )

        result = await self.db.execute(query)

        return [
            {
                "id": row.id,
                "graph_id": row.graph_id,
                "dims": row.dims,
                "metrics": row.metrics,
            }
            for row in result
        ]

    async def get_distinct_dim_values(
        self,
        dashboard_id: UUID,
        dim_keys: list[str],
        limit: int | None = None,
    ) -> dict[str, list[Any]]:
        """Read the distinct non-null values of each dimension key.

        This is the single filter-vocabulary read: the worker's filter-value
        rebuild calls it in BOTH write modes (and its caller clears the
        vocabulary unconditionally). The rebuild only needs the distinct values
        of each filter dimension, not every aggregate row. This bounded,
        DISTINCT read serves that: per requested key it issues
        ``SELECT DISTINCT dims ->> key`` with a non-null predicate, ordered for
        determinism and optionally limited. It reads the dimension key's stored
        scalar directly -- the write path (:func:`_canonicalize_dim_scalar`)
        stores every scalar as text, so ``->>`` returns that same canonical form
        and no read-side canonicalisation is applied here.

        A JSON ``null`` dimension (a missing value, stored as a real JSON
        ``null`` per DP-103) renders as SQL ``NULL`` through ``->>`` and is
        excluded, matching :meth:`AggregationService.extract_filter_values`,
        which skips ``None``.

        Args:
            dashboard_id: Dashboard identifier (UUID).
            dim_keys: Dimension keys to read distinct values for.
            limit: Optional per-key cap on the number of distinct values;
                ``None`` returns every distinct value.

        Returns:
            Mapping of each requested key to its distinct values in ascending
            order. Keys with no stored value map to an empty list.
        """
        values_by_key: dict[str, list[Any]] = {key: [] for key in dim_keys}

        for key in dim_keys:
            dim_value = AggregatedData.dims[key].astext
            query = (
                select(dim_value)
                .where(
                    AggregatedData.dashboard_id == dashboard_id,
                    dim_value.is_not(None),
                )
                .distinct()
                .order_by(dim_value)
            )
            if limit is not None:
                query = query.limit(limit)

            result = await self.db.execute(query)
            values_by_key[key] = list(result.scalars().all())

        logger.debug(
            "Distinct dim values read: dashboard_id=%s, keys=%d, limit=%s",
            dashboard_id,
            len(dim_keys),
            limit,
        )

        return values_by_key

    async def find_measure_key_mismatches(
        self,
        dashboard_id: UUID,
        expected_by_graph: Mapping[UUID, set[str]],
    ) -> list[UUID]:
        """Return the graphs whose stored measure keys differ from the expected set.

        An APPEND upserts only the rows for the incoming dimension keys and
        leaves every other row of the same graph untouched, so a chart whose
        metric set or aggregation function changed would end up serving two
        incompatible measure-name vocabularies from one graph (DP-212). The
        caller therefore compares each affected chart's expected measure keys
        with the stored measure keys of **every** row of that chart -- including
        rows an append would not touch -- before it writes anything.

        The comparison is per row, not over a union of keys: rows whose combined
        key sets happen to equal the expectation (`{"a_sum", "b_sum"}` beside
        `{"a_sum"}`) are still incompatible row by row, and a union would hide
        exactly that.

        Each probe is a bounded existence check: ``jsonb_object_keys`` of one
        row's ``metrics`` (the managed coverage key excluded) is compared with
        the expected set by containment in both directions, and ``LIMIT 1``
        stops at the first offending row. No row payload is read into Python and
        the check runs on the ``(dashboard_id, graph_id)`` index.

        "No stored rows" and "stored rows with an empty key set" are different
        answers: the first matches no row at all, so the graph is not reported
        and an initial append is allowed; the second is a stored row whose
        measures do not carry the expected keys, so it is reported.

        Args:
            dashboard_id: Dashboard owning the rows, scoping every probe.
            expected_by_graph: Expected measure-key set per graph id. A graph id
                absent from this mapping is not probed.

        Returns:
            The graph ids whose stored rows are incompatible, in the order the
            mapping was given. Empty when every stored row matches.
        """
        probe = text(_MEASURE_KEY_MISMATCH_PROBE_SQL).bindparams(
            bindparam("dashboard_id", type_=PG_UUID(as_uuid=True)),
            bindparam("graph_id", type_=PG_UUID(as_uuid=True)),
            bindparam("coverage_key", type_=Text),
            bindparam("expected_keys", type_=JSONB),
        )

        mismatched: list[UUID] = []

        for graph_id, expected_keys in expected_by_graph.items():
            result = await self.db.execute(
                probe,
                {
                    "dashboard_id": dashboard_id,
                    "graph_id": graph_id,
                    "coverage_key": COVERAGE_KEY,
                    # A JSON array bound as JSONB: containment on arrays is
                    # set containment, so the order of this list is irrelevant.
                    "expected_keys": sorted(expected_keys),
                },
            )
            if result.first() is not None:
                mismatched.append(graph_id)

        logger.debug(
            "Measure-key contract checked: dashboard_id=%s, graphs=%d, mismatched=%d",
            dashboard_id,
            len(expected_by_graph),
            len(mismatched),
        )

        return mismatched

    async def delete_by_graph(
        self,
        graph_id: UUID,
    ) -> int:
        """Delete data for a specific graph."""
        result = await self.db.execute(
            delete(AggregatedData).where(
                AggregatedData.graph_id == graph_id,
            )
        )

        deleted = result.rowcount or 0

        logger.info(
            "Deleted %d records for graph_id=%s",
            deleted,
            graph_id,
        )

        return deleted

    async def delete_by_dashboard(
        self,
        dashboard_id: UUID,
    ) -> int:
        """Delete all data for a dashboard."""
        result = await self.db.execute(
            delete(AggregatedData).where(
                AggregatedData.dashboard_id == dashboard_id,
            )
        )

        deleted = result.rowcount or 0

        logger.info(
            "Deleted %d records for dashboard_id=%s",
            deleted,
            dashboard_id,
        )

        return deleted

    # =========================================================================
    # Internal methods
    # =========================================================================

    async def _bulk_insert(
        self,
        dashboard_id: UUID,
        aggregates: list[dict[str, Any]],
        table_model: Any,
    ) -> int:
        """Perform the OVERWRITE write as one set-based statement per chunk.

        An OVERWRITE is an exact replacement: the dashboard's rows are deleted
        first and these rows are inserted, never merged. The merge policy is
        therefore pinned to ``REPLACE`` here, so no caller can route an additive
        merge through ``clear_old=True``.

        Each statement is an ``INSERT ... SELECT`` over
        ``jsonb_to_recordset(<document bind>)``, so a chunk of N rows costs a
        fixed two bind parameters -- one dashboard UUID and one JSON document --
        regardless of N, not one per row. The chunk size is still bounded, by
        the derived :attr:`ROWS_PER_STATEMENT`, so no single statement carries
        an unbounded document. Statement count is
        ``ceil(N / ROWS_PER_STATEMENT)``.
        """
        return await self._write_set_based(
            dashboard_id=dashboard_id,
            aggregates=aggregates,
            table_model=table_model,
            on_conflict=False,
            merge=AggregateMergePolicy.REPLACE,
        )

    async def _bulk_upsert(
        self,
        dashboard_id: UUID,
        aggregates: list[dict[str, Any]],
        table_model: Any,
        *,
        merge: AggregateMergePolicy = AggregateMergePolicy.REPLACE,
        graphs_empty_at_start: AbstractSet[UUID] = frozenset(),
    ) -> int:
        """Perform the APPEND write as one set-based upsert statement per chunk.

        Same ``jsonb_to_recordset`` shape as :meth:`_bulk_insert`, plus the
        ``ON CONFLICT ... DO UPDATE`` clause. The conflict target is the
        expression unique index ``uq_aggregated_data_dashboard_graph_dims`` on
        ``((dims)::text)``, named identically to every other write site.

        ``merge`` is forwarded to :meth:`_write_set_based`. The default
        ``REPLACE`` is today's behaviour and is never changed here silently;
        ``ADDITIVE`` is chosen explicitly by the managed publication path.
        ``graphs_empty_at_start`` is forwarded unchanged and only matters on the
        ``ADDITIVE`` path.
        """
        return await self._write_set_based(
            dashboard_id=dashboard_id,
            aggregates=aggregates,
            table_model=table_model,
            on_conflict=True,
            merge=merge,
            graphs_empty_at_start=graphs_empty_at_start,
        )

    async def _write_set_based(
        self,
        dashboard_id: UUID,
        aggregates: list[dict[str, Any]],
        table_model: Any,
        *,
        on_conflict: bool,
        merge: AggregateMergePolicy = AggregateMergePolicy.REPLACE,
        graphs_empty_at_start: AbstractSet[UUID] = frozenset(),
    ) -> int:
        """Write rows in set-based chunks, optionally as an UPSERT.

        Each chunk becomes one typed JSON document bound as a single
        ``JSONB`` parameter and expanded by ``jsonb_to_recordset`` into the
        insert-from-select, so a statement carries exactly two parameters
        whatever its row count: the dashboard UUID and the document.

        Canonicalisation is applied here, at the write surface, so the bytes
        PostgreSQL serialises into the ``((dims)::text)`` index key are exactly
        the bytes stored -- the property the conflict target depends on.

        ``merge`` selects how an incoming row combines with a stored row of the
        same key. ``REPLACE`` overwrites ``metrics`` with the incoming document
        and is today's behaviour for every generic/legacy caller. ``ADDITIVE``
        is chosen only by the managed publication path: before the UPSERT, the
        stored rows for this chunk's own keys are read once and each row's
        additive components are combined, so the UPSERT writes the merged value.
        The extra read is the merge cost, charged only to additive writes; the
        conflict target, canonical ``dims`` and chunked statement shape are
        unchanged. An additive merge is valid only on the UPSERT path.

        ``graphs_empty_at_start`` is the publication's per-graph proof that a
        graph held no stored rows when the publishing transaction began; for a
        graph in it the stored-row probe is skipped. See
        :meth:`_merge_additive_chunk` for the safety argument.

        Args:
            dashboard_id: Dashboard owning every row in ``aggregates``.
            aggregates: Validated aggregate dicts (``graph_id``, ``dims``,
                ``metrics``).
            table_model: The ORM model class for the target table.
            on_conflict: When True, append the UPSERT clause; when False, the
                plain insert used by the OVERWRITE path.
            merge: How a conflicting row's ``metrics`` combine.
            graphs_empty_at_start: Graphs whose stored-row additive probe is a
                proven no-op for this publication.

        Returns:
            The number of rows written (one per input aggregate).
        """
        if merge is AggregateMergePolicy.ADDITIVE and not on_conflict:
            raise ValueError("Additive merge requires the UPSERT write path")
        total = 0

        for start in range(0, len(aggregates), self.ROWS_PER_STATEMENT):
            chunk = aggregates[start : start + self.ROWS_PER_STATEMENT]
            if merge is AggregateMergePolicy.ADDITIVE:
                chunk, canonical_dims = await self._merge_additive_chunk(
                    dashboard_id, chunk, graphs_empty_at_start=graphs_empty_at_start
                )
            else:
                canonical_dims = [
                    _canonicalize_dims(aggregate["dims"]) for aggregate in chunk
                ]

            # ``_merge_additive_chunk`` may return the caller's own rows uncopied
            # (the empty-map path and unmatched new keys) and returns one
            # canonical dims document per row; the document below reuses that
            # rendering instead of canonicalising every row a second time.
            # Nothing here mutates a row.
            #
            # One bounded document per chunk. Graph ids are UUID strings and
            # dims are canonicalised once per row, so the value PostgreSQL
            # indexes is the value stored; metrics pass through unchanged
            # (nested JSON, measure/coverage values, real nulls). Duplicate keys
            # inside the document are preserved -- the store, not this loop,
            # refuses them.
            document = [
                {
                    "graph_id": str(aggregate["graph_id"]),
                    "dims": dims,
                    "metrics": aggregate["metrics"],
                }
                for aggregate, dims in zip(chunk, canonical_dims, strict=True)
            ]

            # The bind types are load-bearing: they render ``$1::UUID`` and
            # ``$2::JSONB``. The document is passed as the Python list --
            # ``json.dumps`` here would double-encode it into a JSON string.
            dashboard_id_param = bindparam("dashboard_id", type_=PG_UUID(as_uuid=True))
            document_param = bindparam("document", type_=JSONB)

            # Declared record projection: PostgreSQL requires the column
            # definition list that ``with_types=True`` renders, which is why the
            # columns must be typed.
            recordset = (
                func
                .jsonb_to_recordset(document_param)
                .table_valued(
                    column("graph_id", PG_UUID(as_uuid=True)),
                    column("dims", JSONB),
                    column("metrics", JSONB),
                )
                .render_derived(with_types=True)
            )

            stmt = insert(table_model.__table__).from_select(
                [
                    table_model.dashboard_id,
                    table_model.graph_id,
                    table_model.dims,
                    table_model.metrics,
                ],
                select(
                    dashboard_id_param.label("dashboard_id"),
                    recordset.c.graph_id,
                    recordset.c.dims,
                    recordset.c.metrics,
                ).select_from(recordset),
            )

            if on_conflict:
                stmt = stmt.on_conflict_do_update(
                    index_elements=[
                        table_model.dashboard_id,
                        table_model.graph_id,
                        text("((dims)::text)"),
                    ],
                    set_={
                        "metrics": stmt.excluded.metrics,
                    },
                )

            await self.db.execute(
                stmt,
                {"dashboard_id": dashboard_id, "document": document},
            )

            total += len(chunk)

        return total

    async def _merge_additive_chunk(
        self,
        dashboard_id: UUID,
        chunk: list[dict[str, Any]],
        *,
        graphs_empty_at_start: AbstractSet[UUID] = frozenset(),
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Combine one chunk's incoming rows with their stored rows, once per key.

        The stored ``metrics`` of the chunk's own ``(graph_id, dims)`` keys are
        read in one statement per graph; each incoming row is validated once,
        then merged with its stored row when one exists. A brand-new key keeps
        its incoming document unchanged. Duplicate keys inside the chunk are not
        reduced here -- they still reach the UPSERT and are refused there.

        Returns the rows to write and one canonical dims document per row. The
        chunk renders each row's dims once: a probed row takes the rendering the
        stored-row probe already made for its input document, and an
        empty-at-start row has no stored row to look up but still needs one
        rendering for the write document. Both the key lookup and the caller's
        write document reuse those rendered dims instead of canonicalising the
        same row again.

        Per-row ``validate_additive_metrics`` runs on every row regardless of the
        probe: it is store-independent and is the only write-time enforcement of
        the value-versus-count invariant for the *incoming* documents, so it is
        never skipped alongside the probe. That call parses each row's coverage
        once and returns the parsed model; a matched key passes it to
        :func:`merge_validated_additive_metrics`, which validates the stored row
        but reuses the already-validated incoming coverage instead of parsing and
        validating the incoming document a second time.

        A graph in ``graphs_empty_at_start`` skips the stored-row probe: the
        managed publication proved, once inside the transaction that already holds
        the per-dashboard rebuild advisory lock (``publish_prepared`` ->
        ``managed_target(lock=True)`` -> ``dashboard_rebuild_lock_key``), that the
        graph held zero rows. The legacy rebuilder takes the same advisory key for
        its whole transaction, so no concurrent writer can insert a row for this
        dashboard between that check and these flushes. Within one publication the
        merged keys are globally unique per ``(graph_id, dims)`` key, so a graph
        that was empty at start receives only new keys, for which combining an
        absent stored value is exactly the incoming value. Any writer that does
        not take the same lock would invalidate that argument -- that is the
        invariant this skip depends on, not the graph happening to be empty now.

        When ``existing`` is empty, no stored row was read for this chunk and the
        identity lookup cannot match: every row is a new key whose merged value is
        its incoming value, so the chunk is returned as-is and no per-row key is
        rendered. The predicate is the read result itself -- not the probe skip and
        not ``graphs_empty_at_start`` -- because an empty map is the only condition
        under which the lookup is a proven no-op: it holds for a fresh graph (the
        probe was skipped) and equally for a chunk whose keys are all new (the
        probe ran and matched nothing).

        **Non-mutation:** the returned rows may be the caller's own objects -- on
        the empty-map path the chunk is returned uncopied, and on a non-empty map
        every unmatched new key is returned as the caller's own row while only a
        matched key gets a new outer dict carrying its merged metrics -- so a
        consumer must treat them as read-only. That is safe today because the
        single consumer, :meth:`_write_set_based`, reads each row to build the
        document and never mutates it. The returned canonical dims list is
        read-only for the same reason.
        """
        coverages = [
            validate_additive_metrics(aggregate["metrics"]) for aggregate in chunk
        ]
        probe = [
            aggregate
            for aggregate in chunk
            if aggregate["graph_id"] not in graphs_empty_at_start
        ]
        existing: dict[tuple[UUID, str], dict[str, Any]]
        probe_dims: list[dict[str, Any]]
        if probe:
            existing, probe_dims = await self._existing_metrics_by_key(
                dashboard_id, probe
            )
        else:
            existing, probe_dims = {}, []

        # ``probe`` preserves chunk order, so its rendered dims align with the
        # probed rows in ``chunk``; a skipped row is rendered here once instead
        # of again in the key lookup and the write document.
        canonical_dims: list[dict[str, Any]] = []
        probe_index = 0
        for aggregate in chunk:
            if aggregate["graph_id"] in graphs_empty_at_start:
                canonical_dims.append(_canonicalize_dims(aggregate["dims"]))
            else:
                canonical_dims.append(probe_dims[probe_index])
                probe_index += 1
        if not existing:
            return chunk, canonical_dims
        merged: list[dict[str, Any]] = []
        for aggregate, dims, coverage in zip(
            chunk, canonical_dims, coverages, strict=True
        ):
            stored = existing.get(self._aggregate_key(aggregate, dims))
            if stored is None:
                merged.append(aggregate)
            else:
                merged.append({
                    **aggregate,
                    "metrics": merge_validated_additive_metrics(
                        stored, aggregate["metrics"], coverage
                    ),
                })
        return merged, canonical_dims

    @staticmethod
    def _aggregate_key(
        aggregate: dict[str, Any],
        canonical_dims: dict[str, Any],
    ) -> tuple[UUID, str]:
        """The ``(graph_id, canonical dims)`` identity that pairs E and I.

        ``canonical_dims`` is the row's dims already rendered once by the chunk,
        so the lookup reuses that rendering instead of canonicalising the same
        row again.
        """
        return (aggregate["graph_id"], json.dumps(canonical_dims, sort_keys=True))

    async def _existing_metrics_by_key(
        self,
        dashboard_id: UUID,
        aggregates: list[dict[str, Any]],
    ) -> tuple[dict[tuple[UUID, str], dict[str, Any]], list[dict[str, Any]]]:
        """Read the stored ``metrics`` of the chunk's keys, one probe per key.

        Returns the stored-metrics map and each input row's canonical dims in
        input order. The probe document renders every probed row's dims once,
        so the chunk reuses that rendering for its key lookup and write
        document instead of canonicalising each row again.

        Each graph's keys are rendered to canonical ``(dims)::text`` by
        PostgreSQL (``jsonb_array_elements_text``) and joined through a
        ``LATERAL`` probe, so the planner nested-loops into the unique index
        ``uq_aggregated_data_dashboard_graph_dims`` with the dashboard and graph
        bound per statement. A single join that omitted the dashboard/graph from
        the index prefix would scan the dashboard's whole relation.
        """
        existing: dict[tuple[UUID, str], dict[str, Any]] = {}
        canonical_dims = [
            _canonicalize_dims(aggregate["dims"]) for aggregate in aggregates
        ]
        by_graph: dict[UUID, list[int]] = {}
        for index, aggregate in enumerate(aggregates):
            by_graph.setdefault(aggregate["graph_id"], []).append(index)
        for graph_id, indices in by_graph.items():
            dims_document = [canonical_dims[index] for index in indices]
            dims_param = bindparam("existing_dims", type_=JSONB)
            key_rows = (
                func
                .jsonb_array_elements_text(dims_param)
                .table_valued("dims_text")
                .render_derived()
            )
            probe = (
                select(AggregatedData.dims, AggregatedData.metrics)
                .where(
                    AggregatedData.dashboard_id == dashboard_id,
                    AggregatedData.graph_id == graph_id,
                    sa_cast(AggregatedData.dims, Text) == key_rows.c.dims_text,
                )
                .lateral("existing_row")
            )
            stmt = select(probe.c.dims, probe.c.metrics).select_from(
                key_rows.join(probe, true())
            )
            rows = await self.db.execute(stmt, {"existing_dims": dims_document})
            for dims, metrics in rows:
                existing[
                    (
                        graph_id,
                        json.dumps(_canonicalize_dims(dims), sort_keys=True),
                    )
                ] = metrics
        return existing, canonical_dims

    async def _validate_graphs_exist(
        self,
        graph_ids: set[UUID],
        dashboard_id: UUID,
    ) -> None:
        """Validate that graphs exist and belong to the dashboard."""
        from mkobi.db.models import graphs as graphs_model

        result = await self.db.execute(
            select(graphs_model.Graph.id).where(
                and_(
                    graphs_model.Graph.id.in_(list(graph_ids)),
                    graphs_model.Graph.dashboard_id == dashboard_id,
                )
            )
        )

        found_ids = set(result.scalars().all())

        missing = graph_ids - found_ids

        if missing:
            raise ValueError(
                f"Graphs not found or do not belong to dashboard: {missing}"
            )

    def _validate_aggregates(
        self,
        aggregates: list[dict[str, Any]],
    ) -> None:
        """Validate list of aggregates."""
        required_fields = {
            "graph_id",
            "dims",
            "metrics",
        }

        for idx, agg in enumerate(aggregates):
            missing = required_fields - set(agg.keys())

            if missing:
                raise ValueError(f"Aggregate {idx} missing fields: {missing}")

            self._validate_single_aggregate(
                dims=agg["dims"],
                metrics=agg["metrics"],
            )

    @staticmethod
    def _validate_single_aggregate(
        dims: dict[str, Any],
        metrics: dict[str, Any],
    ) -> None:
        """Validate a single aggregate.

        The ``dims`` width guard runs here, on the single validation choke
        point shared by every write surface: ``save_aggregates`` calls this via
        ``_validate_aggregates`` *before* its ``clear_old`` delete and before
        either bulk write, and ``upsert_aggregate`` calls it before its upsert.
        An over-budget document therefore never reaches the store, so a refused
        overwrite leaves the previous rows intact.
        """
        if not isinstance(dims, dict):
            raise ValueError("dims must be a dict")

        if not isinstance(metrics, dict):
            raise ValueError("metrics must be a dict")

        _enforce_dims_byte_budget(dims)

    # =========================================================================
    # Compatibility API
    # =========================================================================

    async def clear_graph_data(
        self,
        graph_id: UUID,
    ) -> int:
        """Delete aggregated data for a specific graph.

        Args:
            graph_id: Graph ID.

        Returns:
            Number of deleted records.
        """
        return await self.delete_by_graph(graph_id=graph_id)

    async def clear_dashboard_data(
        self,
        dashboard_id: UUID,
    ) -> int:
        """Delete all aggregated data for a dashboard.

        Args:
            dashboard_id: Dashboard ID.

        Returns:
            Number of deleted records.
        """
        return await self.delete_by_dashboard(dashboard_id=dashboard_id)

    @classmethod
    async def save_aggregated_data(
        cls,
        dashboard_id: UUID,
        graph_id: UUID,
        aggregated_results: list[dict[str, Any]],
        mode: UploadMode,
        db: AsyncSession,
    ) -> None:
        """Compatibility wrapper.

        .. deprecated::
            Use instance method :meth:`save_aggregates` instead.
        """
        warnings.warn(
            "save_aggregated_data classmethod is deprecated. Use instance method "
            "save_aggregates instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        manager = cls(db)

        aggregates = [
            {
                "graph_id": graph_id,
                "dims": item.get("dims", {}),
                "metrics": item.get("metrics", {}),
            }
            for item in aggregated_results
        ]

        await manager.save_aggregates(
            dashboard_id=dashboard_id,
            aggregates=aggregates,
            clear_old=(mode == UploadMode.OVERWRITE),
        )

    @classmethod
    async def clear_graph_data_compat(
        cls,
        graph_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Compatibility method with db parameter.

        .. deprecated::
            Use instance method :meth:`clear_graph_data` instead.

        Args:
            graph_id: Graph ID.
            db: Async SQLAlchemy session.

        Returns:
            Number of deleted records.
        """
        warnings.warn(
            "clear_graph_data_compat classmethod is deprecated. Use instance method "
            "clear_graph_data instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        manager = cls(db)
        return await manager.clear_graph_data(graph_id=graph_id)

    @classmethod
    async def clear_dashboard_data_compat(
        cls,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> int:
        """Compatibility method with db parameter.

        .. deprecated::
            Use instance method :meth:`clear_dashboard_data` instead.

        Args:
            dashboard_id: Dashboard ID.
            db: Async SQLAlchemy session.

        Returns:
            Number of deleted records.
        """
        warnings.warn(
            "clear_dashboard_data_compat classmethod is deprecated. Use instance "
            "method clear_dashboard_data instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        manager = cls(db)
        return await manager.clear_dashboard_data(dashboard_id=dashboard_id)
