"""PRF-3: the aggregate read must not materialise what the response discards.

The defect: ``AggregatedData.dashboard`` and ``AggregatedData.graph`` are
``lazy="selectin"``, so reading a dashboard's aggregates cascades into
``Dashboard``'s nine ``selectin`` relationships, and the repository returns ORM
entities whose relationships are eagerly loaded even though the response
serialises only ``graph_id``, ``type``, ``name``, ``config`` and the JSONB
payload. The read path issued 17 SQL statements at 12,500 and 50,000 rows --
structural, not per-row -- and 14 of those 17 came from the ``Dashboard``
cascade.

The fix de-emphasises those relationships **scoped to the aggregate read query**
(SQLAlchemy loader options), leaving the model-level ``lazy`` defaults untouched
for the config/admin read paths, and stops the service building the discarded
per-row intermediate. The endpoint's JSON output is unchanged.

Statement count
---------------
``TestAggregateReadStatementCount`` pins an engine-level tripwire. The ceiling
is the statement count measured **after** the fix, not a vague "fewer than
before". Before the fix the read issued 17 statements; after the fix it issues
the ceiling named in that test's docstring.
"""

import re
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select, update

from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.models.enums import DashboardPermission
from mkobi.models.graph import GraphCreate, GraphRead, GraphUpdate
from mkobi.services.dashboard_service import DashboardService
from mkobi.services.graph_service import GraphService
from mkobi.utils.exceptions import AppException


async def _setup_dashboard_with_aggregates(
    async_db_session,
    owner_id: UUID,
    *,
    rows: int,
    metric_keys: tuple[str, ...] = ("revenue",),
) -> tuple[UUID, UUID]:
    """Create a dashboard, one graph and ``rows`` aggregated records.

    Returns the dashboard id and graph id. Enough relationships exist on the
    dashboard (layout, accesses, processing config, logs, filter values, ...)
    that the nine ``selectin`` queries are all exercised by a read.

    ``metric_keys`` names the metric keys stored on every row and declared on
    the graph. The default reproduces the previous single-metric output exactly.
    """
    ds = DashboardService(DashboardRepository(), AccessRepository())
    dashboard = await ds.create_dashboard(
        name=f"agg-read-path-{uuid4().hex[:8]}",
        config={"graph_types": ["bar"]},
        owner_id=owner_id,
        db=async_db_session,
    )

    graph = await GraphService(GraphRepository()).create(
        GraphCreate(
            name="Aggregate Read Graph",
            type="bar",
            dashboard_id=dashboard.id,
            config={"title": "Revenue"},
            dimensions=["category"],
            metrics=list(metric_keys),
        ),
        db=async_db_session,
    )

    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=owner_id,
        dashboard_id=dashboard.id,
        permission=DashboardPermission.VIEW,
    )
    await async_db_session.commit()

    storage = StorageManager(db=async_db_session)
    aggregates = [
        {
            "graph_id": graph.id,
            "dims": {"category": f"cat-{i}"},
            "metrics": {key: 100 + i for key in metric_keys},
        }
        for i in range(rows)
    ]
    await storage.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=aggregates,
        clear_old=True,
    )
    await async_db_session.commit()

    return dashboard.id, graph.id


async def _setup_dashboard_with_declared_filter(
    async_db_session,
    owner_id: UUID,
    *,
    filters: list[dict[str, object]],
    rows: int = 3,
    row_dims: dict[str, Any] | None = None,
) -> tuple[UUID, UUID]:
    """Create a dashboard declaring ``filters``, one graph and ``rows`` aggregates.

    ``row_dims`` is merged into every stored row's ``category`` value, so a test
    can store rows that do not carry a declared field at all (the
    dimension-absent state) or carry it with a concrete value. Stored rows are
    written through the canonical store, exactly like the worker's write.
    """
    ds = DashboardService(DashboardRepository(), AccessRepository())
    dashboard = await ds.create_dashboard(
        name=f"readiness-budget-{uuid4().hex[:8]}",
        config={"graph_types": ["bar"], "filters": filters},
        owner_id=owner_id,
        db=async_db_session,
    )

    graph = await GraphService(GraphRepository()).create(
        GraphCreate(
            name="Readiness Graph",
            type="bar",
            dashboard_id=dashboard.id,
            config={"title": "Readiness"},
            dimensions=["category"],
            metrics=["revenue"],
        ),
        db=async_db_session,
    )

    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=owner_id,
        dashboard_id=dashboard.id,
        permission=DashboardPermission.VIEW,
    )
    await async_db_session.commit()

    storage = StorageManager(db=async_db_session)
    aggregates = [
        {
            "graph_id": graph.id,
            "dims": {"category": f"cat-{i}", **(row_dims or {})},
            "metrics": {"revenue": 10 + i},
        }
        for i in range(rows)
    ]
    await storage.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=aggregates,
        clear_old=True,
    )
    await async_db_session.commit()

    return dashboard.id, graph.id


async def _setup_dashboard_with_two_layout_graphs(
    async_db_session, owner_id: UUID
) -> tuple[UUID, UUID, UUID]:
    """Create a dashboard with two bar graphs and rows for each.

    Graph A stores a full layout under ``config["layout"]``; graph B stores
    config-level ``xaxis`` / ``yaxis`` and **no** ``layout`` key. The pair pins
    the served layout against the stored column and pins that config-level axis
    keys are not lifted into it.

    Returns ``(dashboard_id, graph_a_id, graph_b_id)``.
    """
    ds = DashboardService(DashboardRepository(), AccessRepository())
    dashboard = await ds.create_dashboard(
        name=f"served-layout-{uuid4().hex[:8]}",
        config={"graph_types": ["bar"]},
        owner_id=owner_id,
        db=async_db_session,
    )

    graph_service = GraphService(GraphRepository())
    graph_a = await graph_service.create(
        GraphCreate(
            name="Layout Graph A",
            type="bar",
            dashboard_id=dashboard.id,
            config={
                "layout": {
                    "title": "Stored Layout",
                    "xaxis": {
                        "title": "Category",
                        "type": "category",
                        "range": [0, 10],
                    },
                    "yaxis": {"title": "Revenue", "type": "linear"},
                    "showlegend": True,
                    "height": 480,
                    "width": 640,
                    "template": "plotly_white",
                },
            },
            dimensions=["category"],
            metrics=["revenue"],
        ),
        db=async_db_session,
    )
    graph_b = await graph_service.create(
        GraphCreate(
            name="Config Axis Graph B",
            type="bar",
            dashboard_id=dashboard.id,
            config={
                "xaxis": {"title": "Config X", "type": "category"},
                "yaxis": {"title": "Config Y", "type": "linear"},
            },
            dimensions=["category"],
            metrics=["revenue"],
        ),
        db=async_db_session,
    )

    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=owner_id,
        dashboard_id=dashboard.id,
        permission=DashboardPermission.VIEW,
    )
    await async_db_session.commit()

    storage = StorageManager(db=async_db_session)
    aggregates = [
        {
            "graph_id": graph.id,
            "dims": {"category": f"cat-{i}"},
            "metrics": {"revenue": 100 + i},
        }
        for graph in (graph_a, graph_b)
        for i in range(2)
    ]
    await storage.save_aggregates(
        dashboard_id=dashboard.id,
        aggregates=aggregates,
        clear_old=True,
    )
    await async_db_session.commit()

    return dashboard.id, graph_a.id, graph_b.id


async def _setup_dashboard_with_layout_precedence_graphs(
    async_db_session, owner_id: UUID
) -> tuple[UUID, dict[str, UUID]]:
    """Create a dashboard with one graph per layout-precedence case.

    Each graph stores a distinct ``config`` so the served ``layout`` can be
    asserted against the documented precedence rule. No aggregate rows are
    stored: the projection in ``_chart_layout`` does not depend on them.

    Returns ``(dashboard_id, graph_ids)`` keyed by case name.
    """
    ds = DashboardService(DashboardRepository(), AccessRepository())
    dashboard = await ds.create_dashboard(
        name=f"layout-precedence-{uuid4().hex[:8]}",
        config={"graph_types": ["bar"]},
        owner_id=owner_id,
        db=async_db_session,
    )

    graph_service = GraphService(GraphRepository())
    configs: dict[str, dict[str, object]] = {
        # Both nested members win over the top-level twins, including a false
        # nested showlegend.
        "nested_wins": {
            "title": "Top-level title",
            "showlegend": True,
            "layout": {"title": "Nested title", "showlegend": False},
        },
        # An explicit empty nested title is a value and wins over the fallback.
        "nested_empty_title": {
            "title": "Top-level title",
            "layout": {"title": ""},
        },
        # A config-level axis key is never lifted; the nested axis is served and
        # its reserved ``label`` does not displace the active ``title``.
        "reserved_label": {
            "layout": {
                "title": "Active title",
                "xaxis": {"title": "Active x", "label": "Reserved label"},
            },
        },
        # No nested layout at all: both top-level fallbacks are lifted.
        "layout_free_fallback": {
            "title": "Fallback title",
            "showlegend": False,
        },
        # A partial nested layout keeps its members and receives only the
        # absent fallbacks.
        "partial_nested_fallback": {
            "title": "Fallback title",
            "showlegend": True,
            "layout": {"height": 300},
        },
    }

    graph_ids: dict[str, UUID] = {}
    for case, config in configs.items():
        graph = await graph_service.create(
            GraphCreate(
                name=f"layout-{case}-{uuid4().hex[:8]}",
                type="bar",
                dashboard_id=dashboard.id,
                config=config,
                dimensions=["category"],
                metrics=["revenue"],
            ),
            db=async_db_session,
        )
        graph_ids[case] = graph.id

    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=owner_id,
        dashboard_id=dashboard.id,
        permission=DashboardPermission.VIEW,
    )
    await async_db_session.commit()

    return dashboard.id, graph_ids


# Graph A's stored layout, written out by hand rather than derived from
# ``ChartLayoutConfig.__annotations__`` or a source constant. The literal is the
# pin: a derivation would drift silently with the source it guards.
SERVED_LAYOUT_A: dict[str, object] = {
    "title": "Stored Layout",
    "xaxis": {"title": "Category", "type": "category", "range": [0, 10]},
    "yaxis": {"title": "Revenue", "type": "linear"},
    "showlegend": True,
    "height": 480,
    "width": 640,
    "template": "plotly_white",
}


class _StatementCounter:
    """Connection-level ``before_cursor_execute`` listener recording statements.

    Bound to one connection, so it sees only that connection's statements. The
    joint metadata suite binds it to each repository read's session connection;
    the identity-gate case binds it to the auth gate's own short-lived session
    connection, never to the request session (which cannot observe that read).
    Nothing from unrelated sessions or from a whole HTTP request's access-control
    queries is captured.
    """

    def __init__(self, sync_connection) -> None:
        self._connection = sync_connection
        self.statements: list[str] = []

    def __enter__(self):
        from sqlalchemy import event

        @event.listens_for(self._connection, "before_cursor_execute")
        def _record(conn, cursor, statement, parameters, context, executemany):
            self.statements.append(statement)

        self._remove = lambda: event.remove(
            self._connection, "before_cursor_execute", _record
        )
        return self

    def __exit__(self, exc_type, exc, tb):
        self._remove()
        return False

    def count_matching(self, needle: str) -> int:
        """Statements whose text contains ``needle`` (case-insensitive)."""
        lowered = needle.lower()
        return sum(1 for s in self.statements if lowered in s.lower())


def _normalize(statement: str) -> str:
    """Collapse whitespace so a SQL shape can be compared as one line."""
    return " ".join(statement.split())


def _select_list(statement: str) -> list[str]:
    """The projected expressions of a ``SELECT a, b FROM ...`` statement."""
    head = statement.split(" FROM ", 1)[0]
    return [column.strip() for column in head.removeprefix("SELECT ").split(",")]


def _assert_compatibility_projection(statement: str) -> None:
    """The guard reads only ``dashboards.config``, by primary key.

    Asserted structurally -- table, projected column set, and an id predicate --
    so a dialect or bind-cast rendering change does not turn this into a red
    gate, while any relationship column or extra table still fails.
    """
    assert statement.startswith("SELECT "), statement
    assert " FROM dashboards" in statement, statement
    assert _select_list(statement) == ["dashboards.config"], statement
    assert "dashboards.id =" in statement, statement
    # No join, no other table: the projection cannot have loaded a relationship.
    for other in (" JOIN ", "dashboard_access", "graphs", "users", "processing_logs"):
        assert other not in statement, statement


def _assert_aggregate_select(statement: str) -> None:
    """The intended single-graph aggregate read, bounded and ordered.

    Asserts the projected column set, both predicates by column, and the stable
    order -- not the literal bind placeholders.
    """
    assert statement.startswith("SELECT "), statement
    assert " FROM aggregated_data " in statement, statement
    assert _select_list(statement) == [
        "aggregated_data.id",
        "aggregated_data.dashboard_id",
        "aggregated_data.graph_id",
        "aggregated_data.dims",
        "aggregated_data.metrics",
    ], statement
    assert "aggregated_data.graph_id =" in statement, statement
    assert "aggregated_data.dashboard_id =" in statement, statement
    assert "ORDER BY aggregated_data.id" in statement, statement
    assert _tables_read(statement) == {"aggregated_data"}, statement


def _tables_read(statement: str) -> set[str]:
    """Every table name a statement reads from, ignoring aliases."""
    return {
        name.lower()
        for name in re.findall(r"\bFROM\s+([A-Za-z_][A-Za-z0-9_]*)", statement)
    }


def _assert_binding_projection(statement: str) -> None:
    """The one deliberate binding select behind the effective-filter projection.

    Asserted structurally -- projected column set, tables read, dashboard scope
    and stable order -- so a dialect rendering change does not turn this into a
    red gate while an entity load or an extra table still fails.
    """
    assert statement.startswith("SELECT "), statement
    assert _select_list(statement) == [
        "filters.id",
        "filters.name",
        "filters.type",
        "filters.config",
    ], statement
    assert _tables_read(statement) == {"filters"}, statement
    assert "dashboard_filters.dashboard_id = " in statement, statement
    assert "ORDER BY filters.name, filters.id" in statement, statement
    assert "aggregated_data" not in statement, statement


def _assert_vocabulary_probe(statement: str) -> None:
    """The readiness rule's first arm: one grouped seek for the whole request.

    ``SELECT DISTINCT dashboard_filter_values.filter_name FROM
    dashboard_filter_values WHERE dashboard_id = ... AND filter_name IN (...)``
    reads only the ``(dashboard_id, filter_name)`` prefix that
    ``idx_dashboard_filter_values_lookup`` serves. No option value and no count is
    selected, so the probe cannot materialise the vocabulary it is only testing
    for, and one statement answers every submitted field: the cost is flat in the
    number of controls.
    """
    assert statement.startswith("SELECT "), statement
    assert _select_list(statement) == [
        "DISTINCT dashboard_filter_values.filter_name"
    ], statement
    assert _tables_read(statement) == {"dashboard_filter_values"}, statement
    assert "dashboard_id = " in statement, statement
    assert "filter_name IN " in statement, statement
    assert "LIMIT " not in statement, statement


def _assert_dimension_presence_probe(statement: str) -> None:
    """The readiness rule's degraded arm: one statement, three existence answers.

    ``has_rows`` is dashboard-scoped; ``key_present`` and ``legacy_key_present``
    are jsonb key tests (``dims ? :key``, bind-typed as text) that the existing
    ``idx_aggregated_data_dims_gin`` index serves.
    """
    assert statement.startswith("SELECT "), statement
    assert "aggregated_data" in statement, statement
    assert "has_rows" in statement, statement
    assert "key_present" in statement, statement
    assert "legacy_key_present" in statement, statement
    assert "dashboard_id = " in statement, statement
    assert "dims ? " in statement, statement
    assert "dashboard_filter_values" not in statement, statement


class TestAggregateReadStatementCount:
    """The read path must not fire the dashboard's nine selectin queries.

    The count is taken on the session's own connection around the service read
    directly, not the whole HTTP request: the endpoint's dashboard access-control
    check queries ``dashboard_access`` on its own, and counting that would
    conflate the permission path with the ORM cascade this phase removes.
    """

    async def test_read_does_not_cascade_into_dashboard_relationships(
        self, async_db_session, test_user: dict
    ) -> None:
        """The service aggregate read issues exactly the guard projection and the read.

        Measured after the fix: **2** statements -- the guard's single-column
        ``dashboards.config`` projection plus one ``aggregated_data`` select
        projecting only the five columns the response consumes, with
        ``ORDER BY aggregated_data.id`` preserved. Before the fix the same read
        issued **14**: the entity load plus its ``selectin`` cascades (accesses
        twice, filter values, processing logs, graphs, filters, processing
        config, users, registration requests). Both statements are asserted by
        shape and the total is pinned, so any re-introduced relationship fails.
        """
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService

        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=5
        )

        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )

        sync_connection = await async_db_session.connection()
        with _StatementCounter(sync_connection.sync_connection) as counter:
            result = await service.get_aggregated_data(
                dashboard_id=dashboard_id, graph_id=graph_id, db=async_db_session
            )

        assert len(result) == 5

        statements = [_normalize(s) for s in counter.statements]
        assert len(statements) == 2, (
            f"aggregate read issued unintended statements: {statements}"
        )
        _assert_compatibility_projection(statements[0])
        _assert_aggregate_select(statements[1])

        # The nine dashboard relationships (accesses, users, layout, graphs,
        # aggregated_data, filters, processing_config, processing_logs,
        # filter_values) are each a selectin query against their own table. A
        # fixed relationship whose table select disappears proves the cascade is
        # gone.
        for table in (
            "dashboard_access",
            "dashboard_filters",
            "processing_config",
            "processing_logs",
            "dashboard_filter_values",
            "users",
            "registration_requests",
        ):
            assert counter.count_matching(f"FROM {table}") == 0, (
                f"aggregate read still selects {table} via a Dashboard selectin"
            )
        # No entity load: the only ``FROM dashboards`` statement is the
        # single-column compatibility projection.
        assert counter.count_matching("FROM dashboards ") == 1
        assert counter.count_matching("SELECT dashboards.config") == 1

        # Pinned budget: the projection and the intended read, nothing else.
        # The pre-fix count was 14; a ceiling of 2 admits exactly this pair.
        assert len(counter.statements) <= 2, (
            f"aggregate read issued {len(counter.statements)} statements, target is 2"
        )

    async def test_read_all_graphs_does_not_cascade(
        self, async_db_session, test_user: dict
    ) -> None:
        """The all-graphs read path (per graph) also avoids the cascade."""
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService

        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=3
        )

        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )

        sync_connection = await async_db_session.connection()
        with _StatementCounter(sync_connection.sync_connection) as counter:
            result = await service.get_aggregated_data(
                dashboard_id=dashboard_id, graph_id=graph_id, db=async_db_session
            )

        assert len(result) == 3
        statements = [_normalize(s) for s in counter.statements]
        assert len(statements) == 2, (
            f"aggregate read issued unintended statements: {statements}"
        )
        _assert_compatibility_projection(statements[0])
        _assert_aggregate_select(statements[1])
        for table in (
            "dashboard_access",
            "dashboard_filters",
            "processing_config",
            "processing_logs",
            "dashboard_filter_values",
            "users",
            "registration_requests",
        ):
            assert counter.count_matching(f"FROM {table}") == 0
        assert len(counter.statements) <= 2

    async def test_unfiltered_admissibility_adds_no_readiness_statement(
        self, async_db_session, test_user: dict
    ) -> None:
        """An unfiltered request returns before any readiness work.

        The read budget is the one stored-config projection the backstop already
        issued: no vocabulary seek and no aggregate presence statement, so an
        unfiltered chart's cost is exactly what it was before readiness existed.
        """
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService

        dashboard_id, _graph_id = await _setup_dashboard_with_declared_filter(
            async_db_session,
            test_user["id"],
            filters=[{"field": "region", "type": "select"}],
        )
        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            config = await service.validate_filter_values(
                dashboard_id, None, async_db_session
            )

        assert config is not None
        statements = [_normalize(statement) for statement in counter.statements]
        assert len(statements) == 1, statements
        assert counter.count_matching("from dashboards ") == 1
        assert counter.count_matching("from dashboard_filter_values") == 0
        assert counter.count_matching("from aggregated_data") == 0

    async def test_filtered_admissibility_adds_exactly_one_statement(
        self, async_db_session, test_user: dict
    ) -> None:
        """The normal filtered arm pays one grouped vocabulary statement.

        The published option vocabulary answers readiness, so the degraded
        aggregate statement is never issued: the admission side of the read adds
        exactly one statement, measured as the delta from the unfiltered call.
        """
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService

        dashboard_id, _graph_id = await _setup_dashboard_with_declared_filter(
            async_db_session,
            test_user["id"],
            filters=[{"field": "region", "type": "select"}],
            row_dims={"region": "North"},
        )
        await DashboardFilterValuesRepository().save_filter_values(
            dashboard_id, "region", ["North"], async_db_session
        )
        await async_db_session.flush()

        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )
        connection = (await async_db_session.connection()).sync_connection

        with _StatementCounter(connection) as baseline_counter:
            await service.validate_filter_values(dashboard_id, None, async_db_session)
        baseline = len(baseline_counter.statements)

        with _StatementCounter(connection) as counter:
            config = await service.validate_filter_values(
                dashboard_id, {"region": "North"}, async_db_session
            )

        assert config is not None
        assert len(counter.statements) == baseline + 1, counter.statements
        assert counter.count_matching("from dashboard_filter_values") == 1
        assert counter.count_matching("from aggregated_data") == 0
        _assert_vocabulary_probe(
            _normalize(
                next(
                    s
                    for s in counter.statements
                    if "from dashboard_filter_values" in s.lower()
                )
            )
        )

    async def test_two_filtered_fields_share_one_vocabulary_statement(
        self, async_db_session, test_user: dict
    ) -> None:
        """A two-control request pays one grouped seek, not one seek per control.

        Both fields are submitted by the same request. ``region`` has a published
        option vocabulary; ``category`` has none published, so it is silent and
        must still be answered by its own aggregate presence statement rather than
        inferred from ``region``'s vocabulary. The vocabulary count is pinned at
        **one for the request** -- the budget the single-field pin cannot see --
        so a per-field seek regression fails here, and the presence count is
        pinned at one, so a silent field can never borrow another field's answer.
        """
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService

        dashboard_id, _graph_id = await _setup_dashboard_with_declared_filter(
            async_db_session,
            test_user["id"],
            filters=[
                {"field": "region", "type": "select"},
                {"field": "category", "type": "select"},
            ],
        )
        await DashboardFilterValuesRepository().save_filter_values(
            dashboard_id, "region", ["North"], async_db_session
        )
        await async_db_session.flush()

        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )
        connection = (await async_db_session.connection()).sync_connection

        with _StatementCounter(connection) as baseline_counter:
            await service.validate_filter_values(dashboard_id, None, async_db_session)
        baseline = len(baseline_counter.statements)

        with _StatementCounter(connection) as counter:
            config = await service.validate_filter_values(
                dashboard_id,
                {"region": "North", "category": "cat-0"},
                async_db_session,
            )

        assert config is not None
        # The rows carry ``category``, so the silent field resolves as ready and
        # the request is permitted; only the probe cost is under test here.
        assert counter.count_matching("from dashboard_filter_values") == 1, (
            counter.statements
        )
        assert counter.count_matching("from aggregated_data") == 1, counter.statements
        assert len(counter.statements) == baseline + 2, counter.statements
        _assert_vocabulary_probe(
            _normalize(
                next(
                    s
                    for s in counter.statements
                    if "from dashboard_filter_values" in s.lower()
                )
            )
        )
        _assert_dimension_presence_probe(
            _normalize(
                next(
                    s for s in counter.statements if "from aggregated_data" in s.lower()
                )
            )
        )

    async def test_degraded_admissibility_adds_exactly_two_statements(
        self, async_db_session, test_user: dict
    ) -> None:
        """Silent vocabulary costs one more: the one aggregate presence statement.

        Rows exist and carry ``category`` only, so the declared ``region`` has no
        published vocabulary and no stored key: the degraded arm answers
        ``has_rows``/``key_present`` in one statement and the request is refused
        with the named conflict.
        """
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService
        from mkobi.utils.exceptions import AppException

        dashboard_id, _graph_id = await _setup_dashboard_with_declared_filter(
            async_db_session,
            test_user["id"],
            filters=[{"field": "region", "type": "select"}],
        )
        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )
        connection = (await async_db_session.connection()).sync_connection

        with _StatementCounter(connection) as baseline_counter:
            await service.validate_filter_values(dashboard_id, None, async_db_session)
        baseline = len(baseline_counter.statements)

        with _StatementCounter(connection) as counter:
            with pytest.raises(AppException) as refused:
                await service.validate_filter_values(
                    dashboard_id, {"region": "North"}, async_db_session
                )

        assert refused.value.code.value == "DASHBOARD_FILTER_DIMENSION_UNAVAILABLE"
        assert len(counter.statements) == baseline + 2, counter.statements
        assert counter.count_matching("from dashboard_filter_values") == 1
        assert counter.count_matching("from aggregated_data") == 1
        _assert_dimension_presence_probe(
            _normalize(
                next(
                    s for s in counter.statements if "from aggregated_data" in s.lower()
                )
            )
        )

    async def test_page_statement_count_is_unchanged_by_filters(
        self, async_db_session, test_user: dict
    ) -> None:
        """The aggregate page statement is one statement with and without filters.

        Readiness is enforced *before* the page statement and never inside it, so
        the read budget itself is untouched by the filtered path.
        """
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService

        dashboard_id, _graph_id = await _setup_dashboard_with_declared_filter(
            async_db_session,
            test_user["id"],
            filters=[{"field": "region", "type": "select"}],
            row_dims={"region": "North"},
        )
        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )
        connection = (await async_db_session.connection()).sync_connection

        with _StatementCounter(connection) as unfiltered_counter:
            await service.get_dashboard_aggregated_page(
                dashboard_id,
                async_db_session,
                per_graph_rows=10,
                max_rows_total=100,
                config_already_validated=True,
            )
        with _StatementCounter(connection) as filtered_counter:
            await service.get_dashboard_aggregated_page(
                dashboard_id,
                async_db_session,
                per_graph_rows=10,
                max_rows_total=100,
                filters={"region": "North"},
                config_already_validated=True,
            )

        assert len(unfiltered_counter.statements) == 1, unfiltered_counter.statements
        assert len(filtered_counter.statements) == 1, filtered_counter.statements


class TestSharedConfigProjection:
    """One owner for the scalar config read, pinned at both call paths.

    ``ManagedDashboardGuard.readable`` and ``DataService.dashboard_config`` both
    read ``dashboards.config`` and apply the compatibility rule. Task 198 moved
    that read into ``read_dashboard_config`` so neither site can drift back to an
    entity load while the other stays scalar. The suites that assert each path's
    shape separately cannot notice a *second*, slightly different projection
    being re-introduced at one site; these two cases compare the paths directly.

    A ``NULL`` config and a missing dashboard are the same short-circuit: no
    binding, no refusal, and the caller sees ``None`` (``readable`` returns
    nothing). Both are covered here because neither was pinned anywhere.
    """

    async def test_both_paths_emit_the_same_single_projection(
        self, async_db_session, test_user: dict
    ) -> None:
        """The two call paths issue one byte-identical ``dashboards.config`` select."""
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService
        from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard

        dashboard_id, _graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=0
        )
        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )
        connection = (await async_db_session.connection()).sync_connection

        with _StatementCounter(connection) as guard_counter:
            await ManagedDashboardGuard().readable(dashboard_id, async_db_session)
        with _StatementCounter(connection) as service_counter:
            config = await service.dashboard_config(dashboard_id, async_db_session)

        assert config is not None
        assert config["graph_types"] == ["bar"]
        assert len(guard_counter.statements) == 1, guard_counter.statements
        assert len(service_counter.statements) == 1, service_counter.statements
        _assert_compatibility_projection(_normalize(guard_counter.statements[0]))
        assert guard_counter.statements == service_counter.statements

    async def test_missing_dashboard_and_null_config_agree_on_both_paths(
        self, async_db_session, test_user: dict
    ) -> None:
        """Neither path raises or adds a statement for a missing or ``NULL`` config."""
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService
        from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard

        null_config_id = uuid4()
        missing_id = uuid4()
        async_db_session.add(
            Dashboard(
                id=null_config_id,
                name=f"null-config-{null_config_id.hex[:8]}",
                config=None,
                created_by=test_user["id"],
            )
        )
        await async_db_session.flush()

        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )
        guard = ManagedDashboardGuard()
        connection = (await async_db_session.connection()).sync_connection

        for dashboard_id in (null_config_id, missing_id):
            for call in (guard.readable, service.dashboard_config):
                with _StatementCounter(connection) as counter:
                    returned = await call(dashboard_id, async_db_session)
                assert returned is None
                assert len(counter.statements) == 1, counter.statements
                _assert_compatibility_projection(_normalize(counter.statements[0]))


class TestAggregateResponseShape:
    """The endpoint's output shape is unchanged by the read-path fix."""

    async def test_single_graph_response_has_expected_shape(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The single-graph response keeps its structural shape and payload.

        Structural comparison against the expected keys, not an incidental
        ordering snapshot. This fixture's graph stores ``config={"title":
        "Revenue"}`` with no nested ``layout``, so the top-level ``title`` is
        lifted into the served ``layout`` while the raw ``config`` is unchanged.
        """
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        assert set(body.keys()) == {"graphs", "total_rows", "truncated"}
        assert len(body["graphs"]) == 1
        graph = body["graphs"][0]
        assert set(graph.keys()) == {
            "graph_id",
            "type",
            "name",
            "data",
            "metrics",
            "dimensions",
            "returned_rows",
            "total_rows",
            "rows_truncated",
            "layout",
            "config",
        }
        assert graph["graph_id"] == str(graph_id)
        assert graph["type"] == "bar"
        assert graph["name"] == "Aggregate Read Graph"
        # The served key lists name the row's own shape: measure and axis.
        assert graph["metrics"] == ["revenue"]
        assert graph["dimensions"] == ["category"]
        assert graph["config"] == {"title": "Revenue"}
        # No nested layout: the legacy top-level title is lifted.
        assert graph["layout"] == {"title": "Revenue"}
        # Two stored rows: under both caps, so nothing is truncated.
        assert body["truncated"] is False
        assert body["total_rows"] == 2
        # DP-13-C: the server supplies the returned-row count the client
        # renders; it is not the client's `data.length`.
        assert graph["returned_rows"] == 2
        assert graph["total_rows"] == 2
        assert graph["rows_truncated"] is False

        # Two rows were stored; each row is one data point whose dict is the
        # merge of dims and metrics.
        data_points = graph["data"]
        assert len(data_points) == 2
        categories = sorted(point["category"] for point in data_points)
        assert categories == ["cat-0", "cat-1"]
        for point in data_points:
            assert set(point.keys()) == {"category", "revenue"}


class TestServedRowKeys:
    """R3 / ``CHTB-2``: the response names the served measure and dimension keys.

    ``convertToPlotlyData`` no longer guesses the measure column from
    ``config.metrics?.[0]``. The landed resolver
    (``chartStates.ts``'s ``resolveMeasureColumns``) prefers the served
    ``metrics`` list, then the configured metrics observed on the served rows,
    then ``config.y``, then the observed literal ``y``; before that chain a
    guess that missed every point rendered as ``0`` under correct category
    labels. These tests pin the served ``metrics`` / ``dimensions`` lists --
    read off the stored rows -- as the unambiguous description of the row's own
    shape. The lists are computed in
    ``DataService.get_bounded_aggregated_data`` and passed through at both route
    construction sites; the derivation is never re-run from ``config``.
    """

    async def test_served_measure_name_is_a_key_on_the_served_row(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The served measure name is a key on every served row, not ``revenue_sum``."""
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        served = set(graph["metrics"])
        assert served, "a graph with rows must name its measure"
        assert graph["data"], "the fixture stored rows"
        # Stronger than intersecting one row: the served measure names are a
        # subset of the keys of *every* served row.
        for row in graph["data"]:
            assert served <= set(row), (
                f"served measure names {served} are not keys on row {row}"
            )
        # The stored row is keyed ``revenue`` (not ``revenue_sum``): re-deriving
        # the ``_{metric_agg}`` name from config would serve a name on no row.
        assert graph["metrics"] == ["revenue"]

    async def test_served_dimension_names_are_keys_on_the_served_row(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The symmetric half: served dimension names are keys on every row."""
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["dimensions"] == ["category"]
        served = set(graph["dimensions"])
        assert served
        for row in graph["data"]:
            assert served <= set(row), (
                f"served dimension names {served} are not keys on row {row}"
            )

    async def test_served_names_are_unaffected_by_the_current_metric_agg(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Flipping ``metric_agg`` after the rows were stored does not rename them.

        Precondition: ``metric_agg`` is mutable without re-aggregation --
        ``ProcessingConfigService.upsert`` writes it and returns, reachable from
        ``PUT /processing-configs/{dashboard_id}``. A derivation that re-applied
        the naming rule would then serve ``revenue_mean``, absent from every
        stored row.
        """
        from mkobi.db.repositories.processing_config_repo import (
            ProcessingConfigRepository,
        )
        from mkobi.models.types import ProcessingSettingsModel
        from mkobi.services.processing_config_service import ProcessingConfigService

        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )

        await ProcessingConfigService(ProcessingConfigRepository()).upsert(
            dashboard_id=dashboard_id,
            db=async_db_session,
            settings=ProcessingSettingsModel(),
            metric_agg="mean",
        )
        await async_db_session.commit()

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["metrics"] == ["revenue"]
        assert "revenue_mean" not in graph["metrics"]

    async def test_zero_row_graph_serves_empty_key_lists(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A graph with no stored rows appears with ``[]`` key lists, not absent.

        The endpoint enumerates the ``graphs`` table, so a zero-row graph is
        present with an empty ``data`` list and an honest ``[]`` for both key
        lists -- never ``None`` and never a fabricated name.
        """
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=0
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        body = response.json()

        graphs = {entry["graph_id"]: entry for entry in body["graphs"]}
        assert str(graph_id) in graphs, "the zero-row graph is present, not absent"
        entry = graphs[str(graph_id)]
        assert entry["data"] == []
        assert entry["returned_rows"] == 0
        assert entry["metrics"] == []
        assert entry["dimensions"] == []

    async def test_both_response_branches_serve_the_same_key_lists(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The all-graphs and single-graph branches serve identical key lists.

        A change applied at only one construction site is invisible without
        this: the all-graphs loop and the single-graph branch must agree.
        """
        dashboard_id, graph_a_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )
        _, graph_b_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=3
        )
        graph_b = await GraphRepository().get(id=graph_b_id, db=async_db_session)
        assert graph_b is not None
        graph_b.dashboard_id = dashboard_id
        graph_b.name = "Aggregate Read Graph B"
        await async_db_session.commit()

        all_response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id)},
        )
        assert all_response.status_code == status.HTTP_200_OK
        all_entries = {
            entry["graph_id"]: entry for entry in all_response.json()["graphs"]
        }

        single_a = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_a_id)},
        )
        single_b = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_b_id)},
        )
        assert single_a.status_code == status.HTTP_200_OK
        assert single_b.status_code == status.HTTP_200_OK

        for graph_id, single_response in (
            (graph_a_id, single_a),
            (graph_b_id, single_b),
        ):
            single = single_response.json()["graphs"][0]
            all_entry = all_entries[str(graph_id)]
            assert single["metrics"] == all_entry["metrics"]
            assert single["dimensions"] == all_entry["dimensions"]

    async def test_every_metric_key_of_a_multi_metric_graph_is_served(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Both stored metric keys are served, not only the first.

        Guards against an implementation that serves ``metrics[0]`` only -- the
        exact ``[0]`` bug class the renderer has. The expected order is the
        stored row's own key order: PostgreSQL ``jsonb`` canonicalises object
        keys (length-then-bytes) on write, so the stored order is
        input-independent. The served list must match that stored order rather
        than reorder it or drop all but the first key.
        """
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session,
            test_user["id"],
            rows=2,
            metric_keys=("revenue", "profit"),
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert set(graph["metrics"]) == {"revenue", "profit"}
        # The served order is the served row's key order, not a guess.
        assert graph["metrics"] == list(graph["data"][0].keys())[1:]
        for row in graph["data"]:
            assert set(graph["metrics"]) <= set(row)

    async def test_served_keys_ignore_a_config_metric_no_row_carries(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The served list reports the row's real keys, not the config's guess.

        The actual ``CHT-001`` failure mode: ``config["metrics"]`` names a column
        no stored row carries. The served list must equal the row's real keys.

        This does **not** fix the renderer: ``config.metrics[0]`` still points at
        a missing key and ``convertToPlotlyData`` still collapses to ``0``. The
        ``?? 0`` collapse and the nameable-vs-known gap are ``R4``'s and
        ``R6``'s.
        """
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )

        # The graph's config names a measure that no stored row carries.
        graph_repo = GraphRepository()
        stored_graph = await graph_repo.get(id=graph_id, db=async_db_session)
        assert stored_graph is not None
        stored_graph.config = {**stored_graph.config, "metrics": ["ghost_metric"]}
        await async_db_session.commit()

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["metrics"] == ["revenue"]
        assert "ghost_metric" not in graph["metrics"]
        assert "revenue" in graph["data"][0]

    async def test_service_returns_the_served_key_lists(
        self, async_db_session, test_user: dict
    ) -> None:
        """The 4-tuple carries the key unions in the pinned positions.

        A service-level pin by position: a silent reorder or a same-typed swap
        of the third and fourth elements fails here.
        """
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.services.data_service import DataService

        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=3
        )

        service = DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )

        (
            records,
            total_rows,
            metric_keys,
            dimension_keys,
        ) = await service.get_bounded_aggregated_data(
            dashboard_id=dashboard_id,
            graph_id=graph_id,
            db=async_db_session,
            max_rows=10,
        )

        assert total_rows == 3
        assert metric_keys == ["revenue"]
        assert dimension_keys == ["category"]
        # The served keys really are keys on the served records.
        served_rows = [record["preview"][0] for record in records]
        for row in served_rows:
            assert set(metric_keys) <= set(row)
            assert set(dimension_keys) <= set(row)

    async def test_served_keys_union_a_later_row_that_row_zero_lacks(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A key carried only by a later row is still served, never dropped.

        ``_served_row_keys`` is required to take an order-preserving union over
        the **whole page**, never ``records[0]``. Every other fixture in this
        class stores **uniform** keys across rows, so row 0 already carries every
        key and a ``records[0]``-only implementation would pass them all; the
        requirement is otherwise unguarded.

        Heterogeneous **stored** rows are reachable here: the only unique index
        is ``uq_aggregated_data_dashboard_graph_dims`` on
        ``(dashboard_id, graph_id, dims::text)``, keyed on ``dims`` only. Two
        rows of one graph whose ``dims`` differ are two rows, and each keeps its
        own ``metrics`` mapping -- so row 0 can carry ``revenue`` alone while
        row 1 adds ``profit`` and ``segment``. This test stores exactly that and
        asserts the served lists contain **all** of ``revenue`` / ``profit`` and
        ``category`` / ``segment``.

        Red against a ``records[0]``-only implementation: it would serve
        ``["revenue"]`` / ``["category"]``, missing the keys that appear only on
        row 1.
        """
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=0
        )

        # Two rows of one graph that disagree on their key sets. Distinct
        # ``dims`` make them distinct rows; ``ORDER BY id`` serves row 0 first.
        storage = StorageManager(db=async_db_session)
        await storage.save_aggregates(
            dashboard_id=dashboard_id,
            aggregates=[
                {
                    "graph_id": graph_id,
                    "dims": {"category": "cat-0"},
                    "metrics": {"revenue": 1},
                },
                {
                    "graph_id": graph_id,
                    "dims": {"category": "cat-1", "segment": "seg-1"},
                    "metrics": {"revenue": 2, "profit": 3},
                },
            ],
            clear_old=True,
        )
        await async_db_session.commit()

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        # Row 0 really lacks the keys later rows carry: the fixture is not
        # accidentally uniform, which is what would make the test vacuous.
        assert "profit" not in graph["data"][0]
        assert "segment" not in graph["data"][0]
        assert "profit" in graph["data"][1]
        assert "segment" in graph["data"][1]

        assert set(graph["metrics"]) == {"revenue", "profit"}
        assert set(graph["dimensions"]) == {"category", "segment"}


class TestServedGraphLayout:
    """The served ``layout`` is a precedence projection of the stored config.

    Both construction sites in ``get_aggregated_data_endpoint`` project the
    layout through ``_chart_layout``. The nested ``config["layout"]`` is
    authoritative; the legacy top-level ``config["title"]`` and
    ``config["showlegend"]`` are lifted **only** when the corresponding nested
    member is genuinely absent, with membership (not truthiness) deciding
    absence. An explicit nested ``showlegend: false`` or ``title: ""`` wins.
    Config-level ``xaxis`` / ``yaxis`` stay reserved and are never lifted. The
    stored ``config`` is always served unchanged.
    """

    async def test_single_graph_branch_serves_the_stored_layout_verbatim(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The single-graph branch serves graph A's stored layout as stored."""
        (
            dashboard_id,
            graph_a_id,
            _graph_b_id,
        ) = await _setup_dashboard_with_two_layout_graphs(
            async_db_session, test_user["id"]
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_a_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["layout"] == SERVED_LAYOUT_A
        # Additive change: the stored config is still served untouched.
        assert graph["config"] == {"layout": SERVED_LAYOUT_A}

    async def test_all_graphs_branch_serves_the_stored_layout_verbatim(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The all-graphs branch serves A's layout and B's ``None``."""
        (
            dashboard_id,
            graph_a_id,
            graph_b_id,
        ) = await _setup_dashboard_with_two_layout_graphs(
            async_db_session, test_user["id"]
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        entries = {entry["graph_id"]: entry for entry in response.json()["graphs"]}

        assert entries[str(graph_a_id)]["layout"] == SERVED_LAYOUT_A
        assert entries[str(graph_b_id)]["layout"] is None

    async def test_config_level_axis_keys_are_not_lifted_into_layout(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Graph B's config-level ``xaxis`` / ``yaxis`` stay out of ``layout``.

        Axis keys remain deliberately unwired (Decision 1 of residual block
        ``R2``): graph B stores only config-level axes and no title/showlegend,
        so the projection has nothing to lift and stays ``None``.
        """
        (
            dashboard_id,
            _graph_a_id,
            graph_b_id,
        ) = await _setup_dashboard_with_two_layout_graphs(
            async_db_session, test_user["id"]
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_b_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        # The fixture really carries the config-level axis ...
        assert graph["config"]["xaxis"] == {
            "title": "Config X",
            "type": "category",
        }
        # ... and it is deliberately not lifted into layout.
        assert graph["layout"] is None

    async def test_nested_layout_wins_over_top_level_twins(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A nested title and ``showlegend: false`` win over the top-level twins."""
        dashboard_id, graph_ids = await _setup_dashboard_with_layout_precedence_graphs(
            async_db_session, test_user["id"]
        )
        graph_id = graph_ids["nested_wins"]

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["layout"] == {"title": "Nested title", "showlegend": False}
        # The raw config still carries the overridden top-level twins untouched.
        assert graph["config"] == {
            "title": "Top-level title",
            "showlegend": True,
            "layout": {"title": "Nested title", "showlegend": False},
        }

    async def test_empty_nested_title_wins_over_top_level_title(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """An explicit empty nested title is a value, not an absence."""
        dashboard_id, graph_ids = await _setup_dashboard_with_layout_precedence_graphs(
            async_db_session, test_user["id"]
        )
        graph_id = graph_ids["nested_empty_title"]

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["layout"] == {"title": ""}
        assert graph["config"] == {
            "title": "Top-level title",
            "layout": {"title": ""},
        }

    async def test_layout_free_config_lifts_title_and_showlegend(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """With no nested layout, both top-level fallbacks are lifted."""
        dashboard_id, graph_ids = await _setup_dashboard_with_layout_precedence_graphs(
            async_db_session, test_user["id"]
        )
        graph_id = graph_ids["layout_free_fallback"]

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["layout"] == {"title": "Fallback title", "showlegend": False}
        assert graph["config"] == {
            "title": "Fallback title",
            "showlegend": False,
        }

    async def test_partial_nested_layout_receives_only_absent_fallbacks(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A nested layout keeps its members and gains only the absent fallbacks."""
        dashboard_id, graph_ids = await _setup_dashboard_with_layout_precedence_graphs(
            async_db_session, test_user["id"]
        )
        graph_id = graph_ids["partial_nested_fallback"]

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        assert graph["layout"] == {
            "height": 300,
            "title": "Fallback title",
            "showlegend": True,
        }

    async def test_reserved_axis_label_leaves_active_title_unchanged(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A reserved axis ``label`` never displaces the active axis ``title``."""
        dashboard_id, graph_ids = await _setup_dashboard_with_layout_precedence_graphs(
            async_db_session, test_user["id"]
        )
        graph_id = graph_ids["reserved_label"]

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )
        assert response.status_code == status.HTTP_200_OK
        graph = response.json()["graphs"][0]

        # The reserved label survives the wire ...
        assert graph["layout"]["xaxis"]["label"] == "Reserved label"
        # ... and the active caption is still the layout/axis ``title``.
        assert graph["layout"]["title"] == "Active title"
        assert graph["layout"]["xaxis"]["title"] == "Active x"
        assert graph["layout"] == {
            "title": "Active title",
            "xaxis": {"title": "Active x", "label": "Reserved label"},
        }

    async def test_config_round_trip_serves_precedence_and_preserves_raw_config(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Write/read/update/read: the served layout follows the rule, config round-trips."""
        dashboard_id, graph_ids = await _setup_dashboard_with_layout_precedence_graphs(
            async_db_session, test_user["id"]
        )
        graph_id = graph_ids["nested_wins"]
        params = {"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)}

        first = await authenticated_client.get("/data/aggregated", params=params)
        assert first.status_code == status.HTTP_200_OK
        first_graph = first.json()["graphs"][0]
        assert first_graph["layout"] == {
            "title": "Nested title",
            "showlegend": False,
        }
        assert first_graph["config"] == {
            "title": "Top-level title",
            "showlegend": True,
            "layout": {"title": "Nested title", "showlegend": False},
        }

        # Replace the nested layout as the client's read-modify-write would,
        # keeping the legacy twins that must remain inert.
        updated_config: dict[str, object] = {
            "title": "Top-level title",
            "showlegend": True,
            "layout": {"title": "Updated nested title", "showlegend": True},
        }
        await GraphService(GraphRepository()).update(
            graph_id,
            GraphUpdate(config=updated_config),
            db=async_db_session,
        )

        second = await authenticated_client.get("/data/aggregated", params=params)
        assert second.status_code == status.HTTP_200_OK
        second_graph = second.json()["graphs"][0]
        assert second_graph["layout"] == {
            "title": "Updated nested title",
            "showlegend": True,
        }
        assert second_graph["config"] == updated_config


class TestAggregateGraphScoping:
    """AZ-8: a supplied ``graph_id`` is scoped to the named ``dashboard_id``.

    The defect: the endpoint resolved ``graph_repo.get(id=graph_id)`` with no
    dashboard constraint, so a caller with access to dashboard A could pass
    dashboard B's ``graph_id`` to A's endpoint. The parent-dashboard
    authorization already ran before the lookup, so the fix only adds the
    belonging assertion; it must stay *after* that authorization or the endpoint
    becomes a graph-existence oracle for dashboards the caller cannot read.
    """

    async def test_graph_of_another_dashboard_is_refused(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A and B are readable by the same caller; A's endpoint must refuse B's graph."""
        dashboard_a, _graph_a = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=1
        )
        dashboard_b, graph_b = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=1
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_a), "graph_id": str(graph_b)},
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == "GRAPH_NOT_FOUND"

    async def test_legitimate_pair_still_returns_its_rows(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The matching pair is unchanged: the same rows as before this fix."""
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=3
        )

        response = await authenticated_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
        )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert len(body["graphs"]) == 1
        assert body["graphs"][0]["graph_id"] == str(graph_id)
        assert len(body["graphs"][0]["data"]) == 3
        assert body["total_rows"] == 3

    async def test_caller_without_access_to_named_dashboard_is_refused_first(
        self, async_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The caller cannot read B; naming B's dashboard is refused before any graph lookup."""
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        dashboard_b, graph_b = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=1
        )

        outsider = await UserRepository().create(
            db=async_db_session,
            email=f"az8_outsider_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        assert outsider is not None
        await async_db_session.flush()
        token = create_access_token({
            "user_id": str(outsider.id),
            "email": outsider.email,
        })

        # The outsider has no grant on B and asks for B's graph on B's endpoint.
        # The response must be a refusal, and must not be GRAPH_NOT_FOUND: the
        # graph exists, and the authorization runs first, so the endpoint is not
        # an existence oracle. The refusal code is normalized to PERMISSION_DENIED
        # by the AZ-11 work item; this test pins the status and that the refusal
        # is not the graph-not-found branch.
        response = await async_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(dashboard_b), "graph_id": str(graph_b)},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["code"] != "GRAPH_NOT_FOUND"


class TestDashboardMetadataReads:
    """Public dashboard detail, user-list and admin-list read metadata only.

    Every ``Dashboard`` relationship is ``lazy="selectin"``, so an unadorned
    entity read cascades into nine batched selects -- including
    ``Dashboard.aggregated_data`` and, transitively through the loaded ``Graph``
    entities, ``Graph.aggregated_data``. The defect is structural and scales with
    the stored aggregate volume, not with the metadata, which is what turned a
    fresh browser reload of the representative import into a 502.

    These tests pin the fix: each public read issues only the metadata statements
    it needs, never touches an aggregate or a transitively loaded relationship,
    and completes under a listener that refuses aggregate selects.
    """

    #: Statement fragments that name a relationship the DTO never reads.
    #:
    #: ``dashboard_access`` is deliberately absent: the access-control check is a
    #: separate query on the authorization path, not part of the ORM cascade, and
    #: conflating the two is exactly the measurement error the aggregate read path
    #: already documents. The cascade reaches it through ``Dashboard.accesses``
    #: and ``Dashboard.users``, which are covered by ``from users`` and by the
    #: statement-count assertion.
    UNRELATED = (
        "from aggregated_data",
        "from users",
        "from graphs",
        "from processing_logs",
        "from registration_requests",
        "from filters",
        "from filter_values",
        "from processing_config",
    )

    async def _service(self, async_db_session, owner_id):
        """A dashboard with a stored layout, a graph and five aggregate rows.

        The layout is what the detail DTO reads, so it must actually be stored;
        without it ``dashboard.layout`` is ``None`` and the loader would never be
        exercised.
        """
        from mkobi.db.models.layout import Layout
        from mkobi.db.repositories.access_repo import AccessRepository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.services.dashboard_service import DashboardService

        dashboard_id, _graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, owner_id, rows=5
        )
        layout = Layout(
            name=f"metadata-layout-{uuid4().hex[:8]}",
            definition={"grid": [{"w": 12}]},
        )
        async_db_session.add(layout)
        await async_db_session.flush()
        await async_db_session.execute(
            update(Dashboard)
            .where(Dashboard.id == dashboard_id)
            .values(layout_id=layout.id)
        )
        await async_db_session.commit()
        return dashboard_id, DashboardService(DashboardRepository(), AccessRepository())

    @staticmethod
    def _assert_metadata_only(
        counter: "_StatementCounter", *, allow_binding_select: bool = False
    ) -> None:
        """No statement reads an aggregate or walks a relationship cascade.

        ``allow_binding_select`` admits the one deliberate dashboard-scoped
        ``FROM filters JOIN dashboard_filters`` select that the effective-filter
        projection issues. That is a scalar-column read, not a relationship
        cascade (``Dashboard.filters`` is refused by name at the repository
        boundary), so the aggregate refusals still apply unchanged to every
        other statement. The shape of the admitted select is asserted by
        :func:`_assert_binding_projection`, never merely tolerated.
        """
        for fragment in TestDashboardMetadataReads.UNRELATED:
            if allow_binding_select and fragment == "from filters":
                continue
            assert counter.count_matching(fragment) == 0, (
                f"{fragment!r} in {counter.statements}"
            )

    async def test_detail_read_issues_two_statements_and_no_aggregate(
        self, async_db_session, test_user: dict
    ) -> None:
        """``DashboardRepository.get`` reads the row and its layout, nothing else.

        Before the fix this read issued 12 statements with two aggregate selects;
        the DTO consumes only scalars plus ``layout``.
        """
        from mkobi.db.repositories.dashboard_repo import DashboardRepository

        dashboard_id, _service = await self._service(async_db_session, test_user["id"])
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            dashboard = await DashboardRepository().get(dashboard_id, async_db_session)

        assert dashboard is not None
        self._assert_metadata_only(counter)
        assert len(counter.statements) == 2
        assert counter.count_matching("from layouts") == 1

    async def test_detail_dto_carries_the_stored_layout_and_access_still_denied(
        self, async_db_session, test_user: dict
    ) -> None:
        """The narrowed read still serves the layout and still denies strangers."""

        dashboard_id, service = await self._service(async_db_session, test_user["id"])
        stored_layout_id = await async_db_session.scalar(
            select(Dashboard.layout_id).where(Dashboard.id == dashboard_id)
        )
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            detail = await service.get_dashboard(
                dashboard_id, test_user["id"], async_db_session, user_role="viewer"
            )
        assert detail is not None
        assert detail.layout is not None
        assert str(detail.layout.id) == str(stored_layout_id)
        # The detail read now also publishes the effective-filter projection,
        # whose one binding select is admitted here and asserted by shape below.
        self._assert_metadata_only(counter, allow_binding_select=True)
        statements = [_normalize(statement) for statement in counter.statements]
        binding = [s for s in statements if " from filters " in f" {s.lower()} "]
        assert len(binding) == 1, statements
        _assert_binding_projection(binding[0])

        with pytest.raises(AppException):
            await service.get_dashboard(
                dashboard_id, uuid4(), async_db_session, user_role="viewer"
            )

    async def test_detail_read_issues_one_dashboard_scoped_binding_select(
        self, async_db_session, test_user: dict
    ) -> None:
        """The projection adds one binding select and the readiness probes.

        The repository-level read keeps its pinned two statements (the row and
        its layout); the access gate contributes its own ``dashboard_access``
        query; the service adds exactly one deliberate
        ``FROM filters JOIN dashboard_filters`` select, plus the readiness
        probes for the one published definition. No relationship cascade is
        admitted: every readiness statement is a scalar existence probe against
        a named table, asserted by shape below.

        The readiness probes are new here (CHT-015), and this pin is corrected
        rather than widened: the grouped vocabulary seek (one for the request)
        and, because this dashboard published no option vocabulary for ``region``,
        the aggregate presence statement (one) are each asserted by shape, and the
        total is the exact sum. The previous expectation of four statements held
        while the detail read published availability without probing anything.
        """
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.models.dashboard import (
            FilterAvailability,
            FilterUnavailableReason,
        )
        from mkobi.models.enums import FilterType

        dashboard_id, service = await self._service(async_db_session, test_user["id"])
        filter_obj = await FilterRepository().create(
            db=async_db_session,
            name=f"statement-pin-{uuid4().hex[:8]}",
            type=FilterType.SELECT,
            config={"field": "region"},
        )
        assert filter_obj is not None
        await DashboardFilterRepository().bind_filter(
            dashboard_id=dashboard_id, filter_id=filter_obj.id, db=async_db_session
        )
        await async_db_session.flush()

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            detail = await service.get_dashboard(
                dashboard_id, test_user["id"], async_db_session, user_role="viewer"
            )

        assert detail is not None
        assert detail.effective_filters is not None
        assert [
            definition.field for definition in detail.effective_filters.definitions
        ] == ["region"]
        # The fixture's rows carry ``category`` only, so the published verdict is
        # the missing-dimension state and never a silent "ready".
        definition = detail.effective_filters.definitions[0]
        assert definition.availability is FilterAvailability.UNAVAILABLE
        assert definition.unavailable_reason is FilterUnavailableReason.DIMENSION_ABSENT

        statements = [_normalize(statement) for statement in counter.statements]
        binding = [s for s in statements if " from filters " in f" {s.lower()} "]
        assert len(binding) == 1, statements
        _assert_binding_projection(binding[0])
        vocabulary = [
            s
            for s in statements
            if " from dashboard_filter_values " in f" {s.lower()} "
        ]
        assert len(vocabulary) == 1, statements
        _assert_vocabulary_probe(vocabulary[0])
        presence = [
            s for s in statements if " from aggregated_data " in f" {s.lower()} "
        ]
        assert len(presence) == 1, statements
        _assert_dimension_presence_probe(presence[0])

        # Composition: the repository's row + layout, the access gate, the
        # projection's binding select and its two readiness probes. A third
        # relationship statement or a cascaded entity load would fail here.
        assert counter.count_matching("from dashboards ") == 1, statements
        assert counter.count_matching("from layouts") == 1, statements
        assert counter.count_matching("from dashboard_access") == 1, statements
        assert len(statements) == 6, statements

    async def test_detail_read_groups_readiness_probes_for_two_definitions(
        self, async_db_session, test_user: dict
    ) -> None:
        """Two published definitions cost one grouped seek, exactly as one does.

        This is the same seam the aggregate boundary uses: ``publish_filter_readiness``
        stamps every definition from one readiness batch. ``region`` has a
        published option vocabulary while ``category`` is silent about it (the
        rows carry the key but no options were published), so the vocabulary
        statement answers the pair in one statement and ``category`` alone pays
        the aggregate presence statement. The total stays at six -- the exact
        composition the one-definition pin measures -- which is what makes the
        detail read's readiness cost flat in the number of controls instead of
        one seek per definition.
        """
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )
        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.models.dashboard import FilterAvailability
        from mkobi.models.enums import FilterType

        dashboard_id, service = await self._service(async_db_session, test_user["id"])
        region_filter = await FilterRepository().create(
            db=async_db_session,
            name=f"grouped-region-{uuid4().hex[:8]}",
            type=FilterType.SELECT,
            config={"field": "region"},
        )
        category_filter = await FilterRepository().create(
            db=async_db_session,
            name=f"grouped-category-{uuid4().hex[:8]}",
            type=FilterType.SELECT,
            config={"field": "category"},
        )
        assert region_filter is not None
        assert category_filter is not None
        for filter_obj in (region_filter, category_filter):
            await DashboardFilterRepository().bind_filter(
                dashboard_id=dashboard_id, filter_id=filter_obj.id, db=async_db_session
            )
        await DashboardFilterValuesRepository().save_filter_values(
            dashboard_id, "region", ["North"], async_db_session
        )
        await async_db_session.flush()

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            detail = await service.get_dashboard(
                dashboard_id, test_user["id"], async_db_session, user_role="viewer"
            )

        assert detail is not None
        assert detail.effective_filters is not None
        definitions = {
            definition.field: definition
            for definition in detail.effective_filters.definitions
        }
        assert set(definitions) == {"region", "category"}, definitions
        # ``region`` is answered by its published vocabulary, ``category`` by the
        # presence probe over rows that carry the key.
        assert all(
            definition.availability is FilterAvailability.READY
            for definition in definitions.values()
        ), definitions

        statements = [_normalize(statement) for statement in counter.statements]
        vocabulary = [
            s
            for s in statements
            if " from dashboard_filter_values " in f" {s.lower()} "
        ]
        assert len(vocabulary) == 1, statements
        _assert_vocabulary_probe(vocabulary[0])
        presence = [
            s for s in statements if " from aggregated_data " in f" {s.lower()} "
        ]
        assert len(presence) == 1, statements
        _assert_dimension_presence_probe(presence[0])

        assert counter.count_matching("from dashboards ") == 1, statements
        assert counter.count_matching("from dashboard_access") == 1, statements
        assert len(statements) == 6, statements

    async def test_admin_dashboard_list_does_not_pay_for_the_projection(
        self, async_db_session, test_user: dict
    ) -> None:
        """The admin list's statement count is flat in the number of dashboards.

        The list is projected into ``DashboardAdmin``, which drops ``config``;
        resolving a projection per row would add one binding select per
        dashboard. The explicit opt-out keeps the read at the repository's own
        two statements -- the rows and the batched layout select -- regardless of
        how many dashboards the page holds.
        """
        _dashboard_id, service = await self._service(async_db_session, test_user["id"])
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as baseline_counter:
            await service.get_all_dashboards(async_db_session, limit=100)
        baseline = len(baseline_counter.statements)
        assert baseline_counter.count_matching("from filters") == 0

        for _ in range(2):
            await self._service(async_db_session, test_user["id"])

        # ``_service`` commits, so the tracked connection is re-acquired for the
        # measured read; a stale one would silently see no statements at all.
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as grown_counter:
            page = await service.get_all_dashboards(async_db_session, limit=100)

        assert len(page) >= 3
        assert len(grown_counter.statements) == baseline, grown_counter.statements
        assert grown_counter.count_matching("from filters") == 0

    async def test_user_list_reads_no_aggregate_and_keeps_the_permission(
        self, async_db_session, test_user: dict
    ) -> None:
        """``get_by_user`` returns the granted permission without any join walk."""

        dashboard_id, service = await self._service(async_db_session, test_user["id"])
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            listed = await service.get_user_dashboards(
                test_user["id"], async_db_session, user_role="viewer"
            )
        self._assert_metadata_only(counter)
        summary = next(item for item in listed if str(item.id) == str(dashboard_id))
        assert summary.permission == DashboardPermission.VIEW

        with _StatementCounter(connection) as counter:
            admin_listed = await service.get_user_dashboards(
                test_user["id"], async_db_session, user_role="admin"
            )
        self._assert_metadata_only(counter)
        assert any(str(item.id) == str(dashboard_id) for item in admin_listed)

    async def test_admin_list_reads_no_aggregate_and_still_paginates(
        self, async_db_session, test_user: dict
    ) -> None:
        """``get_all`` bounds by ``limit``/``skip`` without loading relationships."""
        from mkobi.db.repositories.dashboard_repo import DashboardRepository

        await self._service(async_db_session, test_user["id"])
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            page = await DashboardRepository().get_all(
                async_db_session, limit=1, skip=0
            )
        self._assert_metadata_only(counter)
        assert len(page) == 1

    async def test_refusing_aggregate_listener_lets_the_metadata_routes_complete(
        self, async_db_session, test_user: dict
    ) -> None:
        """A listener that raises on any aggregate select does not fire.

        This is the acceptance criterion in its strongest form: if any metadata
        read still reached ``aggregated_data`` it would raise here.
        """
        from sqlalchemy import event
        from sqlalchemy.exc import ProgrammingError

        from mkobi.db.repositories.dashboard_repo import DashboardRepository

        dashboard_id, service = await self._service(async_db_session, test_user["id"])
        connection = (await async_db_session.connection()).sync_connection

        def refuse(conn, cursor, statement, parameters, context, executemany):
            if "from aggregated_data" in statement.lower():
                raise ProgrammingError(
                    "aggregated_data is forbidden on a metadata read", None, None
                )

        event.listen(connection, "before_cursor_execute", refuse)
        try:
            assert await DashboardRepository().get(dashboard_id, async_db_session)
            await service.get_user_dashboards(
                test_user["id"], async_db_session, user_role="viewer"
            )
            await DashboardRepository().get_all(async_db_session, limit=5)
            assert await DashboardRepository().get_by_name(
                (await DashboardRepository().get(dashboard_id, async_db_session)).name,
                async_db_session,
            )
        finally:
            event.remove(connection, "before_cursor_execute", refuse)


class TestGraphMetadataReads:
    """A graph metadata read must not hydrate the graph's aggregates.

    ``Graph.aggregated_data`` and ``Graph.dashboard`` are both ``lazy="selectin"``
    at the mapper level, and ``dashboard`` is the *second* hop: the loaded
    ``Dashboard`` eagerly loads its own ``aggregated_data`` and its ``graphs``,
    whose ``Graph`` rows are eager again. One ``select(Graph)`` therefore
    materialises a whole dashboard's aggregate volume -- before the aggregate
    route's 2,000-per-graph / 20,000-total caps are applied, which is what made
    ``GET /api/v1/data/aggregated`` allocate the incident table.

    These tests pin the fix at the repository boundary: the metadata reads emit
    no ``aggregated_data`` statement, an access on the returned objects raises
    ``InvalidRequestError`` instead of silently loading, the update path keeps
    that refusal across its ``refresh``, and deleting a graph still deletes its
    owned aggregate rows while leaving another graph's rows intact.
    """

    @staticmethod
    def _count_rows(session, graph_id: UUID) -> object:
        from mkobi.db.models.aggregated_data import AggregatedData

        return session.scalar(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.graph_id == graph_id)
        )

    async def test_get_by_dashboard_id_reads_only_the_graph_row(
        self, async_db_session, test_user: dict
    ) -> None:
        """The dashboard-wide route lookup issues the graph row and nothing else.

        Before the fix this read fired the selectin ``FROM aggregated_data WHERE
        graph_id IN (...)`` (the incident statement) and, through
        ``Graph.dashboard``, ``FROM aggregated_data WHERE dashboard_id IN
        (...)`` -- the whole dashboard.
        """
        from sqlalchemy.exc import InvalidRequestError

        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=3
        )
        async_db_session.expunge_all()  # a fresh instance, as the route gets one

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            graphs = await GraphRepository().get_by_dashboard_id(
                dashboard_id, async_db_session
            )

        assert [graph.id for graph in graphs] == [graph_id]
        statements = [_normalize(statement) for statement in counter.statements]
        assert counter.count_matching("from aggregated_data") == 0, statements
        assert counter.count_matching("from dashboards") == 0, statements
        assert len(statements) == 1, statements
        assert " from graphs " in f" {statements[0].lower()} "

        with pytest.raises(InvalidRequestError):
            _ = graphs[0].aggregated_data
        with pytest.raises(InvalidRequestError):
            _ = graphs[0].dashboard

    async def test_get_reads_only_the_graph_row_for_the_single_graph_branch(
        self, async_db_session, test_user: dict
    ) -> None:
        """``?graph_id=``'s lookup never reaches the dashboard's aggregate set."""
        from sqlalchemy.exc import InvalidRequestError

        _dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=3
        )
        async_db_session.expunge_all()

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            graph = await GraphRepository().get(id=graph_id, db=async_db_session)

        assert graph is not None
        assert counter.count_matching("from aggregated_data") == 0, counter.statements
        assert counter.count_matching("from dashboards") == 0, counter.statements
        assert len(counter.statements) == 1, counter.statements

        with pytest.raises(InvalidRequestError):
            _ = graph.aggregated_data
        with pytest.raises(InvalidRequestError):
            _ = graph.dashboard

    async def test_sibling_entity_reads_are_metadata_only(
        self, async_db_session, test_user: dict
    ) -> None:
        """``get_all``, ``get_by_dashboard_ids`` and ``get_by_name_and_dashboard``.

        The rest of the file's entity reads are one ``select(Graph)`` away from
        the same defect, so they carry the same discipline.
        """
        from sqlalchemy.exc import InvalidRequestError

        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )
        repo = GraphRepository()
        reads = (
            lambda: repo.get_all(async_db_session),
            lambda: repo.get_by_dashboard_ids([dashboard_id], async_db_session),
            lambda: repo.get_by_name_and_dashboard(
                "Aggregate Read Graph", dashboard_id, async_db_session
            ),
        )
        for read in reads:
            async_db_session.expunge_all()
            connection = (await async_db_session.connection()).sync_connection
            with _StatementCounter(connection) as counter:
                result = await read()
            assert result is not None
            assert counter.count_matching("from aggregated_data") == 0, (
                counter.statements
            )
            assert counter.count_matching("from dashboards") == 0, counter.statements
            loaded = result if isinstance(result, list) else [result]
            # ``get_all`` is not scoped to this fixture: other committed rows in
            # the suite are expected. Every returned graph is still a metadata
            # read, which is what is asserted.
            assert any(graph.id == graph_id for graph in loaded)
            for graph in loaded:
                with pytest.raises(InvalidRequestError):
                    _ = graph.aggregated_data

    async def test_update_keeps_the_refusal_across_its_refresh(
        self, async_db_session, test_user: dict
    ) -> None:
        """The update lookup and its post-flush ``refresh`` load no aggregate.

        ``Session.refresh`` re-applies the loader options recorded on the
        instance, so the refresh reloads the modified columns and keeps the
        relationships refused. If it fell back to the mapper's ``selectin``
        default, the access below would return a list instead of raising.
        """
        from sqlalchemy.exc import InvalidRequestError

        _dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )
        async_db_session.expunge_all()

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            updated = await GraphRepository().update(
                graph_id, async_db_session, name="Renamed Graph"
            )

        assert updated is not None
        assert updated.name == "Renamed Graph"
        assert counter.count_matching("from aggregated_data") == 0, counter.statements
        assert counter.count_matching("from dashboards") == 0, counter.statements
        with pytest.raises(InvalidRequestError):
            _ = updated.aggregated_data

    async def test_delete_still_removes_the_owned_aggregates_only(
        self, async_db_session, test_user: dict
    ) -> None:
        """The delete lookup refuses the dashboard hop and keeps the cascade.

        ``Graph.aggregated_data`` carries ``cascade="all, delete-orphan"``, so
        the unit of work loads the owned collection during the flush and then
        deletes it row by row; those rows are ``AggregatedData`` entities whose
        own ``dashboard``/``graph`` relationships are eager, so the flush issues
        unit-of-work SQL beyond the lookup. AC6 allows exactly that. What must
        hold is the outcome: the deleted rows are that graph's, and a sibling
        graph on the same dashboard keeps every row. The lookup itself is
        asserted to be the plain graph row -- the refused ``dashboard`` hop is
        absent from it.
        """
        (
            dashboard_id,
            graph_a_id,
            graph_b_id,
        ) = await _setup_dashboard_with_two_layout_graphs(
            async_db_session, test_user["id"]
        )
        assert await self._count_rows(async_db_session, graph_a_id) == 2
        assert await self._count_rows(async_db_session, graph_b_id) == 2
        async_db_session.expunge_all()

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            deleted = await GraphRepository().delete(graph_a_id, async_db_session)
        await async_db_session.commit()

        assert deleted is True
        statements = [_normalize(statement) for statement in counter.statements]
        # The lookup is the first statement: the graph row, no dashboard join.
        assert statements[0].startswith("SELECT graphs."), statements[0]
        assert " FROM dashboards" not in statements[0], statements[0]
        assert " JOIN " not in statements[0], statements[0]
        # The owned rows are gone with the graph; the sibling's are untouched.
        assert await self._count_rows(async_db_session, graph_a_id) == 0
        assert await self._count_rows(async_db_session, graph_b_id) == 2
        assert (
            await async_db_session.scalar(
                select(Dashboard.id).where(Dashboard.id == dashboard_id)
            )
            == dashboard_id
        )

    async def test_both_route_branches_issue_no_aggregate_relationship_read(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Both branches read counts and rows with two aggregate statements.

        The all-graphs branch runs one bounded page statement (grouped counts and
        rows from one snapshot) plus the dashboard-wide unfiltered total; the
        single-graph branch runs the same page statement narrowed to one chart
        plus the same total. The all-graphs metadata read is bounded at
        ``ceiling + 1``, which is the request's only ``LIMIT``.
        """
        dashboard_id, graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=3
        )
        connection = (await async_db_session.connection()).sync_connection

        with _StatementCounter(connection) as counter:
            response = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )
        assert response.status_code == status.HTTP_200_OK
        assert counter.count_matching("from aggregated_data") == 2, counter.statements
        assert counter.count_matching("graph_id in") == 0, counter.statements
        assert counter.count_matching("dashboard_id in") == 0, counter.statements
        # The bounded metadata read is the only LIMIT; the page statement has
        # none (its rows are bounded by ROW_NUMBER, not a variable LIMIT).
        assert counter.count_matching("limit") == 1, counter.statements
        page_statements = [
            statement
            for statement in counter.statements
            if "row_number" in statement.lower()
        ]
        assert len(page_statements) == 1, counter.statements
        assert " limit " not in f" {page_statements[0].lower()} "
        assert counter.count_matching("count(") == 2, counter.statements

        with _StatementCounter(connection) as counter:
            response = await authenticated_client.get(
                "/data/aggregated",
                params={"dashboard_id": str(dashboard_id), "graph_id": str(graph_id)},
            )
        assert response.status_code == status.HTTP_200_OK
        assert counter.count_matching("from aggregated_data") == 2, counter.statements
        assert counter.count_matching("graph_id in") == 0, counter.statements
        assert counter.count_matching("dashboard_id in") == 0, counter.statements
        assert counter.count_matching("count(") == 2, counter.statements


class TestGraphCreationMetadataReads:
    """Creating a graph must not read the dashboard's aggregate volume.

    ``GraphRepository.create`` flushed and then refreshed the new instance under
    the mapper's ``selectin`` defaults, so a graph with no rows of its own fired
    ``Graph.aggregated_data`` and, through ``Graph.dashboard``, the owning
    dashboard's whole eager tree -- ``SELECT … FROM aggregated_data WHERE
    dashboard_id IN (…)`` for every retained row of the dashboard. The public
    ``POST /graphs`` path also loaded that dashboard as an entity in
    ``ManagedDashboardGuard.mutation`` before the insert, and package
    reconciliation reaches the same repository seam.

    Each test runs against a dashboard that already holds retained rows, so the
    absence of an ``aggregated_data`` statement is not vacuous.
    """

    #: The created graph's non-identity fields, shared by the two create seams.
    CREATE_FIELDS: dict[str, object] = {
        "name": "Created Metadata Only",
        "type": "bar",
        "config": {"title": "Created"},
        "dimensions": ["category"],
        "metrics": ["revenue"],
    }

    @pytest.mark.parametrize("supplied_id", [False, True])
    async def test_create_issues_the_insert_and_no_relationship_read(
        self, async_db_session, test_user: dict, supplied_id: bool
    ) -> None:
        """One ``INSERT … RETURNING`` carries every field the response needs.

        Both identity forms are pinned: the HTTP route lets the column default
        generate ``id``, and package apply supplies the runtime identity. The
        second statement this used to emit was the post-flush ``refresh``, so
        the count of exactly one statement is the gate.
        """
        (
            dashboard_id,
            _graph_a,
            _graph_b,
        ) = await _setup_dashboard_with_two_layout_graphs(
            async_db_session, test_user["id"]
        )
        async_db_session.expunge_all()
        supplied = uuid4()
        kwargs: dict[str, object] = dict(self.CREATE_FIELDS)
        if supplied_id:
            kwargs["id"] = supplied

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            created = await GraphRepository().create(
                async_db_session, dashboard_id=dashboard_id, **kwargs
            )

        assert created is not None
        statements = [_normalize(statement) for statement in counter.statements]
        assert counter.count_matching("from aggregated_data") == 0, statements
        assert counter.count_matching("from dashboards") == 0, statements
        assert len(statements) == 1, statements
        assert statements[0].startswith("INSERT INTO graphs"), statements[0]
        # The server default rides the insert itself; anything else would have
        # to be a second read of the row.
        assert "RETURNING" in statements[0], statements[0]
        assert "created_at" in statements[0], statements[0]

        read = GraphRead.model_validate(created).model_dump(mode="json")
        assert read["id"] == str(created.id)
        assert read["dashboard_id"] == str(dashboard_id)
        assert read["name"] == self.CREATE_FIELDS["name"]
        assert read["type"] == "bar"
        assert read["config"] == self.CREATE_FIELDS["config"]
        assert read["dimensions"] == ["category"]
        assert read["metrics"] == ["revenue"]
        assert read["created_at"]
        if supplied_id:
            assert created.id == supplied

        # The commit must not expire-and-reload the row either.
        with _StatementCounter(connection) as commit_counter:
            await async_db_session.commit()
        assert commit_counter.count_matching("from graphs") == 0, (
            commit_counter.statements
        )
        assert created.created_at is not None

    async def test_public_create_path_reads_no_aggregate_rows(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """``POST /graphs`` keeps its 201 contract without an aggregate read.

        The guard must still read the dashboard row -- the package-managed
        refusal inspects ``config`` -- but as metadata only: no relationship
        select, no ``aggregated_data`` statement, no ``IN (…)`` row read.
        """
        (
            dashboard_id,
            _graph_a,
            _graph_b,
        ) = await _setup_dashboard_with_two_layout_graphs(
            async_db_session, test_user["id"]
        )
        async_db_session.expunge_all()

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            response = await authenticated_client.post(
                "/graphs/",
                json={"dashboard_id": str(dashboard_id), **self.CREATE_FIELDS},
            )

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert sorted(body) == [
            "config",
            "created_at",
            "dashboard_id",
            "dimensions",
            "id",
            "metrics",
            "name",
            "type",
        ]
        assert body["dashboard_id"] == str(dashboard_id)
        assert body["name"] == self.CREATE_FIELDS["name"]
        assert body["type"] == "bar"
        assert body["created_at"]

        statements = [_normalize(statement) for statement in counter.statements]
        assert counter.count_matching("from aggregated_data") == 0, statements
        assert counter.count_matching("graph_id in") == 0, statements
        assert counter.count_matching("dashboard_id in") == 0, statements
        # Exactly one dashboard statement: the guard's own row, no joins and no
        # relationship select riding along.
        assert counter.count_matching("from dashboards") == 1, statements
        guard_read = next(
            statement
            for statement in statements
            if " from dashboards" in statement.lower()
        )
        assert " JOIN " not in guard_read, guard_read
        assert "processing_logs" not in guard_read.lower(), guard_read
        assert "aggregated_data" not in guard_read.lower(), guard_read

    async def test_package_apply_create_seam_issues_only_the_insert(
        self, async_session_maker
    ) -> None:
        """Package reconciliation's create call reads no aggregate row.

        The instance keeps ten other charts' retained rows while one missing
        chart is repaired, so the seam runs against a populated dashboard. Only
        the seam is asserted: the apply's own dashboard-config write is a
        different repository call and is not part of this boundary.
        """
        from sqlalchemy import delete

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.models.filters import Filter
        from mkobi.db.models.graphs import Graph
        from mkobi.db.models.layout import Layout
        from mkobi.db.models.user import User
        from mkobi.models.dashboard_package import DashboardPackageApplyRequest
        from mkobi.models.enums import UserRole
        from mkobi.services.dashboard_package_service import DashboardPackageService
        from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard

        actor = uuid4()
        async with async_session_maker() as db:
            db.add(
                User(
                    id=actor,
                    email=f"{actor}@creation-seam.example.com",
                    password_hash="unused",
                    role=UserRole.ADMIN,
                )
            )
            await db.commit()
        service = DashboardPackageService(ManagedDashboardGuard(actor_user_id=actor))
        dashboard_id: UUID | None = None
        original_create = service.graph_repo.create
        try:
            async with async_session_maker() as db:
                first = await service.apply(
                    "theiss", DashboardPackageApplyRequest(), db
                )
                await db.commit()
            dashboard_id = first.dashboard_id
            graph_ids = list(first.binding.runtime_ids.graphs.values())

            # Retained volume on the live instance, as an import leaves it.
            async with async_session_maker() as db:
                db.add_all([
                    AggregatedData(
                        dashboard_id=dashboard_id,
                        graph_id=graph_id,
                        dims={"category": f"seam-{index}"},
                        metrics={"value": index},
                    )
                    for graph_id in graph_ids
                    for index in range(2)
                ])
                await db.commit()

            async with async_session_maker() as db:
                doomed = await db.get(Graph, graph_ids[0])
                assert doomed is not None
                await db.delete(doomed)
                await db.commit()

            async with async_session_maker() as db:
                connection = (await db.connection()).sync_connection
                seam: dict[str, list[str]] = {}

                async def instrumented_create(session, **kwargs):
                    """Slice the capture to exactly this repository call."""
                    start = len(counter.statements)
                    result = await original_create(session, **kwargs)
                    seam["statements"] = counter.statements[start:]
                    return result

                with _StatementCounter(connection) as counter:
                    service.graph_repo.create = instrumented_create  # type: ignore[method-assign]
                    applied = await service.apply(
                        "theiss",
                        DashboardPackageApplyRequest(dashboard_id=dashboard_id),
                        db,
                    )
                    await db.commit()

            assert applied.changed
            assert len(applied.binding.runtime_ids.graphs) == 8
            statements = [_normalize(statement) for statement in seam["statements"]]
            assert statements, "the reconcile did not reach the create seam"
            assert len(statements) == 1, statements
            assert statements[0].startswith("INSERT INTO graphs"), statements[0]
            assert "RETURNING" in statements[0], statements[0]
        finally:
            service.graph_repo.create = original_create  # type: ignore[method-assign]
            if dashboard_id is not None:
                async with async_session_maker() as db:
                    dashboard = await db.get(Dashboard, dashboard_id)
                    if dashboard is not None:
                        await db.delete(dashboard)
                    await db.execute(
                        delete(Filter).where(
                            Filter.name.startswith(f"pkg.{dashboard_id}.")
                        )
                    )
                    await db.execute(
                        delete(Layout).where(
                            Layout.name.startswith(f"pkg.{dashboard_id}.")
                        )
                    )
                    await db.execute(delete(User).where(User.id == actor))
                    await db.commit()


def _as_datetime(value: str | datetime) -> datetime:
    """Parse a JSON timestamp into an aware ``datetime`` for exact comparison."""
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class TestDashboardUpdateMetadataReads:
    """Updating a dashboard must not read the retained aggregate volume.

    ``DashboardRepository.update`` used a bare ``select(Dashboard)`` and a
    post-flush ``refresh``, both under the mapper's ``selectin`` defaults. Each
    load hydrated the dashboard's own ``aggregated_data`` and, through
    ``Dashboard.graphs``, every graph's rows -- four aggregate statements for
    one update on a populated dashboard. The public ``PUT
    /dashboards/{id}`` reaches the same call after
    ``ManagedDashboardGuard.mutation`` has already put a scalar-only instance
    in the identity map, and every changing package apply reaches it too.

    These tests pin the update seam on a dashboard that really holds retained
    rows: no ``aggregated_data`` statement from the repository lookup, the
    post-write read, the public PUT response construction, or the package
    apply's update call. They also keep the response honest: the reload still
    carries the database trigger's ``updated_at`` and the current ``layout``
    for unchanged, replaced and cleared values.
    """

    @staticmethod
    async def _create_layout(session) -> UUID:
        """Persist one layout and return its id without attaching it."""
        from mkobi.db.models.layout import Layout

        layout = Layout(
            name=f"update-layout-{uuid4().hex[:8]}",
            definition={"grid": [{"w": 12}]},
        )
        session.add(layout)
        await session.flush()
        return layout.id

    @classmethod
    async def _attach_layout(cls, session, dashboard_id: UUID) -> UUID:
        """Store one layout on the dashboard and return its id."""
        layout_id = await cls._create_layout(session)
        await session.execute(
            update(Dashboard)
            .where(Dashboard.id == dashboard_id)
            .values(layout_id=layout_id)
        )
        await session.commit()
        return layout_id

    @staticmethod
    async def _persisted(session, dashboard_id: UUID):
        """Read persisted metadata with scalar projections (no identity-map hit)."""
        return (
            await session.execute(
                select(
                    Dashboard.name,
                    Dashboard.layout_id,
                    Dashboard.created_at,
                    Dashboard.updated_at,
                ).where(Dashboard.id == dashboard_id)
            )
        ).one()

    async def test_repo_update_reads_no_aggregate_and_returns_persisted_metadata(
        self, async_db_session, test_user: dict
    ) -> None:
        """The cold repository update reads metadata only and keeps the trigger."""
        from sqlalchemy.exc import InvalidRequestError

        dashboard_id, _graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )
        layout_id = await self._attach_layout(async_db_session, dashboard_id)
        before = await self._persisted(async_db_session, dashboard_id)
        async_db_session.expunge_all()

        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            updated = await DashboardRepository().update(
                dashboard_id, async_db_session, name="Renamed By Repository"
            )

        assert updated is not None
        assert counter.count_matching("from aggregated_data") == 0, counter.statements
        assert counter.count_matching("from graphs") == 0, counter.statements
        assert counter.count_matching("dashboard_id in") == 0, counter.statements
        assert counter.count_matching("graph_id in") == 0, counter.statements

        persisted = await self._persisted(async_db_session, dashboard_id)
        assert updated.name == persisted.name == "Renamed By Repository"
        assert updated.layout_id == persisted.layout_id == layout_id
        assert updated.layout is not None and updated.layout.id == layout_id
        assert updated.created_at == persisted.created_at
        # The trigger wrote ``updated_at`` after the flush, so the instance must
        # have been read back rather than trusted.
        assert updated.updated_at == persisted.updated_at
        assert persisted.updated_at != before.updated_at

        with pytest.raises(InvalidRequestError):
            _ = updated.graphs
        with pytest.raises(InvalidRequestError):
            _ = updated.aggregated_data
        await async_db_session.commit()

    @pytest.mark.parametrize("layout_mode", ["unchanged", "replaced", "cleared"])
    async def test_public_put_after_guard_preload_reads_no_aggregate(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
        layout_mode: str,
    ) -> None:
        """The identity-map PUT path keeps the trigger value and the layout.

        The dashboard is loaded through ``ManagedDashboardGuard.mutation``
        before the request, so the plain lookup inside ``update`` would see an
        existing instance and the old ``refresh`` would re-apply the eager
        defaults. The captured window starts at the guard call, which is the
        real public path, and the response is compared against a scalar read of
        the persisted row.
        """
        from sqlalchemy.exc import InvalidRequestError

        from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard

        dashboard_id, _graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=2
        )
        original_layout_id = await self._attach_layout(async_db_session, dashboard_id)
        expected_layout_id: UUID | None = original_layout_id
        payload: dict[str, object] = {"name": f"Renamed Via Route {layout_mode}"}
        if layout_mode == "replaced":
            expected_layout_id = await self._create_layout(async_db_session)
            await async_db_session.commit()
            payload["layout_id"] = str(expected_layout_id)
        elif layout_mode == "cleared":
            expected_layout_id = None
            payload["layout_id"] = None
        before = await self._persisted(async_db_session, dashboard_id)
        async_db_session.expunge_all()

        guard = ManagedDashboardGuard(actor_user_id=test_user["id"])
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            preloaded = await guard.mutation(
                dashboard_id, async_db_session, DashboardPermission.EDIT
            )
            assert preloaded is not None
            response = await authenticated_client.put(
                f"/dashboards/{dashboard_id}", json=payload
            )

        assert response.status_code == status.HTTP_200_OK
        assert counter.count_matching("from aggregated_data") == 0, counter.statements
        assert counter.count_matching("dashboard_id in") == 0, counter.statements
        assert counter.count_matching("graph_id in") == 0, counter.statements

        body = response.json()
        # The instance loaded through the guard is still the identity-mapped
        # one and the update landed on it, not on a freshly loaded copy.
        assert any(
            value is preloaded for value in async_db_session.identity_map.values()
        )
        assert preloaded.name == body["name"] == payload["name"]
        with pytest.raises(InvalidRequestError):
            _ = preloaded.graphs
        with pytest.raises(InvalidRequestError):
            _ = preloaded.aggregated_data

        persisted = await self._persisted(async_db_session, dashboard_id)
        assert UUID(body["id"]) == dashboard_id
        assert body["name"] == persisted.name
        assert body["layout_id"] == (
            str(expected_layout_id) if expected_layout_id is not None else None
        )
        assert persisted.layout_id == expected_layout_id
        assert _as_datetime(body["created_at"]) == persisted.created_at
        assert _as_datetime(body["updated_at"]) == persisted.updated_at
        assert persisted.updated_at != before.updated_at

        if expected_layout_id is None:
            assert body["layout"] is None
            assert preloaded.layout is None
        else:
            assert body["layout"] is not None
            assert body["layout"]["id"] == str(expected_layout_id)
            assert preloaded.layout is not None
            assert preloaded.layout.id == expected_layout_id

    async def test_missing_dashboard_update_still_reports_not_found(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A missing dashboard still returns ``None`` and a 404, with no read."""
        from mkobi.models.enums import ErrorCode

        missing = uuid4()
        connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(connection) as counter:
            updated = await DashboardRepository().update(
                missing, async_db_session, name="Never Stored"
            )
        assert updated is None
        assert counter.count_matching("from aggregated_data") == 0, counter.statements

        response = await authenticated_client.put(
            f"/dashboards/{missing}", json={"name": "Never Stored"}
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == ErrorCode.DASHBOARD_NOT_FOUND

    async def test_package_apply_change_reads_no_aggregate_from_the_update_seam(
        self, async_session_maker
    ) -> None:
        """A changing package apply's binding write reads no aggregate row.

        The instance keeps ten other charts' retained rows (40 in total) while
        one missing chart is repaired, so the update seam runs against a
        populated dashboard. The assertions are on the update call itself; the
        apply's package queries stay outside this boundary.
        """
        from sqlalchemy import delete

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.models.filters import Filter
        from mkobi.db.models.graphs import Graph
        from mkobi.db.models.layout import Layout
        from mkobi.db.models.user import User
        from mkobi.models.dashboard_package import DashboardPackageApplyRequest
        from mkobi.models.enums import UserRole
        from mkobi.services.dashboard_package_service import DashboardPackageService
        from mkobi.services.managed_dashboard_guard import (
            ManagedDashboardGuard,
            package_binding,
        )

        actor = uuid4()
        async with async_session_maker() as db:
            db.add(
                User(
                    id=actor,
                    email=f"{actor}@update-seam.example.com",
                    password_hash="unused",
                    role=UserRole.ADMIN,
                )
            )
            await db.commit()
        service = DashboardPackageService(ManagedDashboardGuard(actor_user_id=actor))
        dashboard_id: UUID | None = None
        original_update = service.dashboard_repo.update
        try:
            async with async_session_maker() as db:
                first = await service.apply(
                    "theiss", DashboardPackageApplyRequest(), db
                )
                await db.commit()
            dashboard_id = first.dashboard_id
            graph_ids = list(first.binding.runtime_ids.graphs.values())

            # Retained volume on the live instance, as an import leaves it.
            async with async_session_maker() as db:
                db.add_all([
                    AggregatedData(
                        dashboard_id=dashboard_id,
                        graph_id=graph_id,
                        dims={"category": f"seam-{index}"},
                        metrics={"value": index},
                    )
                    for graph_id in graph_ids
                    for index in range(4)
                ])
                await db.commit()

            async with async_session_maker() as db:
                doomed = await db.get(Graph, graph_ids[0])
                assert doomed is not None
                await db.delete(doomed)
                await db.commit()
            async with async_session_maker() as db:
                retained_before = await db.scalar(
                    select(func.count())
                    .select_from(AggregatedData)
                    .where(AggregatedData.dashboard_id == dashboard_id)
                )

            async with async_session_maker() as db:
                connection = (await db.connection()).sync_connection
                seam: dict[str, list[str]] = {}

                async def instrumented_update(session, *args, **kwargs):
                    """Slice the shared capture to exactly this repository call."""
                    start = len(counter.statements)
                    result = await original_update(session, *args, **kwargs)
                    seam["statements"] = counter.statements[start:]
                    return result

                with _StatementCounter(connection) as counter:
                    service.dashboard_repo.update = instrumented_update  # type: ignore[method-assign]
                    applied = await service.apply(
                        "theiss",
                        DashboardPackageApplyRequest(dashboard_id=dashboard_id),
                        db,
                    )
                    await db.commit()

            assert applied.changed
            assert applied.binding.definition_revision == 2
            assert len(applied.binding.runtime_ids.graphs) == 8

            statements = [_normalize(statement) for statement in seam["statements"]]
            assert statements, "the apply did not reach the update seam"
            assert not [s for s in statements if "from aggregated_data" in s.lower()], (
                statements
            )
            for fragment in (
                "from graphs",
                "from processing_logs",
                "from dashboard_filter_values",
                "from users",
                "from filters",
                "from processing_configs",
                "from dashboard_access",
                "from registration_requests",
            ):
                assert not [s for s in statements if fragment in s.lower()], statements
            assert [s for s in statements if s.startswith("UPDATE dashboards")], (
                statements
            )
            assert (
                len([s for s in statements if s.startswith("SELECT dashboards")]) == 2
            ), statements

            async with async_session_maker() as db:
                dashboard = await db.get(Dashboard, dashboard_id)
                assert dashboard is not None
                assert package_binding(dashboard.config).definition_revision == 2
                retained_after = await db.scalar(
                    select(func.count())
                    .select_from(AggregatedData)
                    .where(AggregatedData.dashboard_id == dashboard_id)
                )
            assert retained_after == retained_before == (len(graph_ids) - 1) * 4
        finally:
            service.dashboard_repo.update = original_update  # type: ignore[method-assign]
            if dashboard_id is not None:
                async with async_session_maker() as db:
                    dashboard = await db.get(Dashboard, dashboard_id)
                    if dashboard is not None:
                        await db.delete(dashboard)
                    await db.execute(
                        delete(Filter).where(
                            Filter.name.startswith(f"pkg.{dashboard_id}.")
                        )
                    )
                    await db.execute(
                        delete(Layout).where(
                            Layout.name.startswith(f"pkg.{dashboard_id}.")
                        )
                    )
                    await db.execute(delete(User).where(User.id == actor))
                    await db.commit()


class TestSiblingMetadataRelationshipRefusals:
    """The five sibling metadata/status reads stay bounded as aggregates grow.

    ``Layout.dashboards``, ``Filter.dashboards``, ``ProcessingConfig.dashboard``,
    ``ProcessingLog.dashboard`` and ``RegistrationRequest.reviewer`` are all
    ``lazy="selectin"``. An unadorned read of any of these rows therefore loads
    the related ``Dashboard`` (or ``User``) and, through its own eager tree, the
    retained aggregate volume -- so the statement count and identity map grew
    with stored rows. Each repository now refuses the relationship no DTO reads
    (the ``dashboard_repo._metadata_only`` convention); ``ProcessingLog`` still
    serves ``dashboard_name``, but from a joined scalar.

    These tests pin the fix at the repository boundary: the read stays at one
    statement, no ``Dashboard``/``Graph``/``AggregatedData`` entity is
    materialised, the statement count and identity-map contents do not move
    between 2 and 40 aggregate rows, the refused attribute raises
    ``InvalidRequestError``, and the log reads still return the dashboard name.
    """

    AGGREGATE_ENTITIES = ("Dashboard", "Graph", "AggregatedData")

    async def _seed(
        self, async_db_session, owner_id: UUID, *, rows: int
    ) -> dict[str, UUID]:
        """One dashboard of ``rows`` aggregates plus one row per metadata table."""
        from mkobi.db.models.filters import Filter
        from mkobi.db.models.layout import Layout
        from mkobi.db.models.processing_configs import ProcessingConfig
        from mkobi.db.models.processing_logs import ProcessingLog
        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.models.enums import FilterType, ProcessingStatus, RegistrationStatus

        dashboard_id, _graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, owner_id, rows=rows
        )

        suffix = uuid4().hex[:8]
        layout = Layout(name=f"meta-layout-{suffix}", definition={"grid": []})
        filter_obj = Filter(
            name=f"meta-filter-{suffix}",
            type=FilterType.SELECT,
            config={"field": "category"},
        )
        config = ProcessingConfig(
            dashboard_id=dashboard_id, settings={"loader": "meta"}
        )
        log = ProcessingLog(
            dashboard_id=dashboard_id,
            status=ProcessingStatus.COMPLETED,
            message="meta log",
            started_at=datetime.now(),
        )
        request = RegistrationRequest(
            email=f"meta-{suffix}@example.com",
            status=RegistrationStatus.PENDING,
            reviewed_by=owner_id,
        )
        async_db_session.add_all([layout, filter_obj])
        await async_db_session.flush()
        async_db_session.add_all([config, log, request])
        await DashboardFilterRepository().bind_filter(
            dashboard_id, filter_obj.id, async_db_session
        )
        await async_db_session.execute(
            update(Dashboard)
            .where(Dashboard.id == dashboard_id)
            .values(layout_id=layout.id)
        )
        await async_db_session.commit()
        return {
            "owner_id": owner_id,
            "dashboard_id": dashboard_id,
            "layout_id": layout.id,
            "filter_id": filter_obj.id,
            "log_id": log.id,
            "request_id": request.id,
        }

    @staticmethod
    def _reads(ids: dict[str, UUID], session) -> dict[str, Any]:
        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.db.repositories.layout_repo import LayoutRepository
        from mkobi.db.repositories.processing_config_repo import (
            ProcessingConfigRepository,
        )
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import DashboardPermission
        from mkobi.services.managed_dashboard_guard import (
            ManagedDashboardGuard,
            read_dashboard_config,
        )

        async def _guard_authorize() -> bool:
            await ManagedDashboardGuard(actor_user_id=ids["owner_id"]).authorize(
                session, ids["dashboard_id"], DashboardPermission.VIEW
            )
            return True

        return {
            # Plan-03 counterparts: the identity select behind the auth gate's
            # fetch, the guard's scalar role/active/password check, and the
            # shared scalar config read.
            "identity": lambda: UserRepository().get(ids["owner_id"], session),
            "guard_authorize": _guard_authorize,
            "dashboard_config": lambda: read_dashboard_config(
                ids["dashboard_id"], session
            ),
            # The five metadata repositories of PERF-201.
            "layout": lambda: LayoutRepository().get(ids["layout_id"], session),
            "filter": lambda: FilterRepository().get(ids["filter_id"], session),
            "processing_config": lambda: ProcessingConfigRepository().get(
                ids["dashboard_id"], session
            ),
            "processing_log": lambda: ProcessingLogRepository().get_by_id(
                ids["log_id"], session
            ),
            "registration_request": lambda: RegistrationRequestRepository().get_by_id(
                ids["request_id"], session
            ),
        }

    @staticmethod
    def _loaded_types(session) -> set[str]:
        return {type(obj).__name__ for obj in session.identity_map.values()}

    @staticmethod
    def _assert_no_aggregate_statements(counter: "_StatementCounter") -> None:
        assert counter.count_matching("from aggregated_data") == 0, counter.statements
        assert counter.count_matching("from graphs") == 0, counter.statements

    async def test_statement_count_and_identity_map_stay_flat_as_rows_grow(
        self, async_db_session, test_user: dict
    ) -> None:
        """Every family read issues one statement with 1 and with 40 aggregate rows.

        The family is PERF-201's five metadata repositories *and* the plan-03
        identity counterparts: ``UserRepository._identity_select`` (through
        ``get``), ``ManagedDashboardGuard.authorize`` and
        ``read_dashboard_config``. The rows belong to the dashboard the identity
        read would cascade into before plan 03's ``raiseload``, so the empty
        aggregate identity map asserted below is not vacuous.
        """
        observed: dict[int, dict[str, tuple[int, frozenset[str]]]] = {}
        for rows in (1, 40):
            ids = await self._seed(async_db_session, test_user["id"], rows=rows)
            connection = (await async_db_session.connection()).sync_connection
            per_read: dict[str, tuple[int, frozenset[str]]] = {}
            for name, read in self._reads(ids, async_db_session).items():
                async_db_session.expunge_all()
                with _StatementCounter(connection) as counter:
                    result = await read()
                assert result is not None
                if name == "identity":
                    # The narrower identity select still serves the UserRead DTO,
                    # and no credential column leaks through it.
                    dumped = result.model_dump()
                    assert result.id == ids["owner_id"]
                    assert "password" not in dumped
                    assert "password_hash" not in dumped
                if name == "dashboard_config":
                    # The shared scalar read still applies the compatibility rule.
                    assert result["graph_types"] == ["bar"]
                self._assert_no_aggregate_statements(counter)
                assert len(counter.statements) == 1, (name, counter.statements)
                loaded = self._loaded_types(async_db_session)
                assert loaded.isdisjoint(self.AGGREGATE_ENTITIES), (name, loaded)
                per_read[name] = (len(counter.statements), frozenset(loaded))
            observed[rows] = per_read

        for name in observed[1]:
            assert observed[1][name] == observed[40][name], (
                name,
                observed[1][name],
                observed[40][name],
            )

    async def test_identity_gate_read_is_metered_on_the_gates_own_session(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_session_maker,
        test_user: dict,
    ) -> None:
        """The auth gate's identity read is metered on the gate's own session.

        Instrumentation choice: this suite meters the **auth gate's own
        short-lived session** (the first option), not the engine. In production
        the gate opens that session through ``api.deps.IdentitySessionFactory``,
        so a counter bound to the request session's connection cannot observe the
        read. This test replaces the fixture's lent-session override with a
        genuinely separate session -- the production shape -- and proves both
        halves:

        * the gate-session counter records exactly one ``FROM users`` identity
          read (positive), and
        * the request-session counter records none (negative), so an instrument
          that watched only the request session would leave the read unmetered.

        The ``request + gate == 1`` assertion is the explicit gate: it fails if
        the gate's identity read is not metered. The set of ORM objects the gate
        session loads is also asserted aggregate-free, so the dashboard this admin
        owns (with its five retained rows) is not hydrated by the gate read.
        """
        from contextlib import asynccontextmanager

        from mkobi.api.deps import get_identity_session_factory
        from mkobi.main import app

        dashboard_id, _graph_id = await _setup_dashboard_with_aggregates(
            async_db_session, test_user["id"], rows=5
        )

        gate: dict[str, Any] = {}

        @asynccontextmanager
        async def instrumented_identity_session():
            """The gate's own session, with a counter bound to its connection."""
            from sqlalchemy import event

            async with async_session_maker() as identity_session:
                connection = (await identity_session.connection()).sync_connection
                loaded_types: set[str] = set()

                def _record_loaded(session, instance) -> None:
                    # ``loaded_as_persistent`` fires as each ORM object enters the
                    # session, so a ``selectin`` cascade would be recorded even if
                    # the instance is later garbage-collected out of the (weakly
                    # referenced) identity map.
                    loaded_types.add(type(instance).__name__)

                event.listen(
                    identity_session.sync_session,
                    "loaded_as_persistent",
                    _record_loaded,
                )
                try:
                    with _StatementCounter(connection) as gate_counter:
                        gate["counter"] = gate_counter
                        gate["loaded"] = loaded_types
                        yield identity_session
                finally:
                    event.remove(
                        identity_session.sync_session,
                        "loaded_as_persistent",
                        _record_loaded,
                    )

        app.dependency_overrides[get_identity_session_factory] = lambda: (
            instrumented_identity_session
        )

        request_connection = (await async_db_session.connection()).sync_connection
        with _StatementCounter(request_connection) as request_counter:
            response = await authenticated_client.get(f"/dashboards/{dashboard_id}")

        assert response.status_code == status.HTTP_200_OK, response.text

        gate_counter = gate.get("counter")
        assert isinstance(gate_counter, _StatementCounter), (
            "the auth gate did not open the instrumented identity session; "
            "its identity read is unmetered"
        )

        request_identity = request_counter.count_matching("from users")
        gate_identity = gate_counter.count_matching("from users")
        # Negative: the request-session instrument cannot see the gate's read ...
        assert request_identity == 0, request_counter.statements
        # ... so the gate-session instrument is the one that meters it.
        assert gate_identity == 1, gate_counter.statements
        # Explicit gate: the family measures exactly one identity read, and it is
        # the gate's. An unmetered gate read would make this zero.
        assert request_identity + gate_identity == 1, (
            "the gate's identity read is unmetered: "
            f"request={request_identity} gate={gate_identity}"
        )

        normalized_gate = [
            _normalize(statement) for statement in gate_counter.statements
        ]
        identity_sql = next(
            statement
            for statement in normalized_gate
            if " from users " in f" {statement.lower()} "
        )
        assert identity_sql.startswith("SELECT users."), identity_sql
        assert "users.id =" in identity_sql, identity_sql
        assert " JOIN " not in identity_sql, identity_sql

        loaded = gate["loaded"]
        assert loaded.isdisjoint(self.AGGREGATE_ENTITIES), loaded
        assert "User" in loaded, loaded
        self._assert_no_aggregate_statements(gate_counter)

    async def test_refused_relationships_raise_instead_of_loading(
        self, async_db_session, test_user: dict
    ) -> None:
        """Touching a refused relationship raises ``InvalidRequestError``."""
        from sqlalchemy.exc import InvalidRequestError

        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.db.repositories.layout_repo import LayoutRepository
        from mkobi.db.repositories.processing_config_repo import (
            ProcessingConfigRepository,
        )
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        ids = await self._seed(async_db_session, test_user["id"], rows=2)
        async_db_session.expunge_all()

        layout = await LayoutRepository().get(ids["layout_id"], async_db_session)
        with pytest.raises(InvalidRequestError):
            _ = layout.dashboards

        filter_obj = await FilterRepository().get(ids["filter_id"], async_db_session)
        with pytest.raises(InvalidRequestError):
            _ = filter_obj.dashboards

        config = await ProcessingConfigRepository().get(
            ids["dashboard_id"], async_db_session
        )
        with pytest.raises(InvalidRequestError):
            _ = config.dashboard

        request = await RegistrationRequestRepository().get_by_id(
            ids["request_id"], async_db_session
        )
        with pytest.raises(InvalidRequestError):
            _ = request.reviewer

    async def test_log_reads_serve_the_joined_dashboard_name_without_the_entity(
        self, async_db_session, test_user: dict
    ) -> None:
        """All four log reads return ``dashboard_name`` from ``dashboards.name``."""
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.processing_logs import ProcessingLogFilter

        ids = await self._seed(async_db_session, test_user["id"], rows=2)
        dashboard_name = await async_db_session.scalar(
            select(Dashboard.name).where(Dashboard.id == ids["dashboard_id"])
        )
        repo = ProcessingLogRepository()
        reads = {
            "get_by_id": lambda: repo.get_by_id(ids["log_id"], async_db_session),
            "get_by_dashboard": lambda: repo.get_by_dashboard(
                ids["dashboard_id"], async_db_session
            ),
            "get_filtered": lambda: repo.get_filtered(
                ProcessingLogFilter(dashboard_id=ids["dashboard_id"]),
                async_db_session,
            ),
            "get_latest_by_dashboard": lambda: repo.get_latest_by_dashboard(
                ids["dashboard_id"], async_db_session
            ),
        }
        connection = (await async_db_session.connection()).sync_connection
        for name, read in reads.items():
            async_db_session.expunge_all()
            with _StatementCounter(connection) as counter:
                result = await read()
            self._assert_no_aggregate_statements(counter)
            assert "Dashboard" not in self._loaded_types(async_db_session), (
                name,
                counter.statements,
            )
            entries = result if isinstance(result, list) else [result]
            target = next(entry for entry in entries if entry.id == ids["log_id"])
            assert target.dashboard_name == dashboard_name, (name, counter.statements)
