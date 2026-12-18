"""Tests for layouts API."""

import uuid

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.db.models import layout as layout_model
from mkobi.db.repositories.layout_repo import LayoutRepository
from mkobi.models.enums import ErrorCode, UserRole
from mkobi.models.layout import LayoutRead
from tests.template_release_support import THEISS_RELEASE_ID


@pytest.mark.asyncio
class TestLayoutsAPI:
    """Test cases for layouts API endpoints."""

    async def test_create_layout_admin_required(
        self, async_db_session: AsyncSession, authenticated_client: AsyncClient
    ) -> None:
        """Test that creating layout requires admin role."""
        # Create viewer user
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        user = await user_repo.create(
            db=async_db_session,
            email="viewer_layout@example.com",
            password_hash="hash",
            role="viewer",
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(user.id), "email": user.email})
        viewer_client = authenticated_client
        viewer_client.headers["Authorization"] = f"Bearer {token}"

        response = await viewer_client.post(
            "/layouts",
            json={"name": "test_layout", "definition": {"grid": []}},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value

    async def test_create_layout_admin_success(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test creating layout as admin (success)."""
        response = await authenticated_client.post(
            "/layouts",
            json={"name": "admin_layout", "definition": {"grid": []}},
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["name"] == "admin_layout"

    async def test_get_layouts_list(
        self, async_db_session: AsyncSession, authenticated_client: AsyncClient
    ) -> None:
        """The admin listing includes the owned layout with its public fields."""
        repo = LayoutRepository()
        layout = await repo.create(
            db=async_db_session,
            name=f"list-test-layout-{uuid.uuid4().hex}",
            definition={"grid": []},
        )
        assert layout is not None
        expected = LayoutRead.model_validate(layout).model_dump(mode="json")
        row_count = await async_db_session.scalar(
            select(func.count()).select_from(layout_model.Layout)
        )
        assert row_count is not None and row_count > 0

        page_size = 100
        for offset in range(0, row_count, page_size):
            response = await authenticated_client.get(
                "/layouts", params={"skip": offset, "limit": page_size}
            )
            assert response.status_code == status.HTTP_200_OK
            rows = response.json()
            assert isinstance(rows, list)
            for row in rows:
                if row["id"] == expected["id"]:
                    assert row == expected
                    return

        pytest.fail(f"Layout {expected['id']} was absent from the admin listing")

    async def test_get_layout_by_id(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test getting layout by ID."""
        repo = LayoutRepository()
        layout = await repo.create(
            db=async_db_session,
            name="detail_test_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        response = await authenticated_client.get(f"/layouts/{layout.id}")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["id"] == str(layout.id)
        assert data["name"] == "detail_test_layout"

    async def test_update_layout_admin_required(
        self, async_db_session: AsyncSession, authenticated_client: AsyncClient
    ) -> None:
        """Test that updating layout requires admin role."""
        # Create viewer user and layout
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        user = await user_repo.create(
            db=async_db_session,
            email="viewer_layout2@example.com",
            password_hash="hash",
            role="viewer",
        )
        await async_db_session.flush()

        repo = LayoutRepository()
        layout = await repo.create(
            db=async_db_session,
            name="update_test_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(user.id), "email": user.email})
        viewer_client = authenticated_client
        viewer_client.headers["Authorization"] = f"Bearer {token}"

        response = await viewer_client.put(
            f"/layouts/{layout.id}",
            json={"name": "hacked_layout"},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value

    async def test_update_layout_admin_success(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test updating layout as admin (success)."""
        repo = LayoutRepository()
        layout = await repo.create(
            db=async_db_session,
            name="update_success_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        response = await authenticated_client.put(
            f"/layouts/{layout.id}",
            json={"name": "updated_layout_name"},
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["name"] == "updated_layout_name"

    async def test_delete_layout_admin_required(
        self, async_db_session: AsyncSession, authenticated_client: AsyncClient
    ) -> None:
        """Test that deleting layout requires admin role."""
        # Create viewer user and layout
        from mkobi.db.repositories.user_repo import UserRepository

        user_repo = UserRepository()
        user = await user_repo.create(
            db=async_db_session,
            email="viewer_layout3@example.com",
            password_hash="hash",
            role="viewer",
        )
        await async_db_session.flush()

        repo = LayoutRepository()
        layout = await repo.create(
            db=async_db_session,
            name="delete_test_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(user.id), "email": user.email})
        viewer_client = authenticated_client
        viewer_client.headers["Authorization"] = f"Bearer {token}"

        response = await viewer_client.delete(f"/layouts/{layout.id}")
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value

    async def test_delete_layout_admin_success(
        self,
        async_db_session: AsyncSession,
        async_session_maker: async_sessionmaker[AsyncSession],
        authenticated_client: AsyncClient,
    ) -> None:
        """A successful delete removes a previously committed layout."""
        repo = LayoutRepository()
        async with async_session_maker() as seed_session:
            layout = await repo.create(
                db=seed_session,
                name=f"delete-success-layout-{uuid.uuid4().hex}",
                definition={"grid": []},
            )
            assert layout is not None
            layout_id = layout.id
            await seed_session.commit()

        try:
            async with async_session_maker() as before_delete:
                assert (
                    await before_delete.get(layout_model.Layout, layout_id) is not None
                )

            response = await authenticated_client.delete(f"/layouts/{layout_id}")
            assert response.status_code == status.HTTP_204_NO_CONTENT

            async with async_session_maker() as after_delete:
                assert await after_delete.get(layout_model.Layout, layout_id) is None
        finally:
            await async_db_session.rollback()
            async with async_session_maker() as cleanup_session:
                await cleanup_session.execute(
                    delete(layout_model.Layout).where(
                        layout_model.Layout.id == layout_id
                    )
                )
                await cleanup_session.commit()

    async def test_get_layout_requires_dashboard_access(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test that getting layout by ID requires dashboard access."""
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.user_repo import UserRepository

        # Create a viewer user
        user_repo = UserRepository()
        viewer = await user_repo.create(
            db=async_db_session,
            email="layout_viewer@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Create a dashboard with a layout
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="dashboard_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="Protected Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        dashboard.layout_id = layout.id  # Associate layout with dashboard
        await async_db_session.flush()

        # Login as viewer (no access granted)
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})
        viewer_client = authenticated_client
        viewer_client.headers["Authorization"] = f"Bearer {token}"

        # Viewer should not have access to layout tied to a dashboard they don't have access to
        response = await viewer_client.get(f"/layouts/{layout.id}")
        assert response.status_code == status.HTTP_403_FORBIDDEN
        json_response = response.json()
        assert "access" in json_response["detail"].lower()

    async def test_get_layout_orphaned_returns_404(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test that orphaned layout (no dashboard) returns 404 for non-admin."""
        from mkobi.db.repositories.user_repo import UserRepository

        # Create a viewer user
        user_repo = UserRepository()
        viewer = await user_repo.create(
            db=async_db_session,
            email="layout_viewer_orphan@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Create a layout without associating it to any dashboard
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="orphaned_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})
        viewer_client = authenticated_client
        viewer_client.headers["Authorization"] = f"Bearer {token}"

        # Viewer should get 404 for orphaned layout (to prevent enumeration)
        response = await viewer_client.get(f"/layouts/{layout.id}")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    async def test_get_layout_with_dashboard_access(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test that user with dashboard read access can get the layout."""
        from mkobi.db.repositories.access_repo import AccessRepository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.user_repo import UserRepository

        # Create a viewer user
        user_repo = UserRepository()
        viewer = await user_repo.create(
            db=async_db_session,
            email="layout_viewer_with_access@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        # Create a dashboard with a layout
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="accessible_dashboard_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="Accessible Dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        dashboard.layout_id = layout.id
        await async_db_session.flush()

        # Grant view access to the viewer
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=viewer.id,
            dashboard_id=dashboard.id,
            permission="view",
        )
        await async_db_session.flush()

        # Login as viewer
        from mkobi.core.security import create_access_token

        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})
        viewer_client = authenticated_client
        viewer_client.headers["Authorization"] = f"Bearer {token}"

        # Viewer should have access to layout tied to a dashboard they have access to
        response = await viewer_client.get(f"/layouts/{layout.id}")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["id"] == str(layout.id)

    async def test_get_layout_admin_can_access_any(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test that admin can access any layout including orphaned ones."""
        # Create an orphaned layout
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="orphaned_for_admin_test",
            definition={"grid": []},
        )
        await async_db_session.flush()

        # Admin should be able to access orphaned layout
        response = await authenticated_client.get(f"/layouts/{layout.id}")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["id"] == str(layout.id)

    @pytest.mark.parametrize("granted_position", [0, 1])
    async def test_get_layout_uses_the_whole_referencing_set(
        self,
        async_db_session: AsyncSession,
        async_client: AsyncClient,
        granted_position: int,
    ) -> None:
        """A layout on two dashboards is readable through either association.

        The old item read resolved one parent with ``LIMIT 1`` and no ordering,
        so a caller granted only on the association the planner did not return
        was refused. Granting on the first association and then on the second
        proves the verdict is the whole-set intersection and does not depend on
        association order.
        """
        from mkobi.core.security import create_access_token
        from mkobi.db.repositories.access_repo import AccessRepository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.user_repo import UserRepository
        from mkobi.models.enums import DashboardPermission

        user_repo = UserRepository()
        viewer = await user_repo.create(
            db=async_db_session,
            email=f"layout_multi_{uuid.uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name=f"multi-ref-layout-{uuid.uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert layout is not None

        dashboard_repo = DashboardRepository()
        referencing = []
        for position in (0, 1):
            dashboard = await dashboard_repo.create(
                db=async_db_session,
                name=f"multi-ref-dashboard-{position}-{uuid.uuid4().hex[:8]}",
                created_by=viewer.id,
                layout_id=layout.id,
                template_release_id=THEISS_RELEASE_ID,
            )
            referencing.append(dashboard)
        await async_db_session.flush()

        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=viewer.id,
            dashboard_id=referencing[granted_position].id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        token = create_access_token({"user_id": str(viewer.id), "email": viewer.email})
        async_client.headers["Authorization"] = f"Bearer {token}"

        response = await async_client.get(f"/layouts/{layout.id}")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["id"] == str(layout.id)

    async def test_get_missing_layout_returns_typed_404(
        self, authenticated_client: AsyncClient
    ) -> None:
        """An unknown layout id is the typed RFC 9457 404, not a 500."""
        response = await authenticated_client.get(f"/layouts/{uuid.uuid4()}")
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["code"] == ErrorCode.LAYOUT_NOT_FOUND

    # --- Validation error tests ---

    async def test_create_layout_missing_name_returns_422(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test that creating layout without name returns validation error 422."""
        response = await authenticated_client.post(
            "/layouts",
            json={"definition": {"grid": []}},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        data = response.json()
        # RFC 7807 Problem Details envelope.
        for member in ("type", "title", "status", "detail", "code"):
            assert member in data
        assert data["code"] == ErrorCode.VALIDATION_ERROR
        assert data["status"] == status.HTTP_422_UNPROCESSABLE_ENTITY
        # Field-level validation errors live in the top-level 'errors' array.
        errors = data["errors"]
        assert isinstance(errors, list)
        # Find the error for the 'name' field
        name_errors = [e for e in errors if "name" in e.get("loc", [])]
        assert len(name_errors) > 0, "Expected validation error for 'name' field"

    async def test_create_layout_missing_definition_returns_422(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Test that creating layout without definition returns validation error 422."""
        response = await authenticated_client.post(
            "/layouts",
            json={"name": "test_layout_no_def"},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        data = response.json()
        # RFC 7807 Problem Details envelope.
        for member in ("type", "title", "status", "detail", "code"):
            assert member in data
        assert data["code"] == ErrorCode.VALIDATION_ERROR
        assert data["status"] == status.HTTP_422_UNPROCESSABLE_ENTITY
        # Field-level validation errors live in the top-level 'errors' array.
        errors = data["errors"]
        assert isinstance(errors, list)
        # Find the error for the 'definition' field
        definition_errors = [e for e in errors if "definition" in e.get("loc", [])]
        assert len(definition_errors) > 0, (
            "Expected validation error for 'definition' field"
        )

    async def test_create_layout_duplicate_name_returns_409(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """A duplicate layout name answers 409, not 500 or 422.

        The unique index on ``layouts.name`` is the detector: the service no
        longer pre-checks, so the conflict always arrives as a flush-time
        ``IntegrityError`` and the route maps it to ``DUPLICATE_RESOURCE``.
        """
        # Create first layout on the shared session.
        repo = LayoutRepository()
        await repo.create(
            db=async_db_session,
            name="duplicate_test_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        # Try to create another layout with same name.
        response = await authenticated_client.post(
            "/layouts",
            json={"name": "duplicate_test_layout", "definition": {"grid": []}},
        )
        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.status_code != status.HTTP_500_INTERNAL_SERVER_ERROR
        assert response.status_code != status.HTTP_422_UNPROCESSABLE_CONTENT
        data = response.json()
        # RFC 7807 Problem Details envelope.
        for member in ("type", "title", "status", "detail", "code"):
            assert member in data
        assert data["code"] == ErrorCode.DUPLICATE_RESOURCE
        assert data["status"] == status.HTTP_409_CONFLICT
        assert data["details"] == {"name": "duplicate_test_layout"}
        assert "already exists" in data["detail"].lower()

    async def test_duplicate_name_409_leaves_session_usable(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """A 409 must not poison the session for the next request.

        A duplicate-key ``IntegrityError`` aborts the transaction, so the next
        statement on the same session raises ``PendingRollbackError`` unless the
        route rolls back. The fixture's teardown issues a ``ROLLBACK`` that
        would clear the aborted transaction anyway, so a follow-up request on
        the same client -- and therefore the same session -- is the only way to
        observe whether the route's own rollback happened. The follow-up GET is
        an ordinary, unambiguous request that cannot itself trip a duplicate
        check.
        """
        repo = LayoutRepository()
        await repo.create(
            db=async_db_session,
            name="session_survival_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        conflict = await authenticated_client.post(
            "/layouts",
            json={"name": "session_survival_layout", "definition": {"grid": []}},
        )
        assert conflict.status_code == status.HTTP_409_CONFLICT

        # Same client, same session: a poisoned transaction would answer 500.
        follow_up = await authenticated_client.get("/layouts")
        assert follow_up.status_code == status.HTTP_200_OK
        assert isinstance(follow_up.json(), list)

    async def test_update_layout_rename_onto_existing_name_returns_409(
        self,
        async_db_session: AsyncSession,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """Renaming a layout onto an existing name answers 409, not 500 or 422."""
        repo = LayoutRepository()
        await repo.create(
            db=async_db_session,
            name="rename_target_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        layout = await repo.create(
            db=async_db_session,
            name="rename_source_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()
        layout_id = layout.id

        response = await authenticated_client.put(
            f"/layouts/{layout_id}",
            json={"name": "rename_target_layout"},
        )
        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.status_code != status.HTTP_500_INTERNAL_SERVER_ERROR
        assert response.status_code != status.HTTP_422_UNPROCESSABLE_CONTENT
        data = response.json()
        for member in ("type", "title", "status", "detail", "code"):
            assert member in data
        assert data["code"] == ErrorCode.DUPLICATE_RESOURCE
        assert data["status"] == status.HTTP_409_CONFLICT
        assert data["details"] == {"name": "rename_target_layout"}
        assert "already exists" in data["detail"].lower()

    async def test_create_layout_duplicate_name_race_returns_409(
        self,
        async_db_session: AsyncSession,
        async_session_maker,
        authenticated_client: AsyncClient,
        test_user: dict,
    ) -> None:
        """The loser of a create race answers 409, never 500.

        Two real sessions exercise the sequential/loser ordering: one session
        commits a layout, then the HTTP request runs in a second session and
        must observe the unique-index conflict as 409 rather than a 500. The
        ordering is fixed by the test -- no coroutine is raced.
        """
        name = f"race_layout_{uuid.uuid4().hex[:8]}"

        repo = LayoutRepository()
        try:
            # Winner: a genuinely separate connection commits the row.
            async with async_session_maker() as winner_session:
                await repo.create(
                    db=winner_session,
                    name=name,
                    definition={"grid": []},
                )
                await winner_session.commit()

            # Loser: the request session now creates the same name.
            response = await authenticated_client.post(
                "/layouts",
                json={"name": name, "definition": {"grid": []}},
            )
            assert response.status_code == status.HTTP_409_CONFLICT
            assert response.status_code != status.HTTP_500_INTERNAL_SERVER_ERROR
            assert response.status_code != status.HTTP_422_UNPROCESSABLE_CONTENT
            assert response.json()["code"] == ErrorCode.DUPLICATE_RESOURCE
        finally:
            # A production commit is durable; the fixture teardown cannot undo
            # it, so the winner's row must be deleted through its own session.
            async with async_session_maker() as cleanup_session:
                await cleanup_session.execute(
                    delete(layout_model.Layout).where(layout_model.Layout.name == name)
                )
                await cleanup_session.commit()
