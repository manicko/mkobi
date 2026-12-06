"""Tests for authentication API endpoints."""

import pytest
from fastapi import status
from httpx import AsyncClient

from mkobi.core.security import AsyncRateLimiter, create_refresh_token
from mkobi.db.repositories.registration_request_repo import (
    RegistrationRequestRepository,
)
from mkobi.models.enums import UserRole


class TestLogin:
    """Tests for login endpoint."""

    async def test_login_success(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test successful login with correct credentials."""
        response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        # Verify user data is included in response
        assert "user" in data
        assert data["user"]["email"] == test_user["email"]
        assert "id" in data["user"]
        assert "role" in data["user"]
        assert "display_name" in data["user"]
        assert "created_at" in data["user"]

    async def test_login_wrong_password(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test login with incorrect password."""
        response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "WrongPassword123!",
            },
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_login_nonexistent_user(self, async_client: AsyncClient) -> None:
        """Test login with non-existent user email."""
        response = await async_client.post(
            "/auth/login",
            json={
                "email": "nonexistent@example.com",
                "password": "TestPass123!",
            },
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


class TestRegisterRequest:
    """Tests for registration request endpoint."""

    async def test_register_request_success(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test successful registration request creation."""
        response = await async_client.post(
            "/auth/register-request",
            json={"email": "new_user@example.com"},
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert "id" in data
        assert data["email"] == "new_user@example.com"
        assert data["status"] == "pending"

        # Cleanup
        repo = RegistrationRequestRepository()
        request = await repo.get_by_email("new_user@example.com", async_db_session)
        if request:
            await repo.delete(request.id, async_db_session)
            await async_db_session.flush()

    async def test_register_request_duplicate(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test registration request with duplicate email."""
        email = "duplicate@example.com"

        # First request
        first = await async_client.post(
            "/auth/register-request",
            json={"email": email},
        )
        assert first.status_code == status.HTTP_201_CREATED

        # Second request (duplicate)
        response = await async_client.post(
            "/auth/register-request",
            json={"email": email},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["code"] == "VALIDATION_ERROR"

        # Exactly one request row survives the duplicate submission.
        repo = RegistrationRequestRepository()
        requests = await repo.get_all(async_db_session)
        assert len([r for r in requests if r.email == email]) == 1

        # Cleanup
        request = await repo.get_by_email(email, async_db_session)
        if request:
            await repo.delete(request.id, async_db_session)
            await async_db_session.commit()


class TestGetMe:
    """Tests for get current user endpoint."""

    async def test_get_me_authenticated(
        self, authenticated_client: AsyncClient, test_user: dict
    ) -> None:
        """Test getting current user with valid token."""
        response = await authenticated_client.get("/auth/me")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["email"] == test_user["email"]
        assert data["role"] == UserRole.ADMIN

    async def test_get_me_unauthenticated(self, async_client: AsyncClient) -> None:
        """Test getting current user without token (401)."""
        response = await async_client.get("/auth/me")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_get_me_deleted_user_returns_401_authentication_failed(
        self, async_client: AsyncClient
    ) -> None:
        """A well-formed access token for a deleted user is refused with 401.

        This is the access-gate counterpart to ``test_refresh_nonexistent_user``:
        the refresh route already answers this exact condition with
        AUTHENTICATION_FAILED (401), and every other refusal on the gate is 401
        too. A 404 USER_NOT_FOUND would both disagree with the refresh route and
        misreport an authentication failure as a missing resource.
        """
        from mkobi.core.security import create_access_token

        # Mint an access token for a user id that does not exist in the DB.
        token = create_access_token({
            "user_id": "00000000-0000-0000-0000-000000000042",
            "email": "ghost@example.com",
        })
        async_client.headers = {"Authorization": f"Bearer {token}"}

        response = await async_client.get("/auth/me")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        assert data["code"] == "AUTHENTICATION_FAILED"
        assert data["code"] != "USER_NOT_FOUND"


class TestLogout:
    """Tests for logout endpoint."""

    async def test_logout_authenticated(
        self, authenticated_client: AsyncClient, test_user: dict
    ) -> None:
        """Test logout with valid token."""
        response = await authenticated_client.post("/auth/logout")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["message"] == "Logged out successfully"
        # Verify cookie header is present (setting cookie for deletion)
        assert "set-cookie" in response.headers or "refresh_token" in str(
            response.headers.get("set-cookie", "")
        )

    async def test_logout_unauthenticated(self, async_client: AsyncClient) -> None:
        """Test logout without token (401)."""
        response = await async_client.post("/auth/logout")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


class TestRefreshToken:
    """Tests for token refresh endpoint."""

    async def test_refresh_missing_cookie(self, async_client: AsyncClient) -> None:
        """Test refresh without cookie returns 401."""
        response = await async_client.post("/auth/refresh")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        assert "detail" in data

    async def test_refresh_invalid_token(self, async_client: AsyncClient) -> None:
        """Test refresh with invalid token returns 401."""
        response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": "invalid.token.here"},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        assert "detail" in data

    async def test_refresh_valid_token(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test refresh with valid token returns new access token."""
        # Create a valid refresh token for the test user
        refresh_token = create_refresh_token(
            data={
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
            }
        )

        response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": refresh_token},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    async def test_refresh_nonexistent_user(self, async_client: AsyncClient) -> None:
        """Test refresh with token for non-existent user returns 401."""
        # Create a refresh token for a user that doesn't exist
        refresh_token = create_refresh_token(
            data={
                "sub": "00000000-0000-0000-0000-000000000001",
                "email": "nonexistent@example.com",
                "role": "viewer",
            }
        )

        response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": refresh_token},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        assert "User not found" in data["detail"]

    async def test_inactive_user_refresh_rejected(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A deactivated row is refused by /auth/refresh via the row, not the marker.

        The refresh token is minted directly so the login change under test
        cannot pre-empt the request. The app's own Redis instance is asserted to
        carry no user-level revocation marker, so a pass here cannot come from
        the marker branch and must exercise the new row comparison.
        """
        from sqlalchemy import select

        from mkobi.core.security import hash_password
        from mkobi.db.models import user as user_model
        from mkobi.db.repositories.user_repo import UserRepository

        # Create then deactivate a row. No Redis marker is written.
        user_repo = UserRepository()
        user_read = await user_repo.create(
            db=async_db_session,
            email="deactivated_refresh_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
            is_active=True,
        )
        await async_db_session.commit()

        result = await async_db_session.execute(
            select(user_model.User).where(user_model.User.id == user_read.id)
        )
        user_obj = result.scalar_one_or_none()
        assert user_obj is not None
        user_obj.is_active = False
        await async_db_session.commit()

        # The app's own Redis instance must have no user_tokens_revoked marker,
        # so the marker branch cannot be what refuses the request.
        mock_redis = async_client._transport.app.state.mock_redis
        marker_key = f"user_tokens_revoked:{user_read.id}"
        assert await mock_redis.exists(marker_key) == 0

        refresh_token = create_refresh_token(
            data={
                "sub": str(user_read.id),
                "email": user_read.email,
                "role": user_read.role,
            }
        )

        response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": refresh_token},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        assert data["code"] == "AUTHENTICATION_FAILED"
        assert data["detail"] == "User account is deactivated"


class TestDeactivatedUser:
    """Tests for deactivated user authentication."""

    async def test_deactivated_user_receives_401(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test that deactivated users receive 401 on authenticated requests."""
        from sqlalchemy import select

        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.models import user as user_model
        from mkobi.db.repositories.user_repo import UserRepository

        # Create an active user
        user_repo = UserRepository()
        user_read = await user_repo.create(
            db=async_db_session,
            email="deactivated_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
            is_active=True,
        )
        await async_db_session.commit()

        # Deactivate the user - need to update the SQLAlchemy model in DB
        user_id = user_read.id
        result = await async_db_session.execute(
            select(user_model.User).where(user_model.User.id == user_id)
        )
        user_obj = result.scalar_one_or_none()
        if user_obj:
            user_obj.is_active = False
            await async_db_session.commit()

        # Try to access authenticated endpoint with deactivated user's token
        token = create_access_token({"user_id": str(user_id), "email": user_read.email})
        async_client.headers = {"Authorization": f"Bearer {token}"}

        response = await async_client.get("/auth/me")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        assert "deactivated" in data["detail"].lower()

    async def test_inactive_user_login(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A deactivated row is refused at login, not only at the gate.

        This is the login half of the deactivation contract: ``is_active`` is
        authoritative on the token-issuing path, so a deactivated account cannot
        obtain freshly signed tokens at all.
        """
        from sqlalchemy import select

        from mkobi.core.security import hash_password
        from mkobi.db.models import user as user_model
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        user_read = await user_repo.create(
            db=async_db_session,
            email="deactivated_login_test@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
            is_active=True,
        )
        await async_db_session.commit()

        # Deactivate the row directly on the ORM model.
        result = await async_db_session.execute(
            select(user_model.User).where(user_model.User.id == user_read.id)
        )
        user_obj = result.scalar_one_or_none()
        assert user_obj is not None
        user_obj.is_active = False
        await async_db_session.commit()

        # Correct credentials, but the account is deactivated.
        response = await async_client.post(
            "/auth/login",
            json={
                "email": "deactivated_login_test@example.com",
                "password": "TestPass123!",
            },
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        data = response.json()
        # The detail is the same "Invalid credentials" a wrong password yields,
        # so the endpoint is not an account-existence oracle.
        assert data["detail"] == "Invalid credentials"
        assert "access_token" not in data


class TestRateLimiting:
    """Tests for login rate limiting using strict_redis fixture."""

    @pytest.mark.asyncio
    async def test_rate_limiter_allows_under_limit(self, strict_redis) -> None:
        """Verify rate limiter allows requests under the limit."""
        limiter = AsyncRateLimiter(strict_redis)

        # Clear any previous state
        strict_redis.clear()

        # Make requests up to limit (5 attempts), all should succeed
        for i in range(5):
            allowed, retry_after = await limiter.check_rate_limit(
                "login:test_ip", max_attempts=5, ttl=300
            )
            assert allowed is True, f"Attempt {i + 1} should be allowed"
            assert retry_after is None

    @pytest.mark.asyncio
    async def test_rate_limiter_blocks_over_limit(self, strict_redis) -> None:
        """Verify rate limiter blocks requests exceeding the limit."""
        limiter = AsyncRateLimiter(strict_redis)

        # Clear any previous state
        strict_redis.clear()

        # Make 5 allowed requests (at the limit)
        for i in range(5):
            allowed, retry_after = await limiter.check_rate_limit(
                "login:test_ip", max_attempts=5, ttl=300
            )
            assert allowed is True, f"Attempt {i + 1} should be allowed"
            assert retry_after is None

        # 6th request should be blocked
        allowed, retry_after = await limiter.check_rate_limit(
            "login:test_ip", max_attempts=5, ttl=300
        )
        assert allowed is False, "Request over limit should be blocked"
        assert retry_after is not None and retry_after > 0

    @pytest.mark.asyncio
    async def test_rate_limiter_fail_open_on_redis_error(self, monkeypatch) -> None:
        """Verify rate limiter allows requests when Redis is unavailable (fail-open)."""

        class FailingRedisClient:
            """Redis client that raises exceptions on all operations."""

            def __init__(self):
                self._data = {}

            async def get(self, key):
                raise ConnectionError("Redis connection failed")

            def pipeline(self):
                return self

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def incr(self, key):
                raise ConnectionError("Redis connection failed")

            async def expire(self, key, ttl):
                raise ConnectionError("Redis connection failed")

            async def execute(self):
                raise ConnectionError("Redis connection failed")

        failing_redis = FailingRedisClient()
        limiter = AsyncRateLimiter(failing_redis, fail_closed=False)

        # With fail-open behavior (default), requests should still succeed despite Redis failure
        allowed, retry_after = await limiter.check_rate_limit(
            "login:test_ip", max_attempts=5, ttl=300
        )
        assert allowed is True, (
            "Fail-open should allow requests when Redis is unavailable"
        )
        assert retry_after is None

    @pytest.mark.asyncio
    async def test_rate_limiter_fail_closed_on_redis_error(self) -> None:
        """Verify rate limiter blocks requests when Redis is unavailable (fail-closed)."""

        class FailingRedisClient:
            """Redis client that raises exceptions on all operations."""

            def __init__(self):
                self._data = {}

            async def get(self, key):
                raise ConnectionError("Redis connection failed")

            def pipeline(self):
                return self

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def incr(self, key):
                raise ConnectionError("Redis connection failed")

            async def expire(self, key, ttl):
                raise ConnectionError("Redis connection failed")

            async def execute(self):
                raise ConnectionError("Redis connection failed")

        failing_redis = FailingRedisClient()
        limiter = AsyncRateLimiter(failing_redis, fail_closed=True)

        # With fail-closed behavior, requests should be blocked when Redis is unavailable.
        # The limiter guarantees the configured ttl is returned as the retry hint.
        allowed, retry_after = await limiter.check_rate_limit(
            "login:test_ip", max_attempts=5, ttl=300
        )
        assert allowed is False, (
            "Fail-closed should block requests when Redis is unavailable"
        )
        assert retry_after == 300

    @pytest.mark.asyncio
    async def test_rate_limiter_different_ips_independent(self, strict_redis) -> None:
        """Verify rate limit is tracked independently per IP."""
        limiter = AsyncRateLimiter(strict_redis)

        # Clear any previous state
        strict_redis.clear()

        # Make 5 requests from IP1
        for i in range(5):
            allowed, retry_after = await limiter.check_rate_limit(
                "login:ip1", max_attempts=5, ttl=300
            )
            assert allowed is True, f"IP1 attempt {i + 1} should be allowed"
            assert retry_after is None

        # IP1 should be blocked
        allowed, retry_after = await limiter.check_rate_limit(
            "login:ip1", max_attempts=5, ttl=300
        )
        assert allowed is False, "IP1 should be rate limited"
        assert retry_after is not None and retry_after > 0

        # IP2 should still be allowed (independent counter)
        allowed, retry_after = await limiter.check_rate_limit(
            "login:ip2", max_attempts=5, ttl=300
        )
        assert allowed is True, "IP2 should be allowed (different rate limit key)"
        assert retry_after is None


class TestPasswordByteBudgetMint:
    """SECB-10: minting refuses a password the hasher cannot represent.

    The byte budget is enforced at the request-model boundary for every field
    that mints a new credential, while the verify path stays symmetric with
    hashing so a pre-existing over-length credential still authenticates.
    """

    _OVER_LENGTH = "a" * 73 + "1"

    def test_register_request_refuses_over_length_password(self) -> None:
        from pydantic import ValidationError

        from mkobi.models.auth import RegisterRequest

        with pytest.raises(ValidationError):
            RegisterRequest(email="user@example.com", password=self._OVER_LENGTH)

    def test_change_password_request_refuses_over_length_new_password(self) -> None:
        from pydantic import ValidationError

        from mkobi.models.auth import ChangePasswordRequest

        with pytest.raises(ValidationError):
            ChangePasswordRequest(
                current_password="CurrentPass123!",
                new_password=self._OVER_LENGTH,
                confirm_password=self._OVER_LENGTH,
            )

    def test_user_create_request_refuses_over_length_password(self) -> None:
        from pydantic import ValidationError

        from mkobi.models.user import UserCreateRequest

        with pytest.raises(ValidationError):
            UserCreateRequest(
                email="user@example.com",
                password=self._OVER_LENGTH,
                role=UserRole.VIEWER,
            )

    async def test_legacy_over_length_password_can_still_log_in(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A stored >72-byte hash must still authenticate through the API.

        The hash is produced exactly as a pre-change deployment produced it (the
        mint path truncated it); the login must succeed with the original value,
        proving the verify path still truncates rather than the login field
        refusing it.
        """
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository

        email = f"legacy_{__import__('uuid').uuid4().hex[:8]}@example.com"
        legacy_password = "z" * 100

        repo = UserRepository()
        await repo.create(
            db=async_db_session,
            email=email,
            password_hash=hash_password(legacy_password),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        response = await async_client.post(
            "/auth/login",
            json={"email": email, "password": legacy_password},
        )
        assert response.status_code == status.HTTP_200_OK, response.text


class TestCanonicalAccountIdentity:
    """One canonical identity across writers, lookups and both login operations."""

    _PASSWORD = "TestPass123!"

    @staticmethod
    async def _delete_users(session, *emails: str) -> None:
        """Delete the rows this test committed (the fixture does not undo them)."""
        from sqlalchemy import delete

        from mkobi.db.models.user import User

        if not emails:
            return
        await session.execute(delete(User).where(User.email.in_(emails)))
        await session.commit()

    async def test_case_varied_json_and_form_login_succeed(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Both login operations accept a case- and whitespace-varied address."""
        from uuid import uuid4

        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository

        email = f"case_login_{uuid4().hex[:8]}@example.com"
        await UserRepository().create(
            db=async_db_session,
            email=email.upper(),
            password_hash=hash_password(self._PASSWORD),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        try:
            json_response = await async_client.post(
                "/auth/login",
                json={"email": email.upper(), "password": self._PASSWORD},
            )
            assert json_response.status_code == status.HTTP_200_OK, json_response.text
            assert json_response.json()["user"]["email"] == email

            form_response = await async_client.post(
                "/auth/login/form",
                data={"username": f"  {email.upper()}  ", "password": self._PASSWORD},
            )
            assert form_response.status_code == status.HTTP_200_OK, form_response.text
            assert form_response.json()["user"]["email"] == email
        finally:
            await self._delete_users(async_db_session, email)

    async def test_bootstrap_identity_signs_in_through_the_api(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The shipped bootstrap identity works from the SPA's JSON login path."""
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository

        email = "admin@example.com"
        repo = UserRepository()
        created_here = await repo.get_by_email(email, async_db_session) is None
        if created_here:
            await repo.create(
                db=async_db_session,
                email=email,
                password_hash=hash_password(self._PASSWORD),
                role=UserRole.ADMIN,
            )
            await async_db_session.commit()

        try:
            response = await async_client.post(
                "/auth/login",
                json={"email": "Admin@Example.COM", "password": self._PASSWORD},
            )
            assert response.status_code == status.HTTP_200_OK, response.text
            assert response.json()["user"]["email"] == email
        finally:
            if created_here:
                await self._delete_users(async_db_session, email)

    async def test_admin_user_create_stores_the_canonical_address(
        self, authenticated_client: AsyncClient, async_db_session
    ) -> None:
        """The admin create endpoint persists the canonical identity."""
        from uuid import uuid4

        from mkobi.db.repositories.user_repo import UserRepository

        email = f"admin_create_{uuid4().hex[:8]}@example.com"
        response = await authenticated_client.post(
            "/users/",
            json={
                "email": f"  {email.upper()}  ",
                "password": self._PASSWORD,
                "role": "viewer",
            },
        )
        assert response.status_code == status.HTTP_201_CREATED, response.text
        assert response.json()["email"] == email

        try:
            stored = await UserRepository().get_by_email(
                email.upper(), async_db_session
            )
            assert stored is not None
            assert stored.email == email
        finally:
            await self._delete_users(async_db_session, email)

    async def test_repository_normalizes_create_update_and_lookup(
        self, async_db_session
    ) -> None:
        """Create and update store the canonical value; lookups resolve it by any case."""
        from uuid import uuid4

        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository

        email = f"repo_identity_{uuid4().hex[:8]}@example.com"
        repo = UserRepository()
        created = await repo.create(
            db=async_db_session,
            email=f"  {email.upper()}  ",
            password_hash=hash_password(self._PASSWORD),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        assert created is not None
        assert created.email == email

        updated_email = f"updated_{email}"
        try:
            updated = await repo.update(
                created.id, async_db_session, email=f"  {updated_email.upper()}  "
            )
            await async_db_session.commit()
            assert updated is not None
            assert updated.email == updated_email

            found = await repo.get_by_email(updated_email.upper(), async_db_session)
            assert found is not None
            assert found.id == created.id
        finally:
            await self._delete_users(async_db_session, email, updated_email)

    async def test_registration_duplicate_check_is_case_insensitive(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A case variant of a pending address is the documented duplicate."""
        from uuid import uuid4

        from sqlalchemy import delete

        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        email = f"reg_case_{uuid4().hex[:8]}@example.com"
        first = await async_client.post(
            "/auth/register-request", json={"email": email.upper()}
        )
        assert first.status_code == status.HTTP_201_CREATED, first.text
        assert first.json()["email"] == email

        try:
            second = await async_client.post(
                "/auth/register-request", json={"email": email}
            )
            assert second.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
            assert second.json()["code"] == "VALIDATION_ERROR"

            stored = await RegistrationRequestRepository().get_by_email(
                email.upper(), async_db_session
            )
            assert stored is not None
            assert stored.email == email
        finally:
            await async_db_session.execute(
                delete(RegistrationRequest).where(RegistrationRequest.email == email)
            )
            await async_db_session.commit()

    async def test_legacy_mixed_case_row_signs_in_without_rewrite(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A pre-canonical row signs in and is not rewritten by the lookup."""
        from uuid import uuid4

        from sqlalchemy import select, text

        from mkobi.core.security import hash_password
        from mkobi.db.models.user import User

        mixed = f"Legacy.Admin.{uuid4().hex[:8]}@Example.COM"
        canonical = mixed.lower()
        legacy_id = uuid4()
        await async_db_session.execute(
            text(
                "INSERT INTO users (id, email, password_hash, role, is_active) "
                "VALUES (:id, :email, :password, :role, true)"
            ),
            {
                "id": str(legacy_id),
                "email": mixed,
                "password": hash_password(self._PASSWORD),
                "role": UserRole.VIEWER,
            },
        )
        await async_db_session.commit()

        try:
            response = await async_client.post(
                "/auth/login",
                json={"email": canonical.upper(), "password": self._PASSWORD},
            )
            assert response.status_code == status.HTTP_200_OK, response.text
            # The same row signed in; the stored value was not rewritten.
            assert response.json()["user"]["id"] == str(legacy_id)
            assert response.json()["user"]["email"].lower() == canonical

            stored = await async_db_session.scalar(
                select(User.email).where(User.email == mixed)
            )
            assert stored == mixed, "the lookup must not rewrite the stored value"
        finally:
            await self._delete_users(async_db_session, mixed)

    async def test_concurrent_case_variant_registration_keeps_one_row(
        self, async_session_maker
    ) -> None:
        """Two concurrent case variants leave exactly one request row."""
        import asyncio
        from uuid import uuid4

        from sqlalchemy import delete, func, select

        from mkobi.db.models.registration_request import RegistrationRequest
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        canonical = f"concurrent_identity_{uuid4().hex[:8]}@example.com"
        repo = RegistrationRequestRepository()

        async def create(value: str):
            async with async_session_maker() as session:
                created = await repo.create(value, "127.0.0.1", session)
                await session.commit()
                return created

        try:
            results = await asyncio.gather(
                create(canonical), create(canonical.upper())
            )
            assert sum(result is not None for result in results) == 1

            async with async_session_maker() as session:
                count = await session.scalar(
                    select(func.count())
                    .select_from(RegistrationRequest)
                    .where(RegistrationRequest.email == canonical)
                )
                assert count == 1
        finally:
            async with async_session_maker() as session:
                await session.execute(
                    delete(RegistrationRequest).where(
                        RegistrationRequest.email == canonical
                    )
                )
                await session.commit()
