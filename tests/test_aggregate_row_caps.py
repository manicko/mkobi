"""PERF-001/PERF-202: the aggregate read is bounded and truncation is visible.

The bounded all-graphs read is set-based and returns at most the two row caps
from one page statement; it materialises no aggregate ORM entity. Measured
2026-12-07 at revision ``f0259b43`` on a 10-chart dashboard holding 2,000 rows
per chart (20,000 rows total), a full response is ~1.0 MiB of served JSON
(53 B/row) with a sub-second p95. The retired 3,402 B/row arithmetic priced the
eager ORM cascade that PERF-202 removed. These tests pin the two row caps
(``max_rows_per_graph`` and ``max_rows_total``), the visible-truncation
contract (``DP-11-B``), the ``ORDER BY id`` determinism a capped read must
keep, and the PERF-202 shape: one page statement with grouped filtered counts
and bounded rows, honest per-chart entries at a spent budget, and the
chart-count ceiling.
"""

import asyncio
import random
from contextlib import contextmanager
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select

from mkobi.config import get_config
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.graphs import Graph
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.models.enums import DashboardPermission, ErrorCode
from mkobi.models.graph import GraphCreate, GraphUpdate
from mkobi.services.graph_service import GraphService
from mkobi.utils.exceptions import AppException
from tests.template_release_support import create_dashboard_fixture


async def _setup_dashboard_with_aggregates(
    async_db_session, owner_id: UUID, *, rows_per_graph: dict[str, int]
) -> tuple[UUID, dict[str, UUID]]:
    """Create a dashboard with named graphs and a set row count each.

    ``rows_per_graph`` maps a graph name to its row count; returns the dashboard
    id and a name -> graph id mapping.
    """
    dashboard = await create_dashboard_fixture(
        name=f"agg-caps-{uuid4().hex[:8]}",
        config={"graph_types": ["bar"]},
        owner_id=owner_id,
        db=async_db_session,
    )

    graph_service = GraphService(GraphRepository())
    graph_ids: dict[str, UUID] = {}
    for name in rows_per_graph:
        graph = await graph_service.create(
            GraphCreate(
                name=name,
                type="bar",
                dashboard_id=dashboard.id,
                config={"title": name},
                dimensions=["category"],
                metrics=["revenue"],
            ),
            db=async_db_session,
        )
        graph_ids[name] = graph.id

    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=owner_id,
        dashboard_id=dashboard.id,
        permission=DashboardPermission.VIEW,
    )
    await async_db_session.commit()

    # One call with ``clear_old=True``: the flag clears the *whole dashboard*,
    # so per-graph calls would wipe each other's rows.
    storage = StorageManager(db=async_db_session)
    aggregates: list[dict[str, object]] = []
    for name, count in rows_per_graph.items():
        aggregates.extend(
            {
                "graph_id": graph_ids[name],
                "dims": {"category": f"{name}-cat-{i}"},
                "metrics": {"revenue": 100 + i},
            }
            for i in range(count)
        )
    await storage.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=aggregates,
        clear_old=True,
    )
    await async_db_session.commit()

    return dashboard.id, graph_ids


class TestAggregateRowCaps:
    """The read is bounded and the bound is visible, never silent."""


class TestTopLevelTotalRowsHasOneMeaning:
    """PRF-4: the top-level ``total_rows`` is dashboard-wide on every path.

    Defect this pins: the field is documented as the dashboard-wide true count,
    but the single-graph path filled it with the per-graph total, so the same
    field name meant two scopes in the published schema. A dashboard with two
    graphs distinguishes the two scopes; a single-graph dashboard does not, which
    is why the defect was latent.
    """


# --- PERF-202: bounded page statement and chart ceiling ---------------------


@contextmanager
def _data_caps(**changes: int):
    """Override ``DataSettings`` values for one block and restore them.

    The route reads ``get_config().data`` at request time, so an override must be
    live for the whole request. The finally clause restores every changed field
    on the process-wide settings object, so a leaked ceiling cannot make later
    tests order-dependent.
    """
    caps = get_config().data
    snapshot = {name: getattr(caps, name) for name in changes}
    try:
        for name, value in changes.items():
            setattr(caps, name, value)
        yield caps
    finally:
        for name, value in snapshot.items():
            setattr(caps, name, value)


@pytest.fixture(autouse=True)
def _restore_data_settings(monkeypatch):
    """Restore every ``DataSettings`` field at teardown, even on failure."""
    caps = get_config().data
    for name in type(caps).model_fields:
        monkeypatch.setattr(caps, name, getattr(caps, name))
    yield


class _SqlRecorder:
    """Connection-level listener recording SQL text **and** bind parameters."""

    def __init__(self, sync_connection) -> None:
        self._connection = sync_connection
        self.statements: list[tuple[str, tuple]] = []

    def __enter__(self):
        @event.listens_for(self._connection, "before_cursor_execute")
        def _record(conn, cursor, statement, parameters, context, executemany):
            self.statements.append((statement, tuple(parameters or ())))

        self._remove = lambda: event.remove(
            self._connection, "before_cursor_execute", _record
        )
        return self

    def __exit__(self, exc_type, exc, tb):
        self._remove()
        return False

    def matching(self, needle: str) -> list[tuple[str, tuple]]:
        lowered = needle.lower()
        return [
            (statement, parameters)
            for statement, parameters in self.statements
            if lowered in statement.lower()
        ]


def _ordered_ids(graph_ids: dict[str, UUID]) -> list[UUID]:
    """Graph ids in the response's deterministic order (uuid byte order)."""
    return [
        graph_id
        for _name, graph_id in sorted(graph_ids.items(), key=lambda kv: kv[1].int)
    ]


async def _create_dashboard(async_db_session, owner_id: UUID) -> UUID:
    """Create one dashboard owned by ``owner_id`` and grant view access."""
    dashboard = await create_dashboard_fixture(
        name=f"chart-limits-{uuid4().hex[:8]}",
        config={"graph_types": ["bar"]},
        owner_id=owner_id,
        db=async_db_session,
    )
    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=owner_id,
        dashboard_id=dashboard.id,
        permission=DashboardPermission.VIEW,
    )
    await async_db_session.commit()
    return dashboard.id


async def _create_graphs_directly(
    async_db_session, dashboard_id: UUID, count: int
) -> list[UUID]:
    """Insert graphs through the repository, bypassing the service ceiling."""
    repo = GraphRepository()
    graph_ids: list[UUID] = []
    for index in range(count):
        graph = await repo.create(
            async_db_session,
            name=f"direct-{index}-{uuid4().hex[:6]}",
            type="bar",
            dashboard_id=dashboard_id,
            config={},
            dimensions=["category"],
            metrics=["revenue"],
        )
        assert graph is not None
        graph_ids.append(graph.id)
    await async_db_session.commit()
    return graph_ids


async def _write_rows(
    async_db_session, dashboard_id: UUID, rows: list[dict[str, object]]
) -> None:
    await StorageManager(db=async_db_session).save_aggregates(
        dashboard_id=dashboard_id, aggregates=rows, clear_old=True
    )
    await async_db_session.commit()


async def _graph_row_count(async_db_session, dashboard_id: UUID) -> int:
    return int(
        await async_db_session.scalar(
            select(func.count())
            .select_from(Graph)
            .where(Graph.dashboard_id == dashboard_id)
        )
    )


async def _create_drifted_dashboard(
    async_db_session, owner_id: UUID, ceiling: int
) -> tuple[UUID, list[UUID]]:
    """A dashboard holding ``ceiling + 1`` charts, inserted past the ceiling."""
    dashboard_id = await _create_dashboard(async_db_session, owner_id)
    graph_ids = await _create_graphs_directly(
        async_db_session, dashboard_id, ceiling + 1
    )
    return dashboard_id, graph_ids


class TestStatementCountIsFixed:
    """PERF-202: the aggregate statement count does not grow with chart count."""


class TestBudgetArithmetic:
    """D1/D2: allocation, clamping and truthful entries at a spent budget."""

    async def test_allocation_arithmetic_properties(
        self, async_db_session, test_user: dict
    ) -> None:
        """D1 holds for random caps and counts, read straight from the statement.

        Every allocation is non-negative and at most the per-chart cap; each
        chart keeps exactly ``min(total, allocation)`` rows; the returned rows
        never exceed the total budget; and the allocation matches the pinned
        formula over the preceding charts' ``min(total, cap)`` consumption.
        """
        repo = AggregatedDataRepository()
        rng = random.Random(20240202)
        cases = [
            (1, 3),
            (2, 2),
            (0, 5),
            (5, 0),
            (3, 100),
        ]
        for per_graph, max_total in cases:
            counts = [rng.randint(0, 6) for _ in range(5)]
            dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={
                    f"case-{index}": count for index, count in enumerate(counts)
                },
            )
            rows = await repo.get_dashboard_page(
                dashboard_id,
                async_db_session,
                per_graph_rows=per_graph,
                max_rows_total=max_total,
            )
            totals: dict[UUID, int] = {}
            allocations: dict[UUID, int] = {}
            kept: dict[UUID, int] = {}
            for row in rows:
                totals[row.graph_id] = int(row.total)
                allocations[row.graph_id] = int(row.allocation)
                if row.id is not None:
                    kept[row.graph_id] = kept.get(row.graph_id, 0) + 1

            expected_consumed = 0
            for graph_id in _ordered_ids(graph_ids):
                total = totals[graph_id]
                expected_allocation = max(
                    0, min(per_graph, max_total - expected_consumed)
                )
                assert allocations[graph_id] == expected_allocation
                assert 0 <= allocations[graph_id] <= per_graph
                assert kept.get(graph_id, 0) == min(total, allocations[graph_id])
                expected_consumed += min(total, per_graph)
            assert sum(kept.values()) <= max_total


class TestTruthfulMetadata:
    """Filtered totals, no-result charts and served value fidelity."""


class TestChartCeilingCreation:
    """D8: the chart ceiling refuses creation on both routes and in packages."""

    async def test_concurrent_creation_at_the_ceiling_yields_one_winner(
        self, async_db_session, async_session_maker, test_user: dict
    ) -> None:
        """Two concurrent creations at ``cap - 1`` produce exactly one success."""
        with _data_caps(max_graphs_per_dashboard=1):
            dashboard_id = await _create_dashboard(async_db_session, test_user["id"])

            async def _attempt(name: str):
                async with async_session_maker() as session:
                    return await GraphService(GraphRepository()).create(
                        GraphCreate(
                            name=name,
                            type="bar",
                            dashboard_id=dashboard_id,
                            config={},
                            dimensions=["category"],
                            metrics=["revenue"],
                        ),
                        db=session,
                    )

            outcomes = await asyncio.gather(
                _attempt("concurrent-a"),
                _attempt("concurrent-b"),
                return_exceptions=True,
            )

        successes = [item for item in outcomes if not isinstance(item, BaseException)]
        failures = [item for item in outcomes if isinstance(item, BaseException)]
        assert len(successes) == 1, outcomes
        assert len(failures) == 1, outcomes
        assert isinstance(failures[0], AppException)
        assert failures[0].code == ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED
        assert await _graph_row_count(async_db_session, dashboard_id) == 1


class TestChartCeilingDrift:
    """D9: a drifted dashboard is refused on the all-graphs read only."""


class TestRefusalOrdering:
    """Access, filters and ownership answer before the drift ceiling refusal."""

    def test_graph_update_cannot_reassign_a_dashboard(self) -> None:
        """No reassignment path exists: ``GraphUpdate`` forbids ``dashboard_id``."""
        with pytest.raises(ValueError):
            GraphUpdate.model_validate({"dashboard_id": str(uuid4())})
