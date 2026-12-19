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
On a **standalone** dashboard (``config`` has no ``package_binding``) holding
``ROW_FLOOR`` stored rows **as a minority of the store** -- the shape the product
can actually reach, where a standalone dashboard shares ``aggregated_data`` with
other dashboards' mass -- so the package-bound early returns cannot short-circuit
and the failure mode, cost that scales with the slice, can show:

* the **present** answer stops early: it examines a bounded number of rows that
  does not grow with the slice, and no subplan filters the slice away;
* the **absent** answer costs its own dashboard's slice plus the key's candidate
  rows and never more. The ceiling is expressed against the probed dashboard's
  own row count, and the unrelated mass is several times that count, so a
  whole-table scan fails it by construction rather than by luck of size;
* one vocabulary-silent filtered read returns the same four readiness verdicts the
  rule always returned (``ready``, ``no_data``, ``dimension_absent``,
  ``generation_mixed``) through **both** public seams that issue the statement --
  the data-service filter check and the dashboard-detail publication -- and stays
  bounded in time.

Assertions are behavioural and bounded. A plan name is never the only assertion:
every measurement carries rows examined, buffers and execution time, and the path
is read from the plan tree rather than guessed.

Sensitivity, stated exactly
---------------------------
The in-suite control (``test_gate_detects_an_access_path_change``) proves the
detector distinguishes two plans *for one statement* when a planner setting is
removed: a count over a key one row carries reaches the index at the planner's
defaults and scans when both index paths are disabled. That is a property of the
detector. It says nothing about the index under audit, because the product never
issues that predicate.

The presence arm's sensitivity to the index is **measured, not asserted**, and it
is a diagnostic replay on a throwaway clone at this fixture's shape (``.ai/tmp/388/``):
with ``idx_aggregated_data_dims_gin`` the absent answer is the GIN's Bitmap Index
Scan -- 1,000 candidates, 2,001 tuples examined, 27 buffers, 0.18 ms -- and passes
the ceiling; with the index dropped it is a scan of the whole store -- 401,001
tuples, 13,156 buffers, 45.9 ms -- and fails the ceiling by 3.9x. The present
answer is unchanged by the drop (2 tuples), and every readiness verdict is
unchanged.

At the earlier, smaller fixture this gate used (105,001 rows) dropping the index
changed nothing at all: the planner answered the absent arm with a scan of that
table either way. A bound that cannot fail is not a gate, so the fixture was
rebuilt to the shape above, where the same assertion fails when the index goes.
The ceiling is also satisfied by the dashboard-prefix path (100,001 tuples on
this slice), so the gate does not require the index: it requires that the answer
is not paid for by the store.

The corpus-scale clause (A1)
----------------------------
The 677,349-row re-measurement is satisfied **diagnostically only**. Seeding that
volume per suite run would cost more than the suite it feeds, and the deployment's
677,349-row corpus is a package-bound dashboard, which is not the shape this gate
serves. On a clone at 677,349 rows the statement was measured at both answers and
at every readiness verdict, and its absent-arm path was found to depend on the
store's shape -- the GIN's empty bitmap where the key exists nowhere, a small
bitmap where it exists on a sibling dashboard, a whole-table scan where the probed
dashboard dominates the store. Those figures are diagnostic and are never
presented as the recorded scale.

Fixtures, isolation and cost
----------------------------
Volume is seeded as plain rows through the table rather than through
``StorageManager`` (the subject is the read statement; the writer's per-row
validation is what would make the fixture cost more than the gate it feeds), the
index's pending list is merged before measuring (a per-run bulk seed leaves every
entry pending, and the planner prices that transient state rather than the index
the deployment has), and each measurement runs inside one rolled-back transaction
that hides every aggregated row of another dashboard and re-takes the statistics --
so the planner sees the fixture's store, not whatever earlier tests left behind,
and no other test loses a row. The fixture seeds ``ROW_FLOOR + OTHER_ROWS +
MASS_ROWS`` rows, logs the seed's wall-clock cost when it runs, and the delivery
record carries the measured cost of a suite run.

Adjudication
------------
Phase A was accepted **with conditions** on 2026-12-13 by a validator session that
did not author this gate. The executor authored it; the adjudicator did not. The
conditions are applied here: the fixture was rebuilt so the absent ceiling can
fail, the sensitivity claim was narrowed to what the suite proves and what the
clone measures, the corpus-scale clause is recorded as diagnostic rather than as
the recorded scale, the detail-read seam is driven, and the amended readiness
assertion runs in the same isolated transaction this module uses.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Text, func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.access_repo import AccessRepository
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
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    FilterType,
    GraphType,
)
from mkobi.services.dashboard_service import DashboardService
from mkobi.services.data_service import DataService
from mkobi.services.effective_filters import filter_fields_readiness
from mkobi.services.managed_dashboard_guard import package_binding
from mkobi.utils.exceptions import AppException
from tests.template_release_support import THEISS_RELEASE_ID

logger = logging.getLogger(__name__)

#: The accepted gate spec's row floor: the probed dashboard's stored slice.
#: Below it the failure mode -- probe cost scaling with the slice -- cannot show.
ROW_FLOOR = 100_000

#: Rows on the sibling dashboard that carries the key the probed dashboard does
#: not. This makes the negative answer the realistic one: the key exists in the
#: store, just not on this dashboard, so the key's own index has a candidate set
#: and the dashboard scope has to reject it. Kept small on purpose: the index's
#: cost is proportional to it, and a small candidate set keeps the index's win over
#: a table scan wide enough to be stable across statistics samples.
OTHER_ROWS = 1_000

#: The unrelated mass the probed dashboard shares the store with -- other
#: dashboards' rows, shaped like a managed dashboard's. A whole-table scan is
#: several times the probed slice because of it, which is what makes the absent
#: ceiling able to fail.
MASS_ROWS = 300_000

#: Rows of the probed dashboard that also carry the pre-cutover bound-name key.
LEGACY_ROWS = 1_000

#: The present answer stops at the first matching row. The ceiling is a hundredth
#: of the slice: two orders of magnitude below it, so "the probe scanned the
#: dashboard" can never pass, while the handful of rows a warm cache adds cannot
#: fail it.
PRESENT_ROW_CEILING = ROW_FLOOR // 100

#: The absent answer may cost the probed dashboard's slice plus the key's candidate
#: rows, and never more -- expressed against the slice, not against the table. With
#: ``MASS_ROWS`` in the store a whole-table scan examines
#: ``ROW_FLOOR + OTHER_ROWS + MASS_ROWS`` and cannot pass this.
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
    mass_dashboard_id: UUID
    present_field: str
    legacy_field: str
    absent_field: str
    legacy_key: str
    rare_key: str
    empty_dashboard_id: UUID


_PROBED_INSERT = text(
    """
    INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
    SELECT
        CAST(:dashboard_id AS uuid),
        CAST(:graph_id AS uuid),
        jsonb_build_object(
            CAST(:present AS text), 'North-' || (g % 10),
            CAST(:legacy AS text), 'W 30-50',
            'row', g
        )
        || CASE WHEN g <= :legacy_rows THEN
               jsonb_build_object(CAST(:legacy_key AS text), 'W 30-50')
           ELSE '{}'::jsonb END
        || CASE WHEN g = :rare_row THEN
               jsonb_build_object(CAST(:rare AS text), 'one')
           ELSE '{}'::jsonb END,
        jsonb_build_object('value', 1)
    FROM generate_series(1, :rows) AS g
    """
)

_CARRIER_INSERT = text(
    """
    INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
    SELECT
        CAST(:dashboard_id AS uuid),
        CAST(:graph_id AS uuid),
        jsonb_build_object(CAST(:absent AS text), 'S-' || (g % 7), 'row', g),
        jsonb_build_object('value', 1)
    FROM generate_series(1, :rows) AS g
    """
)

#: The unrelated mass, shaped like a managed dashboard's stored rows: several
#: dims keys per row and a per-row identity, so its heap pages are what a shared
#: store's pages look like rather than a synthetic minimum-width row.
_MASS_INSERT = text(
    """
    INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
    SELECT
        CAST(:dashboard_id AS uuid),
        CAST(:graph_id AS uuid),
        jsonb_build_object(
            'advertiser', 'adv-' || (g % 97),
            'brand', 'brand-' || (g % 31),
            'category', 'cat-' || (g % 53),
            'date', '2026-01-' || lpad((1 + g % 28)::text, 2, '0'),
            'audience', 'W ' || (20 + g % 30),
            'channel', 'ch-' || (g % 11),
            'position', 'pos-' || (g % 13),
            'row', g
        ),
        jsonb_build_object('value', 1)
    FROM generate_series(1, :rows) AS g
    """
)


async def _dashboard_with_graph(
    session: Any, name: str, fields: list[str]
) -> tuple[UUID, UUID]:
    """Create one dashboard and its single graph; return both identifiers."""
    dashboard = await DashboardRepository().create(
        db=session,
        name=name,
        config={
            "graph_types": ["bar"],
            "filters": [{"field": field, "type": "select"} for field in fields],
        },
        template_release_id=THEISS_RELEASE_ID,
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


@pytest.fixture(scope="module")
async def gate_volume(
    async_session_maker: async_sessionmaker[AsyncSession],
    admin_async_session_maker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[_Volume]:
    """A standalone dashboard as a store minority, its carrier, mass and an empty one.

    Every field name is unique to this run, so no other test's stored rows can
    reach the probe's candidate set and the measured candidate count is exactly
    the rows this fixture wrote.

    The three answers the readiness rule distinguishes live on this one store:

    * ``present_field`` -- on every row of the probed dashboard: **ready**;
    * ``legacy_field`` -- on every row, and its bound control's old name on
      ``LEGACY_ROWS`` rows: **generation_mixed**;
    * ``absent_field`` -- on no row of the probed dashboard, but on every row of
      the carrier: **dimension_absent**;
    * the empty dashboard -- no rows at all: **no_data**.

    ``MASS_ROWS`` rows on a fourth dashboard carry none of the probe's fields.
    They are the store's unrelated mass, and they are what lets the absent
    ceiling fail: without them the table is the fixture, and a scan of it would
    satisfy any ceiling the slice may satisfy.
    """
    suffix = uuid4().hex[:8]
    present_field = f"gate388_present_{suffix}"
    legacy_field = f"gate388_legacy_{suffix}"
    absent_field = f"gate388_absent_{suffix}"
    rare_key = f"gate388_rare_{suffix}"
    fields = [present_field, legacy_field, absent_field]

    started = time.perf_counter()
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
        carrier_id, carrier_graph = await _dashboard_with_graph(
            session, f"gate388_other_{suffix}", fields
        )
        mass_id, mass_graph = await _dashboard_with_graph(
            session, f"gate388_mass_{suffix}", []
        )
        empty_id, _ = await _dashboard_with_graph(
            session, f"gate388_empty_{suffix}", fields
        )
        await session.commit()

        await session.execute(
            _PROBED_INSERT,
            {
                "dashboard_id": dashboard_id,
                "graph_id": graph_id,
                "present": present_field,
                "legacy": legacy_field,
                "legacy_key": legacy_key,
                "rare": rare_key,
                "legacy_rows": LEGACY_ROWS,
                "rare_row": ROW_FLOOR // 2,
                "rows": ROW_FLOOR,
            },
        )
        await session.execute(
            _CARRIER_INSERT,
            {
                "dashboard_id": carrier_id,
                "graph_id": carrier_graph,
                "absent": absent_field,
                "rows": OTHER_ROWS,
            },
        )
        await session.execute(
            _MASS_INSERT,
            {
                "dashboard_id": mass_id,
                "graph_id": mass_graph,
                "rows": MASS_ROWS,
            },
        )
        await session.commit()
        # Merge the index's pending list before measuring. A per-run bulk seed
        # leaves every entry in the GIN's pending list, and the planner prices
        # that transient state (measured on a clone: the same Bitmap Index Scan
        # is estimated at 1,071.30 right after the seed and at 17.30 once the
        # list is merged), which would hide the path the deployed index serves.
        # Task 499 migrations run as admin, so owner-only maintenance uses the
        # admin connection after the application seed commits.
        async with admin_async_session_maker() as admin:
            await admin.execute(
                text("select gin_clean_pending_list('idx_aggregated_data_dims_gin')")
            )
            await admin.execute(text("ANALYZE aggregated_data"))
            await admin.commit()
        logger.info(
            "gate388 fixture seeded rows=%d in %.2fs",
            ROW_FLOOR + OTHER_ROWS + MASS_ROWS,
            time.perf_counter() - started,
        )

        volume = _Volume(
            dashboard_id=dashboard_id,
            carrier_dashboard_id=carrier_id,
            mass_dashboard_id=mass_id,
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
                {"ids": [dashboard_id, carrier_id, mass_id, empty_id]},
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
        admin_async_test_engine: AsyncEngine,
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
            admin_async_test_engine,
            statement,
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
                gate_volume.mass_dashboard_id,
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
        admin_async_test_engine: AsyncEngine,
    ) -> None:
        """A key no row of this dashboard carries is answered without the table.

        The key exists on the carrier dashboard, so the candidate set is real and
        the dashboard scope has to reject it. The ceiling is the probed slice plus
        the candidates; a whole-table scan -- which is what the statement becomes
        when the key's own access path is taken away, measured on a clone of this
        fixture -- examines the store and fails it.
        """
        repository = AggregatedDataRepository()
        statement = repository.dimension_presence_statement(
            gate_volume.dashboard_id, gate_volume.absent_field
        )
        measurement = await _measure(
            admin_async_test_engine,
            statement,
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
                gate_volume.mass_dashboard_id,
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
        admin_async_test_engine: AsyncEngine,
    ) -> None:
        """Sensitivity control: the detector sees a path change when there is one.

        The predicate is a key only one row carries, unscoped, and the query
        counts its matches -- so the index is the only access path that can answer
        it at a cost below a scan of the store. At the planner's defaults the plan
        reaches the index; with both index paths disabled it must scan. The two
        measurements differ in the reported path and in rows examined.

        This proves the detector, not the index: the product never issues this
        predicate. The presence arm's sensitivity to the index under audit is the
        clone measurement named in the module docstring.
        """
        statement = (
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dims.op("?")(literal(gate_volume.rare_key, Text)))
        )
        default = await _measure(
            admin_async_test_engine,
            statement,
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
                gate_volume.mass_dashboard_id,
            ),
        )
        forced = await _measure(
            admin_async_test_engine,
            statement,
            planner={"enable_indexscan": "off", "enable_bitmapscan": "off"},
            isolate_to=(
                gate_volume.dashboard_id,
                gate_volume.carrier_dashboard_id,
                gate_volume.mass_dashboard_id,
            ),
        )

        assert default.index_names, default.scans
        assert default.path != forced.path, (default.path, forced.path)
        assert forced.filtered_rows >= ROW_FLOOR, (default, forced)


class TestReadinessReadAtVolume:
    """One vocabulary-silent filtered read, end to end, through both public seams."""

    async def test_data_service_seam_keeps_the_four_verdicts(
        self,
        gate_volume: _Volume,
        async_db_session,
    ) -> None:
        """The rule's four answers are unchanged, and the filter check enforces them.

        None of these fields has a published option vocabulary, so every one of
        them takes the degraded arm and executes the presence statement. The
        verdicts are the rule's; the data-service seam's answers corroborate them,
        and the whole read is bounded in time.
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

    async def test_detail_read_seam_publishes_the_same_verdicts(
        self,
        gate_volume: _Volume,
        async_db_session,
        test_user: dict[str, Any],
    ) -> None:
        """The dashboard-detail seam publishes the verdicts the filter check enforces.

        ``DashboardService.get_dashboard`` reaches ``_effective_filters``, which
        issues the same ``filter_fields_readiness`` call for every published
        definition. Neither seam caches, so the control the UI renders and the
        answer a direct API client receives come from one statement each, and the
        bundle's ``package_binding`` early return is not taken because this
        dashboard is standalone.
        """
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=gate_volume.dashboard_id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.commit()

        service = DashboardService(DashboardRepository(), AccessRepository())
        started = time.perf_counter()
        dashboard = await service.get_dashboard(
            gate_volume.dashboard_id, test_user["id"], async_db_session
        )
        duration_ms = (time.perf_counter() - started) * 1000.0

        assert dashboard is not None
        assert duration_ms < READ_DURATION_CEILING_MS, duration_ms
        effective = dashboard.effective_filters
        assert effective is not None
        published = {
            definition.field: definition for definition in effective.definitions
        }

        present = published[gate_volume.present_field]
        legacy = published[gate_volume.legacy_field]
        absent = published[gate_volume.absent_field]
        assert present.availability is FilterAvailability.READY
        assert legacy.availability is FilterAvailability.UNAVAILABLE
        assert legacy.unavailable_reason is FilterUnavailableReason.GENERATION_MIXED
        assert absent.availability is FilterAvailability.UNAVAILABLE
        assert absent.unavailable_reason is FilterUnavailableReason.DIMENSION_ABSENT
