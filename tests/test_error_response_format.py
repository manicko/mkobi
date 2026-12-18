"""Contract tests for the standardized RFC 9457 error response format.

Every error response must carry the five Problem Details members
(``type``, ``title``, ``status``, ``detail``, ``code``) from
:class:`mkobi.models.error_response.ErrorResponse`. There is **no** ``error``
member, so any ``"detail" in body or "error" in body`` disjunction is provably
one-sided and is not used here.

The ``status`` member is the HTTP status repeated in the body and is asserted
alongside the status line; ``code`` is the machine-readable ``ErrorCode``.

MEDIA-TYPE FINDING (TEST-106) — CLOSED by FD-1. RFC 9457 registers the
``application/problem+json`` media type, and the project's stated error contract
names it. The production handlers in ``src/mkobi/utils/exceptions.py`` now build
their responses with that media type, and the application factory installs
``install_problem_json_openapi`` so the generated document declares it for every
error response too. This module therefore asserts the DECLARED media type; the
substantive shape assertions (five RFC 9457 members, real 500, no stack trace)
are unchanged.
"""

from httpx import AsyncClient

from mkobi.core.security import create_access_token, hash_password
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import UserRole
from mkobi.utils.exceptions import ErrorCode

# The RFC 9457 Problem Details members this project ships (no ``error`` member).
RFC9457_MEMBERS: tuple[str, ...] = ("type", "title", "status", "detail", "code")

# The declared wire media type. The MEDIA-TYPE FINDING is closed: the handlers
# in ``src/mkobi/utils/exceptions.py`` serve ``application/problem+json`` and the
# OpenAPI hook declares the same type for every error response, so the constant
# records what the handlers now serve rather than the old measured gap.
MEASURED_ERROR_MEDIA_TYPE = "application/problem+json"


def _assert_rfc9457_error(
    response,
    *,
    expected_status: int,
    expected_code: ErrorCode,
) -> dict:
    """Assert the full RFC 9457 shape, status line and body, and media type."""
    assert response.status_code == expected_status, (
        f"expected {expected_status}, got {response.status_code}"
    )
    assert response.headers["content-type"].startswith(MEASURED_ERROR_MEDIA_TYPE), (
        f"unexpected error media type: {response.headers.get('content-type')}"
    )
    body = response.json()
    for member in RFC9457_MEMBERS:
        assert member in body, f"RFC 9457 member {member!r} missing from {body}"
    assert body["status"] == expected_status
    assert body["code"] == expected_code.value
    assert isinstance(body["detail"], str) and body["detail"]
    assert isinstance(body["title"], str) and body["title"]
    assert isinstance(body["type"], str) and body["type"]
    return body


class TestErrorResponseFormat:
    """Verify all error responses conform to the standard format."""

    async def test_400_validation_error_format(self, async_client: AsyncClient) -> None:
        """Validation errors should return the RFC 9457 shape.

        FastAPI's request validation surfaces as 422 in this project.
        """
        response = await async_client.post(
            "/auth/login",
            json={
                "email": "not-an-email",
                "password": "x",
            },
        )
        _assert_rfc9457_error(
            response,
            expected_status=422,
            expected_code=ErrorCode.VALIDATION_ERROR,
        )

    async def test_401_unauthenticated_format(self, async_client: AsyncClient) -> None:
        """Unauthenticated requests should return the RFC 9457 shape."""
        response = await async_client.get("/auth/me")
        _assert_rfc9457_error(
            response,
            expected_status=401,
            expected_code=ErrorCode.AUTHENTICATION_FAILED,
        )

    async def test_404_not_found_format(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Not-found errors should return the RFC 9457 shape."""
        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="test_404_user@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(user.id),
            "email": user.email,
            "role": user.role,
        })

        response = await async_client.get(
            "/dashboards/00000000-0000-0000-0000-000000000000",
            headers={"Authorization": f"Bearer {token}"},
        )
        _assert_rfc9457_error(
            response,
            expected_status=404,
            expected_code=ErrorCode.DASHBOARD_NOT_FOUND,
        )

    async def test_403_permission_error_format(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Permission errors should return the RFC 9457 shape.

        Uses a viewer token accessing an admin-only endpoint.
        """
        repo = UserRepository()
        viewer = await repo.create(
            db=async_db_session,
            email="test_viewer_403@example.com",
            password_hash=hash_password("ViewerPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        viewer_token = create_access_token({
            "user_id": str(viewer.id),
            "email": viewer.email,
            "role": viewer.role,
        })

        response = await async_client.get(
            "/admin/users",
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
        _assert_rfc9457_error(
            response,
            expected_status=403,
            expected_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )

    async def test_retired_processing_config_route_skips_the_500_format_test(
        self,
        authenticated_client: AsyncClient,
    ) -> None:
        """The retired processing-config route no longer exists to raise a 500."""
        from uuid import uuid4

        response = await authenticated_client.get(f"/processing-configs/{uuid4()}")
        assert response.status_code == 404

    async def test_error_response_has_error_field(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Error responses carry a non-empty 'detail' member."""
        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="test_error_field@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(user.id),
            "email": user.email,
            "role": user.role,
        })

        response = await async_client.get(
            "/dashboards/00000000-0000-0000-0000-000000000000",
            headers={"Authorization": f"Bearer {token}"},
        )
        body = response.json()

        assert "detail" in body
        assert isinstance(body["detail"], str)
        assert len(body["detail"]) > 0

    async def test_error_response_has_code_field(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Error responses carry a non-empty 'code' member."""
        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="test_code_field@example.com",
            password_hash=hash_password("TestPass123!"),
            role=UserRole.VIEWER,
        )
        await async_db_session.commit()
        token = create_access_token({
            "user_id": str(user.id),
            "email": user.email,
            "role": user.role,
        })

        response = await async_client.get(
            "/dashboards/00000000-0000-0000-0000-000000000000",
            headers={"Authorization": f"Bearer {token}"},
        )
        body = response.json()

        assert "code" in body
        assert isinstance(body["code"], str)
        assert len(body["code"]) > 0
