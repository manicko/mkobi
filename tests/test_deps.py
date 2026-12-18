"""Tests for api/deps.py FastAPI dependencies.

Tests for authentication, authorization, and dependency injection functions.
"""

from contextlib import aclosing, asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI, status
from httpx import ASGITransport, AsyncClient
from jose import jwt
from pytest_mock import MockerFixture
from sqlalchemy import delete, event, select, text
from sqlalchemy.exc import (
    InterfaceError,
    InvalidRequestError,
    OperationalError,
    StatementError,
    TimeoutError as SATimeoutError,
)
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from starlette.requests import Request as StarletteRequest

from mkobi.api.deps import (
    get_auth_service,
    get_current_user_dependency,
    get_dashboard_service,
    get_data_service,
    get_db_dependency,
    get_filter_service,
    get_graph_service,
    get_identity_session_factory,
    get_layout_service,
    get_redis_client_dependency,
    get_temp_password_store,
)
from mkobi.api.routes.dashboard_queries import router as query_router
from mkobi.config import get_config
from mkobi.core import security
from mkobi.core.security import (
    create_access_token,
    hash_password,
    revoke_all_user_tokens,
)
from mkobi.db import session as session_module
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.db.models.user import User
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.registration_request_repo import (
    RegistrationRequestRepository,
)
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.db.session import (
    get_dashboard_query_session,
    get_session,
    register_dashboard_query_ownership,
)
from mkobi.models.enums import ErrorCode, UserRole
from mkobi.models.user import UserRead
from mkobi.services.graph_service import GraphService
from mkobi.utils.exceptions import AppException, add_exception_handlers
from tests.conftest import build_test_access_token
from tests.dashboard_packages import query_fixtures as fx
from tests.template_release_support import THEISS_RELEASE_ID


class TestGetDbDependency:
    """Tests for get_db_dependency session lifecycle."""

    @pytest.mark.usefixtures("setup_test_database")
    async def test_get_db_session_usable(self, mocker: MockerFixture) -> None:
        """The real dependency yields a working session and closes it on exit."""
        async with aclosing(get_db_dependency()) as dependency:
            session = await anext(dependency)
            assert isinstance(session, AsyncSession)
            close_session = mocker.spy(session, "close")
            assert await session.scalar(text("SELECT 1")) == 1
            assert session.in_transaction()

            with pytest.raises(StopAsyncIteration):
                await anext(dependency)

        close_session.assert_awaited_once()
        assert not session.in_transaction()


class TestGetCurrentUserDependency:
    """Tests for get_current_user_dependency with token authentication."""

    async def test_valid_token_returns_user(
        self, async_client, test_user: dict
    ) -> None:
        """Test that valid token returns correct user data."""
        response = await async_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {test_user['token']}"},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["email"] == test_user["email"]
        assert data["role"] == test_user["role"]

    async def test_invalid_token_returns_401(self, async_client) -> None:
        """Test that invalid token returns 401."""
        response = await async_client.get(
            "/auth/me",
            headers={"Authorization": "Bearer invalid.token.here"},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_missing_token_returns_401(self, async_client) -> None:
        """Test that missing token returns 401."""
        response = await async_client.get("/auth/me")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_wrong_auth_scheme_returns_401(self, async_client) -> None:
        """Test that non-Bearer auth scheme returns 401."""
        response = await async_client.get(
            "/auth/me",
            headers={"Authorization": "Basic dGVzdDp0ZXN0"},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_missing_account_returns_401(self, async_client) -> None:
        """A still-valid token for a deleted account is refused as a credential."""
        token = create_access_token({
            "user_id": str(uuid4()),
            "email": "gone@example.com",
        })

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        body = response.json()
        assert body["code"] == ErrorCode.AUTHENTICATION_FAILED
        assert body["detail"] == "User not found"

    async def test_inactive_account_returns_401(
        self, async_client, async_db_session
    ) -> None:
        """A deactivated row is refused on the gate through the identity session."""
        user = await UserRepository().create(
            db=async_db_session,
            email="gate_inactive_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
            is_active=False,
        )
        await async_db_session.commit()
        token = create_access_token({"user_id": str(user.id), "email": user.email})

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        body = response.json()
        assert body["code"] == ErrorCode.AUTHENTICATION_FAILED
        assert body["detail"] == "User account is deactivated"

    async def test_revoked_token_returns_401(
        self, async_client, async_db_session
    ) -> None:
        """The revocation check still precedes the identity lookup."""
        user = await UserRepository().create(
            db=async_db_session,
            email="gate_revoked_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({"user_id": str(user.id), "email": user.email})
        app = async_client._transport.app  # type: ignore[attr-defined]
        await revoke_all_user_tokens(
            app.state.mock_redis, user.id, access_ttl=900, refresh_ttl=604800
        )

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == ErrorCode.TOKEN_REVOKED

    async def test_gate_compares_the_origin_not_the_issuance_time(
        self, async_client, async_db_session, monkeypatch
    ) -> None:
        """A refreshed family is withdrawn by its origin even with a newer iat."""
        user = await UserRepository().create(
            db=async_db_session,
            email="gate_origin_compare_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        base = security.current_time_millis()
        monkeypatch.setattr(security, "current_time_millis", lambda: base)
        token = build_test_access_token(
            {"user_id": str(user.id), "email": user.email},
            session_started_at=base - 60_000,
        )
        app = async_client._transport.app  # type: ignore[attr-defined]
        app.state.mock_redis._data[f"user_tokens_revoked:{user.id}"] = str(
            base - 30_000
        )

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == ErrorCode.TOKEN_REVOKED

    async def test_legacy_access_token_still_compares_its_signed_iat(
        self, async_client, async_db_session, monkeypatch
    ) -> None:
        """A token without the claim keeps the documented one-release fallback."""
        user = await UserRepository().create(
            db=async_db_session,
            email="gate_legacy_iat_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        base = security.current_time_millis()
        monkeypatch.setattr(security, "current_time_millis", lambda: base)
        config = get_config()
        legacy = jwt.encode(
            {
                "user_id": str(user.id),
                "email": user.email,
                "iat": base,
                "exp": datetime.now(UTC) + timedelta(minutes=5),
                "jti": uuid4().hex,
            },
            config.jwt.secret_key,
            algorithm=config.jwt.algorithm,
        )
        app = async_client._transport.app  # type: ignore[attr-defined]
        marker_key = f"user_tokens_revoked:{user.id}"
        app.state.mock_redis._data[marker_key] = str(base - 30_000)

        allowed = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {legacy}"}
        )
        assert allowed.status_code == status.HTTP_200_OK

        app.state.mock_redis._data[marker_key] = str(base + 30_000)
        revoked = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {legacy}"}
        )
        assert revoked.status_code == status.HTTP_401_UNAUTHORIZED
        assert revoked.json()["code"] == ErrorCode.TOKEN_REVOKED

    async def test_gate_rejects_a_future_dated_origin_claim(
        self, async_client, async_db_session, monkeypatch
    ) -> None:
        """A future-dated signed origin is an invalid credential."""
        user = await UserRepository().create(
            db=async_db_session,
            email="gate_future_origin_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        base = security.current_time_millis()
        monkeypatch.setattr(security, "current_time_millis", lambda: base)
        token = build_test_access_token(
            {"user_id": str(user.id), "email": user.email},
            session_started_at=base + 60_000,
        )

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == ErrorCode.INVALID_TOKEN

    async def test_forced_password_change_returns_403(
        self, async_client, async_db_session
    ) -> None:
        """The forced-password gate still refuses off the allow-list with 403."""
        user_repo = UserRepository()
        user = await user_repo.create(
            db=async_db_session,
            email="gate_forced_password_test@example.com",
            password_hash=hash_password("TempPass123!"),
            role=UserRole.VIEWER,
        )
        await user_repo.update(user.id, async_db_session, force_password_change=True)
        await async_db_session.commit()
        token = create_access_token({"user_id": str(user.id), "email": user.email})

        response = await async_client.get(
            f"/users/{user.id}", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED

    async def test_authenticated_write_route_commits_through_the_gate(
        self, async_client, async_db_session, async_session_maker, test_user: dict
    ) -> None:
        """A write route keeps its own committing session behind the new gate."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name="Gate Write Commit Test Dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        response = await async_client.put(
            f"/dashboards/{dashboard.id}",
            json={"description": "committed through the gate"},
            headers={"Authorization": f"Bearer {test_user['token']}"},
        )
        assert response.status_code == status.HTTP_200_OK

        try:
            async with async_session_maker() as observer:
                stored = await observer.scalar(
                    select(Dashboard.description).where(Dashboard.id == dashboard.id)
                )
            assert stored == "committed through the gate"
        finally:
            await async_db_session.execute(
                delete(Dashboard).where(Dashboard.id == dashboard.id)
            )
            await async_db_session.commit()


class _UnrevokedRedis:
    """Minimal revocation store double: no token and no marker are revoked."""

    class _Pipeline:
        async def __aenter__(self) -> "_UnrevokedRedis._Pipeline":
            return self

        async def __aexit__(self, *exc_info: object) -> bool:
            return False

        def exists(self, key: str) -> None:
            return None

        def get(self, key: str) -> None:
            return None

        async def execute(self) -> list[object]:
            return [0, None]

    def pipeline(self, transaction: bool = False) -> "_UnrevokedRedis._Pipeline":
        return self._Pipeline()


class TestIdentitySessionFactory:
    """The identity-session seam is overridable and resolves to the request source."""

    def test_factory_resolves_to_the_request_session_source(self) -> None:
        """Production default is the same session source ``get_db_dependency`` uses."""
        assert get_identity_session_factory() is get_session

    def test_factory_is_exported(self) -> None:
        """The public seam is part of the module's export contract."""
        import mkobi.api.deps as deps

        assert "get_identity_session_factory" in deps.__all__
        assert "IdentitySessionFactory" in deps.__all__


class TestIdentitySessionLifetime:
    """The gate owns exactly the identity session it opens, and nothing else."""

    async def test_lent_fixture_transaction_keeps_fixture_cleanup_ownership(
        self, async_client, async_db_session, test_user: dict, mocker: MockerFixture
    ) -> None:
        """A borrowed transaction is neither committed, rolled back nor closed."""
        commit = mocker.spy(async_db_session, "commit")
        rollback = mocker.spy(async_db_session, "rollback")
        close = mocker.spy(async_db_session, "close")

        uncommitted = User(
            id=uuid4(),
            email="lent_transaction_marker@example.com",
            password_hash="unused",
            role=UserRole.VIEWER,
        )
        async_db_session.add(uncommitted)
        await async_db_session.flush()

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {test_user['token']}"}
        )

        assert response.status_code == status.HTTP_200_OK
        commit.assert_not_awaited()
        rollback.assert_not_awaited()
        close.assert_not_awaited()
        # The borrowed session is still open and its open transaction intact:
        # a close would refuse the query, a rollback would drop the marker row.
        assert await async_db_session.scalar(text("SELECT 1")) == 1
        assert await async_db_session.get(User, uncommitted.id) is not None

    async def test_gate_closes_its_session_when_lookup_returns_none(
        self, async_client
    ) -> None:
        """The identity context exits before the missing-user verdict is raised."""
        app = async_client._transport.app  # type: ignore[attr-defined]
        steps: list[str] = []

        @asynccontextmanager
        async def tracking_factory():
            steps.append("enter")
            try:
                yield AsyncSession()
            finally:
                steps.append("exit")

        class _MissingUserAuthService:
            async def get_user_by_id(self, user_id: object, session: object):
                steps.append("lookup")
                return None

        request = StarletteRequest({
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/v1/dashboards",
            "raw_path": b"/api/v1/dashboards",
            "query_string": b"",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 123),
        })
        token = create_access_token({
            "user_id": str(uuid4()),
            "email": "missing@example.com",
        })

        with pytest.raises(AppException) as error:
            await get_current_user_dependency(
                request=request,
                token=token,
                identity_session_factory=tracking_factory,  # type: ignore[arg-type]
                redis_client=app.state.mock_redis,
                auth_service=_MissingUserAuthService(),  # type: ignore[arg-type]
            )

        assert error.value.code == ErrorCode.AUTHENTICATION_FAILED
        assert steps == ["enter", "lookup", "exit"]


class _RevokedRedis:
    """Revocation double that reports the presented token as revoked."""

    class _Pipeline:
        async def __aenter__(self) -> "_RevokedRedis._Pipeline":
            return self

        async def __aexit__(self, *exc_info: object) -> bool:
            return False

        def exists(self, key: str) -> None:
            return None

        def get(self, key: str) -> None:
            return None

        async def execute(self) -> list[object]:
            return [1, "1"]

    def pipeline(self, transaction: bool = False) -> "_RevokedRedis._Pipeline":
        return self._Pipeline()


class _UnreachableRedis:
    """Revocation double whose store cannot be read at all."""

    def pipeline(self, transaction: bool = False) -> object:
        raise ConnectionError("revocation store unreachable")


class _RaisingSessionContext:
    """Async context manager whose session acquisition fails with ``exc``."""

    def __init__(self, exc: BaseException) -> None:
        self._exc = exc

    async def __aenter__(self) -> object:
        raise self._exc

    async def __aexit__(self, *exc_info: object) -> bool:
        return False


@asynccontextmanager
async def _yield_borrowed_session():
    """Async context manager that lends an inert object to the lookup."""
    yield object()


class _StubAuthService:
    """Auth service double: returns a fixed user or raises a fixed error."""

    def __init__(self, result: object) -> None:
        self._result = result

    async def get_user_by_id(self, user_id: object, session: object) -> object:
        if isinstance(self._result, BaseException):
            raise self._result
        return self._result


class TestGateDependencyClassification:
    """The gate separates dependency availability from credential verdicts.

    Availability failures while opening the identity session or fetching the
    user must surface as a retryable 503 problem without a Bearer challenge.
    Statement construction, mapping and unrelated defects must reach the
    central 500 handler. Every credential outcome keeps its 401/403 challenge.
    """

    def _valid_token(self) -> str:
        return create_access_token({
            "user_id": str(uuid4()),
            "email": "gate-classification@example.com",
        })

    def _probe_client(
        self,
        *,
        identity_session_factory: object | None = None,
        auth_service: object | None = None,
        redis_client: object | None = None,
    ) -> AsyncClient:
        app = FastAPI()
        add_exception_handlers(app)
        app.dependency_overrides[get_redis_client_dependency] = (
            (lambda: redis_client) if redis_client is not None else _UnrevokedRedis
        )
        app.dependency_overrides[get_temp_password_store] = lambda: None
        if identity_session_factory is not None:
            app.dependency_overrides[get_identity_session_factory] = lambda: (
                identity_session_factory
            )
        if auth_service is not None:
            app.dependency_overrides[get_auth_service] = lambda: auth_service

        @app.get("/__probe__/gate")
        async def _probe(
            user: UserRead = Depends(get_current_user_dependency),
        ) -> dict[str, str]:
            return {"user_id": str(user.id)}

        return AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )

    async def _get(self, client: AsyncClient, token: str):
        return await client.get(
            "/__probe__/gate", headers={"Authorization": f"Bearer {token}"}
        )

    async def test_operational_error_during_session_acquisition_returns_503(
        self,
    ) -> None:
        """A connection-acquisition failure is a 503 dependency problem."""
        error = OperationalError("SELECT 1", {}, Exception("connection refused"))
        client = self._probe_client(
            identity_session_factory=lambda: _RaisingSessionContext(error),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.SERVICE_UNAVAILABLE.value

    async def test_pool_timeout_during_session_acquisition_returns_503(self) -> None:
        """Exhausting the pool's checkout timeout is a 503, not a credential."""
        error = SATimeoutError("QueuePool limit reached")
        client = self._probe_client(
            identity_session_factory=lambda: _RaisingSessionContext(error),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.SERVICE_UNAVAILABLE.value

    async def test_interface_error_during_user_fetch_returns_503(self) -> None:
        """An interface failure during the fetch is a 503 dependency problem."""
        error = InterfaceError("SELECT 1", {}, Exception("connection closed"))
        client = self._probe_client(
            identity_session_factory=lambda: _yield_borrowed_session(),
            auth_service=_StubAuthService(error),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.SERVICE_UNAVAILABLE.value

    async def test_revocation_store_outage_keeps_its_503_without_challenge(
        self,
    ) -> None:
        """The Redis revocation fault keeps its 503 and gains no challenge."""
        client = self._probe_client(redis_client=_UnreachableRedis())
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.SERVICE_UNAVAILABLE.value

    async def test_statement_error_from_fetch_reaches_central_500(self) -> None:
        """Statement construction faults are programming errors, not 401/503."""
        error = StatementError("bad bind", "SELECT 1", None, ValueError("x"))
        client = self._probe_client(
            identity_session_factory=lambda: _yield_borrowed_session(),
            auth_service=_StubAuthService(error),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.INTERNAL_ERROR.value

    async def test_invalid_request_error_from_fetch_reaches_central_500(self) -> None:
        """ORM misuse is a programming error, not a credential or availability."""
        error = InvalidRequestError("ORM misuse")
        client = self._probe_client(
            identity_session_factory=lambda: _yield_borrowed_session(),
            auth_service=_StubAuthService(error),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.INTERNAL_ERROR.value

    async def test_unrelated_service_error_from_fetch_reaches_central_500(
        self,
    ) -> None:
        """An unrelated service failure is not masked as a credential verdict."""
        client = self._probe_client(
            identity_session_factory=lambda: _yield_borrowed_session(),
            auth_service=_StubAuthService(RuntimeError("unexpected service failure")),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.INTERNAL_ERROR.value

    async def test_malformed_token_keeps_401_with_challenge(self) -> None:
        """An undecodable token stays a credential verdict with a challenge."""
        client = self._probe_client()
        async with client:
            response = await self._get(client, "invalid.token.here")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers.get("www-authenticate") == "Bearer"
        assert response.json()["code"] == ErrorCode.INVALID_TOKEN.value

    async def test_revoked_token_keeps_401_with_challenge(self) -> None:
        """A revoked token stays a credential verdict with a challenge."""
        client = self._probe_client(redis_client=_RevokedRedis())
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers.get("www-authenticate") == "Bearer"
        assert response.json()["code"] == ErrorCode.TOKEN_REVOKED.value

    async def test_missing_account_keeps_401_with_challenge(self) -> None:
        """A still-valid token for a deleted account keeps 401 with a challenge."""
        client = self._probe_client(
            identity_session_factory=lambda: _yield_borrowed_session(),
            auth_service=_StubAuthService(None),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers.get("www-authenticate") == "Bearer"
        assert response.json()["code"] == ErrorCode.AUTHENTICATION_FAILED.value

    async def test_inactive_account_keeps_401_with_challenge(self) -> None:
        """A deactivated account keeps its 401 credential verdict."""
        inactive = UserRead(
            id=uuid4(),
            email="inactive-gate@example.com",
            role=UserRole.VIEWER,
            is_active=False,
            force_password_change=False,
            created_at=datetime.now(),
        )
        client = self._probe_client(
            identity_session_factory=lambda: _yield_borrowed_session(),
            auth_service=_StubAuthService(inactive),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers.get("www-authenticate") == "Bearer"
        assert response.json()["code"] == ErrorCode.AUTHENTICATION_FAILED.value

    async def test_forced_password_change_keeps_403_without_challenge(self) -> None:
        """The forced-password refusal stays a 403 with no Bearer challenge."""
        forced = UserRead(
            id=uuid4(),
            email="forced-gate@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            force_password_change=True,
            created_at=datetime.now(),
        )
        client = self._probe_client(
            identity_session_factory=lambda: _yield_borrowed_session(),
            auth_service=_StubAuthService(forced),
        )
        async with client:
            response = await self._get(client, self._valid_token())

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.headers.get("www-authenticate") is None
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value


@pytest.fixture
async def pooled_session_source(async_test_engine, monkeypatch):
    """A real bounded pool wired as the production session source.

    The default identity factory and the package snapshot factory both resolve
    ``get_async_sessionlocal``, so patching it for this test routes both through
    one real pool whose checkout/check-in activity can be observed.
    """
    engine = create_async_engine(
        async_test_engine.url,
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )
    register_dashboard_query_ownership(engine)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def sessionlocal():
        return maker

    monkeypatch.setattr(session_module, "get_async_sessionlocal", sessionlocal)
    try:
        yield engine, maker
    finally:
        await engine.dispose()


async def test_gate_returns_identity_connection_before_package_snapshot(
    pooled_session_source, async_session_maker
) -> None:
    """The gate's connection checks in before the package snapshot checks out.

    The real auth gate and the real package service run over one real bounded
    pool. A single request must show exactly one identity checkout/check-in pair
    followed by the Repeatable Read snapshot's pair, and the physical connection
    handed back by the gate is the one the snapshot then borrows.
    """
    engine, _ = pooled_session_source
    actor = uuid4()
    email = f"{actor}@gate-pool.example.com"
    async with async_session_maker() as db:
        db.add(User(id=actor, email=email, password_hash="unused", role=UserRole.ADMIN))
        await db.commit()
    result = await fx.activated(async_session_maker, actor)
    await fx.seed_bases(async_session_maker, result)

    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(query_router)
    app.dependency_overrides[get_redis_client_dependency] = _UnrevokedRedis
    app.dependency_overrides[get_temp_password_store] = lambda: None

    events: list[tuple[str, object]] = []

    def record_checkout(dbapi_connection, connection_record, connection_proxy):
        events.append(("checkout", dbapi_connection))

    def record_checkin(dbapi_connection, connection_record):
        events.append(("checkin", dbapi_connection))

    event.listen(engine.sync_engine, "checkout", record_checkout)
    event.listen(engine.sync_engine, "checkin", record_checkin)
    try:
        token = create_access_token({"user_id": str(actor), "email": email})
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                f"/dashboards/{result.dashboard_id}/package-query",
                json={
                    "audience": fx.AUDIENCE,
                    "entity_scope": fx.entity_scope(entities=["A", "B"]),
                },
                headers={"Authorization": f"Bearer {token}"},
            )
        assert response.status_code == status.HTTP_200_OK
    finally:
        event.remove(engine.sync_engine, "checkout", record_checkout)
        event.remove(engine.sync_engine, "checkin", record_checkin)
        async with async_session_maker() as db:
            await db.execute(
                delete(AggregatedData).where(
                    AggregatedData.dashboard_id == result.dashboard_id
                )
            )
            await db.execute(
                delete(Dashboard).where(Dashboard.id == result.dashboard_id)
            )
            await db.execute(
                delete(Filter).where(
                    Filter.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.execute(
                delete(Layout).where(
                    Layout.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.execute(delete(User).where(User.id == actor))
            await db.commit()

    kinds = [kind for kind, _ in events]
    assert kinds == ["checkout", "checkin", "checkout", "checkin"], (
        "expected the identity connection to be returned before the snapshot "
        f"checked out, observed {kinds}"
    )
    identity_connection = events[0][1]
    assert events[1][1] is identity_connection
    assert events[2][1] is identity_connection


async def test_production_package_snapshot_is_still_repeatable_read(
    pooled_session_source,
) -> None:
    """The package snapshot factory still opens at Repeatable Read."""
    async with get_dashboard_query_session() as db:
        isolation = await db.scalar(text("SHOW transaction_isolation"))

    assert isolation == "repeatable read"


class TestRoleRequirements:
    """Tests for role requirement dependencies."""

    async def test_viewer_can_access_viewer_endpoint(
        self, async_client, async_db_session
    ) -> None:
        """Test that viewer role can access viewer-level endpoints."""
        # Create a viewer user
        repo = UserRepository()
        viewer_user = await repo.create(
            db=async_db_session,
            email="viewer_role_test@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        # Access /auth/me which requires viewer role
        response = await async_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_editor_can_access_viewer_endpoint(
        self, async_client, async_db_session
    ) -> None:
        """Test that editor role can access viewer-level endpoints."""
        repo = UserRepository()
        editor_user = await repo.create(
            db=async_db_session,
            email="editor_role_test@example.com",
            password_hash=hash_password("EditorPass123!"),
            role=UserRole.EDITOR,
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })

        response = await async_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_admin_can_access_viewer_endpoint(
        self, async_client, test_user
    ) -> None:
        """Test that admin role can access viewer-level endpoints."""
        response = await async_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {test_user['token']}"},
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_viewer_cannot_access_admin_endpoint(
        self, async_client, async_db_session
    ) -> None:
        """Test that viewer role cannot access admin endpoints."""
        # Create a viewer user
        repo = UserRepository()
        viewer_user = await repo.create(
            db=async_db_session,
            email="viewer_admin_blocked_test@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        # Viewer should get 403 when accessing admin-only endpoint
        response = await async_client.get(
            "/admin/users",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN


class TestDashboardAccessDependencies:
    """Tests for dashboard access dependencies."""

    async def test_read_access_with_permission(
        self, async_client, async_db_session, test_user
    ) -> None:
        """Test that user with view permission can read dashboard."""
        # Create a dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="Read Access Test Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        # Create viewer user with access
        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_read_test@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        # Grant view access
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=viewer_user.id,
            dashboard_id=dashboard.id,
            permission="view",
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        # Access dashboard
        response = await async_client.get(
            f"/dashboards/{dashboard.id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_read_access_without_permission(
        self, async_client, async_db_session, test_user
    ) -> None:
        """Test that user without access gets 403."""
        # Create a dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="No Access Test Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        # Create viewer user without access
        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_no_access_test@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        # Try to access dashboard
        response = await async_client.get(
            f"/dashboards/{dashboard.id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_write_access_denied_for_editor_with_edit_permission(
        self, async_client, async_db_session, test_user
    ) -> None:
        """Test that editor with edit permission can update dashboard.

        Editor with edit permission now CAN update the dashboard after
        resource-level access control was implemented (TASK_012).
        """
        # Create dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="Write Access Test Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        # Create editor user with edit access
        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="editor_write_test@example.com",
            password_hash=hash_password("EditorPass123!"),
            role=UserRole.EDITOR,
        )
        await async_db_session.commit()

        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor_user.id,
            dashboard_id=dashboard.id,
            permission="edit",
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })

        # Editor with edit permission can now update the dashboard
        response = await async_client.put(
            f"/dashboards/{dashboard.id}",
            json={"description": "Updated description"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_write_access_with_view_only(
        self, async_client, async_db_session, test_user
    ) -> None:
        """Test that user with view permission gets 403 for write."""
        # Create dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="View Only Write Test Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        # Create viewer user with view-only access
        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_view_only_test@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=viewer_user.id,
            dashboard_id=dashboard.id,
            permission="view",
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        # Try to update dashboard (PUT endpoint requires admin role)
        response = await async_client.put(
            f"/dashboards/{dashboard.id}",
            json={"description": "Should fail"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_admin_access_with_admin_permission(
        self, async_client, async_db_session, test_user
    ) -> None:
        """Test that editor with admin dashboard permission can delete.

        After resource-level access control (TASK_012), editors with admin
        permission on a dashboard can delete it (no global ADMIN role required).
        """
        # Create dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="Admin Access Test Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        # Create editor user with admin access (but not global admin role)
        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="editor_admin_test@example.com",
            password_hash=hash_password("EditorPass123!"),
            role=UserRole.EDITOR,
        )
        await async_db_session.commit()

        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor_user.id,
            dashboard_id=dashboard.id,
            permission="admin",
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })

        # Delete endpoint now checks dashboard admin permission
        response = await async_client.delete(
            f"/dashboards/{dashboard.id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        # Editor with admin permission on dashboard should succeed
        assert response.status_code == status.HTTP_204_NO_CONTENT

    async def test_admin_access_with_admin_role(
        self, async_client, async_db_session, test_user
    ) -> None:
        """Test that user with ADMIN role can delete any dashboard."""
        # Create dashboard (created_by is the owner)
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="Admin Role Delete Test Dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        # test_user has ADMIN role, so delete should succeed
        response = await async_client.delete(
            f"/dashboards/{dashboard.id}",
            headers={"Authorization": f"Bearer {test_user['token']}"},
        )
        assert response.status_code == status.HTTP_204_NO_CONTENT

    async def test_admin_access_with_edit_permission(
        self, async_client, async_db_session, test_user
    ) -> None:
        """Test that user with edit permission gets 403 for admin actions."""
        # Create dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="Edit Only Admin Test Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        # Create editor user with edit-only access
        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="editor_edit_only_test@example.com",
            password_hash=hash_password("EditorPass123!"),
            role=UserRole.EDITOR,
        )
        await async_db_session.commit()

        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor_user.id,
            dashboard_id=dashboard.id,
            permission="edit",
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })

        # Try to delete dashboard (admin-only)
        response = await async_client.delete(
            f"/dashboards/{dashboard.id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN


class TestDIFactories:
    """Tests for dependency injection factory functions."""

    def test_get_auth_service_returns_auth_service(self) -> None:
        """Test that get_auth_service returns AuthService instance."""
        from mkobi.services.auth_service import AuthService

        service = get_auth_service()
        assert isinstance(service, AuthService)

    def test_get_dashboard_service_returns_dashboard_service(self) -> None:
        """Test that get_dashboard_service returns DashboardService instance."""
        from mkobi.services.dashboard_service import DashboardService

        service = get_dashboard_service()
        assert isinstance(service, DashboardService)

    def test_get_graph_service_returns_graph_service(self) -> None:
        """Test that get_graph_service returns GraphService instance."""
        from mkobi.services.graph_service import GraphService

        service = get_graph_service()
        assert isinstance(service, GraphService)

    def test_get_data_service_returns_data_service(self) -> None:
        """Test that get_data_service returns DataService instance."""
        from mkobi.services.data_service import DataService

        service = get_data_service()
        assert isinstance(service, DataService)

    def test_get_filter_service_returns_filter_service(self) -> None:
        """Test that get_filter_service returns FilterService instance."""
        from mkobi.services.filter_service import FilterService

        service = get_filter_service()
        assert isinstance(service, FilterService)

    def test_get_layout_service_returns_layout_service(self) -> None:
        """Test that get_layout_service returns LayoutService instance."""
        from mkobi.services.layout_service import LayoutService

        service = get_layout_service()
        assert isinstance(service, LayoutService)


class TestRepositoryProviderAnnotations:
    """Runtime resolution of the narrowed repository provider annotations.

    ``mypy`` never evaluates a runtime annotation, but FastAPI resolves every
    ``Depends`` parameter annotation at import time. The four route modules
    carry no ``from __future__ import annotations``, so a ``TYPE_CHECKING``-only
    import there is a startup ``NameError`` that no static gate reports. This
    test performs the exact resolution FastAPI performs and builds the app.
    """

    def test_narrowed_dependency_annotations_resolve_at_runtime(self) -> None:
        """Import the changed route modules, resolve their annotations, build the app."""
        import importlib
        import typing

        from mkobi.app import create_app

        # 1. Importing each changed module must succeed. A TYPE_CHECKING-only
        #    import in a module without the future import would raise NameError here.
        admin = importlib.import_module("mkobi.api.routes.admin")
        dashboards_filters = importlib.import_module(
            "mkobi.api.routes.dashboards_filters"
        )
        dashboards_graphs = importlib.import_module(
            "mkobi.api.routes.dashboards_graphs"
        )
        data = importlib.import_module("mkobi.api.routes.data")

        # 2. Resolve one narrowed parameter per module, exactly as FastAPI does
        #    while building the dependency graph. ``dashboards_graphs`` now takes
        #    the graph service rather than the repository, so its entry pins the
        #    service annotation the route carries.
        expected = {
            admin.get_registration_requests_admin_endpoint: (
                "repo",
                RegistrationRequestRepository,
            ),
            dashboards_filters.get_dashboard_filters_endpoint: (
                "dashboard_filter_repo",
                DashboardFilterRepository,
            ),
            dashboards_graphs.get_dashboard_graphs_endpoint: (
                "graph_service",
                GraphService,
            ),
            data.get_aggregated_data_endpoint: ("graph_repo", GraphRepository),
        }
        for handler, (param, concrete) in expected.items():
            hints = typing.get_type_hints(handler)
            assert hints[param] is concrete

        # 3. Build the application so the full dependency graph is constructed;
        #    an unresolvable forward reference raises at startup here.
        create_app()


class TestRepositoryFactories:
    """Tests for repository DI factory functions."""

    def test_get_user_repository_returns_user_repository(self) -> None:
        """Test that get_user_repository returns UserRepository instance."""
        from mkobi.api.deps import get_user_repository
        from mkobi.db.repositories.user_repo import UserRepository

        repo = get_user_repository()
        assert isinstance(repo, UserRepository)

    def test_get_dashboard_repository_returns_dashboard_repository(self) -> None:
        """Test that get_dashboard_repository returns DashboardRepository instance."""
        from mkobi.api.deps import get_dashboard_repository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository

        repo = get_dashboard_repository()
        assert isinstance(repo, DashboardRepository)

    def test_get_access_repository_returns_access_repository(self) -> None:
        """Test that get_access_repository returns AccessRepository instance."""
        from mkobi.api.deps import get_access_repository
        from mkobi.db.repositories.access_repo import AccessRepository

        repo = get_access_repository()
        assert isinstance(repo, AccessRepository)


class TestExportSurface:
    """Contract for the public export surface of ``api/deps.py``.

    ``__all__`` is the module's public API contract. Unlike a type annotation,
    it is runtime-observable: a symbol added to the module and left out of
    ``__all__`` silently disappears from the export surface, and no lint, mypy
    or import gate reports the omission. This test derives the module's public
    names by inspection so it fails the moment a public symbol is defined
    without being exported -- the one defect in this module that no gate catches.
    """

    def test_all_matches_public_module_surface(self) -> None:
        """Every public defined symbol is exported; ``__all__`` has no duplicates."""
        import inspect
        import types

        import mkobi.api.deps as deps

        exported = list(deps.__all__)

        # 1. ``__all__`` must be duplicate-free -- the export contract is a set.
        duplicates = sorted({name for name in exported if exported.count(name) > 1})
        assert duplicates == [], f"duplicate entries in __all__: {duplicates}"

        # 2. Alphabetised-within-groups is a convention, not the contract, so we
        #    only require that every name in ``__all__`` is actually defined.
        undefined = sorted(name for name in exported if not hasattr(deps, name))
        assert undefined == [], f"__all__ references undefined names: {undefined}"

        # 3. Derive the public callables the module defines itself. Imported
        #    names (``Any``, ``Depends``, ``AsyncSession``, ...) live in other
        #    modules and are excluded by the ``__module__`` check. Symbols with
        #    a leading underscore are explicitly private.
        public_defined: set[str] = set()
        for name, obj in vars(deps).items():
            if name.startswith("_"):
                continue
            if getattr(obj, "__module__", None) != deps.__name__:
                continue
            if inspect.isfunction(obj) or inspect.iscoroutinefunction(obj):
                public_defined.add(name)
            elif isinstance(obj, types.GeneratorType):
                public_defined.add(name)

        # The three ``Annotated`` convenience aliases are public values, not
        # functions, and are defined in this module by assignment.
        for name in ("CurrentUser", "AdminUser", "EditorUser"):
            assert name in vars(deps), f"expected alias {name!r} to be defined"
            public_defined.add(name)

        # ``security = HTTPBearer()`` is a module-internal singleton, not a
        # FastAPI dependency or an exported callable.
        known_internal = {"security"}

        unexported = sorted(public_defined - set(exported) - known_internal)
        assert unexported == [], (
            f"public symbols defined in deps.py are missing from __all__: {unexported}"
        )


class TestTempPasswordStoreDependency:
    """The store dependency is lifespan-scoped but usable without a lifespan.

    The ``ASGITransport(app)`` client the suite uses never runs the application
    lifespan, so a dependency that only read ``app.state`` would find nothing.
    These tests pin the injectable seam: a lifespan-published store is returned
    as-is, and an application without a lifespan gets exactly one store, created
    on first use and reused by later requests.
    """

    @staticmethod
    def _request_for(target_app: FastAPI) -> StarletteRequest:
        scope = {
            "type": "http",
            "app": target_app,
            "headers": [],
            "query_string": b"",
            "method": "GET",
            "path": "/",
            "root_path": "",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "http_version": "1.1",
        }
        return StarletteRequest(scope)

    def test_lifespan_published_store_is_returned(self) -> None:
        """Application state wins: the dependency never builds its own store."""
        from mkobi.core.temp_password_store import TempPasswordStore
        from mkobi.main import app

        published = TempPasswordStore(redis_client=object())
        app.state.temp_password_store = published
        try:
            assert get_temp_password_store(self._request_for(app)) is published
        finally:
            app.state.temp_password_store = None

    def test_lifespan_less_application_reuses_one_store(
        self, mocker: MockerFixture
    ) -> None:
        """Without a lifespan the first call builds the store, later calls reuse it."""
        from mkobi.core.temp_password_store import TempPasswordStore
        from mkobi.main import app
        from tests.conftest import MockRedis

        mocker.patch("mkobi.api.deps.get_async_redis_client", return_value=MockRedis())
        app.state.temp_password_store = None
        try:
            first = get_temp_password_store(self._request_for(app))
            second = get_temp_password_store(self._request_for(app))

            assert isinstance(first, TempPasswordStore)
            assert first is second
            assert first.holder is second.holder
        finally:
            app.state.temp_password_store = None

    async def test_asgi_client_without_lifespan_issues_and_claims(
        self, mocker: MockerFixture
    ) -> None:
        """Explicit regression: issue in one request, claim in a later one.

        A fresh store per request would break exactly this flow, because the
        plaintext holder is process-local. The application is built without a
        lifespan, mirroring ``tests/conftest.py::async_client``.
        """
        from mkobi.core.temp_password_store import TempPasswordStore
        from tests.conftest import MockRedis

        mocker.patch("mkobi.api.deps.get_async_redis_client", return_value=MockRedis())

        lifespan_less_app = FastAPI()

        @lifespan_less_app.post("/issue")
        async def issue(
            store: TempPasswordStore = Depends(get_temp_password_store),
        ) -> dict[str, str]:
            stored = await store.store("seam_handle", "SeamPass1234")
            return {"stored": str(stored)}

        @lifespan_less_app.post("/claim")
        async def claim(
            store: TempPasswordStore = Depends(get_temp_password_store),
        ) -> dict[str, str | None]:
            return {"password": await store.retrieve("seam_handle")}

        transport = ASGITransport(app=lifespan_less_app)
        async with AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            issued = await client.post("/issue")
            claimed = await client.post("/claim")

        assert issued.json() == {"stored": "True"}
        assert claimed.json() == {"password": "SeamPass1234"}
