"""Tests for dashboard access cascade delete behavior and reference classification."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI, status
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError

from mkobi.core.security import create_access_token
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import DashboardPermission, ErrorCode, UserRole
from mkobi.models.user import UserRead
from mkobi.utils.exceptions import AppException
from tests.template_release_support import THEISS_RELEASE_ID

_ACCESS_CHECK_UNAVAILABLE_DETAIL = "Access check is temporarily unavailable"


class TestDashboardAccessCascadeDelete:
    """Tests for cascade delete of access records when dashboard is deleted."""

    async def test_dashboard_access_cascade_delete(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test that access records are deleted when dashboard is deleted."""

        # Create a second user to grant access
        user_repo = UserRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email=f"access_user_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Create dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"cascade-test-dashboard-{uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant access to other_user
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=other_user.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        # Verify access exists before deletion
        access_before = await access_repo.get_by_dashboard(
            dashboard.id, async_db_session
        )
        assert len(access_before) >= 1, "Access record should exist before deletion"
        access_for_user = await access_repo.check_access(
            other_user.id, dashboard.id, async_db_session
        )
        assert access_for_user == DashboardPermission.VIEW.value

        # Delete the dashboard via API (as admin)
        response = await authenticated_client.delete(f"/dashboards/{dashboard.id}")
        assert response.status_code == 204, "Dashboard deletion should succeed"

        # Verify access record is also deleted (no orphaned records)
        access_after = await access_repo.get_by_dashboard(
            dashboard.id, async_db_session
        )
        assert len(access_after) == 0, "Access records should be deleted with dashboard"

        access_after_for_user = await access_repo.check_access(
            other_user.id, dashboard.id, async_db_session
        )
        assert access_after_for_user is None, (
            "User should no longer have access after dashboard deletion"
        )


class TestAccessGrantReferenceClassification:
    """Unknown users are a typed reference failure, after the destination gate."""

    async def test_grant_access_unknown_user_returns_typed_404(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """An unknown ``AccessGrant.user_id`` is ``USER_NOT_FOUND`` 404, not 500."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"unknown-user-grant-{uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.post(
            f"/dashboards/{dashboard.id}/access",
            json={
                "user_id": str(uuid4()),
                "dashboard_id": str(dashboard.id),
                "permission": "view",
            },
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == ErrorCode.USER_NOT_FOUND

    async def test_grant_access_without_destination_gate_gets_ordinary_refusal(
        self, async_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A caller outside the destination audience is refused, not told the user is absent."""
        from mkobi.core.security import create_access_token

        viewer = await UserRepository().create(
            db=async_db_session,
            email=f"grant_outsider_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"outsider-grant-{uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})
        async_client.headers["Authorization"] = f"Bearer {token}"
        response = await async_client.post(
            f"/dashboards/{dashboard.id}/access",
            json={
                "user_id": str(uuid4()),
                "dashboard_id": str(dashboard.id),
                "permission": "view",
            },
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["code"] != ErrorCode.USER_NOT_FOUND


class TestDashboardVerdictFromTheSubject:
    """The three dashboard dependencies decide from the subject, without a re-read.

    A request supplies its authenticated subject's role once; the read, write and
    admin dependencies must report the same verdict for the same subject and
    dashboard, and none of them may re-read the identity row to recover a role
    the subject already carries.
    """

    async def test_three_dependencies_agree_and_read_no_user_row(
        self, async_db_session, monkeypatch
    ) -> None:
        from datetime import UTC, datetime

        from mkobi.api.deps import (
            require_dashboard_admin_access,
            require_dashboard_read_access,
            require_dashboard_write_access,
        )
        from mkobi.models.user import UserRead

        viewer = await UserRepository().create(
            db=async_db_session,
            email=f"verdict_subject_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"verdict-dashboard-{uuid4().hex[:8]}",
            created_by=viewer.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=viewer.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.commit()

        subject = UserRead(
            id=viewer.id,
            email=viewer.email,
            role=viewer.role,
            is_active=True,
            force_password_change=False,
            created_at=datetime.now(UTC),
        )

        async def _refuse_to_reread(self, id, db):
            raise AssertionError("the dashboard gate re-read the user row")

        monkeypatch.setattr(UserRepository, "get", _refuse_to_reread)

        assert (
            await require_dashboard_read_access(dashboard.id, subject, async_db_session)
            is subject
        )
        assert (
            await require_dashboard_write_access(
                dashboard.id, subject, async_db_session
            )
            is subject
        )
        with pytest.raises(AppException) as exc_info:
            await require_dashboard_admin_access(
                dashboard.id, subject, async_db_session
            )
        assert exc_info.value.code is ErrorCode.PERMISSION_DENIED


class TestDashboardAccessFaultClassification:
    """Faults on the dashboard gate are classified at the API boundary.

    A dependency outage is a retryable ``503`` problem; any other fault escapes
    to the central ``500`` handler. A real refusal keeps its ``403``. None of the
    fault paths runs the protected action.
    """

    def _viewer(self) -> UserRead:
        return UserRead(
            id=uuid4(),
            email="dashboard-gate-fault@example.com",
            role=UserRole.VIEWER,
            is_active=True,
            force_password_change=False,
            created_at=datetime.now(UTC),
        )

    def _dependency_probe(
        self,
        monkeypatch,
        error: BaseException,
        ran: list[str],
    ) -> AsyncClient:
        """Build a probe app whose only route resolves the read dependency."""
        from mkobi.api.deps import (
            get_current_user_dependency,
            get_db_dependency,
            require_dashboard_read_access,
        )
        from mkobi.utils.exceptions import add_exception_handlers

        async def _no_user_row(self, id, db):
            return None

        async def _raise_from_access_check(self, **_: object):
            raise error

        monkeypatch.setattr(UserRepository, "get", _no_user_row)
        monkeypatch.setattr(AccessRepository, "check_access", _raise_from_access_check)

        async def _lend_session():
            yield object()

        app = FastAPI()
        add_exception_handlers(app)
        app.dependency_overrides[get_current_user_dependency] = self._viewer
        app.dependency_overrides[get_db_dependency] = _lend_session

        @app.get("/__probe__/dashboards/{dashboard_id}")
        async def _probe(
            dashboard_id: UUID,
            user: UserRead = Depends(require_dashboard_read_access),
        ) -> dict[str, str]:
            ran.append("endpoint")
            return {"user_id": str(user.id)}

        return AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )

    async def test_dependency_outage_is_a_503_problem(self, monkeypatch) -> None:
        """An unavailable grant read is a retryable 503, not a refusal."""
        ran: list[str] = []
        error = OperationalError("SELECT 1", {}, Exception("connection refused"))

        async with self._dependency_probe(monkeypatch, error, ran) as client:
            response = await client.get(f"/__probe__/dashboards/{uuid4()}")

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.headers.get("retry-after") is None
        body = response.json()
        assert body["code"] == ErrorCode.SERVICE_UNAVAILABLE.value
        assert body["detail"] == _ACCESS_CHECK_UNAVAILABLE_DETAIL
        assert ran == []

    async def test_unrelated_fault_reaches_the_central_500(self, monkeypatch) -> None:
        """A mapping or statement defect is a 500, never a denial."""
        ran: list[str] = []
        error = RuntimeError("row mapping defect")

        async with self._dependency_probe(monkeypatch, error, ran) as client:
            response = await client.get(f"/__probe__/dashboards/{uuid4()}")

        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["code"] == ErrorCode.INTERNAL_ERROR.value
        assert body["detail"] == "Internal server error"
        assert ran == []

    async def _viewer_with_dashboard(self, async_db_session, async_client) -> tuple:
        viewer = await UserRepository().create(
            db=async_db_session,
            email=f"fault_viewer_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"fault-dashboard-{uuid4().hex[:8]}",
            created_by=viewer.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.commit()

        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})
        async_client.headers["Authorization"] = f"Bearer {token}"
        return viewer, dashboard

    @staticmethod
    def _raise_unavailable(self, **_: object) -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    async def test_data_route_answers_503_not_500_on_outage(
        self, async_client: AsyncClient, async_db_session, monkeypatch
    ) -> None:
        """``GET /data/aggregated`` serves the availability problem as 503."""
        _viewer, dashboard = await self._viewer_with_dashboard(
            async_db_session, async_client
        )
        monkeypatch.setattr(AccessRepository, "check_access", self._raise_unavailable)

        response = await async_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard.id)}
        )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["code"] == ErrorCode.SERVICE_UNAVAILABLE.value
        assert body["detail"] == _ACCESS_CHECK_UNAVAILABLE_DETAIL

    async def test_graph_route_answers_503_not_500_on_outage(
        self, async_client: AsyncClient, async_db_session, monkeypatch
    ) -> None:
        """``GET /graphs/{graph_id}`` serves the availability problem as 503."""
        from mkobi.models.graph import GraphCreate
        from mkobi.services.graph_service import GraphService

        _viewer, dashboard = await self._viewer_with_dashboard(
            async_db_session, async_client
        )
        graph = await GraphService(GraphRepository()).create(
            GraphCreate(
                name=f"fault-graph-{uuid4().hex[:8]}",
                type="bar",
                dashboard_id=dashboard.id,
                config={},
                dimensions=["category"],
                metrics=["revenue"],
            ),
            db=async_db_session,
        )
        monkeypatch.setattr(AccessRepository, "check_access", self._raise_unavailable)

        response = await async_client.get(f"/graphs/{graph.id}")

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["code"] == ErrorCode.SERVICE_UNAVAILABLE.value
        assert body["detail"] == _ACCESS_CHECK_UNAVAILABLE_DETAIL
