"""Task 193: the legacy aggregate read refuses a package-bound dashboard.

``GET /api/v1/data/aggregated`` is a flat scalar projection of retained rows:
``GraphDataResponse.data`` is ``list[dict[str, int | float | str]]``. A managed
dashboard's rows carry a server-calculated chart result and the reserved
``__mkobi_coverage`` object, so the projection cannot serve it -- on a populated
managed dashboard it used to answer ``404 NOT_FOUND`` ("Requested data not
found") for a dashboard that exists and is readable.

The accepted contract (``.ai/research/191-managed-coverage-legacy-response.md``
§10) replaces that with a typed refusal: ``409`` ``application/problem+json``,
code ``DASHBOARD_PACKAGE_QUERY_REQUIRED``, whose ``details.use`` names the
package-query operation. The precedence is part of the contract, not an
implementation detail:

1. authentication and ``VIEW`` permission (403),
2. filter admissibility (422),
3. a supplied graph's lookup and ownership (404 ``GRAPH_NOT_FOUND``, identical
   for a missing and a foreign graph),
4. the package-binding refusal (409),
5. and only then any ``aggregated_data`` statement.

These tests pin that order through the HTTP surface, prove the refusal issues
zero aggregate statements and loads no ``Dashboard`` entity for binding
detection, and pin both unmanaged forms' bodies byte-for-byte.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import delete

from mkobi.core.security import create_access_token
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.models.user import User
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import ErrorCode, GraphType, UserRole
from tests.dashboard_packages import query_fixtures as fx
from tests.template_release_support import THEISS_RELEASE_ID
from tests.test_aggregated_read_path import (
    _assert_compatibility_projection,
    _normalize,
    _StatementCounter,
)

#: The exact problem document §10.1 fixes. ``details.use.path`` is the route
#: *template* the caller must use, never an interpolated id.
EXPECTED_PROBLEM: dict[str, Any] = {
    "type": "https://api.mkobi.com/errors/dashboard_package_query_required",
    "title": "Managed dashboard requires package query",
    "status": 409,
    "detail": (
        "This dashboard is package-bound, so the legacy aggregate projection "
        "cannot serve it. Read it with "
        "POST /api/v1/dashboards/{dashboard_id}/package-query"
    ),
    "code": "DASHBOARD_PACKAGE_QUERY_REQUIRED",
    "details": {
        "use": {
            "method": "POST",
            "path": "/api/v1/dashboards/{dashboard_id}/package-query",
            "contract": "docs/02-dashboards/dashboards-managed-query-api.md",
        }
    },
}

PROBLEM_JSON = "application/problem+json"

_DOC_ROOT = Path(__file__).resolve().parents[2] / "docs"

# Deterministic unmanaged byte pin: fixed primary keys, fixed row ids and a
# stored graph config, so the expected bodies are literals captured from the
# pre-change endpoint (task 193 STEP 0) rather than re-derived by the code the
# test guards.
PINNED_DASHBOARD = UUID("19300000-0000-4000-8000-000000000101")
PINNED_GRAPH = UUID("19300000-0000-4000-8000-000000000102")
PINNED_ROW_IDS = (9_000_000_001, 9_000_000_002)

#: The pre-change body for the dashboard-wide form. The single-graph form
#: served the same bytes on this one-graph fixture.
PINNED_BODY = (
    b'{"graphs":[{"graph_id":"19300000-0000-4000-8000-000000000102",'
    b'"type":"bar","name":"pinned graph","data":[{"category":"A","revenue":10},'
    b'{"category":"B","revenue":20}],"metrics":["revenue"],'
    b'"dimensions":["category"],"returned_rows":2,"total_rows":2,'
    b'"rows_truncated":false,"layout":{"title":"Pinned"},'
    b'"config":{"title":"Pinned","layout":{"title":"Pinned"}}}],'
    b'"total_rows":2,"truncated":false}'
)


def _read_doc(relative: str) -> str:
    return (_DOC_ROOT / relative).read_text(encoding="utf-8")


async def _drop_managed_rows(maker: Any, dashboard_id: UUID, actor: UUID) -> None:
    """Remove every durable row the managed fixtures create (they commit)."""
    async with maker() as db:
        await db.execute(
            delete(AggregatedData).where(AggregatedData.dashboard_id == dashboard_id)
        )
        await db.execute(delete(Dashboard).where(Dashboard.id == dashboard_id))
        await db.execute(
            delete(Filter).where(Filter.name.startswith(f"pkg.{dashboard_id}."))
        )
        await db.execute(
            delete(Layout).where(Layout.name.startswith(f"pkg.{dashboard_id}."))
        )
        await db.execute(delete(User).where(User.id == actor))
        await db.commit()


@pytest.fixture
async def populated_managed_env(async_session_maker) -> AsyncIterator[Any]:
    """A real Theiss-managed dashboard with coverage-shaped retained rows.

    One row per graph carries the reserved coverage object together with JSON
    ``null`` measures, so the fixture is populated in the exact shape the worker
    writes -- the shape that used to make the legacy projection answer 404.
    """
    actor = uuid4()
    async with async_session_maker() as db:
        db.add(
            User(
                id=actor,
                email=f"{actor}@legacy-refusal.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    result = await fx.activated(async_session_maker, actor)
    async with async_session_maker() as db:
        payload = [
            fx.observed_row(fx.CURRENT_ROWS[0], covered=("RtgPerSum",)),
            fx.observed_row(fx.CURRENT_ROWS[1]),
            fx.observed_row(fx.CURRENT_ROWS[2]),
        ]
        fx.insert_observed(
            db, result.dashboard_id, result.binding.runtime_ids.graphs, payload
        )
        await db.commit()
    try:
        yield result
    finally:
        await _drop_managed_rows(async_session_maker, result.dashboard_id, actor)


@pytest.fixture
async def empty_managed_env(async_session_maker) -> AsyncIterator[Any]:
    """A package-bound dashboard with no retained rows at all."""
    actor = uuid4()
    async with async_session_maker() as db:
        db.add(
            User(
                id=actor,
                email=f"{actor}@legacy-empty.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    result = await fx.activated(async_session_maker, actor)
    try:
        yield result
    finally:
        await _drop_managed_rows(async_session_maker, result.dashboard_id, actor)


def _mapped_graph(result: Any) -> UUID:
    return next(iter(result.binding.runtime_ids.graphs.values()))


async def _set_reupload_required(maker: Any, dashboard_id: UUID) -> None:
    async with maker() as db:
        dashboard = await db.get(Dashboard, dashboard_id)
        assert dashboard is not None
        dashboard.config = {
            **dashboard.config,
            "package_data_state": {"status": "reupload_required"},
        }
        await db.commit()


class TestManagedDashboardRefusal:
    """Both legacy forms refuse a package-bound dashboard with the same body."""

    async def test_both_forms_return_the_identical_problem_document(
        self, populated_managed_env, authenticated_client: AsyncClient
    ) -> None:
        result = populated_managed_env
        dashboard_id = result.dashboard_id

        dashboard_wide = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )
        graph_form = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(dashboard_id),
                "graph_id": str(_mapped_graph(result)),
            },
        )

        for response in (dashboard_wide, graph_form):
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.headers["content-type"].startswith(PROBLEM_JSON)
            assert response.json() == EXPECTED_PROBLEM
            # The reserved internal bookkeeping never reaches a legacy body.
            assert "__mkobi_coverage" not in response.text

        # Not merely equivalent: the same problem document, byte for byte.
        assert dashboard_wide.content == graph_form.content

    async def test_empty_but_package_bound_dashboard_also_refuses(
        self, empty_managed_env, authenticated_client: AsyncClient
    ) -> None:
        result = empty_managed_env
        dashboard_id = result.dashboard_id

        dashboard_wide = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )
        graph_form = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(dashboard_id),
                "graph_id": str(_mapped_graph(result)),
            },
        )

        for response in (dashboard_wide, graph_form):
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.json() == EXPECTED_PROBLEM
        assert dashboard_wide.content == graph_form.content

    async def test_refusal_issues_no_aggregate_statement_and_no_entity_load(
        self,
        populated_managed_env,
        authenticated_client: AsyncClient,
        async_db_session,
    ) -> None:
        """Zero ``aggregated_data`` statements, and binding read from one scalar.

        The listener sees every statement the request issues on the test
        session's own connection. A ``Dashboard`` entity load would project its
        columns; the projection assertion accepts exactly ``dashboards.config``.
        """
        result = populated_managed_env
        dashboard_id = result.dashboard_id

        connection = await async_db_session.connection()
        with _StatementCounter(connection.sync_connection) as counter:
            dashboard_wide = await authenticated_client.get(
                "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
            )
            graph_form = await authenticated_client.get(
                "/data/aggregated",
                params={
                    "dashboard_id": str(dashboard_id),
                    "graph_id": str(_mapped_graph(result)),
                },
            )

        assert dashboard_wide.status_code == status.HTTP_409_CONFLICT
        assert graph_form.status_code == status.HTTP_409_CONFLICT

        statements = [_normalize(statement) for statement in counter.statements]
        assert counter.count_matching("from aggregated_data") == 0, statements

        # One scalar config projection per request -- the binding decision --
        # and no entity load. A ``SELECT dashboards.*`` would fail the shape.
        config_reads = [
            statement
            for statement in statements
            if " from dashboards" in f" {statement.lower()} "
        ]
        assert len(config_reads) == 2, statements
        for statement in config_reads:
            _assert_compatibility_projection(statement)

        # The graph form resolved the supplied graph before refusing, so the
        # ownership check really ran ahead of the package refusal.
        assert counter.count_matching("from graphs") == 1, statements


class TestPrecedence:
    """Access, filters and graph ownership answer before the package refusal."""

    async def test_caller_without_view_is_refused_first(
        self,
        populated_managed_env,
        async_client: AsyncClient,
        async_db_session,
    ) -> None:
        result = populated_managed_env
        outsider = await UserRepository().create(
            db=async_db_session,
            email=f"legacy-outsider-{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        assert outsider is not None
        await async_db_session.flush()
        token = create_access_token({
            "user_id": str(outsider.id),
            "email": outsider.email,
        })

        response = await async_client.get(
            "/data/aggregated",
            params={"dashboard_id": str(result.dashboard_id)},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.headers["content-type"].startswith(PROBLEM_JSON)
        assert response.json()["code"] == "PERMISSION_DENIED"

    async def test_invalid_filters_shape_is_422_not_409(
        self, populated_managed_env, authenticated_client: AsyncClient
    ) -> None:
        result = populated_managed_env

        response = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(result.dashboard_id),
                "filters": "not-json",
            },
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR

    async def test_unevaluable_filter_value_is_422_not_409(
        self,
        empty_managed_env,
        authenticated_client: AsyncClient,
        async_session_maker,
    ) -> None:
        """Admissibility still reads the dashboard's own declared filter types."""
        result = empty_managed_env
        async with async_session_maker() as db:
            dashboard = await db.get(Dashboard, result.dashboard_id)
            assert dashboard is not None
            dashboard.config = {
                **dashboard.config,
                "filters": [{"field": "channel", "type": "range"}],
            }
            await db.commit()

        response = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(result.dashboard_id),
                "filters": '{"channel": "C1"}',
            },
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        problem = response.json()
        assert problem["code"] == ErrorCode.VALIDATION_ERROR
        assert problem["details"]["filter"] == "channel"

    async def test_missing_and_foreign_graph_answer_the_same_graph_not_found(
        self,
        populated_managed_env,
        authenticated_client: AsyncClient,
        async_db_session,
    ) -> None:
        result = populated_managed_env
        foreign_dashboard = UUID("19300000-0000-4000-8000-000000000701")
        foreign_graph = UUID("19300000-0000-4000-8000-000000000702")
        async_db_session.add(
            Dashboard(
                id=foreign_dashboard,
                name=f"legacy-foreign-{uuid4().hex[:8]}",
                config={"graph_types": ["bar"]},
                template_release_id=THEISS_RELEASE_ID,
            )
        )
        async_db_session.add(
            Graph(
                id=foreign_graph,
                dashboard_id=foreign_dashboard,
                name="foreign graph",
                type=GraphType.BAR,
                config={},
                dimensions=["category"],
                metrics=["revenue"],
            )
        )
        await async_db_session.flush()

        missing = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(result.dashboard_id),
                "graph_id": str(uuid4()),
            },
        )
        foreign = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(result.dashboard_id),
                "graph_id": str(foreign_graph),
            },
        )

        for response in (missing, foreign):
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert response.headers["content-type"].startswith(PROBLEM_JSON)
            assert response.json()["code"] == ErrorCode.GRAPH_NOT_FOUND
        # Existence of a graph elsewhere is not leaked through the body.
        assert missing.content == foreign.content

    async def test_reupload_required_binding_refuses_before_graph_ownership(
        self,
        populated_managed_env,
        authenticated_client: AsyncClient,
        async_session_maker,
        async_db_session,
    ) -> None:
        """The shared compatibility rule keeps its established position.

        ``DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`` is raised from filter
        admissibility, i.e. before a supplied graph is even looked up -- the
        legacy route's approved order for that state, unchanged here.
        """
        result = populated_managed_env
        await _set_reupload_required(async_session_maker, result.dashboard_id)

        connection = await async_db_session.connection()
        with _StatementCounter(connection.sync_connection) as counter:
            dashboard_wide = await authenticated_client.get(
                "/data/aggregated",
                params={"dashboard_id": str(result.dashboard_id)},
            )
            missing_graph = await authenticated_client.get(
                "/data/aggregated",
                params={
                    "dashboard_id": str(result.dashboard_id),
                    "graph_id": str(uuid4()),
                },
            )

        for response in (dashboard_wide, missing_graph):
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.headers["content-type"].startswith(PROBLEM_JSON)
            assert (
                response.json()["code"] == ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE
            )

        statements = [_normalize(statement) for statement in counter.statements]
        # Neither the aggregate read nor the graph lookup ran: compatibility is
        # decided before ownership for this state.
        assert counter.count_matching("from aggregated_data") == 0, statements
        assert counter.count_matching("from graphs") == 0, statements


class TestUnmanagedBodiesAreUnchanged:
    """Both unmanaged forms keep their pre-change bytes."""

    async def _seed_byte_pin(self, db: Any) -> None:
        db.add(
            Dashboard(
                id=PINNED_DASHBOARD,
                name=f"byte-pin-{uuid4().hex[:8]}",
                config={"graph_types": ["bar"]},
                template_release_id=THEISS_RELEASE_ID,
            )
        )
        db.add(
            Graph(
                id=PINNED_GRAPH,
                dashboard_id=PINNED_DASHBOARD,
                name="pinned graph",
                type=GraphType.BAR,
                config={"title": "Pinned", "layout": {"title": "Pinned"}},
                dimensions=["category"],
                metrics=["revenue"],
            )
        )
        db.add(
            AggregatedData(
                id=PINNED_ROW_IDS[0],
                dashboard_id=PINNED_DASHBOARD,
                graph_id=PINNED_GRAPH,
                dims={"category": "A"},
                metrics={"revenue": 10},
            )
        )
        db.add(
            AggregatedData(
                id=PINNED_ROW_IDS[1],
                dashboard_id=PINNED_DASHBOARD,
                graph_id=PINNED_GRAPH,
                dims={"category": "B"},
                metrics={"revenue": 20},
            )
        )
        await db.flush()

    async def test_both_forms_serve_the_pre_change_bytes(
        self, authenticated_client: AsyncClient, async_db_session
    ) -> None:
        await self._seed_byte_pin(async_db_session)

        dashboard_wide = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(PINNED_DASHBOARD)}
        )
        graph_form = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(PINNED_DASHBOARD),
                "graph_id": str(PINNED_GRAPH),
            },
        )

        assert dashboard_wide.status_code == status.HTTP_200_OK
        assert graph_form.status_code == status.HTTP_200_OK
        assert dashboard_wide.content == PINNED_BODY
        assert graph_form.content == PINNED_BODY


class TestPublishedContractAgreement:
    """The vocabulary, the OpenAPI document and the four documents agree."""

    def test_error_vocabulary_registers_status_and_title(self) -> None:
        from mkobi.utils.exceptions import (
            _ERROR_CODE_STATUS_MAP,
            _ERROR_CODE_TITLE_MAP,
        )

        code = ErrorCode.DASHBOARD_PACKAGE_QUERY_REQUIRED
        assert _ERROR_CODE_STATUS_MAP[code] == 409
        assert _ERROR_CODE_TITLE_MAP[code] == "Managed dashboard requires package query"

    def test_openapi_declares_the_conflict_problem_response(self) -> None:
        from mkobi.app import API_PREFIX
        from mkobi.main import app

        operation = app.openapi()["paths"][f"{API_PREFIX}/data/aggregated"]["get"]
        response = operation["responses"]["409"]
        content = response["content"]
        assert PROBLEM_JSON in content
        assert "application/json" not in content
        schema = content[PROBLEM_JSON]["schema"]
        assert schema["$ref"].endswith("/ErrorResponse")

    def test_four_documents_state_the_contract(self) -> None:
        owned = _read_doc("03-processing/processing-api.md")
        managed_query = _read_doc("02-dashboards/dashboards-managed-query-api.md")
        dashboards = _read_doc("02-dashboards/dashboards-api.md")
        error_format = _read_doc("08-security/error-format.md")

        for document in (owned, managed_query, dashboards, error_format):
            assert "DASHBOARD_PACKAGE_QUERY_REQUIRED" in document
        assert "/api/v1/dashboards/{dashboard_id}/package-query" in owned
        assert "409" in owned
        assert "Managed dashboard requires package query" in error_format
