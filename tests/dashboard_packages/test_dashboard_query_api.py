"""HTTP surface for the managed package-query route.

The route adds no logic: it takes the authenticated actor UUID from the request
session, delegates to the managed service and lets ``AppException`` propagate to
the RFC 7807 handler. These tests exercise the serialized response, the closed
request validation (422), the RFC 7807 generation conflict (409) with safe
details and the reviewed coverage metadata.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, create_autospec
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import delete, text

from mkobi.api.deps import get_current_user_dependency, get_dashboard_query_service
from mkobi.api.routes.dashboard_queries import router as query_router
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.db.models.user import User
from mkobi.models.enums import ErrorCode, UserRole
from mkobi.models.user import UserRead
from mkobi.services.dashboard_query_service import DashboardQueryService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import add_exception_handlers
from tests.dashboard_packages import query_fixtures as fx


@pytest.fixture
async def api_env(async_session_maker):
    actor = uuid4()
    async with async_session_maker() as db:
        db.add(
            User(
                id=actor,
                email=f"{actor}@api.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    result = await fx.activated(async_session_maker, actor)
    await fx.seed_bases(async_session_maker, result)
    service = fx.build_service(async_session_maker, actor)
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(query_router)
    app.dependency_overrides[get_dashboard_query_service] = lambda: service
    user = UserRead(
        id=actor,
        email=f"{actor}@api.example.com",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    app.dependency_overrides[get_current_user_dependency] = lambda: user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, async_session_maker, actor, service, result
    async with async_session_maker() as db:
        await db.execute(
            delete(AggregatedData).where(
                AggregatedData.dashboard_id == result.dashboard_id
            )
        )
        await db.execute(delete(Dashboard).where(Dashboard.id == result.dashboard_id))
        await db.execute(
            delete(Filter).where(Filter.name.startswith(f"pkg.{result.dashboard_id}."))
        )
        await db.execute(
            delete(Layout).where(Layout.name.startswith(f"pkg.{result.dashboard_id}."))
        )
        await db.execute(delete(User).where(User.id == actor))
        await db.commit()


@pytest.fixture
async def validation_client() -> AsyncIterator[tuple[AsyncClient, AsyncMock]]:
    """Run the request validator with no database or service dependencies."""
    actor = UserRead(
        id=uuid4(),
        email="query-validation@example.com",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    service = create_autospec(DashboardQueryService, instance=True)
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(query_router)
    app.dependency_overrides[get_dashboard_query_service] = lambda: service
    app.dependency_overrides[get_current_user_dependency] = lambda: actor
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, service.query


def _validation_error(response: Response, location: list[str], error_type: str) -> str:
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    problem = response.json()
    assert problem["status"] == 422
    assert problem["code"] == ErrorCode.VALIDATION_ERROR
    (error,) = problem["errors"]
    assert error["loc"] == location
    assert error["type"] == error_type
    assert "input" not in error
    return str(error["msg"])


async def test_post_package_query_returns_one_generation(api_env):
    """A successful request returns one generation with charts and coverage."""
    client, _, _, _, result = api_env
    body = {
        "audience": fx.AUDIENCE,
        "entity_scope": fx.entity_scope(entities=["A", "B"]),
    }
    response = await client.post(
        f"/dashboards/{result.dashboard_id}/package-query", json=body
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["entity_scope"] == {
        "dimension_mode": "brand",
        "category_ids": [],
        "entity_ids": ["A", "B"],
    }
    assert payload["generation"]["package_key"] == "theiss"
    assert len(payload["charts"]) == 11
    assert payload["coverage"]["coverage"] == "observed_only"
    assert payload["coverage"]["observed_start"] == "2025-01-06"
    assert payload["total_returned_rows"] == sum(
        c["returned_row_count"] for c in payload["charts"]
    )


async def test_missing_audience_is_422(
    validation_client: tuple[AsyncClient, AsyncMock],
) -> None:
    """A chart query without audience is refused by closed validation (422)."""
    client, query = validation_client
    response = await client.post(f"/dashboards/{uuid4()}/package-query", json={})
    assert "audience is required" in _validation_error(
        response, ["body"], "value_error"
    )
    query.assert_not_called()


async def test_unknown_field_is_422(
    validation_client: tuple[AsyncClient, AsyncMock],
) -> None:
    """An unknown request key is refused by the closed model."""
    client, query = validation_client
    graph_id = str(uuid4())
    response = await client.post(
        f"/dashboards/{uuid4()}/package-query",
        json={"audience": fx.AUDIENCE, "graph_id": graph_id},
    )
    _validation_error(response, ["body", "graph_id"], "extra_forbidden")
    assert graph_id not in response.text
    query.assert_not_called()


async def test_generation_conflict_is_rfc7807_409(api_env):
    """A stale expected generation returns the new 409 code, not incompatible."""
    client, _, _, _, result = api_env
    body = {
        "audience": fx.AUDIENCE,
        "chart_ids": [fx.chart_id_for(result.binding.snapshot, "G01")],
        "expected_generation": {
            "published_revision": 1,
            "reset_epoch": 0,
            "definition_revision": 1,
            "fingerprint": result.binding.fingerprint,
        },
    }
    response = await client.post(
        f"/dashboards/{result.dashboard_id}/package-query", json=body
    )
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    payload = response.json()
    assert payload["code"] == ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT
    assert payload["details"]["actual"]["published_revision"] is None
    assert payload["details"]["expected"]["published_revision"] == 1


async def test_incompatible_data_is_distinct_409(api_env):
    """Real retained-semantics drift yields the incompatible code, not conflict."""
    client, maker, _, _, result = api_env
    async with maker() as db:
        dashboard = await db.get(Dashboard, result.dashboard_id)
        dashboard.config = {
            **dashboard.config,
            "package_data_state": {"status": "reupload_required"},
        }
        await db.commit()
    response = await client.post(
        f"/dashboards/{result.dashboard_id}/package-query",
        json={
            "audience": fx.AUDIENCE,
            "chart_ids": [],
            "entity_scope": fx.entity_scope(),
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE


async def test_unknown_dashboard_is_404(api_env):
    """A missing dashboard returns 404 through the RFC 7807 handler."""
    client, _, _, _, _ = api_env
    response = await client.post(
        f"/dashboards/{uuid4()}/package-query",
        json={
            "audience": fx.AUDIENCE,
            "chart_ids": [],
            "entity_scope": fx.entity_scope(),
        },
    )
    assert response.status_code == 404
    assert response.json()["code"] == ErrorCode.DASHBOARD_NOT_FOUND


async def test_options_only_request_without_audience(api_env):
    """An options-only request (empty chart_ids) needs no audience and returns pages."""
    client, _, _, _, result = api_env
    body = {
        "chart_ids": [],
        "entity_scope": fx.entity_scope(),
        "options": [{"control_id": "entity_ids", "offset": 0, "limit": 2}],
    }
    response = await client.post(
        f"/dashboards/{result.dashboard_id}/package-query", json=body
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["charts"] == []
    assert payload["options"][0]["control_id"] == "entity_ids"
    assert payload["options"][0]["total_count"] == 2


async def test_context_controls_publish_context_slots(api_env):
    """Every control publishes the request slots its option context reads (374)."""
    client, _, _, _, result = api_env
    response = await client.post(
        f"/dashboards/{result.dashboard_id}/package-query",
        json={"chart_ids": [], "entity_scope": fx.entity_scope()},
    )
    assert response.status_code == 200
    controls = {
        control["control_id"]: control
        for control in response.json()["context"]["controls"]
    }
    assert controls["category"]["context_slots"] == ["audience", "date_interval"]
    assert controls["audience"]["context_slots"] == ["category_ids", "date_interval"]
    assert controls["entity_ids"]["context_slots"] == [
        "audience",
        "category_ids",
        "date_interval",
        "dimension_mode",
    ]
    assert controls["profile-year"]["context_slots"] == [
        "audience",
        "category_ids",
        "date_interval",
    ]
    assert controls["period"]["context_slots"] == ["audience", "category_ids"]
    assert controls["rating"]["context_slots"] == []
    assert controls["dimension_mode"]["context_slots"] == []


async def test_statement_timeout_is_rfc7807_503(api_env):
    """A managed statement timeout is an RFC 7807 503, never a generic 500.

    The strongest formulation: a real service endpoint is driven over HTTP with
    a repository whose first read sleeps past a one-second statement timeout, so
    the genuine PostgreSQL cancellation path runs end to end. The served body is
    ``application/problem+json`` with ``SERVICE_UNAVAILABLE``, and no chart rows
    (no partial calculation) are present.
    """
    client, maker, actor, _, result = api_env
    service = DashboardQueryService(
        ManagedDashboardGuard(actor_user_id=actor),
        session_factory=fx.snapshot_factory(maker),
        timeout_seconds=1,
    )
    service.repo = _SleepingRepository()
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(query_router)
    app.dependency_overrides[get_dashboard_query_service] = lambda: service
    user = UserRead(
        id=actor,
        email=f"{actor}@api.example.com",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    app.dependency_overrides[get_current_user_dependency] = lambda: user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as probe:
        response = await probe.post(
            f"/dashboards/{result.dashboard_id}/package-query",
            json={
                "audience": fx.AUDIENCE,
                "entity_scope": fx.entity_scope(entities=["A", "B"]),
            },
        )
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    payload = response.json()
    assert payload["code"] == ErrorCode.SERVICE_UNAVAILABLE
    assert payload["status"] == 503
    # No partially calculated response: the failure carries no chart data.
    assert "charts" not in payload
    assert "total_returned_rows" not in payload


class _SleepingRepository:
    """A repository whose first read sleeps past the snapshot's statement timeout.

    Issues a real ``pg_sleep`` so PostgreSQL cancels the statement with SQLSTATE
    ``57014``; the service must translate that server-side cancellation into
    ``SERVICE_UNAVAILABLE`` rather than the generic 500.
    """

    async def market_entity_rank(self, graph_id, dashboard_id, scope, budget, db):
        await db.execute(text("SELECT pg_sleep(30)"))
        return await self.latest_profile_year(graph_id, dashboard_id, scope, db), []

    async def latest_profile_year(self, graph_id, dashboard_id, scope, db):
        await db.execute(text("SELECT pg_sleep(30)"))
        return None

    async def annual_totals(self, graph_id, dashboard_id, scope, budget, db):
        await db.execute(text("SELECT pg_sleep(30)"))
        return 0, []


def _normalized_payload_of_size(target: int) -> dict:
    """Build a literal full-default payload using an independent UTF-8 encoder."""
    import json

    payload = {
        "chart_ids": [],
        "measure": None,
        "audience": None,
        "category": "X",
        "advertisers": ["é" * 256] * 2000,
        "date_interval": None,
        "display_brands": [],
        "profile_year": None,
        "active_week_threshold": None,
        "options": [],
        "expected_generation": None,
    }

    def size():
        return len(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        )

    while target - size() > 259:
        payload["advertisers"].append("x" * 256)
    remaining = target - size()
    if remaining >= 4:
        payload["advertisers"].append("x" * (remaining - 3))
    else:
        payload["category"] += "x" * remaining
    assert size() == target
    return payload


@pytest.mark.parametrize("byte_delta", [-1, 0, 1])
async def test_normalized_unicode_request_byte_boundary(api_env, byte_delta):
    """Defaults count toward 1 MiB and Unicode characters count as UTF-8 bytes."""
    import json

    from pydantic import ValidationError

    from mkobi.models.dashboard_query import DashboardPackageQueryRequest

    client, _, _, _, result = api_env
    payload = _normalized_payload_of_size(1048576 + byte_delta)
    assert len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) < 1048576
    minimal_payload = {
        key: value
        for key, value in payload.items()
        if key == "chart_ids" or (value is not None and value != [])
    }
    if byte_delta <= 0:
        request = DashboardPackageQueryRequest.model_validate(payload)
        assert len(request.model_dump_json().encode("utf-8")) == 1048576 + byte_delta
        assert DashboardPackageQueryRequest.model_validate(minimal_payload) == request
    else:
        with pytest.raises(ValidationError, match="normalized query exceeds"):
            DashboardPackageQueryRequest.model_validate(minimal_payload)
        response = await client.post(
            f"/dashboards/{result.dashboard_id}/package-query", json=minimal_payload
        )
        assert response.status_code == 422


@pytest.mark.parametrize(
    ("extra", "phrase"),
    [
        (
            {"profile_year": 2026},
            "all_profile_years cannot be combined with profile_year",
        ),
        (
            {"chart_ids": []},
            "all_profile_years requires at least one structure chart",
        ),
        (
            {"options": [{"control_id": "entity_ids"}]},
            "all_profile_years cannot be combined with options",
        ),
    ],
    ids=["profile-year", "options-only", "options"],
)
async def test_all_profile_years_model_validation_is_422(
    validation_client: tuple[AsyncClient, AsyncMock],
    extra: dict,
    phrase: str,
) -> None:
    """The model-level all-years refusals keep the closed 422 vocabulary."""
    client, query = validation_client
    body = {
        "audience": fx.AUDIENCE,
        "chart_ids": ["some-chart"],
        "all_profile_years": True,
        **extra,
    }
    if extra.get("chart_ids") == []:
        body.pop("audience", None)
    response = await client.post(
        f"/dashboards/{uuid4()}/package-query", json=body
    )
    message = _validation_error(response, ["body"], "value_error")
    assert phrase in message
    query.assert_not_called()


async def test_all_profile_years_service_refusal_is_rfc7807_422(api_env):
    """A mixed request is refused through the RFC 9457 handler at the boundary."""
    client, _, _, _, result = api_env
    g05 = fx.chart_id_for(result.binding.snapshot, "G05")
    g01 = fx.chart_id_for(result.binding.snapshot, "G01")
    body = {
        "audience": fx.AUDIENCE,
        "chart_ids": [g05, g01],
        "all_profile_years": True,
        "entity_scope": fx.entity_scope(),
    }
    response = await client.post(
        f"/dashboards/{result.dashboard_id}/package-query", json=body
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    payload = response.json()
    assert payload["status"] == 422
    assert payload["code"] == ErrorCode.VALIDATION_ERROR
    assert payload["detail"] == "all_profile_years supports only structure charts"
    assert payload["details"] == {"charts": [g01]}


async def test_all_profile_years_generation_conflict_is_409(api_env):
    """The all-years request keeps the existing generation fence."""
    client, _, _, _, result = api_env
    g05 = fx.chart_id_for(result.binding.snapshot, "G05")
    body = {
        "audience": fx.AUDIENCE,
        "chart_ids": [g05],
        "all_profile_years": True,
        "entity_scope": fx.entity_scope(),
        "expected_generation": {
            "published_revision": 1,
            "reset_epoch": 0,
            "definition_revision": 1,
            "fingerprint": result.binding.fingerprint,
        },
    }
    response = await client.post(
        f"/dashboards/{result.dashboard_id}/package-query", json=body
    )
    assert response.status_code == 409
    assert response.json()["code"] == (
        ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT
    )
