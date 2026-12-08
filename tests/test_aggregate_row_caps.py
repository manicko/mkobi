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
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import event, func, select

from mkobi.config import get_config
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.graphs import Graph
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.models.enums import DashboardPermission, ErrorCode
from mkobi.models.graph import GraphCreate, GraphUpdate
from mkobi.services.dashboard_service import DashboardService
from mkobi.services.graph_service import GraphService
from mkobi.utils.exceptions import AppException


async def _setup_dashboard_with_aggregates(
    async_db_session, owner_id: UUID, *, rows_per_graph: dict[str, int]
) -> tuple[UUID, dict[str, UUID]]:
    """Create a dashboard with named graphs and a set row count each.

    ``rows_per_graph`` maps a graph name to its row count; returns the dashboard
    id and a name -> graph id mapping.
    """
    ds = DashboardService(DashboardRepository(), AccessRepository())
    dashboard = await ds.create_dashboard(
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

    async def test_no_silent_truncation(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Over the cap: total exceeds returned rows and ``truncated`` is true."""
        from mkobi.config import get_config

        caps = get_config().data
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={"Big": caps.max_rows_per_graph + 50},
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(dashboard_id),
                "graph_id": str(graph_ids["Big"]),
            },
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        assert body["total_rows"] == caps.max_rows_per_graph + 50
        assert body["truncated"] is True
        graph = body["graphs"][0]
        assert graph["total_rows"] == caps.max_rows_per_graph + 50
        assert graph["rows_truncated"] is True
        # DP-13-C: the server reports how many rows it actually returned.
        assert graph["returned_rows"] == caps.max_rows_per_graph
        assert len(graph["data"]) == caps.max_rows_per_graph

    async def test_bound_respected_per_graph_and_total(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Above both caps: at most the per-graph and the total bound come back."""
        from mkobi.config import get_config

        caps = get_config().data
        per_graph = caps.max_rows_per_graph
        graph_count = 4
        dashboard_id, _ = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={f"G{i}": per_graph + 10 for i in range(graph_count)},
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        returned_per_graph = [len(g["data"]) for g in body["graphs"]]
        assert all(n <= per_graph for n in returned_per_graph)
        total_returned = sum(returned_per_graph)
        assert total_returned <= caps.max_rows_total
        assert body["truncated"] is True
        # The grand total still reports every stored row.
        assert body["total_rows"] == graph_count * (per_graph + 10)

    async def test_under_the_cap_is_unchanged(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Below both caps: every row comes back and ``truncated`` is false."""
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={"Small": 5},
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(dashboard_id),
                "graph_id": str(graph_ids["Small"]),
            },
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        assert body["truncated"] is False
        assert body["total_rows"] == 5
        graph = body["graphs"][0]
        assert graph["rows_truncated"] is False
        assert graph["total_rows"] == 5
        assert graph["returned_rows"] == 5
        assert len(graph["data"]) == 5

    async def test_determinism(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Two identical requests over the same data return the same slice."""
        from mkobi.config import get_config

        caps = get_config().data
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={"Big": caps.max_rows_per_graph + 25},
        )
        params = {
            "dashboard_id": str(dashboard_id),
            "graph_id": str(graph_ids["Big"]),
        }

        first = await authenticated_client.get("/data/aggregated", params=params)
        second = await authenticated_client.get("/data/aggregated", params=params)

        assert first.status_code == status.HTTP_200_OK
        assert first.json()["graphs"][0]["data"] == second.json()["graphs"][0]["data"]

    async def test_counts_are_true(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The reported totals equal the real seeded row counts."""
        from mkobi.config import get_config

        caps = get_config().data
        seeded = {"A": caps.max_rows_per_graph + 7, "B": 3}
        dashboard_id, _ = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows_per_graph=seeded
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        assert body["total_rows"] == sum(seeded.values())
        by_name = {g["name"]: g for g in body["graphs"]}
        for name, count in seeded.items():
            assert by_name[name]["total_rows"] == count


class TestTopLevelTotalRowsHasOneMeaning:
    """PRF-4: the top-level ``total_rows`` is dashboard-wide on every path.

    Defect this pins: the field is documented as the dashboard-wide true count,
    but the single-graph path filled it with the per-graph total, so the same
    field name meant two scopes in the published schema. A dashboard with two
    graphs distinguishes the two scopes; a single-graph dashboard does not, which
    is why the defect was latent.
    """

    async def test_single_graph_response_reports_dashboard_wide_total(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A single-graph request reports the dashboard total, not the graph total."""
        seeded = {"A": 4, "B": 7}
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows_per_graph=seeded
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(dashboard_id),
                "graph_id": str(graph_ids["A"]),
            },
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        graph = body["graphs"][0]
        # The graph entry carries the per-graph count ...
        assert graph["total_rows"] == seeded["A"]
        # ... while the top-level field carries the dashboard-wide count.
        assert body["total_rows"] == sum(seeded.values())

    async def test_dashboard_and_single_graph_agree_on_the_top_level_field(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Both response shapes mean the same thing by the top-level field."""
        seeded = {"A": 4, "B": 7}
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows_per_graph=seeded
        )

        dashboard_body = (
            await authenticated_client.get(
                "/data/aggregated",
                params={"dashboard_id": str(dashboard_id)},
            )
        ).json()
        single_body = (
            await authenticated_client.get(
                "/data/aggregated",
                params={
                    "dashboard_id": str(dashboard_id),
                    "graph_id": str(graph_ids["B"]),
                },
            )
        ).json()

        assert dashboard_body["total_rows"] == sum(seeded.values())
        assert single_body["total_rows"] == dashboard_body["total_rows"]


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
    ds = DashboardService(DashboardRepository(), AccessRepository())
    dashboard = await ds.create_dashboard(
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

    @pytest.mark.parametrize("chart_count", [1, 25, 50])
    async def test_all_graphs_aggregate_statements_are_fixed(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
        chart_count: int,
    ) -> None:
        """Two aggregate statements at 1, 25 and the configured maximum charts.

        The pre-fix shape was ``2N + 1`` statements touching ``aggregated_data``
        (and ``4 + 3N`` whole-request) -- 51 / 79 at 25 charts. The page
        statement has no ``LIMIT`` at all; the only ``LIMIT`` is the bounded
        metadata read at ``ceiling + 1``.
        """
        with _data_caps(max_graphs_per_dashboard=50):
            dashboard_id, _graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={f"G{i}": 1 for i in range(chart_count)},
            )
            connection = (await async_db_session.connection()).sync_connection
            with _SqlRecorder(connection) as recorder:
                response = await authenticated_client.get(
                    "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
                )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert len(body["graphs"]) == chart_count
        assert sum(len(entry["data"]) for entry in body["graphs"]) == chart_count

        aggregate_statements = recorder.matching("from aggregated_data")
        assert len(aggregate_statements) == 2, recorder.statements
        metadata_reads = recorder.matching("order by graphs.id")
        assert len(metadata_reads) == 1, recorder.statements
        # The metadata read is bounded at ceiling + 1, so a drifted dashboard is
        # refused without materialising its chart rows.
        assert 51 in metadata_reads[0][1], metadata_reads[0]
        page_statements = recorder.matching("row_number")
        assert len(page_statements) == 1, recorder.statements
        assert " limit " not in f" {page_statements[0][0].lower()} ", page_statements[
            0
        ][0]
        # The window is computed once and materialised (PostgreSQL
        # ``AS MATERIALIZED``); the row bound stays ``row_number <= allocation``.
        assert "as materialized" in page_statements[0][0].lower(), page_statements[0][0]


class TestBudgetArithmetic:
    """D1/D2: allocation, clamping and truthful entries at a spent budget."""

    async def test_spent_budget_keeps_every_chart_entry(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The first three charts get one row; the rest keep true empty entries."""
        with _data_caps(max_rows_per_graph=1, max_rows_total=3):
            dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={f"G{i}": 5 for i in range(6)},
            )
            response = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert [entry["graph_id"] for entry in body["graphs"]] == [
            str(graph_id) for graph_id in _ordered_ids(graph_ids)
        ]
        for entry in body["graphs"][:3]:
            assert entry["returned_rows"] == 1
            assert len(entry["data"]) == 1
            assert entry["total_rows"] == 5
            assert entry["rows_truncated"] is True
        for entry in body["graphs"][3:]:
            assert entry["returned_rows"] == 0
            assert entry["data"] == []
            assert entry["metrics"] == []
            assert entry["dimensions"] == []
            assert entry["total_rows"] == 5
            assert entry["rows_truncated"] is True
        assert body["total_rows"] == 30
        assert body["truncated"] is True

    async def test_zero_budget_keeps_every_entry_and_truncation(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """``max_rows_total = 0``: every entry present, empty and truthful."""
        with _data_caps(max_rows_total=0):
            dashboard_id, _graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={"A": 4, "B": 2},
            )
            connection = (await async_db_session.connection()).sync_connection
            with _SqlRecorder(connection) as recorder:
                response = await authenticated_client.get(
                    "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
                )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert len(body["graphs"]) == 2
        for entry in body["graphs"]:
            assert entry["data"] == []
            assert entry["returned_rows"] == 0
            assert entry["total_rows"] > 0
            assert entry["rows_truncated"] is True
        page_statements = recorder.matching("row_number")
        assert len(page_statements) == 1
        assert " limit " not in f" {page_statements[0][0].lower()} "
        assert "limit 0" not in page_statements[0][0].lower()

    async def test_per_graph_zero_with_positive_budget(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """``max_rows_per_graph = 0`` with a positive total still serves entries."""
        with _data_caps(max_rows_per_graph=0, max_rows_total=100):
            dashboard_id, _graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={"A": 3, "B": 2},
            )
            response = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        totals = sorted(entry["total_rows"] for entry in body["graphs"])
        assert totals == [2, 3]
        for entry in body["graphs"]:
            assert entry["data"] == []
            assert entry["returned_rows"] == 0
            assert entry["rows_truncated"] is True

    async def test_allocation_follows_graph_id_order_not_creation_order(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The budget lands on the lowest graph ids, deterministically."""
        with _data_caps(max_rows_per_graph=1, max_rows_total=2):
            dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={f"G{i}": 2 for i in range(4)},
            )
            first = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )
            second = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )

        ordered = _ordered_ids(graph_ids)
        expected = {
            str(graph_id): (1 if index < 2 else 0)
            for index, graph_id in enumerate(ordered)
        }
        for response in (first, second):
            assert response.status_code == status.HTTP_200_OK
            body = response.json()
            returned = {
                entry["graph_id"]: entry["returned_rows"] for entry in body["graphs"]
            }
            assert returned == expected
        assert first.json()["graphs"] == second.json()["graphs"]

    async def test_cumulative_consumption_uses_returned_rows_not_caps(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A large per-chart cap does not reserve budget a chart does not use."""
        with _data_caps(max_rows_per_graph=10, max_rows_total=5):
            dashboard_id, _graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={f"G{i}": 1 for i in range(6)},
            )
            response = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        returned = [entry["returned_rows"] for entry in body["graphs"]]
        assert returned == [1, 1, 1, 1, 1, 0]
        assert body["graphs"][-1]["total_rows"] == 1
        assert body["graphs"][-1]["rows_truncated"] is True

    async def test_single_chart_read_is_bounded_by_the_dashboard_budget(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """``?graph_id=`` honours ``max_rows_total``, not only the per-chart cap.

        The single-chart branch is the documented recovery read, but it is still
        one chart drawn from the same dashboard budget. With the global budget
        below the per-chart cap, naming the chart must return the budget (3),
        never the per-chart cap (10) -- the pre-batch ``min(per_graph, total)``
        arithmetic. The all-graphs read is the unchanged control.
        """
        with _data_caps(max_rows_per_graph=10, max_rows_total=3):
            dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={"Solo": 8},
            )
            single = await authenticated_client.get(
                "/data/aggregated",
                params={
                    "dashboard_id": str(dashboard_id),
                    "graph_id": str(graph_ids["Solo"]),
                },
            )
            all_graphs = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )

        assert single.status_code == status.HTTP_200_OK
        single_body = single.json()
        assert single_body["truncated"] is True
        single_graph = single_body["graphs"][0]
        assert single_graph["returned_rows"] == 3
        assert len(single_graph["data"]) == 3
        # The true filtered total is reported, so the truncation is visible.
        assert single_graph["total_rows"] == 8
        assert single_graph["rows_truncated"] is True

        # Control: the all-graphs path is bounded by the same budget as before.
        assert all_graphs.status_code == status.HTTP_200_OK
        all_body = all_graphs.json()
        all_graph_entry = all_body["graphs"][0]
        assert all_graph_entry["returned_rows"] == 3
        assert all_graph_entry["total_rows"] == 8
        assert all_graph_entry["rows_truncated"] is True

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

    async def test_filtered_and_unfiltered_totals_stay_independent(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Per-chart totals are filtered; the dashboard total is not."""
        with _data_caps(max_rows_per_graph=5, max_rows_total=100):
            dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={"A": 0, "B": 0},
            )
            await _write_rows(
                async_db_session,
                dashboard_id,
                [
                    {
                        "graph_id": graph_ids["A"],
                        "dims": {"category": "x"},
                        "metrics": {"revenue": 1},
                    },
                    {
                        "graph_id": graph_ids["A"],
                        "dims": {"category": "y"},
                        "metrics": {"revenue": 2},
                    },
                    {
                        "graph_id": graph_ids["A"],
                        "dims": {"category": "z"},
                        "metrics": {"revenue": 3},
                    },
                    {
                        "graph_id": graph_ids["B"],
                        "dims": {"category": "y"},
                        "metrics": {"revenue": 4},
                    },
                ],
            )
            response = await authenticated_client.get(
                "/data/aggregated",
                params={
                    "dashboard_id": str(dashboard_id),
                    "filters": '{"category": "x"}',
                },
            )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        by_id = {entry["graph_id"]: entry for entry in body["graphs"]}
        assert by_id[str(graph_ids["A"])]["total_rows"] == 1
        assert by_id[str(graph_ids["A"])]["returned_rows"] == 1
        assert by_id[str(graph_ids["A"])]["rows_truncated"] is False
        assert by_id[str(graph_ids["B"])]["total_rows"] == 0
        assert by_id[str(graph_ids["B"])]["data"] == []
        assert by_id[str(graph_ids["B"])]["rows_truncated"] is False
        # Dashboard-wide total keeps its unfiltered, independent meaning.
        assert body["total_rows"] == 4

    async def test_no_result_chart_still_appears(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A chart with no stored rows keeps its entry and reports zero."""
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={"Empty": 0, "Filled": 2},
        )
        response = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )
        assert response.status_code == status.HTTP_200_OK
        by_id = {entry["graph_id"]: entry for entry in response.json()["graphs"]}
        empty = by_id[str(graph_ids["Empty"])]
        assert empty["total_rows"] == 0
        assert empty["returned_rows"] == 0
        assert empty["data"] == []
        assert empty["rows_truncated"] is False

    async def test_counts_and_rows_agree_at_the_boundary(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """One chart exactly at its allocation, one above it, in one request."""
        with _data_caps(max_rows_per_graph=2, max_rows_total=100):
            dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
                async_db_session,
                test_user["id"],
                rows_per_graph={"AtCap": 2, "OverCap": 4},
            )
            response = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )

        assert response.status_code == status.HTTP_200_OK
        by_id = {entry["graph_id"]: entry for entry in response.json()["graphs"]}
        at_cap = by_id[str(graph_ids["AtCap"])]
        assert at_cap["returned_rows"] == at_cap["total_rows"] == 2
        assert at_cap["rows_truncated"] is False
        over_cap = by_id[str(graph_ids["OverCap"])]
        assert over_cap["returned_rows"] == 2
        assert over_cap["total_rows"] == 4
        assert over_cap["rows_truncated"] is True

    async def test_orphan_aggregate_row_is_ignored(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A stored row for no dashboard chart creates no entry and shifts none.

        ``aggregated_data.graph_id`` has a foreign key to ``graphs``, so a true
        orphan is a row whose ``dashboard_id`` names this dashboard while its
        graph belongs to another one -- an externally inconsistent write. The
        page statement groups it under the dashboard but joins no graph row, so
        it is invisible to the entries.
        """
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={"A": 2, "B": 3},
        )
        foreign_dashboard = await _create_dashboard(async_db_session, test_user["id"])
        foreign_graphs = await _create_graphs_directly(
            async_db_session, foreign_dashboard, 1
        )
        async_db_session.add(
            AggregatedData(
                dashboard_id=dashboard_id,
                graph_id=foreign_graphs[0],
                dims={"category": "orphan"},
                metrics={"revenue": 99},
            )
        )
        await async_db_session.commit()

        response = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert [entry["graph_id"] for entry in body["graphs"]] == [
            str(graph_id) for graph_id in _ordered_ids(graph_ids)
        ]
        by_id = {entry["graph_id"]: entry for entry in body["graphs"]}
        assert by_id[str(graph_ids["A"])]["total_rows"] == 2
        assert by_id[str(graph_ids["B"])]["total_rows"] == 3
        # The top-level total stays the dashboard's true stored row count, which
        # includes the orphan row; the orphan itself is invisible to the entries.
        assert body["total_rows"] == 6

    async def test_served_numeric_fidelity(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Served values keep their JSON numeric types, never ``Decimal``/``str``."""
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={"Numeric": 0},
        )
        await _write_rows(
            async_db_session,
            dashboard_id,
            [
                {
                    "graph_id": graph_ids["Numeric"],
                    "dims": {"category": "x"},
                    "metrics": {"count_value": 7, "ratio_value": 1.5},
                }
            ],
        )
        response = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )
        assert response.status_code == status.HTTP_200_OK
        row = response.json()["graphs"][0]["data"][0]
        assert isinstance(row["count_value"], int)
        assert not isinstance(row["count_value"], bool)
        assert isinstance(row["ratio_value"], float)
        assert not isinstance(row["count_value"], str)
        assert not isinstance(row["ratio_value"], str)

    async def test_metrics_and_dimensions_first_seen_order_with_late_key(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A key introduced by a later row joins the list in first-seen order."""
        dashboard_id, graph_ids = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows_per_graph={"Late": 0},
        )
        await _write_rows(
            async_db_session,
            dashboard_id,
            [
                {
                    "graph_id": graph_ids["Late"],
                    "dims": {"category": "cat-0"},
                    "metrics": {"revenue": 1},
                },
                {
                    "graph_id": graph_ids["Late"],
                    "dims": {"category": "cat-1", "segment": "seg-1"},
                    "metrics": {"revenue": 2, "profit": 3},
                },
            ],
        )
        response = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )
        assert response.status_code == status.HTTP_200_OK
        chart = response.json()["graphs"][0]
        assert chart["metrics"] == ["revenue", "profit"]
        assert chart["dimensions"] == ["category", "segment"]


class TestChartCeilingCreation:
    """D8: the chart ceiling refuses creation on both routes and in packages."""

    @pytest.mark.parametrize(
        "path_template", ["/graphs/", "/dashboards/{dashboard_id}/graphs"]
    )
    async def test_creation_at_the_ceiling_refuses_the_next_graph(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
        path_template: str,
    ) -> None:
        """Exactly ``cap`` creations succeed; ``cap + 1`` answers 409 and writes none."""
        with _data_caps(max_graphs_per_dashboard=2):
            dashboard_id = await _create_dashboard(async_db_session, test_user["id"])
            path = path_template.format(dashboard_id=dashboard_id)
            for index in range(2):
                created = await authenticated_client.post(
                    path,
                    json={
                        "dashboard_id": str(dashboard_id),
                        "name": f"ceiling-{index}",
                        "type": "bar",
                        "config": {},
                        "dimensions": ["category"],
                        "metrics": ["revenue"],
                    },
                )
                assert created.status_code == status.HTTP_201_CREATED, created.text
            refused = await authenticated_client.post(
                path,
                json={
                    "dashboard_id": str(dashboard_id),
                    "name": "ceiling-overflow",
                    "type": "bar",
                    "config": {},
                    "dimensions": ["category"],
                    "metrics": ["revenue"],
                },
            )

        assert refused.status_code == status.HTTP_409_CONFLICT
        assert refused.headers["content-type"].startswith("application/problem+json")
        problem = refused.json()
        assert problem["code"] == ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED.value
        assert problem["details"]["ceiling"] == 2
        assert await _graph_row_count(async_db_session, dashboard_id) == 2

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

    async def test_drifted_dashboard_read_raises_chart_limit_drift(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
    ) -> None:
        """Refused before the page statement, with the exact body contract."""
        with _data_caps(max_graphs_per_dashboard=2):
            dashboard_id, graph_ids = await _create_drifted_dashboard(
                async_db_session, test_user["id"], 2
            )
            connection = (await async_db_session.connection()).sync_connection
            with _SqlRecorder(connection) as recorder:
                refused = await authenticated_client.get(
                    "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
                )
            # The single-chart recovery path is never ceiling-checked.
            recovered = await authenticated_client.get(
                "/data/aggregated",
                params={
                    "dashboard_id": str(dashboard_id),
                    "graph_id": str(graph_ids[0]),
                },
            )
            # Graph management stays usable.
            managed = await authenticated_client.get(f"/graphs/{graph_ids[0]}")

        assert refused.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert refused.headers["content-type"].startswith("application/problem+json")
        problem = refused.json()
        assert problem["code"] == ErrorCode.DASHBOARD_CHART_LIMIT_DRIFT.value
        assert problem["status"] == 500
        assert problem["details"]["observed_at_least"] == 3
        assert problem["details"]["ceiling"] == 2
        assert problem["details"]["recovery"]
        assert "graphs" not in problem["details"]
        # The drift refusal happens before the page statement.
        assert len(recorder.matching("from aggregated_data")) == 0, recorder.statements

        assert recovered.status_code == status.HTTP_200_OK
        assert recovered.json()["graphs"][0]["graph_id"] == str(graph_ids[0])
        assert managed.status_code == status.HTTP_200_OK

    async def test_ceiling_check_bounds_the_metadata_read_and_boundary(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
    ) -> None:
        """At exactly ``ceiling`` charts the read succeeds; one more refuses."""
        with _data_caps(max_graphs_per_dashboard=2):
            at_ceiling = await _create_dashboard(async_db_session, test_user["id"])
            await _create_graphs_directly(async_db_session, at_ceiling, 2)
            connection = (await async_db_session.connection()).sync_connection
            with _SqlRecorder(connection) as recorder:
                allowed = await authenticated_client.get(
                    "/data/aggregated", params={"dashboard_id": str(at_ceiling)}
                )
            metadata_reads = recorder.matching("order by graphs.id")
            assert len(metadata_reads) == 1, recorder.statements
            assert 3 in metadata_reads[0][1], metadata_reads[0]

            over_ceiling, _ = await _create_drifted_dashboard(
                async_db_session, test_user["id"], 2
            )
            refused = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(over_ceiling)}
            )

        assert allowed.status_code == status.HTTP_200_OK
        assert refused.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert refused.json()["code"] == ErrorCode.DASHBOARD_CHART_LIMIT_DRIFT.value


class TestRefusalOrdering:
    """Access, filters and ownership answer before the drift ceiling refusal."""

    async def test_drift_is_refused_after_access_filter_and_ownership(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
    ) -> None:
        with _data_caps(max_graphs_per_dashboard=2):
            drifted, _ = await _create_drifted_dashboard(
                async_db_session, test_user["id"], 2
            )
            foreign_dashboard = await _create_dashboard(
                async_db_session, test_user["id"]
            )
            foreign_graphs = await _create_graphs_directly(
                async_db_session, foreign_dashboard, 1
            )
            connection = (await async_db_session.connection()).sync_connection
            with _SqlRecorder(connection) as recorder:
                foreign = await authenticated_client.get(
                    "/data/aggregated",
                    params={
                        "dashboard_id": str(drifted),
                        "graph_id": str(foreign_graphs[0]),
                    },
                )
                invalid = await authenticated_client.get(
                    "/data/aggregated",
                    params={"dashboard_id": str(drifted), "filters": "not-json"},
                )

        assert foreign.status_code == status.HTTP_404_NOT_FOUND
        assert foreign.json()["code"] == "GRAPH_NOT_FOUND"
        assert invalid.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert len(recorder.matching("from aggregated_data")) == 0, recorder.statements

    def test_graph_update_cannot_reassign_a_dashboard(self) -> None:
        """No reassignment path exists: ``GraphUpdate`` forbids ``dashboard_id``."""
        with pytest.raises(ValueError):
            GraphUpdate.model_validate({"dashboard_id": str(uuid4())})
