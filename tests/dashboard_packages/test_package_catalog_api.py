"""Admin-authorized catalog route: authorization, RFC 9457 and route ordering.

The tests drive the mounted application so they prove the static ``/packages``
path is matched as a literal, not parsed as a dashboard UUID.
"""

from typing import Any

import pytest
from fastapi import status
from fastapi.routing import APIRoute
from httpx import AsyncClient

from mkobi.app import API_PREFIX
from mkobi.core.security import create_access_token
from mkobi.dashboard_packages import catalog, registry
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import EnvironmentEnum, ErrorCode, UserRole

CATALOG_PATH = "/dashboards/packages"


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch) -> None:
    """Each request rebuilds from the current trusted registrations."""
    monkeypatch.setattr(catalog, "_CACHE", None)


async def _token_for(async_db_session, email: str, role: UserRole) -> str:
    user = await UserRepository().create(
        db=async_db_session, email=email, password_hash="unused", role=role
    )
    await async_db_session.flush()
    return create_access_token({"user_id": str(user.id), "email": user.email})


class TestAdminSuccess:
    async def test_admin_receives_the_catalog_page(
        self, authenticated_client: AsyncClient
    ) -> None:
        response = await authenticated_client.get(CATALOG_PATH)
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        theiss = next(item for item in body["items"] if item["key"] == "theiss")
        assert theiss == {"key": "theiss", "title": "Theiss", "version": "2.0.0"}
        demo = next(item for item in body["items"] if item["key"] == "demo")
        assert demo == {"key": "demo", "title": "Demo", "version": "1.0.0"}
        assert body["total_count"] == len(registry.trusted_packages())
        assert body["offset"] == 0 and body["limit"] == 20

    async def test_production_environment_excludes_demo_from_catalog(
        self, authenticated_client: AsyncClient, monkeypatch
    ) -> None:
        from mkobi.api.routes import dashboard_package_catalog as route
        from mkobi.config import get_config

        production = get_config().model_copy(
            update={"environment": EnvironmentEnum.PRODUCTION}
        )
        monkeypatch.setattr(route, "get_config", lambda: production)
        response = await authenticated_client.get(CATALOG_PATH)
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert [item["key"] for item in body["items"]] == ["theiss"]
        assert body["total_count"] == 1
        assert "demo" not in response.text

    async def test_admin_query_search_and_bounds(
        self, authenticated_client: AsyncClient
    ) -> None:
        matched = await authenticated_client.get(
            CATALOG_PATH, params={"q": "  THEISS "}
        )
        assert matched.status_code == status.HTTP_200_OK
        assert [item["key"] for item in matched.json()["items"]] == ["theiss"]
        assert matched.json()["total_count"] == 1
        paged = await authenticated_client.get(
            CATALOG_PATH, params={"offset": 5, "limit": 1}
        )
        body = paged.json()
        assert body["items"] == [] and body["offset"] == 5 and body["limit"] == 1
        assert body["total_count"] == len(registry.trusted_packages())


class TestAuthorization:
    async def test_anonymous_is_rejected(self, async_client: AsyncClient) -> None:
        response = await async_client.get(CATALOG_PATH)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers["content-type"].startswith("application/problem+json")

    @pytest.mark.parametrize("role", [UserRole.EDITOR, UserRole.VIEWER])
    async def test_non_admin_is_refused(
        self, async_client: AsyncClient, async_db_session, role: UserRole
    ) -> None:
        token = await _token_for(
            async_db_session, f"catalog_{role.value}@example.com", role
        )
        response = await async_client.get(
            CATALOG_PATH, headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == ErrorCode.INSUFFICIENT_PERMISSIONS.value


class TestInvalidInputsAreProblemJson:
    @pytest.mark.parametrize(
        "params",
        [
            {"q": "x" * 201},
            {"offset": -1},
            {"limit": 0},
            {"limit": 101},
        ],
    )
    async def test_invalid_bounds_return_rfc9457(
        self, authenticated_client: AsyncClient, params: dict[str, Any]
    ) -> None:
        response = await authenticated_client.get(CATALOG_PATH, params=params)
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["code"] == ErrorCode.VALIDATION_ERROR.value
        assert any(error["loc"][-1] in params for error in body["errors"])


class TestRouteOrdering:
    def test_static_catalog_route_precedes_dynamic_dashboard_route(self) -> None:
        from mkobi.main import app

        catalog_index = next(
            index
            for index, route in enumerate(app.routes)
            if isinstance(route, APIRoute)
            and route.path == f"{API_PREFIX}{CATALOG_PATH}"
            and "GET" in (route.methods or set())
        )
        dynamic_index = next(
            index
            for index, route in enumerate(app.routes)
            if isinstance(route, APIRoute)
            and route.path == f"{API_PREFIX}/dashboards/{{dashboard_id}}"
            and "GET" in (route.methods or set())
        )
        assert catalog_index < dynamic_index

    async def test_packages_is_not_parsed_as_a_dashboard_uuid(
        self, authenticated_client: AsyncClient
    ) -> None:
        response = await authenticated_client.get(CATALOG_PATH)
        assert response.status_code == status.HTTP_200_OK
        assert "items" in response.json()
        # A UUID parse failure would answer 422 with a path-parameter error.
        assert ErrorCode.VALIDATION_ERROR.value not in response.text


class TestOpenAPIContract:
    def test_catalog_operation_is_documented_with_typed_page(self) -> None:
        from mkobi.main import app

        path = f"{API_PREFIX}{CATALOG_PATH}"
        operation = app.openapi()["paths"][path]["get"]
        success = operation["responses"][str(status.HTTP_200_OK)]
        ref = success["content"]["application/json"]["schema"]["$ref"]
        assert ref.endswith("/DashboardPackageCatalogPage")
        parameter_names = {param["name"] for param in operation["parameters"]}
        assert {"q", "offset", "limit"} <= parameter_names

    def test_catalog_operation_declares_auth_and_validation_failures(self) -> None:
        from mkobi.main import app

        operation = app.openapi()["paths"][f"{API_PREFIX}{CATALOG_PATH}"]["get"]
        for code in ("401", "403", "422"):
            assert code in operation["responses"]
        # The security requirement is declared, matching the AdminUser dependency.
        assert operation.get("security")
