"""Integration tests for cookie-based authentication flow and admin password reset.

Tests cover the complete cookie-based authentication flow:
- Login sets refresh token cookie
- Refresh reads from cookie
- Logout clears cookie
- Edge cases (missing cookie, invalid cookie)

Also tests for admin password reset endpoint and registration approval flow.
"""

import asyncio
import re
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import status
from httpx import AsyncClient
from jose import jwt
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

import mkobi.core.security as security
from mkobi.config import get_config
from mkobi.core.security import (
    COOKIE_NAME,
    SESSION_STARTED_AT_CLAIM,
    decode_token,
    revoke_all_user_tokens,
    validate_refresh_token,
)
from mkobi.db.repositories.user_repo import UserRepository
from tests.conftest import build_test_refresh_token


def _extract_refresh_token(response) -> str:
    """Extract refresh token value from set-cookie header.

    Args:
        response: HTTP response with set-cookie header.

    Returns:
        The refresh token value string.
    """
    set_cookie = response.headers.get("set-cookie", "")
    # Format: mkobi_refresh_token=<token>; ...
    for part in set_cookie.split(";"):
        part = part.strip()
        if part.startswith("mkobi_refresh_token="):
            return part.split("=", 1)[1]
    return ""


class TestCookieAuthFlow:
    """Tests for end-to-end cookie-based authentication flow."""

    async def test_login_sets_refresh_cookie(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test that login sets refresh token as httpOnly cookie."""
        response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert response.status_code == status.HTTP_200_OK

        # Verify access token in JSON response
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert "user" in data

        # Verify refresh token cookie is set with security attributes
        assert "set-cookie" in response.headers
        set_cookie = response.headers["set-cookie"]
        assert "mkobi_refresh_token" in set_cookie
        assert "httponly" in set_cookie.lower()
        assert "secure" in set_cookie.lower()
        assert "samesite=strict" in set_cookie.lower()

    async def test_refresh_reads_from_cookie(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test that refresh endpoint reads token from cookie set by login."""
        # First login to get refresh cookie
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK

        # Extract cookie from login response
        refresh_token = _extract_refresh_token(login_response)
        assert refresh_token, "Refresh token should be set in cookie"

        # Then refresh using the cookie
        refresh_response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": refresh_token},
        )
        assert refresh_response.status_code == status.HTTP_200_OK
        assert "access_token" in refresh_response.json()
        assert refresh_response.json()["token_type"] == "bearer"

    async def test_logout_clears_cookie(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test that logout clears the refresh token cookie."""
        # Login first
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK

        # Extract cookie from login response
        refresh_token = _extract_refresh_token(login_response)

        # Logout - need access token in header for authentication
        access_token = login_response.json()["access_token"]
        response = await async_client.post(
            "/auth/logout",
            cookies={"mkobi_refresh_token": refresh_token},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["message"] == "Logged out successfully"

        # Verify cookie is cleared (set to empty with past expiry)
        set_cookie = response.headers.get("set-cookie", "")
        assert "mkobi_refresh_token" in set_cookie
        # Cookie should be cleared (empty value or max-age=0)
        assert (
            "max-age=0" in set_cookie.lower()
            or "mkobi_refresh_token=;" in set_cookie.lower()
        )

    async def test_refresh_fails_without_cookie(
        self, async_client: AsyncClient
    ) -> None:
        """Test that refresh fails without refresh cookie."""
        response = await async_client.post("/auth/refresh")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "Refresh token not found"

    async def test_refresh_fails_with_invalid_cookie(
        self, async_client: AsyncClient
    ) -> None:
        """Test that refresh fails with invalid refresh cookie."""
        response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": "invalid.token.here"},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"] == "Invalid token"

    async def test_refresh_returns_new_access_token(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test that refresh returns a valid access token."""
        # Login to get initial cookie
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK

        # Extract cookie from login response
        refresh_token = _extract_refresh_token(login_response)

        # Refresh
        response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": refresh_token},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "access_token" in data
        # Verify the token is valid by decoding it
        from mkobi.core.security import decode_token

        payload = decode_token(data["access_token"])
        assert payload is not None
        assert payload["user_id"] == str(test_user["id"])
        assert payload["email"] == test_user["email"]

    async def test_refresh_rotates_refresh_cookie(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Each refresh rotates the refresh cookie, and the new cookie works."""
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK
        first_cookie = _extract_refresh_token(login_response)
        assert first_cookie, "login must set a refresh cookie"

        # First refresh: must set a new cookie value.
        first_refresh = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": first_cookie},
        )
        assert first_refresh.status_code == status.HTTP_200_OK
        rotated_cookie = _extract_refresh_token(first_refresh)
        assert rotated_cookie, "refresh must rotate and set a refresh cookie"
        assert rotated_cookie != first_cookie

        # Second refresh with the rotated cookie must succeed.
        second_refresh = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": rotated_cookie},
        )
        assert second_refresh.status_code == status.HTTP_200_OK
        assert "access_token" in second_refresh.json()

    async def test_refresh_does_not_revoke_presented_token(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """The presented refresh token is not revoked by rotation (deliberate).

        Rotation replaces the cookie but leaves the presented token's jti valid,
        so the previous cookie keeps working until its own TTL. This pins the
        ruling's choice: reuse detection is deferred to the frontend's phase, and
        a future change to revoke the presented jti must be a conscious decision.
        """
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK
        original_cookie = _extract_refresh_token(login_response)

        # A rotation happens; the response carries a different cookie.
        refresh_response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": original_cookie},
        )
        assert refresh_response.status_code == status.HTTP_200_OK
        assert _extract_refresh_token(refresh_response) != original_cookie

        # The original cookie is still accepted: the presented jti was not revoked.
        replay_response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": original_cookie},
        )
        assert replay_response.status_code == status.HTTP_200_OK
        assert "access_token" in replay_response.json()

    async def test_full_auth_flow_login_refresh_logout(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Test complete authentication flow: login -> refresh -> logout."""
        # 1. Login and verify cookie is set
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": test_user["email"],
                "password": "TestPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK
        assert "set-cookie" in login_response.headers

        # Extract access token and refresh token
        access_token = login_response.json()["access_token"]
        refresh_token = _extract_refresh_token(login_response)

        # 2. Refresh using the cookie
        refresh_response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": refresh_token},
        )
        assert refresh_response.status_code == status.HTTP_200_OK
        assert "access_token" in refresh_response.json()

        # 3. Logout and verify cookie is cleared
        logout_response = await async_client.post(
            "/auth/logout",
            cookies={"mkobi_refresh_token": refresh_token},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert logout_response.status_code == status.HTTP_200_OK

        # 4. Verify refresh no longer works after logout
        # Use a valid token but without the cookie, or with cleared cookie
        final_refresh = await async_client.post("/auth/refresh")
        assert final_refresh.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_refresh_with_expired_token(self, async_client: AsyncClient) -> None:
        """Test refresh with expired token returns 401."""
        from datetime import UTC, datetime, timedelta

        from jose import jwt

        expired_token = jwt.encode(
            {
                "sub": "test-user-id",
                "email": "test@example.com",
                "role": "admin",
                "exp": datetime.now(UTC) - timedelta(hours=1),
            },
            "test_secret_key_change_in_production",
            algorithm="HS256",
        )

        response = await async_client.post(
            "/auth/refresh",
            cookies={"mkobi_refresh_token": expired_token},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


class TestAdminResetPasswordEndpoint:
    """Tests for POST /admin/users/{user_id}/reset-password endpoint."""

    async def test_admin_reset_password_success(
        self, async_client: AsyncClient, test_user: dict, async_db_session
    ) -> None:
        """Test admin can reset another user's password."""
        # Create a target user (viewer) for the admin to reset
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        target_user = await user_repo.create(
            db=async_db_session,
            email="target_reset@example.com",
            password_hash=hash_password("TargetPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        # Create admin user for testing
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_reset_test@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Admin resets target user's password
        response = await async_client.post(
            f"/admin/users/{target_user.id}/reset-password",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        # Response contains retrieval_token, not temp_password directly
        assert "retrieval_token" in data
        assert "user_id" in data
        assert data["user_id"] == str(target_user.id)

        # The retired credential GET refuses the handle (task 287); the POST body
        # is the only way to claim it.
        retrieval_token = data["retrieval_token"]
        refused_response = await async_client.get(
            f"/admin/temp-passwords/{retrieval_token}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert refused_response.status_code in (
            status.HTTP_404_NOT_FOUND,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

        retrieve_response = await async_client.post(
            "/admin/temp-passwords",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"retrieval_token": retrieval_token},
        )
        assert retrieve_response.status_code == status.HTTP_200_OK
        retrieve_data = retrieve_response.json()
        assert "temp_password" in retrieve_data
        temp_password = retrieve_data["temp_password"]
        assert len(temp_password) >= 16
        # Verify temp password has letters and digits
        assert re.search(r"[a-zA-Z]", temp_password) is not None
        assert re.search(r"\d", temp_password) is not None

    async def test_admin_reset_password_self_guard(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test admin cannot reset own password."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_self_reset@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Admin tries to reset own password - should fail
        response = await async_client.post(
            f"/admin/users/{admin_user.id}/reset-password",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        # SECB-7: the route emits a fixed detail naming the failure class; the
        # service's own "cannot reset your own password" text is logged, not
        # returned. The refusal itself (422, VALIDATION_ERROR) is unchanged.
        assert response.json()["detail"] == "Invalid password reset"

    async def test_admin_reset_password_nonexistent_user(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test admin reset password for non-existent user returns 400."""
        from uuid import uuid4

        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_nonexist_reset@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Try to reset non-existent user
        fake_user_id = uuid4()
        response = await async_client.post(
            f"/admin/users/{fake_user_id}/reset-password",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert "not found" in response.json()["detail"].lower()

    async def test_admin_reset_password_non_admin_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test non-admin user cannot access admin reset password endpoint."""
        from uuid import uuid4

        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_reset_forbidden@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        viewer_token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })

        # Viewer tries to access admin endpoint - should be forbidden
        fake_user_id = uuid4()
        response = await async_client.post(
            f"/admin/users/{fake_user_id}/reset-password",
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN


class TestRegistrationApprovalForcePasswordChange:
    """Tests for force_password_change flag during registration approval."""

    async def test_approve_registration_sets_force_password_change(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test that approving registration sets force_password_change=True on user."""
        from mkobi.core.security import create_access_token, hash_password
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create admin user
        admin_user = await user_repo.create(
            db=async_db_session,
            email="admin_approve_test@example.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
        )
        await async_db_session.commit()

        admin_token = create_access_token({
            "user_id": str(admin_user.id),
            "email": admin_user.email,
        })

        # Create registration request
        reg_repo = RegistrationRequestRepository()
        reg_request = await reg_repo.create(
            email="approve_force_test@example.com",
            ip="127.0.0.1",
            db=async_db_session,
        )
        await async_db_session.commit()

        # Approve the registration request
        response = await async_client.post(
            f"/admin/registration-requests/{reg_request.id}/approve",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code == status.HTTP_200_OK

        # Verify response contains retrieval_token (not temp_password)
        data = response.json()
        assert "retrieval_token" in data
        assert "user_id" in data
        assert "temp_password" not in data
        assert data["message"] == "Registration request approved"

        # Verify user was created with force_password_change=True
        user = await user_repo.get_by_email(
            email="approve_force_test@example.com",
            db=async_db_session,
        )
        assert user is not None
        assert user.force_password_change is True

    async def test_password_change_clears_force_password_change(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test that changing password clears force_password_change flag."""
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create a user with force_password_change=True
        user = await user_repo.create(
            db=async_db_session,
            email="force_change_clear@example.com",
            password_hash=hash_password("TempPass123!"),
            role=UserRole.VIEWER,
        )
        # Manually set the flag (simulating approved registration state)
        await user_repo.update(
            user.id,
            async_db_session,
            force_password_change=True,
        )
        await async_db_session.commit()

        # Verify initial state
        user = await user_repo.get(user.id, async_db_session)
        assert user.force_password_change is True

        # Login to get access token
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": "force_change_clear@example.com",
                "password": "TempPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK
        token = login_response.json()["access_token"]

        # Change password
        change_response = await async_client.post(
            "/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "TempPass123!",
                "new_password": "NewPass123!",
                "confirm_password": "NewPass123!",
            },
        )
        assert change_response.status_code == status.HTTP_200_OK

        # Verify flag is cleared
        user = await user_repo.get(user.id, async_db_session)
        assert user.force_password_change is False

    async def test_password_change_mismatch_returns_422(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test that mismatched passwords return 422 validation error."""
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        # Create a user
        await user_repo.create(
            db=async_db_session,
            email="password_mismatch_test@example.com",
            password_hash=hash_password("TempPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        # Login to get access token
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": "password_mismatch_test@example.com",
                "password": "TempPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK
        token = login_response.json()["access_token"]

        # Try to change password with mismatched confirmation
        change_response = await async_client.post(
            "/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "TempPass123!",
                "new_password": "NewPass123!",
                "confirm_password": "DifferentPass123!",
            },
        )
        assert change_response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        data = change_response.json()
        # Check that error message is in the errors list
        errors_str = str(data.get("errors", []))
        assert "do not match" in errors_str.lower() or "mismatch" in errors_str.lower()

    async def test_password_change_wrong_current_password_returns_422(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A wrong current password is 422 VALIDATION_ERROR, not 401.

        The SPA's axios interceptor treats every 401 as a dead session (silent
        refresh, replay, then a "session expired" sign-out), so mapping a wrong
        current password to 401 would cost the user their session and the real
        error. It must be 422 and fall through the interceptor's
        ``status !== 401 && status !== 429`` arm.
        """
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()

        await user_repo.create(
            db=async_db_session,
            email="wrong_current_password_test@example.com",
            password_hash=hash_password("TempPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": "wrong_current_password_test@example.com",
                "password": "TempPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK
        token = login_response.json()["access_token"]

        # WRONG current password, but new/confirm match and meet strength rules.
        change_response = await async_client.post(
            "/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "WrongCurrent123!",
                "new_password": "NewPass123!",
                "confirm_password": "NewPass123!",
            },
        )
        assert change_response.status_code != status.HTTP_401_UNAUTHORIZED
        assert change_response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert change_response.json()["code"] == "VALIDATION_ERROR"

    async def test_change_password_revokes_existing_tokens(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A successful password change must withdraw the user's existing sessions.

        Behavioural, not a mock-call assertion: a token minted before the change
        is refused by a protected route afterwards, with a revocation error. This
        proves the revocation targets the changing user and runs after the commit
        (a pre-commit revocation would still pass a mock assertion).
        """
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        await user_repo.create(
            db=async_db_session,
            email="change_pwd_revoke_test@example.com",
            password_hash=hash_password("OldPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        # Obtain a token representing an existing session.
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": "change_pwd_revoke_test@example.com",
                "password": "OldPass123!",
            },
        )
        assert login_response.status_code == status.HTTP_200_OK
        old_token = login_response.json()["access_token"]
        old_headers = {"Authorization": f"Bearer {old_token}"}

        # The session works before the change.
        assert (
            await async_client.get("/auth/me", headers=old_headers)
        ).status_code == status.HTTP_200_OK

        change_response = await async_client.post(
            "/auth/change-password",
            headers=old_headers,
            json={
                "current_password": "OldPass123!",
                "new_password": "NewPass456!",
                "confirm_password": "NewPass456!",
            },
        )
        assert change_response.status_code == status.HTTP_200_OK

        # The pre-change token is now refused with a revocation error.
        me_response = await async_client.get("/auth/me", headers=old_headers)
        assert me_response.status_code == status.HTTP_401_UNAUTHORIZED
        body = me_response.json()
        error_msg = body.get("error", "") or body.get("detail", "")
        assert "revoked" in error_msg.lower()


class TestChangePasswordDualBound:
    """SEC-202: change-password throttling and the 72-byte current-password ceiling.

    The route must bound current-password verification (5 per authenticated user,
    50 per peer, 300 s) before any verification runs, and the request model must
    reject an over-long current password before hashing. A stubbed verifier makes
    the "before verification" ordering observable as a call count rather than as
    a timing guess.
    """

    async def _user_and_token(
        self,
        async_client: AsyncClient,
        async_db_session,
        email: str,
        password: str = "OldPass123!",
    ):
        """Provision a user and return ``(user, auth headers)`` after a real login."""
        from mkobi.core.security import hash_password
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import UserRole

        user_repo = UserRepository()
        user = await user_repo.create(
            db=async_db_session,
            email=email,
            password_hash=hash_password(password),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()

        login_response = await async_client.post(
            "/auth/login", json={"email": email, "password": password}
        )
        assert login_response.status_code == status.HTTP_200_OK, login_response.text
        return user, {
            "Authorization": f"Bearer {login_response.json()['access_token']}"
        }

    @staticmethod
    def _payload(current_password: str) -> dict[str, str]:
        return {
            "current_password": current_password,
            "new_password": "NewPass456!",
            "confirm_password": "NewPass456!",
        }

    async def test_per_user_and_per_peer_budgets_are_independent(
        self, async_client: AsyncClient, async_db_session, monkeypatch
    ) -> None:
        """Exhausting one budget never consumes the other.

        User A is driven through its whole per-user budget, then refused. The
        shared peer budget is still far from its ceiling and user B, on the same
        peer, is served. The reverse is then proven: with the peer ceiling
        seeded at its limit, a fresh request is refused by the peer bound without
        touching that user's own counter. A stubbed verifier records every call so
        each 429 is shown to precede verification.
        """
        from mkobi.api.routes.auth import _identifier_digest, _rate_limit_keys

        user_a, headers_a = await self._user_and_token(
            async_client, async_db_session, "cp_budget_a@example.com"
        )
        user_b, headers_b = await self._user_and_token(
            async_client, async_db_session, "cp_budget_b@example.com"
        )

        stub = _VerifyStub(result=False)
        monkeypatch.setattr("mkobi.services.auth_service.verify_password", stub)

        # Exhaust user A's per-user bound: 5 attempts are verified and refused
        # as validation failures, the 6th is throttled.
        for i in range(5):
            response = await async_client.post(
                "/auth/change-password",
                headers=headers_a,
                json=self._payload("WrongCurrent123!"),
            )
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, (
                f"attempt {i + 1} should reach verification, got {response.status_code}"
            )
            assert response.json()["code"] == "VALIDATION_ERROR"
        assert len(stub.calls) == 5, "each in-budget attempt must reach the verifier"

        throttled_a = await async_client.post(
            "/auth/change-password",
            headers=headers_a,
            json=self._payload("WrongCurrent123!"),
        )
        assert throttled_a.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert throttled_a.headers["retry-after"].isdigit()
        assert len(stub.calls) == 5, "a 429 must run before the verifier"

        app_redis = async_client._transport.app.state.mock_redis
        peer_key, identifier_key_a = _rate_limit_keys(
            "change-password", "127.0.0.1", _identifier_digest(str(user_a.id))
        )
        assert int(app_redis._data[identifier_key_a]) >= 5
        assert int(app_redis._data[peer_key]) < 50, (
            "the peer bound must not engage while only one user exhausts its budget"
        )

        # User B behind the same peer owns a separate budget and is served.
        response_b = await async_client.post(
            "/auth/change-password",
            headers=headers_b,
            json=self._payload("WrongCurrent123!"),
        )
        assert response_b.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response_b.json()["code"] == "VALIDATION_ERROR"

        # Reverse direction: at the peer ceiling, B is refused without its own
        # counter moving. ``_enforce_dual_rate_limit`` checks the peer first, so a
        # peer refusal must not consume the per-user budget.
        _, identifier_key_b = _rate_limit_keys(
            "change-password", "127.0.0.1", _identifier_digest(str(user_b.id))
        )
        identifier_b_before = int(app_redis._data[identifier_key_b])
        app_redis._data[peer_key] = "50"
        calls_before = len(stub.calls)

        throttled_peer = await async_client.post(
            "/auth/change-password",
            headers=headers_b,
            json=self._payload("WrongCurrent123!"),
        )
        assert throttled_peer.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert throttled_peer.headers["retry-after"].isdigit()
        assert len(stub.calls) == calls_before, (
            "a peer 429 must run before the verifier"
        )
        assert int(app_redis._data[identifier_key_b]) == identifier_b_before, (
            "a peer-bound refusal must not consume the per-user budget"
        )

    async def test_exactly_72_byte_current_password_is_accepted_verbatim(
        self, async_client: AsyncClient, async_db_session, monkeypatch
    ) -> None:
        """A 72-byte value with surrounding whitespace reaches the verifier intact."""
        _, headers = await self._user_and_token(
            async_client, async_db_session, "cp_72_accept@example.com"
        )

        stub = _VerifyStub(result=True)
        monkeypatch.setattr("mkobi.services.auth_service.verify_password", stub)

        current = " " + ("a" * 70) + " "
        assert len(current.encode("utf-8")) == 72

        response = await async_client.post(
            "/auth/change-password",
            headers=headers,
            json=self._payload(current),
        )
        assert response.status_code == status.HTTP_200_OK, response.text
        assert stub.calls == [current], (
            "the verifier must receive the received value byte-for-byte"
        )

    async def test_73_byte_current_password_is_rejected_before_verification(
        self, async_client: AsyncClient, async_db_session, monkeypatch
    ) -> None:
        """One byte over the ceiling is a 422 and the verifier is never called."""
        _, headers = await self._user_and_token(
            async_client, async_db_session, "cp_73_reject@example.com"
        )

        stub = _VerifyStub(result=True)
        monkeypatch.setattr("mkobi.services.auth_service.verify_password", stub)

        current = "a" * 73
        assert len(current.encode("utf-8")) == 73

        response = await async_client.post(
            "/auth/change-password",
            headers=headers,
            json=self._payload(current),
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["code"] == "VALIDATION_ERROR"
        assert "72" in str(response.json()), "the byte ceiling must be named"
        assert stub.calls == [], "an over-long value must not reach the verifier"

    async def test_multibyte_current_password_boundary_counts_bytes(
        self, async_client: AsyncClient, async_db_session, monkeypatch
    ) -> None:
        """A 3-byte codepoint is weighed by byte length, not character count."""
        _, accepted_headers = await self._user_and_token(
            async_client, async_db_session, "cp_multibyte_accept@example.com"
        )
        # A successful change revokes the caller's session, so the rejection case
        # uses its own authenticated user rather than the now-revoked token.
        _, rejected_headers = await self._user_and_token(
            async_client, async_db_session, "cp_multibyte_reject@example.com"
        )

        stub = _VerifyStub(result=True)
        monkeypatch.setattr("mkobi.services.auth_service.verify_password", stub)

        # 70 characters, 72 bytes exactly: admitted and forwarded verbatim.
        accepted = ("a" * 69) + "\u20ac"
        assert len(accepted) == 70
        assert len(accepted.encode("utf-8")) == 72
        accepted_response = await async_client.post(
            "/auth/change-password",
            headers=accepted_headers,
            json=self._payload(accepted),
        )
        assert accepted_response.status_code == status.HTTP_200_OK, (
            accepted_response.text
        )
        assert stub.calls == [accepted]

        # 71 characters, 73 bytes: over the ceiling although only 71 characters.
        rejected = ("a" * 70) + "\u20ac"
        assert len(rejected) == 71
        assert len(rejected.encode("utf-8")) == 73
        rejected_response = await async_client.post(
            "/auth/change-password",
            headers=rejected_headers,
            json=self._payload(rejected),
        )
        assert rejected_response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert rejected_response.json()["code"] == "VALIDATION_ERROR"
        assert stub.calls == [accepted], (
            "a byte-count refusal must not reach the verifier"
        )

    async def test_wrong_current_password_inside_budget_is_validation_not_429(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A genuinely wrong current password stays the existing 422 failure."""
        _, headers = await self._user_and_token(
            async_client, async_db_session, "cp_wrong_inside_budget@example.com"
        )

        response = await async_client.post(
            "/auth/change-password",
            headers=headers,
            json=self._payload("WrongCurrent123!"),
        )
        assert response.status_code != status.HTTP_429_TOO_MANY_REQUESTS
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["code"] == "VALIDATION_ERROR"


class _VerifyStub:
    """Call-recording stand-in for ``mkobi.services.auth_service.verify_password``."""

    def __init__(self, result: bool) -> None:
        self.result = result
        self.calls: list[str] = []

    def __call__(self, password: str, password_hash: str) -> bool:
        self.calls.append(password)
        return self.result


class TestDisplayNameComputation:
    """Tests for display_name computed field extraction from email."""

    def test_display_name_standard_email(self) -> None:
        """Test display_name extraction from standard email address.

        Given: user@example.com
        Expected: user
        """
        from mkobi.models.enums import UserRole
        from mkobi.models.user import UserRead

        user = UserRead(
            id="550e8400-e29b-41d4-a716-446655440000",
            email="user@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            created_at="2026-04-24T16:02:46+03:00",
        )
        assert user.display_name == "user"

    def test_display_name_with_dots_and_numbers(self) -> None:
        """Test display_name with complex email prefix containing dots and numbers.

        Given: john.smith123@company.org
        Expected: john.smith123
        """
        from mkobi.models.enums import UserRole
        from mkobi.models.user import UserRead

        user = UserRead(
            id="550e8400-e29b-41d4-a716-446655440000",
            email="john.smith123@company.org",
            role=UserRole.EDITOR,
            is_active=True,
            created_at="2026-04-24T16:02:46+03:00",
        )
        assert user.display_name == "john.smith123"

    def test_display_name_plus_addressing(self) -> None:
        """Test display_name with plus addressing in email.

        Given: user+tag@example.com
        Expected: user+tag
        """
        from mkobi.models.enums import UserRole
        from mkobi.models.user import UserRead

        user = UserRead(
            id="550e8400-e29b-41d4-a716-446655440000",
            email="user+tag@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            created_at="2026-04-24T16:02:46+03:00",
        )
        assert user.display_name == "user+tag"

    def test_display_name_with_numbers(self) -> None:
        """Test display_name with numeric prefix.

        Given: user123@company.org
        Expected: user123
        """
        from mkobi.models.enums import UserRole
        from mkobi.models.user import UserRead

        user = UserRead(
            id="550e8400-e29b-41d4-a716-446655440000",
            email="user123@company.org",
            role=UserRole.VIEWER,
            is_active=True,
            created_at="2026-04-24T16:02:46+03:00",
        )
        assert user.display_name == "user123"

    def test_display_name_subdomain_email(self) -> None:
        """Test display_name with subdomain email.

        Given: user@sub.domain.com
        Expected: user (subdomain does not affect prefix extraction)
        """
        from mkobi.models.enums import UserRole
        from mkobi.models.user import UserRead

        user = UserRead(
            id="550e8400-e29b-41d4-a716-446655440000",
            email="user@sub.domain.com",
            role=UserRole.VIEWER,
            is_active=True,
            created_at="2026-04-24T16:02:46+03:00",
        )
        assert user.display_name == "user"

    def test_display_name_serialization(self) -> None:
        """Test that display_name is included in model serialization."""
        from mkobi.models.enums import UserRole
        from mkobi.models.user import UserRead

        user = UserRead(
            id="550e8400-e29b-41d4-a716-446655440000",
            email="jane.doe@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            created_at="2026-04-24T16:02:46+03:00",
        )

        # Test JSON serialization includes display_name
        json_data = user.model_dump(mode="json")
        assert "display_name" in json_data
        assert json_data["display_name"] == "jane.doe"


class TestIdentityPathStaysBounded:
    """Login and an authenticated status read never touch the aggregate volume.

    The identity select runs on every authenticated request, so an eager
    ``Dashboard.aggregated_data`` load would make login and every status read
    proportional to the stored aggregate set. The engine-level listener sees
    every statement the request issues on the test database, which is exactly
    the path a real request takes.
    """

    async def _engine_statements(self, async_test_engine):
        from sqlalchemy import event

        statements: list[str] = []

        def _record(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(async_test_engine.sync_engine, "before_cursor_execute", _record)
        return statements, lambda: event.remove(
            async_test_engine.sync_engine, "before_cursor_execute", _record
        )

    async def _owned_dashboard_with_rows(self, db, owner_id) -> None:
        """Give ``owner_id`` a dashboard that holds real aggregate rows.

        Without this the identity select resolves a user with no dashboards and
        the eager aggregate load never happens, so the test would pass on the
        pre-fix code. The fixture is what makes the assertion discriminating.
        """
        from uuid import uuid4

        from mkobi.data.storage.manager import StorageManager
        from mkobi.db.repositories.access_repo import AccessRepository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.enums import DashboardPermission
        from mkobi.models.graph import GraphCreate
        from mkobi.services.dashboard_service import DashboardService
        from mkobi.services.graph_service import GraphService

        service = DashboardService(DashboardRepository(), AccessRepository())
        dashboard = await service.create_dashboard(
            name=f"auth-bounded-{uuid4().hex[:8]}",
            config={"graph_types": ["bar"]},
            owner_id=owner_id,
            db=db,
        )
        graph = await GraphService(GraphRepository()).create(
            GraphCreate(
                name="Auth Bounded Graph",
                type="bar",
                dashboard_id=dashboard.id,
                config={},
                dimensions=["category"],
                metrics=["revenue"],
            ),
            db=db,
        )
        await AccessRepository().grant_access(
            db=db,
            user_id=owner_id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await StorageManager(db=db).save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"category": f"cat-{i}"},
                    "metrics": {"revenue": i},
                }
                for i in range(5)
            ],
            clear_old=True,
        )
        await db.commit()

    async def test_login_does_not_read_aggregates(
        self,
        async_client: AsyncClient,
        async_db_session,
        async_test_engine,
        test_user: dict,
    ) -> None:
        """A login for a dashboard owner never selects from ``aggregated_data``."""
        await self._owned_dashboard_with_rows(async_db_session, test_user["id"])

        statements, remove = await self._engine_statements(async_test_engine)
        try:
            bounded = await async_client.post(
                "/auth/login",
                json={
                    "email": test_user["email"],
                    "password": "TestPass123!",
                },
            )
        finally:
            remove()

        assert bounded.status_code == status.HTTP_200_OK
        assert [s for s in statements if "aggregated_data" in s.lower()] == []

    async def test_authenticated_status_read_does_not_read_aggregates(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        async_test_engine,
        test_user: dict,
    ) -> None:
        """The auth gate + batch status answer without an aggregate SELECT."""
        from uuid import uuid4

        await self._owned_dashboard_with_rows(async_db_session, test_user["id"])
        dashboard_id = uuid4()
        batch_id = uuid4()
        statements, remove = await self._engine_statements(async_test_engine)
        try:
            response = await authenticated_client.get(
                f"/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
            )
        finally:
            remove()

        # Any status is acceptable as long as the identity path is bounded; a
        # missing dashboard must not make the gate read the aggregate volume.
        assert response.status_code in {
            status.HTTP_200_OK,
            status.HTTP_403_FORBIDDEN,
            status.HTTP_404_NOT_FOUND,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        }
        assert [s for s in statements if "aggregated_data" in s.lower()] == []


class _Orig:
    """Minimal driver-error double exposing the SQLSTATE the classifier reads."""

    def __init__(self, sqlstate: str, constraint_name: str | None = None) -> None:
        self.sqlstate = sqlstate
        self.constraint_name = constraint_name


class _UsersInsertFailingRepository(UserRepository):
    """User repository whose insert raises a chosen IntegrityError, else delegates."""

    def __init__(self, exc: IntegrityError) -> None:
        super().__init__()
        self._exc = exc

    async def create(self, *args, **kwargs):
        raise self._exc


async def _seed_pending_request(db, email: str):
    from mkobi.db.repositories.registration_request_repo import (
        RegistrationRequestRepository,
    )

    request = await RegistrationRequestRepository().create(email, "127.0.0.1", db)
    assert request is not None
    await db.commit()
    return request.id


async def _cleanup_registration(db, email: str) -> None:
    from mkobi.db.models.registration_request import RegistrationRequest
    from mkobi.db.models.user import User

    await db.execute(
        delete(RegistrationRequest).where(RegistrationRequest.email == email)
    )
    await db.execute(delete(User).where(User.email == email))
    await db.commit()


class TestRegistrationDecisionEndpoints:
    """The approve/reject endpoints consume the typed pending-only outcome."""

    async def test_approve_then_reject_commits_only_the_approval(
        self, async_client: AsyncClient, async_db_session, auth_headers, test_user
    ) -> None:
        """One approval commits; the following reject is refused as duplicate."""
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.db.repositories.user_repo import UserRepository

        email = f"pair_{uuid4().hex[:8]}@example.com"
        request_id = await _seed_pending_request(async_db_session, email)
        try:
            approve = await async_client.post(
                f"/admin/registration-requests/{request_id}/approve",
                headers=auth_headers,
            )
            reject = await async_client.post(
                f"/admin/registration-requests/{request_id}/reject",
                headers=auth_headers,
            )

            assert approve.status_code == status.HTTP_200_OK
            assert reject.status_code == status.HTTP_409_CONFLICT
            assert reject.json()["code"] == "DUPLICATE_RESOURCE"

            user = await UserRepository().get_by_email(email, db=async_db_session)
            assert user is not None
            request = await RegistrationRequestRepository().get_by_id(
                request_id, async_db_session
            )
            assert request is not None
            assert request.status.value == "approved"
            assert request.reviewed_by == test_user["id"]
        finally:
            await _cleanup_registration(async_db_session, email)

    async def test_approve_missing_request_returns_not_found(
        self, async_client: AsyncClient, auth_headers
    ) -> None:
        response = await async_client.post(
            f"/admin/registration-requests/{uuid4()}/approve",
            headers=auth_headers,
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == "NOT_FOUND"

    async def test_reject_missing_request_returns_not_found(
        self, async_client: AsyncClient, auth_headers
    ) -> None:
        response = await async_client.post(
            f"/admin/registration-requests/{uuid4()}/reject",
            headers=auth_headers,
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == "NOT_FOUND"

    async def test_approve_non_pending_returns_duplicate_resource(
        self, async_client: AsyncClient, async_db_session, auth_headers
    ) -> None:
        email = f"twice_{uuid4().hex[:8]}@example.com"
        request_id = await _seed_pending_request(async_db_session, email)
        try:
            first = await async_client.post(
                f"/admin/registration-requests/{request_id}/approve",
                headers=auth_headers,
            )
            second = await async_client.post(
                f"/admin/registration-requests/{request_id}/approve",
                headers=auth_headers,
            )
            assert first.status_code == status.HTTP_200_OK
            assert second.status_code == status.HTTP_409_CONFLICT
            assert second.json()["code"] == "DUPLICATE_RESOURCE"
        finally:
            await _cleanup_registration(async_db_session, email)

    async def test_user_creation_race_returns_409_not_500(
        self, async_client: AsyncClient, async_db_session, auth_headers
    ) -> None:
        """A lost users-email unique race reaches the endpoint as 409."""
        from mkobi.api.deps import get_auth_service
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.main import app
        from mkobi.services.auth_service import AuthService

        email = f"http_race_{uuid4().hex[:8]}@example.com"
        request_id = await _seed_pending_request(async_db_session, email)
        # Real asyncpg shape: SQLSTATE 23505 with no constraint name, so the
        # statement prefix is the identity the classifier reads in production.
        conflict = IntegrityError(
            "INSERT INTO users (email) VALUES ($1)",
            (email,),
            _Orig("23505"),
        )
        service = AuthService(
            _UsersInsertFailingRepository(conflict),
            RegistrationRequestRepository(),
            temp_password_store=AsyncMock(),
        )
        app.dependency_overrides[get_auth_service] = lambda: service
        try:
            response = await async_client.post(
                f"/admin/registration-requests/{request_id}/approve",
                headers=auth_headers,
            )
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.json()["code"] == "DUPLICATE_RESOURCE"

            request = await RegistrationRequestRepository().get_by_id(
                request_id, async_db_session
            )
            assert request is not None
            assert request.status.value == "pending"
        finally:
            await _cleanup_registration(async_db_session, email)

    async def test_unrelated_integrity_failure_returns_500(
        self, async_client: AsyncClient, async_db_session, auth_headers
    ) -> None:
        """A check-constraint failure follows the central server-error contract."""
        from mkobi.api.deps import get_auth_service
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )
        from mkobi.main import app
        from mkobi.services.auth_service import AuthService

        email = f"http_check_{uuid4().hex[:8]}@example.com"
        request_id = await _seed_pending_request(async_db_session, email)
        failure = IntegrityError(
            "INSERT INTO users (email) VALUES ($1)",
            (email,),
            _Orig("23514", "users_email_length_check"),
        )
        service = AuthService(
            _UsersInsertFailingRepository(failure),
            RegistrationRequestRepository(),
            temp_password_store=AsyncMock(),
        )
        app.dependency_overrides[get_auth_service] = lambda: service
        try:
            response = await async_client.post(
                f"/admin/registration-requests/{request_id}/approve",
                headers=auth_headers,
            )
            assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
            assert response.json()["code"] == "INTERNAL_ERROR"
        finally:
            await _cleanup_registration(async_db_session, email)


class TestAbsoluteSessionLifetime:
    """The refresh family carries one signed origin and one absolute deadline."""

    def _freeze(self, monkeypatch, now: int) -> None:
        monkeypatch.setattr(security, "current_time_millis", lambda: now)

    def _max_age(self, response) -> int:
        header = response.headers.get("set-cookie", "")
        match = re.search(r"max-age=(\d+)", header, re.IGNORECASE)
        assert match is not None, header
        return int(match.group(1))

    def _refresh_payload(self, token: str) -> dict:
        payload = validate_refresh_token(token)
        assert payload is not None
        return payload

    async def test_login_mints_one_origin_for_both_tokens(
        self, async_client: AsyncClient, test_user: dict
    ) -> None:
        """Login reads the clock once; both tokens carry that single origin."""
        response = await async_client.post(
            "/auth/login",
            json={"email": test_user["email"], "password": "TestPass123!"},
        )
        assert response.status_code == status.HTTP_200_OK
        access = decode_token(response.json()["access_token"])
        assert access is not None
        refresh = self._refresh_payload(_extract_refresh_token(response))
        access_origin = access[SESSION_STARTED_AT_CLAIM]
        refresh_origin = refresh[SESSION_STARTED_AT_CLAIM]
        assert isinstance(access_origin, int)
        assert access_origin == refresh_origin
        assert access["iat"] >= access_origin
        assert refresh["iat"] >= refresh_origin

    async def test_withdrawal_between_login_mints_withdraws_both_tokens(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        """A marker written between the two mints cannot spare the refresh token."""
        from mkobi.api.routes import auth as auth_routes

        base = security.current_time_millis()
        self._freeze(monkeypatch, base)
        app = async_client._transport.app  # type: ignore[attr-defined]
        marker_key = f"user_tokens_revoked:{test_user['id']}"
        captured: dict[str, int] = {}
        real_create_refresh_token = auth_routes.create_refresh_token

        def _mint_after_withdrawal(
            data,
            *,
            session_started_at=None,
            absolute_expiry=None,
            **kwargs,
        ):
            # The marker lands strictly between the access mint (inside
            # AuthService) and this refresh mint.
            captured["origin"] = session_started_at
            app.state.mock_redis._data[marker_key] = str(base)
            return real_create_refresh_token(
                data,
                session_started_at=session_started_at,
                absolute_expiry=absolute_expiry,
            )

        monkeypatch.setattr(
            "mkobi.api.routes.auth.create_refresh_token",
            _mint_after_withdrawal,
        )
        response = await async_client.post(
            "/auth/login",
            json={"email": test_user["email"], "password": "TestPass123!"},
        )
        assert response.status_code == status.HTTP_200_OK
        access = decode_token(response.json()["access_token"])
        assert access is not None
        refresh_token = _extract_refresh_token(response)
        refresh = self._refresh_payload(refresh_token)
        assert access[SESSION_STARTED_AT_CLAIM] == base
        assert refresh[SESSION_STARTED_AT_CLAIM] == base
        assert captured["origin"] == base

        refused_access = await async_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {response.json()['access_token']}"},
        )
        assert refused_access.status_code == status.HTTP_401_UNAUTHORIZED
        assert refused_access.json()["code"] == "TOKEN_REVOKED"

        refused_refresh = await async_client.post(
            "/auth/refresh", cookies={COOKIE_NAME: refresh_token}
        )
        assert refused_refresh.status_code == status.HTTP_401_UNAUTHORIZED
        assert refused_refresh.json()["code"] == "TOKEN_REVOKED"

    async def test_three_rotations_keep_one_origin_and_shrink_the_window(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        lifetime_millis = get_config().jwt.refresh_token_expire_minutes * 60_000
        deadline = base + lifetime_millis
        self._freeze(monkeypatch, base)
        token = build_test_refresh_token(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
            },
            session_started_at=base,
        )

        previous_age = lifetime_millis // 1000
        for hour in (1, 2, 3):
            now = base + hour * 3_600_000
            monkeypatch.setattr(security, "current_time_millis", lambda now=now: now)
            response = await async_client.post(
                "/auth/refresh", cookies={COOKIE_NAME: token}
            )
            assert response.status_code == status.HTTP_200_OK
            token = _extract_refresh_token(response)
            payload = self._refresh_payload(token)
            assert payload[SESSION_STARTED_AT_CLAIM] == base
            assert payload["iat"] == now
            assert int(payload["exp"]) * 1000 <= deadline

            age = self._max_age(response)
            assert age == (deadline - now) // 1000
            assert age < previous_age
            previous_age = age

            access = decode_token(response.json()["access_token"])
            assert access is not None
            assert access[SESSION_STARTED_AT_CLAIM] == base
            assert int(access["exp"]) * 1000 <= deadline

    async def test_parallel_refreshes_inside_the_window_both_succeed(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        lifetime_millis = get_config().jwt.refresh_token_expire_minutes * 60_000
        self._freeze(monkeypatch, base + 3_600_000)
        token = build_test_refresh_token(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
            },
            session_started_at=base,
        )

        # Both requests genuinely run concurrently. The gateway lends one
        # session/transaction to every request, so the lookup is served by a
        # concurrency-safe stub here: the assertion is the two rotations both
        # succeed inside the shared window, not the database driver's ability
        # to multiplex a single test transaction.
        from mkobi.api.deps import get_user_repository
        from mkobi.models.user import UserRead

        class _ConcurrentUserRepository:
            async def get(self, user_id, session):
                await asyncio.sleep(0)
                return UserRead(
                    id=test_user["id"],
                    email=test_user["email"],
                    role=test_user["role"],
                    is_active=True,
                    created_at=datetime.now(UTC),
                )

        app = async_client._transport.app  # type: ignore[attr-defined]
        app.dependency_overrides[get_user_repository] = lambda: (
            _ConcurrentUserRepository()
        )

        first, second = await asyncio.gather(
            async_client.post("/auth/refresh", cookies={COOKIE_NAME: token}),
            async_client.post("/auth/refresh", cookies={COOKIE_NAME: token}),
        )
        assert first.status_code == status.HTTP_200_OK
        assert second.status_code == status.HTTP_200_OK
        first_exp = int(self._refresh_payload(_extract_refresh_token(first))["exp"])
        assert first_exp * 1000 <= base + lifetime_millis

    async def test_every_family_token_is_unusable_at_the_same_deadline(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        lifetime_millis = get_config().jwt.refresh_token_expire_minutes * 60_000
        deadline = base + lifetime_millis
        self._freeze(monkeypatch, base)
        token = build_test_refresh_token(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
            },
            session_started_at=base,
        )
        family: list[str] = [token]
        for hour in (1, 2, 3):
            monkeypatch.setattr(
                security,
                "current_time_millis",
                lambda hour=hour: base + hour * 3_600_000,
            )
            response = await async_client.post(
                "/auth/refresh", cookies={COOKIE_NAME: token}
            )
            assert response.status_code == status.HTTP_200_OK
            token = _extract_refresh_token(response)
            family.append(token)

        monkeypatch.setattr(security, "current_time_millis", lambda: deadline)
        for family_token in family:
            response = await async_client.post(
                "/auth/refresh", cookies={COOKIE_NAME: family_token}
            )
            assert response.status_code == status.HTTP_401_UNAUTHORIZED
            assert response.json()["code"] == "AUTHENTICATION_FAILED"

    async def test_refresh_exactly_at_the_deadline_is_refused(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        lifetime_millis = get_config().jwt.refresh_token_expire_minutes * 60_000
        deadline = base + lifetime_millis
        token = build_test_refresh_token(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
            },
            session_started_at=base,
        )

        # One millisecond before the deadline is inside the window.
        monkeypatch.setattr(security, "current_time_millis", lambda: deadline - 1)
        inside = await async_client.post("/auth/refresh", cookies={COOKIE_NAME: token})
        assert inside.status_code == status.HTTP_200_OK

        # The documented boundary is exclusive: at the deadline it is refused.
        monkeypatch.setattr(security, "current_time_millis", lambda: deadline)
        at_boundary = await async_client.post(
            "/auth/refresh",
            cookies={COOKIE_NAME: _extract_refresh_token(inside)},
        )
        assert at_boundary.status_code == status.HTTP_401_UNAUTHORIZED
        assert at_boundary.json()["code"] == "AUTHENTICATION_FAILED"
        assert at_boundary.json()["detail"] == (
            "Session lifetime has expired; sign in again"
        )

    async def test_legacy_token_transitions_using_its_signed_issuance_time(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        issued_at = base - 3_600_000
        self._freeze(monkeypatch, base)
        config = get_config()
        legacy = jwt.encode(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
                "iat": issued_at,
                "exp": datetime.now(UTC)
                + timedelta(minutes=config.jwt.refresh_token_expire_minutes),
                "jti": uuid4().hex,
            },
            config.jwt.secret_key,
            algorithm=config.jwt.algorithm,
        )

        response = await async_client.post(
            "/auth/refresh", cookies={COOKIE_NAME: legacy}
        )
        assert response.status_code == status.HTTP_200_OK
        rotated = self._refresh_payload(_extract_refresh_token(response))
        assert rotated[SESSION_STARTED_AT_CLAIM] == issued_at
        assert rotated["iat"] == base
        lifetime_millis = config.jwt.refresh_token_expire_minutes * 60_000
        assert self._max_age(response) == ((issued_at + lifetime_millis) - base) // 1000

    async def test_rotation_racing_withdrawal_cannot_mint_a_usable_credential(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        token = build_test_refresh_token(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
            },
            session_started_at=base,
        )
        app = async_client._transport.app  # type: ignore[attr-defined]

        # The withdrawal lands after the origin but before this rotation's
        # issuance (30m vs 60m), so comparing iat would wrongly admit it.
        monkeypatch.setattr(
            security,
            "current_time_millis",
            lambda: base + 30 * 60_000,
        )
        await revoke_all_user_tokens(
            app.state.mock_redis, test_user["id"], access_ttl=900, refresh_ttl=604800
        )
        monkeypatch.setattr(
            security,
            "current_time_millis",
            lambda: base + 60 * 60_000,
        )

        async def _check_lost_the_race(*args, **kwargs):
            return False

        monkeypatch.setattr(
            "mkobi.api.routes.auth.is_user_tokens_revoked",
            _check_lost_the_race,
        )
        response = await async_client.post(
            "/auth/refresh", cookies={COOKIE_NAME: token}
        )
        assert response.status_code == status.HTTP_200_OK

        # The minted access credential inherits the withdrawn family's origin,
        # so the gate refuses it even though its iat is newer than the marker.
        refused = await async_client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {response.json()['access_token']}"},
        )
        assert refused.status_code == status.HTTP_401_UNAUTHORIZED
        assert refused.json()["code"] == "TOKEN_REVOKED"

    async def test_future_dated_origin_is_refused_as_invalid(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        self._freeze(monkeypatch, base)
        token = build_test_refresh_token(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
            },
            session_started_at=base + 60_000,
        )
        response = await async_client.post(
            "/auth/refresh", cookies={COOKIE_NAME: token}
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == "INVALID_TOKEN"

    async def test_non_integer_origin_is_refused_as_invalid(
        self, async_client: AsyncClient, test_user: dict, monkeypatch
    ) -> None:
        base = security.current_time_millis()
        self._freeze(monkeypatch, base)
        config = get_config()
        malformed = jwt.encode(
            {
                "sub": str(test_user["id"]),
                "email": test_user["email"],
                "role": test_user["role"],
                "iat": base,
                SESSION_STARTED_AT_CLAIM: "not-a-number",
                "exp": datetime.now(UTC)
                + timedelta(minutes=config.jwt.refresh_token_expire_minutes),
                "jti": uuid4().hex,
            },
            config.jwt.secret_key,
            algorithm=config.jwt.algorithm,
        )
        response = await async_client.post(
            "/auth/refresh", cookies={COOKIE_NAME: malformed}
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["code"] == "INVALID_TOKEN"
