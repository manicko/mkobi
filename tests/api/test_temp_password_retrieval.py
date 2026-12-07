"""Tests for GET /admin/temp-passwords/{retrieval_token} endpoint."""

import logging
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import status
from httpx import AsyncClient

from mkobi.main import app
from mkobi.models.enums import ErrorCode


class _FaultingPipeline:
    """Pipeline whose execute() always raises, simulating an unreachable Redis."""

    def __init__(self, transaction: bool = True) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def get(self, key):
        return self

    def delete(self, key):
        return self

    async def execute(self):
        raise RuntimeError("Redis pipeline failed")


class _FaultingRedis:
    """Redis double whose only real operation, pipeline(), faults on execute."""

    def pipeline(self, transaction: bool = True):
        return _FaultingPipeline()


def _make_faulting_store():
    """Build a real TempPasswordStore over a faulting Redis client."""
    from mkobi.core.temp_password_store import TempPasswordStore

    return TempPasswordStore(_FaultingRedis())


class TestTempPasswordRetrievalEndpoint:
    """Tests for one-time temporary password retrieval endpoint."""

    async def test_retrieve_temp_password_success(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test admin can retrieve a temporary password with valid token."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create admin user
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_retrieval_test@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Store temp password in Redis directly
        temp_password = "TempPass123!@#ABC"
        retrieval_token = "test_retrieval_token_xyz789"

        # Get the mock Redis from app state and store password
        mock_redis = app.state.mock_redis
        await mock_redis.set(f"temp_pwd:{retrieval_token}", temp_password, ex=3600)

        # Admin retrieves the temp password
        response = await async_client.get(
            f"/admin/temp-passwords/{retrieval_token}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["temp_password"] == temp_password

    async def test_retrieve_temp_password_nonexistent_token(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test retrieving with nonexistent token returns 404."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create admin user
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_nonexistent_retrieval@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Try to retrieve nonexistent temp password
        response = await async_client.get(
            "/admin/temp-passwords/nonexistent_token_12345",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        body = response.json()
        # RFC 7807 format: check detail field, not error
        assert "detail" in body
        assert "not found" in body["detail"].lower()

    async def test_retrieve_temp_password_single_use(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test that temp password can only be retrieved once."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create admin user
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_single_use_retrieval@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Store temp password in Redis directly
        temp_password = "OneTimeOnlyPass!"
        retrieval_token = "single_use_token_abc456"

        # Get the mock Redis from app state and store password
        mock_redis = app.state.mock_redis
        await mock_redis.set(f"temp_pwd:{retrieval_token}", temp_password, ex=3600)

        # First retrieval - should succeed
        response1 = await async_client.get(
            f"/admin/temp-passwords/{retrieval_token}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response1.status_code == status.HTTP_200_OK
        assert response1.json()["temp_password"] == temp_password

        # Second retrieval - should return 404 (password deleted after first retrieve)
        response2 = await async_client.get(
            f"/admin/temp-passwords/{retrieval_token}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response2.status_code == status.HTTP_404_NOT_FOUND
        body = response2.json()
        assert "detail" in body
        assert "not found" in body["detail"].lower()

    async def test_retrieve_temp_password_non_admin_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test non-admin user cannot access temp password retrieval endpoint."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create viewer user (non-admin)
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_retrieval_forbidden@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        viewer_token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        # Viewer tries to access admin endpoint - should be forbidden
        response = await async_client.get(
            "/admin/temp-passwords/some_token",
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_retrieve_temp_password_expired_token(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test retrieving an expired token returns 404.

        Simulates expired token by not storing anything in Redis.
        In production, Redis TTL handles automatic expiration.
        """
        from uuid import uuid4

        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create admin user
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_expired_test@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Use a random UUID token that was never stored (simulates expired/deleted)
        expired_token = str(uuid4())

        # Try to retrieve expired temp password
        response = await async_client.get(
            f"/admin/temp-passwords/{expired_token}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        body = response.json()
        assert "detail" in body
        assert "not found" in body["detail"].lower()

    async def test_retrieve_temp_password_store_fault_returns_503(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A store fault must answer 503, never 404.

        An unreachable store and a spent handle are different states; collapsing
        them would let a retry loop against a 404 be mistaken for an outage.
        """
        from mkobi.api.deps import get_temp_password_store
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_store_fault@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        app.dependency_overrides[get_temp_password_store] = _make_faulting_store
        try:
            response = await async_client.get(
                "/admin/temp-passwords/some_token",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
        finally:
            app.dependency_overrides.pop(get_temp_password_store, None)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        body = response.json()
        assert body["code"] == "SERVICE_UNAVAILABLE"
        assert body["title"] == "Service unavailable"
        assert response.status_code != status.HTTP_404_NOT_FOUND

    async def test_retrieve_via_post_body(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The POST returns the password and keeps the handle out of the URL."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_post_retrieval@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        temp_password = "PostBodyPass123"
        retrieval_token = "post_body_token_abc123"
        mock_redis = app.state.mock_redis
        await mock_redis.set(f"temp_pwd:{retrieval_token}", temp_password, ex=3600)

        response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["temp_password"] == temp_password
        # The handle must not have travelled in the request line.
        assert retrieval_token not in str(response.request.url)

    async def test_legacy_get_route_still_serves_during_window(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The deprecated GET path keeps serving during the deprecation window."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_legacy_get@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        temp_password = "LegacyGetPass123"
        retrieval_token = "legacy_get_token_def456"
        mock_redis = app.state.mock_redis
        await mock_redis.set(f"temp_pwd:{retrieval_token}", temp_password, ex=3600)

        response = await async_client.get(
            f"/admin/temp-passwords/{retrieval_token}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["temp_password"] == temp_password

    async def test_post_route_non_admin_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The admin guard exists on both operations.

        The refusal happens at the dependency, before the body is read, so this
        test alone proves only that a guard exists. It additionally asserts the
        legacy GET refuses the same user, so the pair proves both operations
        carry the guard.
        """
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_post_retrieval@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        viewer_token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        post_response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json={"retrieval_token": "some_token"},
        )
        assert post_response.status_code == status.HTTP_403_FORBIDDEN

        get_response = await async_client.get(
            "/admin/temp-passwords/some_token",
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
        assert get_response.status_code == status.HTTP_403_FORBIDDEN


class _StubStore:
    """Minimal store double returning (or not returning) a known credential."""

    def __init__(self, password: str | None) -> None:
        self._password = password

    async def retrieve(self, token: str) -> str | None:
        return self._password


class _CollectorHandler(logging.Handler):
    """A handler that keeps every record it is given."""

    def __init__(self, records: list[logging.LogRecord], level: int) -> None:
        super().__init__(level=level)
        self._records = records

    def emit(self, record: logging.LogRecord) -> None:
        self._records.append(record)


class _LogCollector:
    """Attach a collector handler to a logger and restore its state on exit.

    The test tier runs with ``LOGGING__LEVEL=WARNING``, so an ``INFO`` record is
    dropped before it reaches any handler. The collector raises the emitting
    logger's level explicitly and restores it afterwards.
    """

    def __init__(self, logger_name: str, level: int) -> None:
        self.records: list[logging.LogRecord] = []
        self._logger = logging.getLogger(logger_name)
        self._level = level
        self._original_level = self._logger.level
        self._was_disabled = self._logger.disabled
        self._handler = _CollectorHandler(self.records, level)

    def __enter__(self) -> list[logging.LogRecord]:
        self._logger.addHandler(self._handler)
        self._logger.setLevel(self._level)
        self._logger.disabled = False
        return self.records

    def __exit__(self, *exc_info: object) -> None:
        self._logger.removeHandler(self._handler)
        self._logger.setLevel(self._original_level)
        self._logger.disabled = self._was_disabled


class TestTempPasswordRetrievalLogging:
    """The retrieval body logs the administrator and the outcome, never the handle."""

    async def test_success_logs_no_part_of_the_handle(self) -> None:
        """A successful retrieval emits no substring of the handle or credential."""
        from mkobi.api.routes.admin import _retrieve_temp_password

        handle = "fixtureHandle9b3c7e1d4a"
        credential = "TempPassFixture123"
        admin_user_id = uuid4()
        with _LogCollector("mkobi.api.routes.admin", logging.INFO) as records:
            response = await _retrieve_temp_password(
                handle, _StubStore(credential), admin_user_id
            )

        assert response.temp_password == credential
        assert records, "retrieval must emit at least one operational record"
        for record in records:
            message = record.getMessage()
            assert handle not in message
            assert handle[:8] not in message
            assert credential not in message
        joined = " ".join(record.getMessage() for record in records)
        assert str(admin_user_id) in joined
        assert "outcome=retrieved" in joined

    async def test_missing_handle_logs_no_part_of_the_handle(self) -> None:
        """A 404 outcome logs neither the handle nor a prefix of it."""
        from mkobi.api.routes.admin import _retrieve_temp_password
        from mkobi.utils.exceptions import AppException

        handle = "fixtureHandleNeverIssued"
        admin_user_id = uuid4()
        with _LogCollector("mkobi.api.routes.admin", logging.INFO) as records:
            with pytest.raises(AppException) as exc_info:
                await _retrieve_temp_password(handle, _StubStore(None), admin_user_id)

        assert exc_info.value.code == ErrorCode.NOT_FOUND
        assert records, "the failed retrieval must emit an operational record"
        for record in records:
            message = record.getMessage()
            assert handle not in message
            assert handle[:8] not in message
        joined = " ".join(record.getMessage() for record in records)
        assert str(admin_user_id) in joined
        assert "outcome=not_found_or_retrieved" in joined


class TestCredentialRecoveryDocumentation:
    """AUTH-012: a committed approval with no stored credential recovers by reset."""

    @staticmethod
    def _docs_root() -> Path:
        return Path(__file__).resolve().parents[2] / "docs"

    def test_auth_and_admin_guides_name_the_reset_recovery(self) -> None:
        """Both guides document the reset route and the non-repeatable approval."""
        auth_api = (self._docs_root() / "01-auth" / "auth-api.md").read_text(
            encoding="utf-8"
        )
        admin_api = (self._docs_root() / "04-admin" / "admin-api.md").read_text(
            encoding="utf-8"
        )
        reset_route = "/api/v1/admin/users/{user_id}/reset-password"

        for name, text in (("auth-api.md", auth_api), ("admin-api.md", admin_api)):
            assert "credential_stored" in text, name
            assert reset_route in text, name
            assert "cannot be repeated" in text, name
            assert "user_id" in text, name
