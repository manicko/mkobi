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
- Each ``POST /auth/logout`` writer fault answers 503 with an expiry
  ``Set-Cookie`` on the error response; a healthy logout revokes both tokens
"""

from fastapi import status
from httpx import AsyncClient

from mkobi.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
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


def _fault_marker_writer(app) -> None:
    """Make the user-level revocation marker write raise.

    ``revoke_all_user_tokens`` writes the timestamped marker through one atomic
    ``EVAL`` script, so that is the operation to fault. The admin gate for the
    same request only reads revocation state, so faulting the writer isolates the
    post-commit withdrawal step from the caller's own authentication.

    ``EVAL`` is shared with the atomic rate-limit primitive, so the failure is
    selected by script: faulting every ``EVAL`` would also trip the request's
    own rate limiter, which fails closed and answers 429 before the handler runs.
    """
    from mkobi.core.security import _REVOKE_ALL_USER_TOKENS_SCRIPT

    mock_redis = app.state.mock_redis
    original = mock_redis.eval

    async def failing(script, numkeys, *args, **kwargs):
        if script.strip() == _REVOKE_ALL_USER_TOKENS_SCRIPT.strip():
            raise ConnectionError("Redis connection failed")
        return await original(script, numkeys, *args, **kwargs)

    mock_redis.eval = failing


def _extract_refresh_cookie(response) -> str:
    """Pull the refresh cookie value out of a login response."""
    set_cookie = response.headers.get("set-cookie", "")
    for part in set_cookie.split(";"):
        part = part.strip()
        if part.startswith("mkobi_refresh_token="):
            return part.split("=", 1)[1]
    return ""


async def _login_tokens(async_client, user) -> tuple[str, str]:
    """Log a user in and return the access token and the refresh cookie value."""
    login = await async_client.post(
        "/auth/login",
        json={"email": user.email, "password": "TestPass123!"},
    )
    assert login.status_code == status.HTTP_200_OK
    return login.json()["access_token"], _extract_refresh_cookie(login)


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
        refresh_token = create_refresh_token({
            "sub": str(user.id),
            "email": user.email,
            "role": user.role,
        })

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
        _fault_marker_writer(async_client._transport.app)  # type: ignore[attr-defined]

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


class TestLogoutRevocationOutage:
    """Logout must fail loudly when either per-token writer cannot be confirmed.

    Both revocations are attempted; a fault on either one turns the request into
    the RFC 9457 503 and the error response carries a ``Set-Cookie`` that expires
    the refresh cookie, so the browser is not left holding a credential the
    server could not revoke.
    """

    async def test_refresh_writer_fault_returns_503_with_expiry_cookie(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        user = await _create_user(async_db_session, "logout_refresh_fault@example.com")
        access_token, refresh_token = await _login_tokens(async_client, user)
        assert refresh_token

        _fault_store(
            async_client._transport.app,  # type: ignore[attr-defined]
            "setex",
            "refresh_token_blacklist:",
        )

        response = await async_client.post(
            "/auth/logout",
            headers={"Authorization": f"Bearer {access_token}"},
            cookies={"mkobi_refresh_token": refresh_token},
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith(
            "application/problem+json"
        )
        body = response.json()
        assert body["code"] == "SERVICE_UNAVAILABLE"
        assert "revocation could not be confirmed" in body["detail"].lower()
        set_cookie = response.headers.get("set-cookie", "")
        assert "mkobi_refresh_token" in set_cookie
        assert (
            "max-age=0" in set_cookie.lower()
            or "mkobi_refresh_token=;" in set_cookie.lower()
        )

    async def test_access_writer_fault_returns_503_with_expiry_cookie(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        user = await _create_user(async_db_session, "logout_access_fault@example.com")
        access_token, refresh_token = await _login_tokens(async_client, user)
        assert refresh_token

        _fault_store(
            async_client._transport.app,  # type: ignore[attr-defined]
            "setex",
            "token_blacklist:",
        )

        response = await async_client.post(
            "/auth/logout",
            headers={"Authorization": f"Bearer {access_token}"},
            cookies={"mkobi_refresh_token": refresh_token},
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        body = response.json()
        assert body["code"] == "SERVICE_UNAVAILABLE"
        assert "revocation could not be confirmed" in body["detail"].lower()
        set_cookie = response.headers.get("set-cookie", "")
        assert "mkobi_refresh_token" in set_cookie
        assert (
            "max-age=0" in set_cookie.lower()
            or "mkobi_refresh_token=;" in set_cookie.lower()
        )

    async def test_success_revokes_both_and_expires_cookie(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        user = await _create_user(async_db_session, "logout_success@example.com")
        access_token, refresh_token = await _login_tokens(async_client, user)
        access_jti = decode_token(access_token)["jti"]
        refresh_jti = decode_token(refresh_token)["jti"]

        response = await async_client.post(
            "/auth/logout",
            headers={"Authorization": f"Bearer {access_token}"},
            cookies={"mkobi_refresh_token": refresh_token},
        )

        assert response.status_code == status.HTTP_200_OK
        app = async_client._transport.app  # type: ignore[attr-defined]
        mock_redis = app.state.mock_redis
        assert await mock_redis.exists(f"token_blacklist:{access_jti}") == 1
        assert await mock_redis.exists(f"refresh_token_blacklist:{refresh_jti}") == 1
        set_cookie = response.headers.get("set-cookie", "")
        assert "mkobi_refresh_token" in set_cookie
        assert (
            "max-age=0" in set_cookie.lower()
            or "mkobi_refresh_token=;" in set_cookie.lower()
        )
