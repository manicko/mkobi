"""Revocation-store failure direction.

A fault reading the revocation store must surface as a dependency outage
(``503 SERVICE_UNAVAILABLE``) rather than as a credential verdict (``401``).
A Redis degradation must not look like a mass sign-out, and "cannot answer"
must never be blurred into "the answer is no".

Tests cover:
- A protected request answers 503 SERVICE_UNAVAILABLE while the store faults
- ``POST /auth/refresh`` answers 503 SERVICE_UNAVAILABLE while the store faults
- ``POST /auth/change-password`` answers 503 SERVICE_UNAVAILABLE when the
  revocation WRITE faults, while the password change stays committed
- A genuine revocation over a healthy store still answers 401 TOKEN_REVOKED
- An absent marker over a healthy store lets the request proceed
- A healthy ``POST /auth/change-password`` answers 200 and writes the marker
"""

from fastapi import status
from httpx import AsyncClient

from mkobi.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    revoke_all_user_tokens,
    verify_password,
)
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import UserRole


def _fault_store(app, operation: str, prefix: str) -> None:
    """Make one revocation store call on the app's own Redis instance raise.

    Only calls whose key starts with ``prefix`` fail, so the fault isolates the
    revocation seam from other users of the same operation (the rate limiter
    also calls ``get``). The wrapper forwards ``*args``/``**kwargs`` unchanged,
    so it faults a WRITE (``setex(key, ttl, value)``) exactly as it faults a
    READ (``get``/``exists``). The app's instance is the one the dependency
    override returns (``app.state.mock_redis``), so the fault must be injected
    into that very object -- a fault placed on the ``strict_redis`` fixture
    instance would exercise nothing.
    """
    mock_redis = app.state.mock_redis
    original = getattr(mock_redis, operation)

    async def failing(key, *args, **kwargs):
        if isinstance(key, str) and key.startswith(prefix):
            raise ConnectionError("Redis connection failed")
        return await original(key, *args, **kwargs)

    setattr(mock_redis, operation, failing)


async def _create_user(async_db_session, email: str):
    user_repo = UserRepository()
    user = await user_repo.create(
        db=async_db_session,
        email=email,
        password_hash=hash_password("TestPass123!"),
        role=UserRole.VIEWER,
    )
    await async_db_session.commit()
    return user


class TestRevocationStoreOutage:
    """A store fault is reported as unavailable, not as a credential verdict."""

    async def test_protected_path_reports_dependency_outage(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        user = await _create_user(async_db_session, "outage_protected@example.com")
        token = create_access_token({"user_id": str(user.id), "email": user.email})

        _fault_store(
            async_client._transport.app,  # type: ignore[attr-defined]
            "exists",
            "token_blacklist:",
        )

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        body = response.json()
        assert body["code"] == "SERVICE_UNAVAILABLE"
        assert body["code"] != "TOKEN_REVOKED"

    async def test_refresh_reports_dependency_outage(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        user = await _create_user(async_db_session, "outage_refresh@example.com")
        refresh_token = create_refresh_token(
            {"sub": str(user.id), "email": user.email, "role": user.role}
        )

        # ``exists`` succeeds (no refresh jti revoked); ``get`` faults only on
        # the user-level marker read, not on the rate limiter's reads.
        _fault_store(
            async_client._transport.app,  # type: ignore[attr-defined]
            "get",
            "user_tokens_revoked:",
        )

        response = await async_client.post(
            "/auth/refresh", cookies={"mkobi_refresh_token": refresh_token}
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        body = response.json()
        assert body["code"] == "SERVICE_UNAVAILABLE"
        assert body["code"] != "TOKEN_REVOKED"
        assert body["code"] != "AUTHENTICATION_FAILED"

    async def test_change_password_write_fault_reports_outage_and_commits(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A fault at the revocation WRITE must not discard the committed change.

        The password change commits first, then the revocation marker is
        written. If that write faults, the handler must answer 503 (a dependency
        outage) rather than 500, and the credential commit must survive: the
        caller must not be told the change failed when it landed.
        """
        user = await _create_user(
            async_db_session, "outage_write_change_pw@example.com"
        )
        token = create_access_token({"user_id": str(user.id), "email": user.email})

        # Fault only the user-level revocation marker write; other writes (the
        # rate limiter's counters) key under a different prefix and pass through.
        _fault_store(
            async_client._transport.app,  # type: ignore[attr-defined]
            "setex",
            "user_tokens_revoked:",
        )

        response = await async_client.post(
            "/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "TestPass123!",
                "new_password": "NewPass123!",
                "confirm_password": "NewPass123!",
            },
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.status_code != status.HTTP_500_INTERNAL_SERVER_ERROR
        body = response.json()
        assert body["code"] == "SERVICE_UNAVAILABLE"
        # The message names both halves of the partial state.
        detail = body["detail"].lower()
        assert "password" in detail
        assert "revok" in detail

        # The commit landed: the new password verifies, the old one does not.
        refreshed = await UserRepository().get_with_hash(user.id, async_db_session)
        assert refreshed is not None
        assert verify_password("NewPass123!", refreshed.password_hash) is True
        assert verify_password("TestPass123!", refreshed.password_hash) is False


class TestHealthyStoreUnaffected:
    """The distinction must not blur "cannot answer" into "the answer is no"."""

    async def test_genuine_revocation_still_401(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        user = await _create_user(async_db_session, "genuine_revocation@example.com")
        # The credential must predate the marker: mint it first, then revoke.
        token = create_access_token({"user_id": str(user.id), "email": user.email})
        app = async_client._transport.app  # type: ignore[attr-defined]
        await revoke_all_user_tokens(
            app.state.mock_redis,
            user.id,
            access_ttl=900,
            refresh_ttl=604800,
        )

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == "TOKEN_REVOKED"

    async def test_marker_absent_still_allows(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        user = await _create_user(async_db_session, "marker_absent@example.com")
        token = create_access_token({"user_id": str(user.id), "email": user.email})

        response = await async_client.get(
            "/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == status.HTTP_200_OK

    async def test_change_password_healthy_writes_marker(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The 503 arm must not swallow the healthy write.

        With a healthy store the route still answers 200 and the revocation
        marker is present, so the guarded arm fires only on a real fault.
        """
        user = await _create_user(async_db_session, "healthy_change_pw@example.com")
        token = create_access_token({"user_id": str(user.id), "email": user.email})

        response = await async_client.post(
            "/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "TestPass123!",
                "new_password": "NewPass123!",
                "confirm_password": "NewPass123!",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        app = async_client._transport.app  # type: ignore[attr-defined]
        marker = await app.state.mock_redis.get(f"user_tokens_revoked:{user.id}")
        assert marker is not None
