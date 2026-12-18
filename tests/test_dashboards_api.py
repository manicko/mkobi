"""Tests for dashboards API endpoints."""

import uuid
from datetime import UTC, datetime

from fastapi import status
from httpx import AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.db.models import dashboard as dashboard_model
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.filter_repo import FilterRepository
from mkobi.models.enums import DashboardPermission, ErrorCode, FilterType, UserRole
from mkobi.models.list_pagination import MAX_LIST_LIMIT
from tests.template_release_support import THEISS_RELEASE_ID


class TestGetMyDashboards:
    """Tests for GET /api/v1/dashboards/my endpoint."""

    async def test_get_my_dashboards(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test getting user's dashboards."""
        # Create dashboard and grant access to test_user
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="test-my-dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant view access to test_user
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        # The shared list contract pages 100 rows by default, so a created row
        # can fall outside the default page once the session database holds more
        # dashboards than that (other suites commit to the same database). Ask
        # for the contract's maximum page instead of relying on the default
        # window; the assertion itself is unchanged.
        response = await authenticated_client.get(
            "/dashboards/my", params={"limit": MAX_LIST_LIMIT}
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert isinstance(data, list)
        assert any(d["id"] == str(dashboard.id) for d in data)

    async def test_get_my_dashboards_includes_permission(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test that dashboard list includes permission field for non-admin users."""
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        # Create a non-admin user
        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="permission_test_user@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        # Create dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="test-permission-dashboard",
            created_by=editor_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant edit access to the user
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor_user.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.flush()

        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        response = await async_client.get("/dashboards/my")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()

        # Find the dashboard in the response
        dashboard_data = next((d for d in data if d["id"] == str(dashboard.id)), None)
        assert dashboard_data is not None, "Dashboard not found in response"
        assert "permission" in dashboard_data, "permission field missing from response"
        assert dashboard_data["permission"] == DashboardPermission.EDIT.value


class TestGetDashboardDetail:
    """Tests for GET /api/v1/dashboards/{id} endpoint."""

    async def test_get_dashboard_detail(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test getting dashboard by ID with access."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="test-detail-dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant access
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["id"] == str(dashboard.id)
        assert data["name"] == "test-detail-dashboard"

    async def test_get_dashboard_no_access(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test getting dashboard without access returns 403 for non-admin."""
        # Create a viewer user (non-admin) to test access control
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_no_access@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Create a dashboard owned by another user
        repo = DashboardRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_owner@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()
        dashboard = await repo.create(
            db=async_db_session,
            name="test-no-access-dashboard",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Login as viewer (no access to this dashboard)
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        # No access granted - should return 403 Forbidden
        response = await async_client.get(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_get_dashboard_not_found(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test getting non-existent dashboard returns 404."""
        from uuid import uuid4

        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_not_found@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Login as viewer
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        # Request non-existent dashboard
        fake_id = uuid4()
        response = await async_client.get(f"/dashboards/{fake_id}")
        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestCreateDashboard:
    """The Generic blank-create route imports cleanly and refuses through the service."""

    async def _table_counts(self, async_db_session: AsyncSession) -> dict[str, int]:
        models = (
            dashboard_model.Dashboard,
            Layout,
            Graph,
            Filter,
            DashboardAccess,
            ProcessingConfig,
        )
        return {
            model.__name__: int(
                await async_db_session.scalar(select(func.count()).select_from(model))
                or 0
            )
            for model in models
        }

    async def test_create_dashboard_admin_returns_typed_refusal_without_mutation(
        self,
        authenticated_client: AsyncClient,
        async_db_session: AsyncSession,
        test_user: dict,
    ) -> None:
        """Blank creation is refused before any read or write with a typed 422."""
        before = await self._table_counts(async_db_session)
        response = await authenticated_client.post(
            "/dashboards/",
            json={
                "name": f"new-dashboard-{uuid.uuid4().hex[:8]}",
                "description": "Test desc",
            },
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.headers["content-type"].startswith("application/problem+json")
        problem = response.json()
        assert problem["code"] == ErrorCode.VALIDATION_ERROR
        assert problem["status"] == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert problem["details"] == {"reason": "template_release_required"}
        assert "trusted template release" in problem["detail"]
        assert await self._table_counts(async_db_session) == before

    async def test_create_dashboard_unknown_layout_is_refused_before_lookup(
        self, authenticated_client: AsyncClient, test_user: dict
    ) -> None:
        """The service refuses blank creation before any layout reference lookup."""
        response = await authenticated_client.post(
            "/dashboards/",
            json={
                "name": f"unknown-layout-create-{uuid.uuid4().hex[:8]}",
                "layout_id": str(uuid.uuid4()),
            },
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR
        assert response.json()["details"] == {"reason": "template_release_required"}

    async def test_create_dashboard_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test creating dashboard without admin role (403)."""
        # Create viewer user
        from mkobi.db.repositories.user_repo import UserRepository

        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="viewer@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(user.id), "email": user.email})
        async_client.headers["Authorization"] = f"Bearer {token}"

        response = await async_client.post(
            "/dashboards/",
            json={"name": "forbidden-dashboard"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_create_dashboard_duplicate_name_is_refused_without_second_row(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """A duplicate name is refused by the typed cutover guard, not created."""
        name = f"dup-dashboard-{uuid.uuid4().hex[:8]}"
        existing = await DashboardRepository().create(
            db=async_db_session,
            name=name,
            created_by=test_user["id"],
            description="existing",
            template_release_id=THEISS_RELEASE_ID,
        )
        assert existing is not None
        await async_db_session.flush()
        before = await async_db_session.scalar(
            select(func.count())
            .select_from(dashboard_model.Dashboard)
            .where(dashboard_model.Dashboard.name == name)
        )
        response = await authenticated_client.post(
            "/dashboards/",
            json={"name": name, "description": "duplicate probe"},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["details"] == {"reason": "template_release_required"}
        after = await async_db_session.scalar(
            select(func.count())
            .select_from(dashboard_model.Dashboard)
            .where(dashboard_model.Dashboard.name == name)
        )
        assert after == before == 1


class TestUpdateDashboard:
    """Tests for PUT /api/v1/dashboards/{id} endpoint."""

    async def test_update_dashboard_admin(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test updating dashboard as admin (success)."""
        # Admin can update any dashboard without explicit access grant
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="update-test-dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={"name": "updated_name"},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["name"] == "updated_name"

    async def _seed_binding_fixture(self, async_db_session):
        """Create an editor, a layout, a destination and a layout source dashboard."""
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.layout_repo import LayoutRepository
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        editor = await user_repo.create(
            db=async_db_session,
            email=f"bind_editor_{uuid.uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        layout = await LayoutRepository().create(
            db=async_db_session,
            name=f"bind-layout-{uuid.uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert layout is not None

        dashboard_repo = DashboardRepository()
        destination = await dashboard_repo.create(
            db=async_db_session,
            name=f"bind-destination-{uuid.uuid4().hex[:8]}",
            created_by=editor.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        source = await dashboard_repo.create(
            db=async_db_session,
            name=f"bind-source-{uuid.uuid4().hex[:8]}",
            created_by=editor.id,
            layout_id=layout.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()
        token = create_access_token({"user_id": str(editor.id), "email": editor.email})
        return editor, layout, destination, source, token

    async def _cleanup_committed_binding(
        self, async_session_maker, dashboard_ids, layout_id, user_id
    ) -> None:
        """Remove rows a successful request committed to the root transaction."""
        from mkobi.db.models.layout import Layout as LayoutModel
        from mkobi.db.models.user import User as UserModel

        async with async_session_maker() as cleanup:
            await cleanup.execute(
                delete(dashboard_model.Dashboard).where(
                    dashboard_model.Dashboard.id.in_(dashboard_ids)
                )
            )
            await cleanup.execute(
                delete(LayoutModel).where(LayoutModel.id == layout_id)
            )
            await cleanup.execute(delete(UserModel).where(UserModel.id == user_id))
            await cleanup.commit()

    async def test_update_dashboard_binds_layout_with_read_access(
        self, async_client: AsyncClient, async_db_session, async_session_maker
    ) -> None:
        """Sharing works: EDIT on the destination plus VIEW on a referencing dashboard."""
        editor, layout, destination, source, token = await self._seed_binding_fixture(
            async_db_session
        )
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=destination.id,
            permission=DashboardPermission.EDIT,
        )
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=source.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        try:
            async_client.headers["Authorization"] = f"Bearer {token}"
            response = await async_client.put(
                f"/dashboards/{destination.id}",
                json={"layout_id": str(layout.id)},
            )
            assert response.status_code == status.HTTP_200_OK
            assert response.json()["layout_id"] == str(layout.id)
        finally:
            await self._cleanup_committed_binding(
                async_session_maker,
                [destination.id, source.id],
                layout.id,
                editor.id,
            )

    async def test_update_dashboard_attach_without_layout_view_is_refused(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """EDIT on the destination is not enough without VIEW on the layout."""
        editor, layout, destination, _source, token = await self._seed_binding_fixture(
            async_db_session
        )
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=destination.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.flush()

        async_client.headers["Authorization"] = f"Bearer {token}"
        response = await async_client.put(
            f"/dashboards/{destination.id}",
            json={"layout_id": str(layout.id)},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

        await async_db_session.refresh(destination)
        assert destination.layout_id is None, (
            "a refused bind must not mutate the destination"
        )

    async def test_update_dashboard_null_detach_layout(
        self, async_client: AsyncClient, async_db_session, async_session_maker
    ) -> None:
        """Null detach is allowed for a caller with EDIT on the destination."""
        editor, layout, destination, source, token = await self._seed_binding_fixture(
            async_db_session
        )
        destination.layout_id = layout.id
        await async_db_session.flush()
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=destination.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.flush()

        try:
            async_client.headers["Authorization"] = f"Bearer {token}"
            response = await async_client.put(
                f"/dashboards/{destination.id}",
                json={"layout_id": None},
            )
            assert response.status_code == status.HTTP_200_OK
            assert response.json()["layout_id"] is None
        finally:
            await self._cleanup_committed_binding(
                async_session_maker,
                [destination.id, source.id],
                layout.id,
                editor.id,
            )

    async def test_update_dashboard_unknown_layout_returns_typed_404(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """An unknown layout id is a typed 404 after the destination gate."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"unknown-layout-dashboard-{uuid.uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={"layout_id": str(uuid.uuid4())},
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == ErrorCode.LAYOUT_NOT_FOUND

    async def test_update_dashboard_draft_bind_requires_global_admin(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An unbound draft is bound by a global administrator only."""
        from mkobi.db.repositories.layout_repo import LayoutRepository

        (
            editor,
            _referenced_layout,
            destination,
            _source,
            token,
        ) = await self._seed_binding_fixture(async_db_session)
        # A genuinely unbound layout: no dashboard references it, so the bind is
        # a first bind of a draft rather than an existing shared layout.
        draft_layout = await LayoutRepository().create(
            db=async_db_session,
            name=f"draft-layout-{uuid.uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert draft_layout is not None
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=destination.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.flush()

        # The editor holds EDIT on the destination, but the draft layout has no
        # referencing dashboard, so a first bind is reserved for a global admin.
        async_client.headers["Authorization"] = f"Bearer {token}"
        refused = await async_client.put(
            f"/dashboards/{destination.id}",
            json={"layout_id": str(draft_layout.id)},
        )
        assert refused.status_code == status.HTTP_403_FORBIDDEN

        await async_db_session.refresh(destination)
        assert destination.layout_id is None

    async def test_update_dashboard_draft_bind_allowed_for_global_admin(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A global administrator may bind an unbound draft first."""
        from mkobi.db.repositories.layout_repo import LayoutRepository

        layout = await LayoutRepository().create(
            db=async_db_session,
            name=f"draft-bind-layout-{uuid.uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert layout is not None
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"draft-bind-dashboard-{uuid.uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={"layout_id": str(layout.id)},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["layout_id"] == str(layout.id)

    async def test_update_dashboard_package_owned_layout_is_reserved(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A package-owned layout cannot be attached through the generic gate."""
        from mkobi.db.repositories.layout_repo import LayoutRepository

        layout = await LayoutRepository().create(
            db=async_db_session,
            name=f"pkg.{uuid.uuid4()}.layout",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert layout is not None
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"reserved-layout-dashboard-{uuid.uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={"layout_id": str(layout.id)},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_update_dashboard_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test updating dashboard without editor role (403)."""
        # Create viewer user and dashboard
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        user = await user_repo.create(
            db=async_db_session,
            email="viewer2@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="update-forbidden-dashboard",
            created_by=user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(user.id), "email": user.email})
        async_client.headers["Authorization"] = f"Bearer {token}"

        response = await async_client.put(
            f"/dashboards/{dashboard.id}",
            json={"name": "hacked_name"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_update_dashboard_editor_without_access(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test updating dashboard as editor without explicit access (403)."""
        # Create editor user
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="editor_no_access@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        # Create a dashboard owned by another user
        dashboard_repo = DashboardRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_owner_update@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="editor-update-test-dashboard",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Login as editor (no access to this dashboard)
        from mkobi.core.security import create_access_token

        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        # Editor has role but no access grant - should return 403
        response = await async_client.put(
            f"/dashboards/{dashboard.id}",
            json={"name": "hacked_name"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_update_dashboard_editor_with_access(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test updating dashboard as editor with explicit edit access (200)."""
        # Create editor user
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="editor_with_access@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        # Create a dashboard owned by another user
        dashboard_repo = DashboardRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_owner_update2@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="editor-update-test-dashboard2",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant edit access to editor
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor_user.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.flush()

        # Login as editor (with access)
        from mkobi.core.security import create_access_token

        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        # Editor has role AND access grant - should succeed
        response = await async_client.put(
            f"/dashboards/{dashboard.id}",
            json={"name": "updated_by_editor"},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["name"] == "updated_by_editor"


class TestDeleteDashboard:
    """Tests for DELETE /api/v1/dashboards/{id} endpoint."""

    async def test_delete_dashboard_admin(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test deleting dashboard as system admin (success)."""
        # Admin can delete any dashboard without explicit access grant
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="delete-test-dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.delete(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_204_NO_CONTENT

    async def test_delete_dashboard_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test deleting dashboard without admin role (403)."""
        # Create viewer user and dashboard
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        user = await user_repo.create(
            db=async_db_session,
            email="viewer3@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="delete-forbidden-dashboard",
            created_by=user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(user.id), "email": user.email})
        async_client.headers["Authorization"] = f"Bearer {token}"

        response = await async_client.delete(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_delete_dashboard_editor_without_admin_access(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test deleting dashboard as editor without admin access (403)."""
        # Create editor user
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="editor_no_admin_access@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        # Create a dashboard owned by another user
        dashboard_repo = DashboardRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_owner_delete@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="editor-delete-test-dashboard",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant edit access (not admin) to editor
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor_user.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.flush()

        # Login as editor (with edit but not admin access)
        from mkobi.core.security import create_access_token

        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        # Editor has role and edit access but NOT admin access - should fail
        response = await async_client.delete(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_delete_dashboard_editor_with_admin_access(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test deleting dashboard as editor with admin access on dashboard (200)."""
        # Create editor user
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        editor_user = await user_repo.create(
            db=async_db_session,
            email="editor_with_admin_access@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        # Create a dashboard owned by another user
        dashboard_repo = DashboardRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_owner_delete2@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="editor-delete-test-dashboard2",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant admin access to editor
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=editor_user.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.ADMIN,
        )
        await async_db_session.flush()

        # Login as editor (with admin access on this dashboard)
        from mkobi.core.security import create_access_token

        token = create_access_token({
            "user_id": str(editor_user.id),
            "email": editor_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        # Editor has role and admin access on dashboard - should succeed
        response = await async_client.delete(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_204_NO_CONTENT


class TestAccessControl:
    """Tests for dashboard access control."""

    async def test_access_control_no_access(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test accessing dashboard without access returns 403 for non-admin."""
        # Create a viewer user (non-admin) to test access control
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_no_access2@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Create a dashboard owned by another user
        repo = DashboardRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_owner2@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()
        dashboard = await repo.create(
            db=async_db_session,
            name="access-test-dashboard",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Login as viewer (no access to this dashboard)
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        # No access granted - should return 403 Forbidden
        response = await async_client.get(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    async def test_access_control_with_access(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test accessing dashboard with access returns 200."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="access-test-dashboard2",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Grant access
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_200_OK


class TestGetDashboardsAdmin:
    """Tests for GET /api/v1/dashboards/ endpoint (admin list all)."""

    async def test_get_all_dashboards_admin(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test getting all dashboards as admin."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="test-admin-dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # The contract's maximum page, not the default 100-row window: the
        # shared session database holds dashboards committed by other suites.
        response = await authenticated_client.get(
            "/dashboards/", params={"limit": MAX_LIST_LIMIT}
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert isinstance(data, list)
        assert any(d["id"] == str(dashboard.id) for d in data)
        assert any(d["name"] == "test-admin-dashboard" for d in data)

    async def test_get_all_dashboards_forbidden(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Test getting all dashboards without admin role (403)."""
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        viewer_user = await user_repo.create(
            db=async_db_session,
            email="viewer_dashboards@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Login as viewer
        token = create_access_token({
            "user_id": str(viewer_user.id),
            "email": viewer_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        response = await async_client.get("/dashboards/")
        assert response.status_code == status.HTTP_403_FORBIDDEN


class TestAdminBypass:
    """Tests for admin bypass functionality."""

    async def test_admin_sees_all_dashboards(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test that admin user sees all dashboards without explicit access."""
        # Create another user and their dashboard (admin has no explicit access)
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_user_admin_test@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        repo = DashboardRepository()
        other_dashboard = await repo.create(
            db=async_db_session,
            name="other-user-dashboard",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Admin requests their dashboards - should include dashboard they have no access to.
        # The contract's maximum page, not the default 100-row window.
        response = await authenticated_client.get(
            "/dashboards/my", params={"limit": MAX_LIST_LIMIT}
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert isinstance(data, list)
        # Admin should see this dashboard even without explicit access
        assert any(d["id"] == str(other_dashboard.id) for d in data)

    async def test_admin_can_access_any_dashboard(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Test that admin can access any dashboard by direct URL."""
        # Create another user and their dashboard (admin has no explicit access)
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        other_user = await user_repo.create(
            db=async_db_session,
            email="other_user_detail_test@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="dashboard_for_admin_bypass",
            created_by=other_user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Admin requests dashboard they have no explicit access to
        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["id"] == str(dashboard.id)
        assert data["name"] == "dashboard_for_admin_bypass"


class TestDashboardFilterTypeBoundary:
    """The dashboard write boundary refuses an unevaluable declared filter type.

    ``DashboardWriteConfig`` types each ``filters`` element with
    ``EvaluableFilterType``, while ``DashboardRead.config`` keeps the tolerant
    ``DashboardConfig``. The last two tests are tripwires against making the
    element shared between the write and read paths.
    """

    async def test_stored_range_filter_is_refused_by_name(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A ``range`` filter is refused with the RFC 7807 body naming the field."""
        response = await authenticated_client.post(
            "/dashboards/",
            json={
                "name": "range-refused-dashboard",
                "config": {
                    "graph_types": ["bar"],
                    "filters": [{"field": "price", "type": "range"}],
                },
            },
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        body = response.json()
        assert body["code"] == "VALIDATION_ERROR"
        assert body["status"] == status.HTTP_422_UNPROCESSABLE_ENTITY
        error = body["errors"][0]
        # The RFC 7807 handler prefixes the body location, so the tail is what
        # names the failing field: ``config.filters.0.type``.
        assert error["loc"][-4:] == ["config", "filters", 0, "type"]
        assert "'select', 'multiselect' or 'date'" in error["msg"]

    async def test_stored_multiselect_filter_is_accepted(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A ``multiselect`` filter is accepted, so the vocabulary is not over-tight."""
        from tests.template_release_support import create_dashboard_row

        dashboard = await create_dashboard_row(
            async_db_session,
            name=f"multiselect-accepted-{uuid.uuid4().hex[:8]}",
            config={"graph_types": ["bar"]},
            created_by=test_user["id"],
            grant_user_id=test_user["id"],
        )
        await async_db_session.flush()
        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={
                "config": {
                    "graph_types": ["bar"],
                    "filters": [{"field": "category", "type": "multiselect"}],
                }
            },
        )
        assert response.status_code == status.HTTP_200_OK

    async def test_a_stored_range_filter_still_reads_back(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A ``range`` element stored directly still reads back unchanged.

        Tripwire against a shared typed element: a ``Literal``/``StrEnum`` on
        ``DashboardConfig.filters`` would make this read a failure and blank the
        dashboard page.
        """
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="legacy-range-dashboard",
            created_by=test_user["id"],
            config={
                "graph_types": ["bar"],
                "filters": [{"field": "price", "type": "range", "min": 0, "max": 100}],
            },
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")

        assert response.status_code == status.HTTP_200_OK
        served = response.json()["config"]["filters"]
        assert served[0]["type"] == "range"
        assert served[0]["min"] == 0
        assert served[0]["max"] == 100

    async def test_undeclared_filter_keys_survive_a_save_round_trip(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Extra keys on a filter element survive create -> read.

        Tripwire against a typed storage element under ``extra="ignore"``, which
        would silently delete ``options`` / ``min`` on the save round trip.
        """
        from tests.template_release_support import create_dashboard_row

        dashboard = await create_dashboard_row(
            async_db_session,
            name=f"extra-keys-{uuid.uuid4().hex[:8]}",
            config={
                "graph_types": ["bar"],
                "filters": [
                    {
                        "field": "category",
                        "type": "multiselect",
                        "options": ["a", "b"],
                        "min": 0,
                    }
                ],
            },
            created_by=test_user["id"],
            grant_user_id=test_user["id"],
        )
        await async_db_session.flush()

        detail = await authenticated_client.get(f"/dashboards/{dashboard.id}")
        assert detail.status_code == status.HTTP_200_OK
        served = detail.json()["config"]["filters"][0]
        assert served["options"] == ["a", "b"]
        assert served["min"] == 0

    async def test_a_tolerated_range_element_still_reads_back_and_is_reported(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A stored ``range`` element is still served and now carries a conflict.

        The stored element is what the read path must keep passing through; the
        projection reports the field by name instead of publishing a control.
        """
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name=f"legacy-range-projection-{uuid.uuid4().hex[:8]}",
            created_by=test_user["id"],
            config={
                "graph_types": ["bar"],
                "filters": [{"field": "price", "type": "range", "min": 0, "max": 100}],
            },
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        # The stored element is unchanged ...
        assert body["config"]["filters"] == [
            {"field": "price", "type": "range", "min": 0, "max": 100}
        ]
        # ... and the projection reports it rather than publishing a control.
        assert body["effective_filters"]["definitions"] == []
        assert [
            (conflict["field"], conflict["reason"])
            for conflict in body["effective_filters"]["conflicts"]
        ] == [("price", "filter_type_not_evaluable")]


async def _bind_filter(
    session,
    dashboard_id,
    *,
    name: str,
    type_label: str = "select",
    config: dict | None = None,
):
    """Create one global filter and bind it to the dashboard."""
    filter_obj = await FilterRepository().create(
        db=session,
        name=name,
        type=FilterType(type_label),
        config=dict(config or {}),
    )
    assert filter_obj is not None
    await DashboardFilterRepository().bind_filter(
        dashboard_id=dashboard_id, filter_id=filter_obj.id, db=session
    )
    await session.flush()
    return filter_obj


async def _seed_dashboard(
    session,
    *,
    owner_id,
    config: dict | None = None,
    name_prefix: str = "projection",
    grant: bool = True,
):
    """Create one dashboard with the given stored config, optionally granting view."""
    dashboard = await DashboardRepository().create(
        db=session,
        name=f"{name_prefix}-{uuid.uuid4().hex[:8]}",
        created_by=owner_id,
        config=config,
        template_release_id=THEISS_RELEASE_ID,
    )
    assert dashboard is not None
    await session.flush()
    if grant:
        await AccessRepository().grant_access(
            db=session,
            user_id=owner_id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await session.flush()
    return dashboard


class TestDashboardEffectiveFilters:
    """The effective-filter projection over the normal dashboard API.

    The projection is additive: ``config`` keeps its stored shape and the new
    ``effective_filters`` field carries normalized definitions plus conflicts.
    """

    async def test_detail_read_distinguishes_binding_config_matching_and_conflicting_fields(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Four fields on one dashboard are distinguishable by field and origin."""
        dashboard = await _seed_dashboard(
            async_db_session,
            owner_id=test_user["id"],
            config={
                "graph_types": ["bar"],
                "filters": [
                    {"field": "config_only", "type": "date"},
                    {"field": "shared", "type": "multiselect"},
                    {"field": "broken", "type": "select"},
                    {"field": "broken", "type": "multiselect"},
                ],
            },
        )
        suffix = uuid.uuid4().hex[:8]
        await _bind_filter(
            async_db_session,
            dashboard.id,
            name=f"binding-only-{suffix}",
            config={"field": "binding_only"},
        )
        await _bind_filter(
            async_db_session,
            dashboard.id,
            name=f"shared-{suffix}",
            config={"field": "shared"},
        )

        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")

        assert response.status_code == status.HTTP_200_OK
        projection = response.json()["effective_filters"]
        definitions = {
            definition["field"]: definition for definition in projection["definitions"]
        }
        # Declaration order first, then binding-only fields by (name, id).
        assert list(definitions) == ["config_only", "shared", "binding_only"]
        assert definitions["config_only"]["origins"] == ["config"]
        assert definitions["config_only"]["filter_id"] is None
        assert definitions["binding_only"]["origins"] == ["binding"]
        assert definitions["binding_only"]["filter_id"] is not None
        assert definitions["shared"]["origins"] == ["config", "binding"]
        assert definitions["shared"]["type"] == "multiselect"
        assert definitions["shared"]["filter_id"] is not None
        # The contradictory field publishes no control, only a conflict.
        assert "broken" not in definitions
        assert [
            (conflict["field"], conflict["reason"])
            for conflict in projection["conflicts"]
        ] == [("broken", "conflicting_declarations")]

    async def test_a_filter_only_field_absent_from_the_graph_axes_is_published(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A filter-only dimension is published even when no graph groups on it."""
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.graph import GraphCreate
        from mkobi.services.graph_service import GraphService

        dashboard = await _seed_dashboard(
            async_db_session,
            owner_id=test_user["id"],
            config={
                "graph_types": ["bar"],
                "filters": [{"field": "region", "type": "select"}],
            },
        )
        graph = await GraphService(GraphRepository()).create(
            GraphCreate(
                name=f"axes-{uuid.uuid4().hex[:8]}",
                type="bar",
                dashboard_id=dashboard.id,
                config={"x": "category"},
                dimensions=["category"],
                metrics=["revenue"],
            ),
            db=async_db_session,
        )
        assert graph.dimensions == ["category"]

        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")

        assert response.status_code == status.HTTP_200_OK
        projection = response.json()["effective_filters"]
        assert [definition["field"] for definition in projection["definitions"]] == [
            "region"
        ]
        assert projection["conflicts"] == []

    async def test_a_package_bound_dashboard_publishes_no_legacy_projection(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
        monkeypatch,
    ) -> None:
        """A package-bound dashboard publishes ``null`` and resolves nothing.

        The package binding itself is validated by its own module; this pins the
        projection decision at the service seam: when a binding is present, the
        stored declarations and the package-owned bound rows are not re-resolved
        as legacy definitions. A real bound row is present here, so the test
        fails if the resolver would have published it.
        """
        monkeypatch.setattr(
            "mkobi.services.dashboard_service.package_binding",
            lambda config: object(),
        )
        dashboard = await _seed_dashboard(
            async_db_session,
            owner_id=test_user["id"],
            config={
                "graph_types": ["bar"],
                "filters": [{"field": "legacy_field", "type": "select"}],
            },
        )
        await _bind_filter(
            async_db_session,
            dashboard.id,
            name=f"package-owned-{uuid.uuid4().hex[:8]}",
            config={"field": "legacy_field"},
        )

        response = await authenticated_client.get(f"/dashboards/{dashboard.id}")

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["effective_filters"] is None
        # The stored config is still served untouched.
        assert body["config"]["filters"] == [
            {"field": "legacy_field", "type": "select"}
        ]

    async def test_create_and_update_responses_carry_the_same_projection_as_the_detail_read(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Every detail-shaped response carries one identical projection."""
        from tests.template_release_support import create_dashboard_fixture

        created = await create_dashboard_fixture(
            name=f"projection-create-{uuid.uuid4().hex[:8]}",
            config={
                "graph_types": ["bar"],
                "filters": [{"field": "region", "type": "select"}],
            },
            owner_id=test_user["id"],
            db=async_db_session,
        )
        await async_db_session.flush()
        dashboard_id = str(created.id)

        detail_after_create = await authenticated_client.get(
            f"/dashboards/{dashboard_id}"
        )
        assert detail_after_create.status_code == status.HTTP_200_OK
        assert (
            created.effective_filters.model_dump(mode="json")
            == detail_after_create.json()["effective_filters"]
        )

        updated = await authenticated_client.put(
            f"/dashboards/{dashboard_id}",
            json={
                "config": {
                    "graph_types": ["bar"],
                    "filters": [{"field": "region", "type": "multiselect"}],
                }
            },
        )
        assert updated.status_code == status.HTTP_200_OK
        detail_after_update = await authenticated_client.get(
            f"/dashboards/{dashboard_id}"
        )
        assert detail_after_update.status_code == status.HTTP_200_OK
        assert (
            updated.json()["effective_filters"]
            == detail_after_update.json()["effective_filters"]
        )
        assert (
            detail_after_update.json()["effective_filters"]["definitions"][0]["type"]
            == "multiselect"
        )


class TestEffectiveDashboardPermission:
    """One resolved effective grant on the list, detail and update surfaces."""

    async def test_admin_list_reports_the_override_not_view(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A global admin without a stored row reports ADMIN, not VIEW."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name=f"admin-override-list-{uuid.uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.get(
            "/dashboards/my", params={"limit": 1000}
        )
        assert response.status_code == status.HTTP_200_OK
        row = next((d for d in response.json() if d["id"] == str(dashboard.id)), None)
        assert row is not None
        assert row["permission"] == DashboardPermission.ADMIN.value

    async def test_admin_update_reports_the_override_not_edit(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The update response carries the resolved override, not a hardcoded EDIT."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name=f"admin-override-update-{uuid.uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}", json={"description": "override"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["permission"] == DashboardPermission.ADMIN.value

    async def test_client_supplied_permission_field_is_rejected(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The request contract has no permission field to inject."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name=f"no-permission-field-{uuid.uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={"name": "still_forbidden", "permission": "admin"},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    async def test_unauthorized_update_is_refused_before_dashboard_read(
        self, async_client: AsyncClient, async_db_session, monkeypatch
    ) -> None:
        """A non-admin without a grant is refused before any dashboard read."""
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        viewer = await user_repo.create(
            db=async_db_session,
            email=f"viewer_before_read_{uuid.uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()
        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})
        async_client.headers["Authorization"] = f"Bearer {token}"

        dashboard_reads: list = []
        original_get = DashboardRepository.get

        async def spy_get(self, dashboard_id, db):
            dashboard_reads.append(dashboard_id)
            return await original_get(self, dashboard_id, db)

        monkeypatch.setattr(DashboardRepository, "get", spy_get)

        missing_id = uuid.uuid4()
        response = await async_client.put(
            f"/dashboards/{missing_id}", json={"name": "nope"}
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert dashboard_reads == []

    async def test_dashboard_scoped_admin_can_delete(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """A dashboard-scoped admin keeps its documented management operations."""
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        dash_admin = await user_repo.create(
            db=async_db_session,
            email=f"dash_admin_{uuid.uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name=f"dash-admin-delete-{uuid.uuid4().hex[:8]}",
            created_by=dash_admin.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=dash_admin.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.ADMIN,
        )
        await async_db_session.flush()

        token = create_access_token({
            "user_id": str(dash_admin.id),
            "email": dash_admin.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        response = await async_client.delete(f"/dashboards/{dashboard.id}")
        assert response.status_code == status.HTTP_204_NO_CONTENT


class TestDashboardListTotalOrder:
    """The paginated dashboard lists have a deterministic total order.

    Batch-86 residual R3: the list assertions were page-independent up to
    ``MAX_LIST_LIMIT`` but the ordering was undefined, so offset paging could
    repeat or skip a dashboard whenever two shared a ``created_at``.
    ``get_by_user`` and ``get_all`` now order by ``created_at`` then ``id``;
    these tests walk real pages over duplicate sort keys and pin the contract.
    """

    _PAGE_SIZE = 3

    async def _walk_my_dashboards(
        self, client: AsyncClient, page_size: int
    ) -> list[dict]:
        """Read ``/dashboards/my`` page by page until a short page is served."""
        collected: list[dict] = []
        skip = 0
        while True:
            response = await client.get(
                "/dashboards/my", params={"limit": page_size, "skip": skip}
            )
            assert response.status_code == status.HTTP_200_OK
            page = response.json()
            collected.extend(page)
            if len(page) < page_size:
                return collected
            skip += page_size

    async def test_user_dashboard_pages_return_each_duplicate_key_row_exactly_once(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """Two ``created_at`` groups page as one total order, stably."""
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        paging_user = await user_repo.create(
            db=async_db_session,
            email=f"paging_order_{uuid.uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        repo = DashboardRepository()
        access_repo = AccessRepository()
        older = datetime(2025, 12, 1, 9, 0, tzinfo=UTC)
        newer = datetime(2025, 12, 2, 9, 0, tzinfo=UTC)
        # The duplicate keys are the point: only ``id`` can separate the rows
        # inside a group, and only ``created_at`` separates one group from the
        # other. Four rows per group cross every page boundary.
        created: dict[datetime, list[uuid.UUID]] = {older: [], newer: []}
        for index in range(8):
            group = older if index % 2 == 0 else newer
            dashboard = await repo.create(
                db=async_db_session,
                name=f"paging-order-{uuid.uuid4().hex[:8]}-{index}",
                created_by=paging_user.id,
                created_at=group,
                template_release_id=THEISS_RELEASE_ID,
            )
            created[group].append(dashboard.id)
            await access_repo.grant_access(
                db=async_db_session,
                user_id=paging_user.id,
                dashboard_id=dashboard.id,
                permission=DashboardPermission.VIEW,
            )
        await async_db_session.flush()

        token = create_access_token({
            "user_id": str(paging_user.id),
            "email": paging_user.email,
        })
        async_client.headers["Authorization"] = f"Bearer {token}"

        first = await self._walk_my_dashboards(async_client, self._PAGE_SIZE)
        second = await self._walk_my_dashboards(async_client, self._PAGE_SIZE)

        expected = [
            str(dashboard_id)
            for group in (older, newer)
            for dashboard_id in sorted(created[group])
        ]
        assert [row["id"] for row in first] == expected
        # Every record exactly once, and the same order on a repeat run.
        assert len({row["id"] for row in first}) == len(expected)
        assert [row["id"] for row in second] == expected

    async def test_admin_list_walk_is_one_total_order_over_the_whole_collection(
        self, async_db_session, test_user: dict
    ) -> None:
        """``get_all`` and the admin bypass arm page in one stable order."""
        repo = DashboardRepository()
        shared_created_at = datetime(2025, 11, 15, 8, 0, tzinfo=UTC)
        planted: list[uuid.UUID] = []
        for index in range(6):
            dashboard = await repo.create(
                db=async_db_session,
                name=f"all-order-{uuid.uuid4().hex[:8]}-{index}",
                created_by=test_user["id"],
                created_at=shared_created_at,
                template_release_id=THEISS_RELEASE_ID,
            )
            planted.append(dashboard.id)
        await async_db_session.flush()

        page_size = 10

        async def walk() -> list[dashboard_model.Dashboard]:
            """Walk every page of ``get_all`` until the collection is exhausted."""
            rows: list[dashboard_model.Dashboard] = []
            skip = 0
            while True:
                page = await repo.get_all(async_db_session, limit=page_size, skip=skip)
                rows.extend(page)
                if len(page) < page_size:
                    return rows
                skip += page_size

        first = await walk()
        second = await walk()

        keys = [(row.created_at, row.id) for row in first]
        assert keys == sorted(keys), "the walk is not one total order"
        assert len({row.id for row in first}) == len(first)
        assert [row.id for row in second] == [row.id for row in first]
        # The duplicate-key fixtures appear exactly once, in id order.
        planted_ids = set(planted)
        assert [row.id for row in first if row.id in planted_ids] == sorted(planted)

        # The admin bypass arm of ``get_by_user`` publishes the same order.
        admin_rows = await repo.get_by_user(
            test_user["id"], async_db_session, is_admin=True
        )
        assert [row[0].id for row in admin_rows] == [row.id for row in first]


class TestDashboardNameBoundary:
    """The single published 3..100 code-point dashboard name rule on the routes."""

    async def test_create_with_101_code_points_is_refused(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A 101-code-point name is a field-level RFC 9457 422, not a stored row."""
        response = await authenticated_client.post(
            "/dashboards/",
            json={"name": "a" * 101},
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["code"] == ErrorCode.VALIDATION_ERROR
        assert any(error["loc"][-1] == "name" for error in body["errors"])

    async def test_update_with_explicit_null_is_refused_naming_the_field(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """An explicit ``name: null`` is refused before it reaches the NOT NULL column."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="null-update-dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={"name": None},
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["code"] == ErrorCode.VALIDATION_ERROR
        name_error = next(err for err in body["errors"] if err["loc"][-1] == "name")
        assert "Dashboard name cannot be null" in name_error["msg"]

    async def test_update_of_a_legacy_name_without_resubmitting_it_succeeds(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A stored 2-code-point name reads unchanged and does not block an edit."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="ab",
            created_by=test_user["id"],
            description="legacy description",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/dashboards/{dashboard.id}",
            json={"description": "unrelated edit"},
        )

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["name"] == "ab"
        assert body["description"] == "unrelated edit"
