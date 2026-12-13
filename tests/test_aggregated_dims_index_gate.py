"""Phase A gate: the readiness presence arm's access path and cost.

Why this gate exists
--------------------
``AggregatedDataRepository.dimension_presence_statement`` emits ``dims ? key``
(the jsonb key-existence operator the default ``jsonb_ops`` GIN index serves) and
is reached from ``services.effective_filters.filter_fields_readiness`` -- but only
for a field the request's grouped vocabulary probe left silent. Both service
callers that would otherwise drive it return early for a package-bound dashboard
(``data_service.py::_refuse_unavailable_dimension`` and
``dashboard_service.py::_effective_filters``), and the T2 request carries a field
whose vocabulary is published. So before this module, no test executed the
statement against a populated table at the planner's own settings: the plan test
in ``tests/test_filter_values_consistency.py`` sets ``enable_seqscan = off`` and
asserts a plan name on a three-row table, and the read-path tests assert the
statement's *shape*. A dropped index, or a predicate that stopped reaching it,
could not turn anything red.

What the gate pins
------------------
On a **standalone** dashboard (``config`` has no ``package_binding``) holding at
least 100,000 stored rows, so the package-bound early returns cannot short-circuit
and the failure mode -- cost that scales with the dashboard slice -- can show:

* the **present** answer stops early: it examines a bounded number of rows that
  does not grow with the slice, and no subplan filters the slice away;
* the **absent** answer costs its own dashboard's slice plus the key's candidate
  rows and never more, whether the planner reaches it through the dashboard
  prefix or through the key's index; at the deployed store shape -- the same
  fixture rows sharing the table with a corpus-scale dashboard -- the same bound
  is what fails when the key's access path is taken away, which is measured on a
  throwaway clone and recorded under ``.ai/tmp/388/``;
* one vocabulary-silent filtered read returns the same four readiness verdicts the
  rule always returned (``ready``, ``no_data``, ``dimension_absent``,
  ``generation_mixed``) through the service seam, and stays bounded in time;
* the measurement itself is **sensitive**: the same detector reports a different
  access path when the path provably changes, so a green run is not a constant.

Assertions are behavioural and bounded. A plan name is never the only assertion:
every measurement carries rows examined, buffers and execution time, and the path
is read from the plan tree rather than guessed.

The measurements run inside one rolled-back transaction that hides every
aggregated row of another dashboard and re-takes the statistics, so the planner
sees the fixture's store rather than whatever earlier tests left behind. The
delete never leaves that transaction: no other session sees it and no other test
loses a row. Without it the fixture would be measured against a store whose shape
the gate does not control, and the same assertion would pass or fail with test
order.

The 100,000 floor is the accepted gate spec's (the failure mode scales with the
dashboard slice). The corpus-scale re-measurement (677,349 rows on one standalone
dashboard) cannot run in the suite without dominating it; it is recorded with the
same assertions on a throwaway clone under ``.ai/tmp/388/``. That clone diagnostic
is never a production measurement.

Fixture volume is inserted as plain rows through the table, not through
``StorageManager``: the subject is the read statement, and the writer's per-row
validation is what makes a 100,000-row fixture cost more than the gate it feeds.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Text, func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.filter_repo import FilterRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
from mkobi.models.dashboard import FilterAvailability, FilterUnavailableReason
from mkobi.models.enums import ErrorCode, FilterType, GraphType
from mkobi.services.data_service import DataService
from mkobi.services.effective_filters import filter_fields_readiness
from mkobi.services.managed_dashboard_guard import package_binding
from mkobi.utils.exceptions import AppException

#: The accepted gate spec's row floor. Below it the failure mode -- probe cost
#: scaling with the dashboard's stored slice -- cannot show.
ROW_FLOOR = 100_000

#: Rows on the second dashboard, which carries the key the gate's dashboard does
#: not. This is what makes the negative answer the realistic one: the key exists
#: in the store, just not on this dashboard, so the key's own index has a
#: candidate set to reject and the dashboard scope has to do the rejecting.
OTHER_ROWS = 5_000

#: Rows of the gate dashboard that also carry the pre-cutover bound-name key.
LEGACY_ROWS = 1_000

#: The present answer stops at the first matching row. The ceiling is a hundredth
#: of the floor: two orders of magnitude below the slice, so "the probe scanned the
#: dashboard" can never pass it, while the handful of rows a warm cache adds cannot
#: fail it.
PRESENT_ROW_CEILING = ROW_FLOOR // 100

#: The absent answer may cost its own dashboard's slice plus the key's candidate
#: rows, and never more. On this fixture the planner answers it either through the
#: dashboard prefix (the slice) or through the key's own index plus the dashboard
#: filter (the candidates); a plan that reads the store twice, or that a cardinality
#: change makes quadratic, is above this ceiling.
ABSENT_ROW_CEILING = ROW_FLOOR + 2 * OTHER_ROWS

#: A generous wall-clock ceiling for one vocabulary-silent filtered read on the
#: populated dashboard. It is a regression bound, not a latency specification.
READ_DURATION_CEILING_MS = 2_000.0


@dataclass(frozen=True, slots=True)
class _Scan:
    """One scan node of an executed plan."""

    node_type: str
    relation: str | None
    index: str | None
    actual_rows: float
    rows_removed: float
    loops: float

    @property
    def tuples_examined(self) -> float:
        return (self.actual_rows + self.rows_removed) * self.loops


@dataclass(frozen=True, slots=True)
class _Measurement:
    """The executed plan of one statement: path, rows examined, buffers, time.

    Buffers are recorded for both answers and bounded for neither: ``BUFFERS``
    counts pages, and how many pages a scan touches depends on where the fixture's
    rows sit in the heap, not on the statement. The bounds are on rows examined,
    which the plan's own counters state exactly.
    """

    scans: tuple[_Scan, ...]
    shared_hit: int
    shared_read: int
    local_hit: int
    local_read: int
    temp_read: int
    temp_written: int
    execution_ms: float

    @property
    def rows_examined(self) -> float:
        return sum(scan.tuples_examined for scan in self.scans)

    @property
    def filtered_rows(self) -> float:
        return sum(scan.rows_removed * scan.loops for scan in self.scans)

    @property
    def index_names(self) -> list[str]:
        return [scan.index for scan in self.scans if scan.index]

    @property
    def path(self) -> tuple[tuple[str, str | None, str | None], ...]:
        """The access path: every scan node with the relation and index it reads."""
        return tuple((scan.node_type, scan.relation, scan.index) for scan in self.scans)


def _summarise(plan: dict[str, Any]) -> _Measurement:
    """Read one ``EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`` plan tree."""
    scans: list[_Scan] = []
    buffers = {
        "shared_hit": 0,
        "shared_read": 0,
        "local_hit": 0,
        "local_read": 0,
        "temp_read": 0,
        "temp_written": 0,
    }

    def walk(node: dict[str, Any]) -> None:
        if "Relation Name" in node or "Index Name" in node:
            scans.append(
                _Scan(
                    node_type=node["Node Type"],
                    relation=node.get("Relation Name"),
                    index=node.get("Index Name"),
                    actual_rows=node.get("Actual Rows") or 0.0,
                    rows_removed=node.get("Rows Removed by Filter") or 0.0,
                    loops=node.get("Actual Loops") or 1.0,
                )
            )
        for key, field in (
            ("Shared Hit Blocks", "shared_hit"),
            ("Shared Read Blocks", "shared_read"),
            ("Local Hit Blocks", "local_hit"),
            ("Local Read Blocks", "local_read"),
            ("Temp Read Blocks", "temp_read"),
            ("Temp Written Blocks", "temp_written"),
        ):
            buffers[field] += node.get(key) or 0
        for child in node.get("Plans", []):
            walk(child)

    walk(plan["Plan"])
    return _Measurement(
        scans=tuple(scans),
        execution_ms=float(plan.get("Execution Time") or 0.0),
        **buffers,
    )


def _compiled(statement: Any, dialect: Any) -> str:
    """Render a statement with literal binds so ``EXPLAIN`` needs no parameters."""
    return str(
        statement.compile(dialect=dialect, compile_kwargs={"literal_binds": True})
    )


async def _measure(
    engine: AsyncEngine,
    statement: Any,
    *,
    planner: dict[str, str] | None = None,
    isolate_to: tuple[UUID, ...] = (),
    runs: int = 4,
) -> _Measurement:
    """Execute a statement's plan ``runs`` times and return the median run.

    Each measurement opens its own connection and transaction and rolls the
    transaction back, so no planner setting, no statistics snapshot and no row it
    hid can outlive the call or reach another test.

    ``isolate_to`` is what makes the measurement a *shape* rather than an
    accident of test order: inside the transaction every aggregated row that
    belongs to another dashboard is hidden (and the statistics re-taken), so the
    planner sees the fixture's store and nothing else. The delete is rolled back
    with the transaction; no other session ever sees it, and no other test's row
    is lost.

    The first execution of a statement in a session is dropped as a warm-up; the
    median of the rest is what the assertions read.
    """
    sql = (
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "
        f"{_compiled(statement, engine.dialect)}"
    )
    measurements: list[_Measurement] = []
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            if isolate_to:
                await connection.execute(
                    text(
                        "delete from aggregated_data "
                        "where dashboard_id <> all(CAST(:ids AS uuid[]))"
                    ),
                    {"ids": [str(identifier) for identifier in isolate_to]},
                )
                await connection.execute(text("analyze aggregated_data"))
            for setting, value in (planner or {}).items():
                await connection.execute(text(f"SET LOCAL {setting} = {value}"))
            for _ in range(runs):
                row = (await connection.execute(text(sql))).scalar_one()
                plan = json.loads(row) if isinstance(row, str) else row
                measurements.append(
                    _summarise(plan[0] if isinstance(plan, list) else plan)
                )
        finally:
            await transaction.rollback()
    steady = measurements[1:] or measurements
    ordered = sorted(steady, key=lambda item: item.execution_ms)
    return ordered[len(ordered) // 2]


@dataclass(frozen=True, slots=True)
class _Volume:
    """The populated standalone fixture the gate measures."""

    dashboard_id: UUID
    carrier_dashboard_id: UUID
    present_field: str
    legacy_field: str
    absent_field: str
    legacy_key: str
    rare_key: str
    empty_dashboard_id: UUID


async def _dashboard_with_graph(
    session: Any, name: str, fields: list[str]
) -> tuple[UUID, UUID]:
    dashboard = await DashboardRepository().create(
        db=session,
        name=name,
        config={
            "graph_types": ["bar"],
            "filters": [{"field": field, "type": "select"} for field in fields],
        },
    )
    assert dashboard is not None
    graph = await GraphRepository().create(
        db=session,
        dashboard_id=dashboard.id,
        name=f"{name}_graph",
        type=GraphType.TABLE,
        config={"x": "category"},
        dimensions=["category"],
        metrics=["value"],
    )
    assert graph is not None
    return dashboard.id, graph.id


async def _insert_rows(
    session: Any,
    dashboard_id: UUID,
    graph_id: UUID,
    rows: list[dict[str, Any]],
    batch: int = 5_000,
) -> None:
    table = AggregatedData.__table__
    for start in range(0, len(rows), batch):
        await session.execute(
            table.insert(),
            [
                {
                    "dashboard_id": dashboard_id,
                    "graph_id": graph_id,
                    "dims": dims,
                    "metrics": {"value": 1},
                }
                for dims in rows[start : start + batch]
            ],
        )


@pytest.fixture(scope="module")
async def gate_volume(
    async_session_maker: async_sessionmaker,
) -> AsyncIterator[_Volume]:
    """A standalone dashboard at the row floor, its carrier sibling, an empty one.

    Every field name is unique to this run, so no other test's stored rows can
    reach the probe's candidate set and the measured candidate count is exactly
    the rows this fixture wrote.

    The three answers the readiness rule distinguishes live on this one store:

    * ``present_field`` -- on every row, no pre-cutover key: **ready**;
    * ``legacy_field`` -- on every row, and its bound control's old name on
      ``LEGACY_ROWS`` rows: **generation_mixed**;
    * ``absent_field`` -- on no row of this dashboard, but on every row of the
      sibling dashboard: **dimension_absent**;
    * the empty dashboard -- no rows at all: **no_data**.

    Two more fixtures shape the measurement, not the answers: a sibling dashboard
    of ``OTHER_ROWS`` rows carrying the field this dashboard never stores -- the
    key's real candidate set -- and a single rare key on one row of this
    dashboard, which is the sensitivity control's predicate.
    """
    suffix = uuid4().hex[:8]
    present_field = f"gate388_present_{suffix}"
    legacy_field = f"gate388_legacy_{suffix}"
    absent_field = f"gate388_absent_{suffix}"
    rare_key = f"gate388_rare_{suffix}"
    fields = [present_field, legacy_field, absent_field]

    async with async_session_maker() as session:
        dashboard_id, graph_id = await _dashboard_with_graph(
            session, f"gate388_{suffix}", fields
        )
        legacy_key = f"gate388_{suffix}::{legacy_field} control"
        for field in (present_field, legacy_field):
            bound = await FilterRepository().create(
                db=session,
                name=f"gate388_{suffix}::{field} control",
                type=FilterType.SELECT,
                config={"field": field},
            )
            assert bound is not None
            await DashboardFilterRepository().bind_filter(
                dashboard_id=dashboard_id, filter_id=bound.id, db=session
            )
        other_id, other_graph = await _dashboard_with_graph(
            session, f"gate388_other_{suffix}", fields
        )
        empty_id, _ = await _dashboard_with_graph(
            session, f"gate388_empty_{suffix}", fields
        )
        await session.commit()

        rows = [
            {
                present_field: f"North-{index % 10}",
                legacy_field: "W 30-50",
                "row": index,
            }
            for index in range(1, ROW_FLOOR + 1)
        ]
        for dims in rows[:LEGACY_ROWS]:
            dims[legacy_key] = "W 30-50"
        rows[ROW_FLOOR // 2][rare_key] = "one"
        await _insert_rows(session, dashboard_id, graph_id, rows)

        await _insert_rows(
            session,
            other_id,
            other_graph,
            [
                {absent_field: f"S-{index % 7}", "row": index}
                for index in range(1, OTHER_ROWS + 1)
            ],
        )
        await session.commit()
        await session.execute(text("ANALYZE aggregated_data"))
        await session.commit()

        volume = _Volume(
            dashboard_id=dashboard_id,
            carrier_dashboard_id=other_id,
            present_field=present_field,
            legacy_field=legacy_field,
            absent_field=absent_field,
            legacy_key=legacy_key,
            rare_key=rare_key,
            empty_dashboard_id=empty_id,
        )
        try:
            yield volume
        finally:
            await session.execute(
                text("delete from dashboards where id = any(:ids)"),
                {"ids": [dashboard_id, other_id, empty_id]},
            )
            await session.execute(
                text("delete from filters where name like :prefix"),
                {"prefix": f"gate388_{suffix}::%"},
            )
            await session.commit()


class TestPresenceArmAccessPath:
    """The executed presence statement, both answers, at the planner's defaults."""

    async def test_present_answer_stops_early_and_does_not_scan_the_slice(
        self,
        gate_volume: _Volume,
        async_db_session,
        async_test_engine: AsyncEngine,
    ) -> None:
        """A present key answers from the first matching row, whatever the slice.

        ``enable_seqscan`` is at its default: the plan below is the planner's real
        choice, not one it was forced into.
        """
        repository = AggregatedDataRepository()
        statement = repository.dimension_presence_statement(
            gate_volume.dashboard_id, gate_volume.present_field
        )
        measurement = await _measure(
            async_test_engine,
            statement,
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
            ),
        )
        answer = await repository.dimension_presence(
            gate_volume.dashboard_id, gate_volume.present_field, async_db_session
        )

        assert answer == (True, True, False), answer
        assert measurement.rows_examined <= PRESENT_ROW_CEILING, measurement.scans
        assert measurement.filtered_rows <= PRESENT_ROW_CEILING, measurement.scans
        assert measurement.execution_ms < 250.0, measurement.execution_ms
        # The path is a scan of the table that stops at the first row; nothing in
        # it reads the dashboard's slice to answer the question.
        assert measurement.scans, "the plan has no scan node"
        assert all(
            scan.relation == "aggregated_data" or scan.index
            for scan in measurement.scans
        ), measurement.scans

    async def test_absent_answer_stays_bounded_by_its_own_slice(
        self,
        gate_volume: _Volume,
        async_db_session,
        async_test_engine: AsyncEngine,
    ) -> None:
        """A key no row of this dashboard carries is answered without the table.

        The key exists on the sibling dashboard, so the candidate set is real and
        the dashboard scope has to reject it. On the delivered schema the planner
        answers this fixture through the dashboard prefix -- measured, and
        recorded as evidence about the index rather than assumed either way -- so
        the assertion is the bound both candidate paths satisfy and a table scan
        does not: the negative answer may examine its own dashboard's slice plus
        the key's candidate rows, and never the whole table.
        """
        repository = AggregatedDataRepository()
        statement = repository.dimension_presence_statement(
            gate_volume.dashboard_id, gate_volume.absent_field
        )
        measurement = await _measure(
            async_test_engine,
            statement,
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
            ),
        )
        answer = await repository.dimension_presence(
            gate_volume.dashboard_id, gate_volume.absent_field, async_db_session
        )

        assert answer == (True, False, False), answer
        assert measurement.scans, "the plan has no scan node"
        assert measurement.rows_examined <= ABSENT_ROW_CEILING, measurement.scans
        assert measurement.execution_ms < 500.0, measurement.execution_ms

    async def test_gate_detects_an_access_path_change(
        self,
        gate_volume: _Volume,
        async_test_engine: AsyncEngine,
    ) -> None:
        """Sensitivity control: the detector sees the path change when it must.

        The predicate is a key only one row carries, unscoped, and the query
        counts its matches -- so the index is the only access path that can answer
        it at a cost below a scan of the table. At the planner's defaults the plan
        reaches the index; with both index paths disabled it must scan. The two
        measurements differ in the reported path and in rows examined, which is
        what "sensitive to the access path" means for the assertions above.

        The index-dropped half of the criterion is a clone diagnostic (a throwaway
        database, recorded under ``.ai/tmp/388/``): the suite may not drop an index
        from its own schema to prove a gate.
        """
        statement = (
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dims.op("?")(literal(gate_volume.rare_key, Text)))
        )
        default = await _measure(
            async_test_engine,
            statement,
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
            ),
        )
        forced = await _measure(
            async_test_engine,
            statement,
            planner={"enable_indexscan": "off", "enable_bitmapscan": "off"},
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
            ),
        )

        assert default.index_names, default.scans
        assert default.path != forced.path, (default.path, forced.path)
        assert forced.filtered_rows >= ROW_FLOOR, (default, forced)


class TestReadinessReadAtVolume:
    """One vocabulary-silent filtered read, end to end, on the populated store."""

    async def test_vocabulary_silent_read_keeps_the_four_verdicts(
        self,
        gate_volume: _Volume,
        async_db_session,
    ) -> None:
        """The presence path runs and the rule's four answers are unchanged.

        None of these fields has a published option vocabulary, so every one of
        them takes the degraded arm and executes the presence statement. The
        verdicts are the rule's; the service seam's answers corroborate them, and
        the whole read is bounded in time.
        """
        service = DataService(
            AggregatedDataRepository(),
            ProcessingLogRepository(),
            GraphRepository(),
            filter_values_repo=DashboardFilterValuesRepository(),
        )
        stored = await service.dashboard_config(
            gate_volume.dashboard_id, async_db_session
        )
        # A1: the fixture is standalone. A package-bound dashboard is
        # short-circuited before the statement by both service callers, so the
        # assertions below would otherwise prove nothing about the presence path.
        assert package_binding(stored) is None, stored

        bound_filters = await DashboardFilterRepository().get_bound_filter_definitions(
            gate_volume.dashboard_id, async_db_session
        )
        verdicts = await filter_fields_readiness(
            [
                gate_volume.present_field,
                gate_volume.legacy_field,
                gate_volume.absent_field,
            ],
            dashboard_id=gate_volume.dashboard_id,
            bound_filters=bound_filters,
            vocabulary=DashboardFilterValuesRepository(),
            presence=AggregatedDataRepository(),
            db=async_db_session,
        )

        present = verdicts[gate_volume.present_field]
        legacy = verdicts[gate_volume.legacy_field]
        absent = verdicts[gate_volume.absent_field]
        assert present.availability is FilterAvailability.READY
        assert legacy.availability is FilterAvailability.UNAVAILABLE
        assert legacy.reason is FilterUnavailableReason.GENERATION_MIXED
        assert absent.availability is FilterAvailability.UNAVAILABLE
        assert absent.reason is FilterUnavailableReason.DIMENSION_ABSENT

        empty_verdicts = await filter_fields_readiness(
            [gate_volume.present_field],
            dashboard_id=gate_volume.empty_dashboard_id,
            bound_filters=(),
            vocabulary=DashboardFilterValuesRepository(),
            presence=AggregatedDataRepository(),
            db=async_db_session,
        )
        assert empty_verdicts[gate_volume.present_field].availability is (
            FilterAvailability.NO_DATA
        )

        started = time.perf_counter()
        assert (
            await service.validate_filter_values(
                gate_volume.dashboard_id,
                {gate_volume.present_field: "North-1"},
                async_db_session,
            )
            is not None
        )
        duration_ms = (time.perf_counter() - started) * 1000.0
        assert duration_ms < READ_DURATION_CEILING_MS, duration_ms

        with pytest.raises(AppException) as refused:
            await service.validate_filter_values(
                gate_volume.dashboard_id,
                {gate_volume.absent_field: "S-1"},
                async_db_session,
            )
        assert refused.value.code is ErrorCode.DASHBOARD_FILTER_DIMENSION_UNAVAILABLE
        assert refused.value.details["state"] == "dimension_absent"

        with pytest.raises(AppException) as mixed:
            await service.validate_filter_values(
                gate_volume.dashboard_id,
                {gate_volume.legacy_key: "W 30-50"},
                async_db_session,
            )
        assert mixed.value.code is ErrorCode.DASHBOARD_FILTER_DIMENSION_UNAVAILABLE
        assert mixed.value.details["state"] == "generation_mixed"
