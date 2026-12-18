"""PRF-10: the aggregate write is set-based, not chunked on the event loop.

PERF-003 (HIGH): ``StorageManager`` chunked its writes, so an N-row save issued
``ceil(N / CHUNK_SIZE) + 2`` statements -- all on the event loop that also
serves requests. The write is now set-based: each statement carries a chunk of
``StorageManager.ROWS_PER_STATEMENT`` rows, and the statement count for a save is
``ceil(N / ROWS_PER_STATEMENT)``, bounded by the store's bind-parameter limit.

These tests pin the outcome, not the mechanism: the statement bound, the UPSERT
identity, the empty-selection and append/overwrite semantics, the hand-built
aggregate conflict target, and the cross-batch boundary.

The bind form is pinned by outcome and by the parameters actually sent:
``test_aggregate_statement_binds_one_uuid_and_one_json_document`` reads the
executed parameters from ``before_cursor_execute`` -- one positional UUID plus
one positional JSON document whose parsed length is the row count -- so it fails
on any form that binds a different number of parameters, without asserting on
SQL text.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from asyncpg.exceptions import CardinalityViolationError
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from mkobi.data.storage.manager import StorageManager, _canonical_dims_text
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.models.enums import AggregateMergePolicy, GraphType
from mkobi.models.ingestion_batch import COVERAGE_KEY
from tests.template_release_support import THEISS_RELEASE_ID
from tests.test_storage_manager import _managed_metrics

# The derived per-statement row capacity:
#
#   ROWS_PER_STATEMENT = MAX_BIND_PARAMS // COLUMNS_PER_ROW = 65535 // 4 = 16383
#
# 65535 is PostgreSQL's protocol limit on bind parameters in one statement
# (``MaxBindParams``). ``aggregated_data`` is written through four columns
# (``dashboard_id``, ``graph_id``, ``dims``, ``metrics``), so in the equivalent
# row-per-parameter form one statement carries at most 65535 // 4 = 16383 rows.
# The old assertion scaled with the arbitrary ``CHUNK_SIZE = 1000``; this one
# does not.
_MAX_BIND_PARAMS = 65535
_COLUMNS_PER_ROW = 4
_DERIVED_ROWS_PER_STATEMENT = _MAX_BIND_PARAMS // _COLUMNS_PER_ROW  # 16383


@pytest.fixture
def manager(async_db_session: AsyncSession) -> StorageManager:
    """Create a StorageManager bound to the isolated test session."""
    return StorageManager(db=async_db_session)


@pytest.fixture
async def graph_pair(async_db_session: AsyncSession) -> tuple[object, object]:
    """Create a dashboard plus the graph its aggregates must reference.

    Names are unique per call: committed rows persist in the test database (see
    ``async_db_session``), so a fixed name would collide across tests.
    """
    suffix = uuid4().hex[:12]
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"set_based_dashboard_{suffix}",
        description="PRF-10 set-based write",
        template_release_id=THEISS_RELEASE_ID,
    )
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"set_based_graph_{suffix}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=["revenue"],
    )
    await async_db_session.commit()
    return dashboard, graph


def _aggregates(graph_id: object, count: int) -> list[dict]:
    """Build ``count`` hand-built aggregates with distinct dims."""
    return [
        {
            "graph_id": graph_id,
            "dims": {"region": str(index)},
            "metrics": {"revenue_sum": index},
        }
        for index in range(count)
    ]


def _aggregate_write_count(statements: list[str]) -> int:
    """Count the aggregate writes in a captured statement list."""
    return sum(
        1 for statement in statements if "INSERT INTO aggregated_data" in statement
    )


@pytest.fixture
def statement_counter(async_test_engine: AsyncEngine) -> Iterator[list[str]]:
    """Count statements executed through this engine's connections.

    A ``before_cursor_execute`` listener appends each statement to a list; a
    test asserts on the count of statements whose text is an aggregate write.
    """
    statements: list[str] = []

    def _record(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        statements.append(statement)

    event.listen(async_test_engine.sync_engine, "before_cursor_execute", _record)
    try:
        yield statements
    finally:
        event.remove(async_test_engine.sync_engine, "before_cursor_execute", _record)


@pytest.fixture
def executed_aggregate_writes(
    async_test_engine: AsyncEngine,
) -> Iterator[list[tuple[str, object]]]:
    """Capture ``(statement, parameters)`` for every aggregate write executed.

    The asyncpg dialect is positional, so ``parameters`` arrives as a tuple of
    post-bind-processor values with no key names. Capturing both halves is what
    lets a test prove *what was bound* without asserting on SQL text.
    """
    writes: list[tuple[str, object]] = []

    def _record(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        if "INSERT INTO aggregated_data" in statement:
            writes.append((statement, parameters))

    event.listen(async_test_engine.sync_engine, "before_cursor_execute", _record)
    try:
        yield writes
    finally:
        event.remove(async_test_engine.sync_engine, "before_cursor_execute", _record)


# --- 1. Statement count ---------------------------------------------------


@pytest.mark.asyncio
async def test_statement_count_is_at_or_below_derived_bound(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    statement_counter: list[str],
) -> None:
    """An N-row save issues at most ``ceil(N / 16383) + 2`` aggregate statements.

    Pinned derived bound: ``ROWS_PER_STATEMENT = 65535 // 4 = 16383``. For the
    N below (20000 rows, one batch boundary) the bound is
    ``ceil(20000 / 16383) = 2`` aggregate statements, plus the two surrounding
    statements a clear-free APPEND issues (the graph-existence SELECT is a
    read, not an aggregate write, and is not counted).
    """
    dashboard, graph = graph_pair
    n = 20000
    old_chunk_count = (n + 999) // 1000  # ceil(N / 1000) under CHUNK_SIZE
    bound = (n + _DERIVED_ROWS_PER_STATEMENT - 1) // _DERIVED_ROWS_PER_STATEMENT

    statement_counter.clear()
    saved = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=_aggregates(graph.id, n),
        clear_old=False,
    )

    assert saved == n
    assert bound == 2
    aggregate_writes = [
        s for s in statement_counter if "INSERT INTO aggregated_data" in s
    ]
    assert len(aggregate_writes) <= bound
    # The old constant would have produced 20 statements; the new bound is two.
    assert len(aggregate_writes) < old_chunk_count


# --- 2. Upsert still upserts ----------------------------------------------


@pytest.mark.asyncio
async def test_same_dims_written_twice_is_one_row(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """APPEND the same dims twice: the UPSERT merges onto one row."""
    dashboard, graph = graph_pair

    for _ in range(2):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"region": "A"},
                    "metrics": {"revenue_sum": 1},
                }
            ],
            clear_old=False,
        )

    rows = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].dims == {"region": "A"}


# --- 2b. Additive vs replace merge policy (task 327) ----------------------
#
# The managed publication path selects ``ADDITIVE``; every generic/legacy caller
# keeps ``REPLACE``. These pin both sides at the write surface so the policy is
# never changed silently.


@pytest.mark.asyncio
async def test_additive_merge_sums_two_saves_into_one_row(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """ADDITIVE combines the managed components across two APPEND writes."""
    dashboard, graph = graph_pair
    first = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=1,
        raw_sum=5.0,
        standard_sum=2.0,
    )
    second = _managed_metrics(
        {"RtgPerSum": 7.0, "StandRtgPerSum": 3.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=2,
        joint=2,
        raw_sum=7.0,
        standard_sum=3.0,
    )
    for metrics in (first, second):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": metrics}
            ],
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
        )
    rows = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    stored = rows[0].metrics
    assert stored["RtgPerSum"] == 12.0
    assert stored["StandRtgPerSum"] == 5.0
    coverage = stored[COVERAGE_KEY]
    assert coverage["eligible_facts"] == 3
    assert coverage["measures"]["RtgPerSum"]["observed"] == 3
    assert coverage["pairs"]["RtgPerSum__StandRtgPerSum"] == {
        "joint_observed": 3,
        "raw_sum": 12.0,
        "standard_sum": 5.0,
    }


@pytest.mark.asyncio
async def test_replace_merge_overwrites_two_saves(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """The default REPLACE keeps the legacy overwrite semantics unchanged."""
    dashboard, graph = graph_pair
    first = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    second = _managed_metrics(
        {"RtgPerSum": 7.0, "StandRtgPerSum": 3.0},
        observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
        eligible=2,
        joint=0,
    )
    for metrics in (first, second):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": metrics}
            ],
            clear_old=False,
        )
    rows = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    # REPLACE stored the second document whole; nothing was summed.
    assert rows[0].metrics == second


@pytest.mark.asyncio
async def test_additive_merge_refuses_a_malformed_stored_row(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """A stored value that disagrees with its count is refused, not merged."""
    dashboard, graph = graph_pair
    malformed = _managed_metrics(
        {"RtgPerSum": 5.0, "StandRtgPerSum": None},
        observed={"RtgPerSum": 0, "StandRtgPerSum": 0},
        eligible=1,
        joint=0,
    )
    async_db_session.add(
        AggregatedData(
            dashboard_id=dashboard.id,
            graph_id=graph.id,
            dims={"region": "A"},
            metrics=malformed,
        )
    )
    await async_db_session.commit()
    incoming = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    with pytest.raises(ValueError, match="zero observations"):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": incoming}
            ],
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
        )


@pytest.mark.asyncio
async def test_additive_merge_is_refused_on_overwrite(
    manager: StorageManager,
    graph_pair: tuple[object, object],
) -> None:
    """An OVERWRITE always replaces and cannot be additive."""
    dashboard, graph = graph_pair
    metrics = _managed_metrics(
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
        observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
        eligible=1,
        joint=0,
    )
    with pytest.raises(ValueError, match="OVERWRITE"):
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {"graph_id": graph.id, "dims": {"region": "A"}, "metrics": metrics}
            ],
            clear_old=True,
            merge=AggregateMergePolicy.ADDITIVE,
        )


# --- 3. Empty selection ---------------------------------------------------


@pytest.mark.asyncio
async def test_empty_selection_with_and_without_clear_old(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """An empty list clears under clear_old=True and preserves rows otherwise."""
    dashboard, graph = graph_pair
    await async_db_session.execute(
        AggregatedData.__table__.insert().values(
            dashboard_id=dashboard.id,
            graph_id=graph.id,
            dims={"region": "A"},
            metrics={"revenue_sum": 1},
        )
    )
    await async_db_session.commit()

    # Without clear_old an empty selection keeps the previous row.
    assert (
        await manager.save_aggregates(
            dashboard_id=dashboard.id, aggregates=[], clear_old=False
        )
        == 0
    )
    remaining = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(remaining) == 1

    # With clear_old an empty selection still clears.
    assert (
        await manager.save_aggregates(
            dashboard_id=dashboard.id, aggregates=[], clear_old=True
        )
        == 0
    )
    remaining = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(remaining) == 0


# --- 4. Overwrite then append ---------------------------------------------


@pytest.mark.asyncio
async def test_overwrite_then_append_is_one_row(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """OVERWRITE the same dims, then APPEND it: one row survives."""
    dashboard, graph = graph_pair
    aggregate = [
        {
            "graph_id": graph.id,
            "dims": {"region": "B"},
            "metrics": {"revenue_sum": 1},
        }
    ]

    await manager.save_aggregates(
        dashboard_id=dashboard.id, aggregates=aggregate, clear_old=True
    )
    await manager.save_aggregates(
        dashboard_id=dashboard.id, aggregates=aggregate, clear_old=False
    )

    rows = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1


# --- 5. Hand-built aggregate through the same conflict target --------------


@pytest.mark.asyncio
async def test_hand_built_aggregate_lands_and_conflicts(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """A hand-built aggregate -- bypassing the service -- still upserts.

    The write surface canonicalises ``dims`` itself, so a hand-built dict with a
    native-typed scalar still collides through the ``((dims)::text)`` conflict
    target rather than inserting a duplicate.
    """
    dashboard, graph = graph_pair

    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": {"region": 1}, "metrics": {"v": 1}}],
        clear_old=True,
    )
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[
            {"graph_id": graph.id, "dims": {"region": "1"}, "metrics": {"v": 2}}
        ],
        clear_old=False,
    )

    rows = (
        (
            await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].dims == {"region": "1"}


# --- 6. Across a batch boundary -------------------------------------------


@pytest.mark.asyncio
async def test_batch_larger_than_one_statement_capacity(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """A save spanning several statements completes and upserts across the seam.

    ``ROWS_PER_STATEMENT + 7`` rows forces two statements. Writing the same set
    again must leave the row count unchanged, so the batch seam does not
    duplicate rows.
    """
    dashboard, graph = graph_pair
    n = _DERIVED_ROWS_PER_STATEMENT + 7
    aggregates = _aggregates(graph.id, n)

    saved = await manager.save_aggregates(
        dashboard_id=dashboard.id, aggregates=aggregates, clear_old=False
    )
    assert saved == n

    count = (
        await async_db_session.execute(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == dashboard.id)
        )
    ).scalar_one()
    assert count == n

    # Re-write the same set: every row conflicts and updates, none duplicates.
    await manager.save_aggregates(
        dashboard_id=dashboard.id, aggregates=aggregates, clear_old=False
    )
    count = (
        await async_db_session.execute(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == dashboard.id)
        )
    ).scalar_one()
    assert count == n


# --- 7. Published values are stored exactly --------------------------------
#
# Equivalence guard: passes on both bind forms by design. It pins the bytes and
# the JSON types that reach ``aggregated_data``, so a double-encoded document
# (a JSON string bound as JSONB) or a lost canonicalisation fails here.


@pytest.mark.asyncio
async def test_published_dims_and_metrics_read_back_unchanged(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """Every sent dims scalar and every metric value survives the write exactly.

    Covers native-typed dims scalars (int, float, bool, missing, ISO datetime,
    Unicode, embedded quotes), a nested dims mapping with a list, and metrics
    with numeric, boolean, text, Unicode, quoted/escaped text, nested
    mapping/list and real JSON null values.
    """
    dashboard, graph = graph_pair
    sent_dims: dict[str, Any] = {
        "region": 7,
        "channel": True,
        "drop_rate": 2.5,
        "missing": None,
        "observed_at": datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC),
        "city": "Москва",
        "quoted": 'he said "hi" \\ back\\slash',
        "nested": {"beta": [1, "2", None], "alpha": True},
    }
    sent_metrics: dict[str, Any] = {
        "revenue_sum": 1234.5,
        "impressions": 42,
        "is_partial": False,
        "label": "канал-1",
        "quoted": 'a "quoted" \\ value\nnew line',
        "blank_measure": None,
        "nested": {"outer": {"inner": [1, 2.5, None, "x"]}, "flag": True},
        "tags": ["a", 1, None],
        "__mkobi_coverage": {
            "eligible_facts": 3,
            "measures": {"revenue_sum": {"observed": 1}},
            "pairs": {},
        },
    }
    expected_dims: dict[str, Any] = {
        "region": "7",
        "channel": "True",
        "drop_rate": "2.5",
        "missing": None,
        "observed_at": "2024-01-02T03:04:05+00:00",
        "city": "Москва",
        "quoted": 'he said "hi" \\ back\\slash',
        "nested": {"alpha": "True", "beta": ["1", "2", None]},
    }

    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": sent_dims, "metrics": sent_metrics}],
        clear_old=False,
    )

    stored = (
        (
            await async_db_session.execute(
                text(
                    "SELECT dims, dims::text AS dims_text, metrics,"
                    " jsonb_typeof(metrics -> 'revenue_sum') AS revenue_type,"
                    " jsonb_typeof(metrics -> 'is_partial') AS bool_type,"
                    " jsonb_typeof(metrics -> 'label') AS label_type,"
                    " jsonb_typeof(metrics -> 'blank_measure') AS null_type,"
                    " jsonb_typeof(metrics -> 'nested') AS object_type,"
                    " jsonb_typeof(metrics -> 'tags') AS array_type,"
                    " jsonb_typeof(metrics -> '__mkobi_coverage') AS coverage_type"
                    " FROM aggregated_data WHERE dashboard_id = :dashboard_id"
                ),
                {"dashboard_id": dashboard.id},
            )
        )
        .mappings()
        .all()
    )
    assert len(stored) == 1
    row = stored[0]

    # The canonical text of the EXPECTED document, rendered by PostgreSQL
    # itself: comparing jsonb text-to-text proves the stored bytes (and so the
    # ``((dims)::text)`` index key) equal the expected canonical document
    # without re-implementing PostgreSQL's key ordering in the test.
    expected_dims_text = (
        await async_db_session.execute(
            text("SELECT CAST(:document AS jsonb)::text"),
            {"document": json.dumps(expected_dims)},
        )
    ).scalar_one()

    assert row["dims"] == expected_dims
    assert row["dims_text"] == expected_dims_text
    assert row["metrics"] == sent_metrics
    assert row["revenue_type"] == "number"
    assert row["bool_type"] == "boolean"
    assert row["label_type"] == "string"
    assert row["null_type"] == "null"
    assert row["object_type"] == "object"
    assert row["array_type"] == "array"
    assert row["coverage_type"] == "object"

    # APPEND of the same key replaces metrics only; dims are never updated.
    replaced = {"revenue_sum": 1.0, "blank_measure": 0}
    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": sent_dims, "metrics": replaced}],
        clear_old=False,
    )
    after = (
        (
            await async_db_session.execute(
                text(
                    "SELECT dims::text AS dims_text, metrics FROM aggregated_data"
                    " WHERE dashboard_id = :dashboard_id"
                ),
                {"dashboard_id": dashboard.id},
            )
        )
        .mappings()
        .all()
    )
    assert len(after) == 1
    assert after[0]["dims_text"] == row["dims_text"]
    assert after[0]["metrics"] == replaced


# --- 8. Bind shape: one UUID plus one JSON document ------------------------
#
# The only case that fails on the previous four-array form: that form executed
# with four positional array parameters instead of one UUID and one JSON
# document. Everything else in this file passes on both forms by design.


@pytest.mark.asyncio
async def test_aggregate_statement_binds_one_uuid_and_one_json_document(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    executed_aggregate_writes: list[tuple[str, object]],
) -> None:
    """One aggregate statement binds exactly a dashboard UUID and a document.

    The event hook receives post-bind-processor values positionally, so the
    document element is already a JSON ``str``; the row count is therefore taken
    from the parsed document, not from its character length.
    """
    dashboard, graph = graph_pair
    rows = 3

    executed_aggregate_writes.clear()
    saved = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=_aggregates(graph.id, rows),
        clear_old=False,
    )

    assert saved == rows
    assert len(executed_aggregate_writes) == 1
    _statement, parameters = executed_aggregate_writes[0]

    assert isinstance(parameters, tuple)
    assert len(parameters) == 2, "the aggregate statement must bind two parameters"
    assert isinstance(parameters[0], UUID)
    assert parameters[0] == dashboard.id
    assert isinstance(parameters[1], str), "the second bind is the serialized document"
    document = json.loads(parameters[1])
    assert isinstance(document, list)
    assert len(document) == rows
    assert len(document) <= StorageManager.ROWS_PER_STATEMENT
    assert {entry["graph_id"] for entry in document} == {str(graph.id)}
    assert {tuple(sorted(entry["dims"].items())) for entry in document} == {
        (("region", str(index)),) for index in range(rows)
    }


# --- 9. Chunk seams for the managed and general shapes ---------------------
#
# Equivalence guard: passes on both bind forms by design. It proves the
# statement count is still ``ceil(N / ROWS_PER_STATEMENT)`` for general storage
# and one statement per managed publication buffer.


@pytest.mark.asyncio
async def test_chunk_seams_for_managed_and_general_shapes(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
    statement_counter: list[str],
    executed_aggregate_writes: list[tuple[str, object]],
) -> None:
    """General storage past the ceiling and the 8 000 + 1 999 managed shape.

    General storage: ``ROWS_PER_STATEMENT + 1`` rows must emit
    ``ceil(N / ROWS_PER_STATEMENT) == 2`` statements and persist N rows.
    Managed: an 8 000-row buffer plus an uneven 1 999-row tail must emit one
    statement each -- 2 in total -- and persist 9 999 rows.
    """
    dashboard, graph = graph_pair
    general_rows = StorageManager.ROWS_PER_STATEMENT + 1

    statement_counter.clear()
    executed_aggregate_writes.clear()
    saved = await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=_aggregates(graph.id, general_rows),
        clear_old=False,
    )
    assert saved == general_rows
    assert _aggregate_write_count(statement_counter) == 2

    # The statement count alone cannot tell a ``[16383, 1]`` split from a
    # ``[1, 16383]`` split, so prove the per-document bound from the parameters
    # actually bound: every chunk is full except the last, and none exceeds the
    # ceiling.
    documents = [
        json.loads(parameters[1])
        for _statement, parameters in executed_aggregate_writes
    ]
    assert len(documents) == 2
    assert all(
        len(document) <= StorageManager.ROWS_PER_STATEMENT for document in documents
    )
    assert [len(document) for document in documents[:-1]] == [
        StorageManager.ROWS_PER_STATEMENT
    ]
    assert sum(len(document) for document in documents) == general_rows

    persisted = (
        await async_db_session.execute(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == dashboard.id)
        )
    ).scalar_one()
    assert persisted == general_rows

    # Managed publication: one write per 8 000-row buffer, uneven tail last.
    tail_dashboard, tail_graph = await _new_graph_pair(async_db_session)
    tail_dashboard_id = tail_dashboard.id
    statement_counter.clear()
    await manager.save_aggregates(
        dashboard_id=tail_dashboard_id,
        aggregates=_aggregates(tail_graph.id, 8000),
        clear_old=False,
    )
    assert _aggregate_write_count(statement_counter) == 1
    # The tail must carry its own keys: the managed buffers of one publication
    # are disjoint partitions of the extracted rows, so an uneven tail adds rows
    # rather than upserting onto the previous buffer.
    tail_rows = [
        {
            "graph_id": tail_graph.id,
            "dims": {"region": f"tail-{index}"},
            "metrics": {"revenue_sum": index},
        }
        for index in range(1999)
    ]
    statement_counter.clear()
    await manager.save_aggregates(
        dashboard_id=tail_dashboard_id,
        aggregates=tail_rows,
        clear_old=False,
    )
    assert _aggregate_write_count(statement_counter) == 1
    tail_persisted = (
        await async_db_session.execute(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == tail_dashboard_id)
        )
    ).scalar_one()
    assert tail_persisted == 9999


# --- 10. Duplicate identity inside one document ----------------------------
#
# Equivalence guard: passes on both bind forms by design -- the cardinality
# refusal is PostgreSQL statement-level behaviour, not a property of the form.


@pytest.mark.asyncio
async def test_duplicate_identity_in_one_write_raises_and_stores_nothing(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """Two rows with the same canonical key in one write refuse atomically.

    ``ON CONFLICT DO UPDATE`` cannot touch the same row twice in one statement;
    the duplicate must raise ``CardinalityViolationError`` and leave no row
    behind, rather than being deduplicated, summed or last-wins filtered.
    """
    dashboard, graph = graph_pair
    dashboard_id = dashboard.id

    duplicated = [
        {"graph_id": graph.id, "dims": {"region": "dup"}, "metrics": {"v": 1}},
        {"graph_id": graph.id, "dims": {"region": "dup"}, "metrics": {"v": 2}},
    ]

    with pytest.raises(DBAPIError) as excinfo:
        await manager.save_aggregates(
            dashboard_id=dashboard_id, aggregates=duplicated, clear_old=False
        )
    assert isinstance(excinfo.value.orig.__cause__, CardinalityViolationError)
    assert "cannot affect row a second time" in str(excinfo.value)

    await async_db_session.rollback()
    count = (
        await async_db_session.execute(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == dashboard_id)
        )
    ).scalar_one()
    assert count == 0


async def _new_graph_pair(session: AsyncSession) -> tuple[object, object]:
    """Create a second dashboard plus its graph, isolated from the fixture's."""
    suffix = uuid4().hex[:12]
    dashboard = await DashboardRepository().create(
        db=session,
        name=f"set_based_tail_dashboard_{suffix}",
        description="PRF-10 managed tail seam",
        template_release_id=THEISS_RELEASE_ID,
    )
    graph = await GraphRepository().create(
        db=session,
        dashboard_id=dashboard.id,
        name=f"set_based_tail_graph_{suffix}",
        type=GraphType.TABLE,
        config={},
        dimensions=["region"],
        metrics=["revenue"],
    )
    await session.commit()
    return dashboard, graph


# --- 12. The width bound measures what the index actually stores -----------
#
# PERF-203: the canonical ``dims`` document is the ``((dims)::text)`` unique
# index key. The write guard measures the UTF-8 byte length of
# ``_canonical_dims_text``; that measurement is only a meaningful bound if it
# equals the bytes PostgreSQL stores for the same write.


@pytest.mark.asyncio
async def test_canonical_dims_length_matches_stored_index_key(
    manager: StorageManager,
    graph_pair: tuple[object, object],
    async_db_session: AsyncSession,
) -> None:
    """The measured bound equals ``octet_length(dims::text)`` for a real write.

    A mismatched measurement would bound the wrong object -- a budget that
    passes here but exceeds the index key in PostgreSQL, or one that refuses a
    document the store would keep small. Unicode, escaped quotes/backslashes and
    a nested document exercise the escaping that changes the byte count.
    """
    dashboard, graph = graph_pair
    dims: dict[str, Any] = {
        "city": "Москва",
        "quoted": 'he said "hi" \\ back\\slash',
        "nested": {"alpha": "True", "beta": ["1", "2", None]},
    }

    await manager.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=[{"graph_id": graph.id, "dims": dims, "metrics": {"v": 1}}],
        clear_old=False,
    )

    stored_bytes = (
        await async_db_session.execute(
            text(
                "SELECT octet_length(dims::text) FROM aggregated_data"
                " WHERE dashboard_id = :dashboard_id"
            ),
            {"dashboard_id": dashboard.id},
        )
    ).scalar_one()

    assert stored_bytes == len(_canonical_dims_text(dims).encode("utf-8"))
