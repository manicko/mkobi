"""Tests for database repositories."""

from uuid import uuid4

import pytest
from sqlalchemy import delete, text

from mkobi.data.storage.manager import StorageManager
from mkobi.db.models import Dashboard, DashboardAccess
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.filter_repo import FilterRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.layout_repo import LayoutRepository
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    FilterType,
    GraphType,
    UserRole,
)
from mkobi.utils.exceptions import AppException
from tests.template_release_support import THEISS_RELEASE_ID


async def _delete_committed_rows(session, dashboard_id) -> None:
    """Remove rows a cross-session test committed; the owner user row stays.

    ``async_db_session``'s SAVEPOINT cannot isolate rows committed through other
    sessions, so the cross-session repository tests own this cleanup.
    """
    await session.execute(
        delete(DashboardAccess).where(DashboardAccess.dashboard_id == dashboard_id)
    )
    await session.execute(delete(Dashboard).where(Dashboard.id == dashboard_id))
    await session.commit()


class TestUserRepository:
    """Tests for UserRepository CRUD operations."""

    async def test_create_user(self, async_db_session) -> None:
        """Test creating a new user."""
        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="repo_test@example.com",
            password_hash="hashed_password",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        assert user.id is not None
        assert user.email == "repo_test@example.com"
        assert user.role == UserRole.VIEWER

    async def test_get_by_id(self, async_db_session) -> None:
        """Test getting user by ID."""
        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="repo_get@example.com",
            password_hash="hashed_password",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        retrieved = await repo.get(user.id, async_db_session)
        assert retrieved is not None
        assert retrieved.id == user.id
        assert retrieved.email == "repo_get@example.com"

    async def test_get_by_email(self, async_db_session) -> None:
        """Test getting user by email."""
        repo = UserRepository()
        await repo.create(
            db=async_db_session,
            email="repo_email@example.com",
            password_hash="hashed_password",
            role=UserRole.ADMIN,
        )
        await async_db_session.flush()

        retrieved = await repo.get_by_email("repo_email@example.com", async_db_session)
        assert retrieved is not None
        assert retrieved.email == "repo_email@example.com"

    async def test_update_user(self, async_db_session) -> None:
        """Test updating a user."""
        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="repo_update@example.com",
            password_hash="hashed_password",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        updated = await repo.update(user.id, db=async_db_session, role=UserRole.EDITOR)
        await async_db_session.flush()

        assert updated.role == UserRole.EDITOR

    async def test_delete_user(self, async_db_session) -> None:
        """Test deleting a user."""
        repo = UserRepository()
        user = await repo.create(
            db=async_db_session,
            email="repo_delete@example.com",
            password_hash="hashed_password",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        result = await repo.delete(user.id, async_db_session)
        await async_db_session.flush()

        assert result is True
        deleted = await repo.get(user.id, async_db_session)
        assert deleted is None


class TestDashboardRepository:
    """Tests for DashboardRepository CRUD operations."""

    async def test_create_dashboard(self, async_db_session, test_user: dict) -> None:
        """Test creating a new dashboard."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="repo_test_dashboard",
            description="Test dashboard for repo tests",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        assert dashboard.id is not None
        assert dashboard.name == "repo_test_dashboard"
        assert dashboard.created_by == test_user["id"]

    async def test_get_by_id(self, async_db_session, test_user: dict) -> None:
        """Test getting dashboard by ID."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="repo_get_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        retrieved = await repo.get(dashboard.id, async_db_session)
        assert retrieved is not None
        assert retrieved.id == dashboard.id

    async def test_get_user_dashboards(self, async_db_session, test_user: dict) -> None:
        """Test getting dashboards accessible by user."""
        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name="repo_user_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Add access for test user
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        # Verify access was granted (check via get_user_dashboards)
        dashboards = await access_repo.get_user_dashboards(
            test_user["id"], async_db_session
        )
        assert len(dashboards) >= 1
        assert any(d.id == dashboard.id for d in dashboards)


class TestGraphRepository:
    """Tests for GraphRepository CRUD operations."""

    async def test_create_graph(self, async_db_session, test_user: dict) -> None:
        """Test creating a new graph."""
        # First create a dashboard
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_test_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Create graph
        graph_repo = GraphRepository()
        graph = await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="test_graph",
            type=GraphType.BAR,
            config={},
            dimensions=[],
            metrics=[],
        )
        await async_db_session.flush()

        assert graph.id is not None
        assert graph.name == "test_graph"
        assert graph.type == GraphType.BAR

    async def test_get_graph(self, async_db_session, test_user: dict) -> None:
        """Test getting graph by ID."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_get_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_repo = GraphRepository()
        graph = await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="test_get_graph",
            type=GraphType.LINE,
            config={},
            dimensions=[],
            metrics=[],
        )
        await async_db_session.flush()

        retrieved = await graph_repo.get(graph.id, async_db_session)
        assert retrieved is not None
        assert retrieved.id == graph.id
        assert retrieved.name == "test_get_graph"

    async def test_update_graph(self, async_db_session, test_user: dict) -> None:
        """Test updating a graph."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_update_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_repo = GraphRepository()
        graph = await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="test_update_graph",
            type=GraphType.BAR,
            config={},
            dimensions=[],
            metrics=[],
        )
        await async_db_session.flush()

        updated = await graph_repo.update(
            graph.id, db=async_db_session, type=GraphType.LINE
        )
        await async_db_session.flush()

        assert updated is not None
        assert updated.type == GraphType.LINE

    async def test_delete_graph(self, async_db_session, test_user: dict) -> None:
        """Test deleting a graph."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_delete_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_repo = GraphRepository()
        graph = await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="test_delete_graph",
            type=GraphType.BAR,
            config={},
            dimensions=[],
            metrics=[],
        )
        await async_db_session.flush()

        result = await graph_repo.delete(graph.id, async_db_session)
        await async_db_session.flush()

        assert result is True
        deleted = await graph_repo.get(graph.id, async_db_session)
        assert deleted is None

    async def test_get_by_dashboard_id(self, async_db_session, test_user: dict) -> None:
        """Test getting all graphs for a dashboard."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_by_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_repo = GraphRepository()
        graph1 = await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="graph1",
            type=GraphType.BAR,
            config={},
            dimensions=[],
            metrics=[],
        )
        graph2 = await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="graph2",
            type=GraphType.LINE,
            config={},
            dimensions=[],
            metrics=[],
        )
        await async_db_session.flush()

        graphs = await graph_repo.get_by_dashboard_id(dashboard.id, async_db_session)
        assert len(graphs) == 2
        graph_ids = {g.id for g in graphs}
        assert graph1.id in graph_ids
        assert graph2.id in graph_ids

    async def test_get_by_dashboard_id_orders_by_id_ascending(
        self, async_db_session, test_user: dict
    ) -> None:
        """DP-108: graphs come back in ascending id order.

        The route iterates these graphs under a shared row budget, so an
        unspecified order made which charts got truncated vary between
        identical requests. The read must be deterministic.
        """
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_order_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_repo = GraphRepository()
        created_ids = []
        for index in range(3):
            graph = await graph_repo.create(
                db=async_db_session,
                dashboard_id=dashboard.id,
                name=f"order_graph_{index}",
                type=GraphType.BAR,
                config={},
                dimensions=[],
                metrics=[],
            )
            created_ids.append(graph.id)
        await async_db_session.flush()

        graphs = await graph_repo.get_by_dashboard_id(dashboard.id, async_db_session)
        returned_ids = [graph.id for graph in graphs]

        assert returned_ids == sorted(returned_ids)
        assert returned_ids == sorted(created_ids)

    async def test_get_by_dashboard_id_orders_by_id_when_limited(
        self, async_db_session, test_user: dict
    ) -> None:
        """DP-108: a bounded read returns the lowest-id page in id order."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_order_limited_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_repo = GraphRepository()
        created_ids = []
        for index in range(4):
            graph = await graph_repo.create(
                db=async_db_session,
                dashboard_id=dashboard.id,
                name=f"order_limited_graph_{index}",
                type=GraphType.LINE,
                config={},
                dimensions=[],
                metrics=[],
            )
            created_ids.append(graph.id)
        await async_db_session.flush()

        graphs = await graph_repo.get_by_dashboard_id(
            dashboard.id, async_db_session, limit=2
        )
        returned_ids = [graph.id for graph in graphs]

        assert returned_ids == sorted(created_ids)[:2]

    async def test_get_by_name_and_dashboard(
        self, async_db_session, test_user: dict
    ) -> None:
        """Test getting graph by name and dashboard ID."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="graph_by_name_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_repo = GraphRepository()
        graph = await graph_repo.create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="unique_graph_name",
            type=GraphType.BAR,
            config={},
            dimensions=[],
            metrics=[],
        )
        await async_db_session.flush()

        retrieved = await graph_repo.get_by_name_and_dashboard(
            "unique_graph_name", dashboard.id, async_db_session
        )
        assert retrieved is not None
        assert retrieved.id == graph.id


class TestFilterRepository:
    """Tests for FilterRepository CRUD operations."""

    async def test_create_filter(self, async_db_session) -> None:
        """Test creating a new filter."""
        filter_repo = FilterRepository()
        filter_obj = await filter_repo.create(
            db=async_db_session,
            name="test_filter",
            type=FilterType.SELECT,
            config={"field": "year"},
        )
        await async_db_session.flush()

        assert filter_obj.id is not None
        assert filter_obj.name == "test_filter"
        assert filter_obj.type == FilterType.SELECT

    async def test_get_filter(self, async_db_session) -> None:
        """Test getting filter by ID."""
        filter_repo = FilterRepository()
        filter_obj = await filter_repo.create(
            db=async_db_session,
            name="test_get_filter",
            type=FilterType.SELECT,
            config={"field": "month"},
        )
        await async_db_session.flush()

        retrieved = await filter_repo.get(filter_obj.id, async_db_session)
        assert retrieved is not None
        assert retrieved.id == filter_obj.id
        assert retrieved.name == "test_get_filter"

    async def test_update_filter(self, async_db_session) -> None:
        """Test updating a filter."""
        filter_repo = FilterRepository()
        filter_obj = await filter_repo.create(
            db=async_db_session,
            name="test_update_filter",
            type=FilterType.SELECT,
            config={"field": "year"},
        )
        await async_db_session.flush()

        updated = await filter_repo.update(
            filter_obj.id, db=async_db_session, type=FilterType.DATE
        )
        await async_db_session.flush()

        assert updated is not None
        assert updated.type == FilterType.DATE

    async def test_delete_filter(self, async_db_session) -> None:
        """Test deleting a filter."""
        filter_repo = FilterRepository()
        filter_obj = await filter_repo.create(
            db=async_db_session,
            name="test_delete_filter",
            type=FilterType.SELECT,
            config={"field": "year"},
        )
        await async_db_session.flush()

        result = await filter_repo.delete(filter_obj.id, async_db_session)
        await async_db_session.flush()

        assert result is True
        deleted = await filter_repo.get(filter_obj.id, async_db_session)
        assert deleted is None

    async def test_get_by_name(self, async_db_session) -> None:
        """Test getting filter by name."""
        filter_repo = FilterRepository()
        filter_obj = await filter_repo.create(
            db=async_db_session,
            name="unique_filter_name",
            type=FilterType.SELECT,
            config={"field": "quarter"},
        )
        await async_db_session.flush()

        retrieved = await filter_repo.get_by_name(
            "unique_filter_name", async_db_session
        )
        assert retrieved is not None
        assert retrieved.id == filter_obj.id
        assert retrieved.name == "unique_filter_name"


class TestLayoutRepository:
    """Tests for LayoutRepository CRUD operations."""

    async def test_create_layout(self, async_db_session) -> None:
        """Test creating a new layout."""
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="test_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        assert layout.id is not None
        assert layout.name == "test_layout"

    async def test_get_layout(self, async_db_session) -> None:
        """Test getting layout by ID."""
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="test_get_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        retrieved = await layout_repo.get(layout.id, async_db_session)
        assert retrieved is not None
        assert retrieved.id == layout.id
        assert retrieved.name == "test_get_layout"

    async def test_update_layout(self, async_db_session) -> None:
        """Test updating a layout."""
        layout_repo = LayoutRepository()
        unique_name = f"test_update_layout_{uuid4().hex[:8]}"
        layout = await layout_repo.create(
            db=async_db_session,
            name=unique_name,
            definition={"grid": []},
        )
        await async_db_session.flush()

        # Use a unique name for update to avoid unique constraint issues
        updated_name = f"updated_layout_name_{uuid4().hex[:8]}"
        updated = await layout_repo.update(
            layout.id, db=async_db_session, name=updated_name
        )
        await async_db_session.flush()

        assert updated is not None
        assert updated.name == updated_name

    async def test_delete_layout(self, async_db_session) -> None:
        """Test deleting a layout."""
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="test_delete_layout",
            definition={"grid": []},
        )
        await async_db_session.flush()

        result = await layout_repo.delete(layout.id, async_db_session)
        await async_db_session.flush()

        assert result is True
        deleted = await layout_repo.get(layout.id, async_db_session)
        assert deleted is None

    async def test_get_by_name(self, async_db_session) -> None:
        """Test getting layout by name."""
        layout_repo = LayoutRepository()
        layout = await layout_repo.create(
            db=async_db_session,
            name="unique_layout_name",
            definition={"grid": []},
        )
        await async_db_session.flush()

        retrieved = await layout_repo.get_by_name(
            "unique_layout_name", async_db_session
        )
        assert retrieved is not None
        assert retrieved.id == layout.id
        assert retrieved.name == "unique_layout_name"


class TestAccessRepository:
    """Tests for AccessRepository operations."""

    async def test_grant_access(self, async_db_session, test_user: dict) -> None:
        """Test granting dashboard access."""
        # Create dashboard first
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="access_test_dashboard",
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
            permission=DashboardPermission.ADMIN,
        )
        await async_db_session.flush()

        # Verify access was granted (check via get_user_dashboards)
        dashboards = await access_repo.get_user_dashboards(
            test_user["id"], async_db_session
        )
        assert any(d.id == dashboard.id for d in dashboards)

    async def test_check_access(self, async_db_session, test_user: dict) -> None:
        """Test checking user access level to dashboard."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="check_access_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.flush()

        permission = await access_repo.check_access(
            test_user["id"], dashboard.id, async_db_session
        )
        assert permission == DashboardPermission.EDIT

    async def test_check_access_no_access(
        self, async_db_session, test_user: dict
    ) -> None:
        """Test checking access when user has no access to dashboard."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="no_access_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        # Create another user without access
        other_user_repo = UserRepository()
        other_user = await other_user_repo.create(
            db=async_db_session,
            email="other_check@example.com",
            password_hash="hashed_password",
            role=UserRole.VIEWER,
        )
        await async_db_session.flush()

        access_repo = AccessRepository()
        permission = await access_repo.check_access(
            other_user.id, dashboard.id, async_db_session
        )
        assert permission is None

    async def test_revoke_access(self, async_db_session, test_user: dict) -> None:
        """Test revoking user access to dashboard."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="revoke_access_dashboard",
            created_by=test_user["id"],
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

        # Verify access exists
        permission_before = await access_repo.check_access(
            test_user["id"], dashboard.id, async_db_session
        )
        assert permission_before == DashboardPermission.VIEW

        # Revoke access
        result = await access_repo.revoke_access(
            test_user["id"], dashboard.id, async_db_session
        )
        await async_db_session.flush()

        assert result is True

        # Verify access was revoked
        permission_after = await access_repo.check_access(
            test_user["id"], dashboard.id, async_db_session
        )
        assert permission_after is None

    async def test_revoke_access_not_found(
        self, async_db_session, test_user: dict
    ) -> None:
        """Test revoking access when no access record exists."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="revoke_not_found_dashboard",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        access_repo = AccessRepository()
        result = await access_repo.revoke_access(
            test_user["id"], dashboard.id, async_db_session
        )

        assert result is False

    async def test_get_by_dashboard(self, async_db_session, test_user: dict) -> None:
        """Test getting all access records for a dashboard."""
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name="get_by_dashboard",
            created_by=test_user["id"],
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

        access_records = await access_repo.get_by_dashboard(
            dashboard.id, async_db_session
        )
        assert len(access_records) == 1
        assert access_records[0].user_id == test_user["id"]
        assert access_records[0].dashboard_id == dashboard.id

    async def test_regrant_writes_the_requested_permission(
        self, async_db_session, async_session_maker, test_user: dict
    ) -> None:
        """A second grant applies the requested permission rather than a no-op.

        Three sessions: ``expire_on_commit=False`` makes a read-back on the
        writing session cached, so only a third session can distinguish "never
        wrote" from "wrote and already knew".
        """
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"regrant_dashboard_{uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        # Commit so the dashboard is durable and visible to the separate
        # sessions the cross-session re-grant needs.
        await async_db_session.commit()

        access_repo = AccessRepository()
        first = async_session_maker()
        try:
            await access_repo.grant_access(
                db=first,
                user_id=test_user["id"],
                dashboard_id=dashboard.id,
                permission=DashboardPermission.VIEW,
            )
            await first.commit()
        finally:
            await first.close()

        second = async_session_maker()
        try:
            await access_repo.grant_access(
                db=second,
                user_id=test_user["id"],
                dashboard_id=dashboard.id,
                permission=DashboardPermission.ADMIN,
            )
            await second.commit()
        finally:
            await second.close()

        third = async_session_maker()
        try:
            permission = await access_repo.check_access(
                test_user["id"], dashboard.id, third
            )
            assert permission == DashboardPermission.ADMIN
        finally:
            await third.close()

        await _delete_committed_rows(async_db_session, dashboard.id)

    async def test_regrant_stores_the_lowercase_enum_label(
        self, async_db_session, async_session_maker, test_user: dict
    ) -> None:
        """The upsert stores the enum ``.value``, asserted by raw SELECT.

        It pins the stored label exactly. Column ``permission`` is a native
        PostgreSQL enum whose label is ``admin``; a typed ORM read normalises
        either spelling back to the member, so only a raw query can show which
        label is stored. Binding ``.name`` would render ``ADMIN``, which
        PostgreSQL rejects rather than silently accepting.
        """
        dashboard_repo = DashboardRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"regrant_label_dashboard_{uuid4().hex[:8]}",
            created_by=test_user["id"],
            template_release_id=THEISS_RELEASE_ID,
        )
        # Commit so the dashboard is durable and visible to the separate
        # sessions the cross-session re-grant needs.
        await async_db_session.commit()

        access_repo = AccessRepository()
        first = async_session_maker()
        try:
            await access_repo.grant_access(
                db=first,
                user_id=test_user["id"],
                dashboard_id=dashboard.id,
                permission=DashboardPermission.VIEW,
            )
            await first.commit()
        finally:
            await first.close()

        second = async_session_maker()
        try:
            await access_repo.grant_access(
                db=second,
                user_id=test_user["id"],
                dashboard_id=dashboard.id,
                permission=DashboardPermission.ADMIN,
            )
            await second.commit()
        finally:
            await second.close()

        third = async_session_maker()
        try:
            result = await third.execute(
                text(
                    "SELECT permission FROM dashboard_access "
                    "WHERE user_id = :uid AND dashboard_id = :did"
                ),
                {"uid": test_user["id"], "did": dashboard.id},
            )
            row = result.fetchone()
            assert row is not None
            assert row[0] == "admin"
        finally:
            await third.close()

        await _delete_committed_rows(async_db_session, dashboard.id)


@pytest.mark.asyncio
class TestAggregatedDataReadOrder:
    """Deterministic stored row order on the aggregated-data read paths.

    DP-017: ``AggregationService._apply_chart_sorting`` sorts the aggregated
    frame and ``_store_aggregates`` inserts in that order, but the three read
    methods had no ``order_by``. The order survived only because PostgreSQL
    happened to return a simple scan in insertion order. These tests pin the
    interim ``ORDER BY id`` guarantee (phase-14 hand-over ``C05-5`` for the
    append limitation).
    """

    async def _make_dashboard_and_graph(self, async_db_session) -> tuple:
        """Create a dashboard and a single graph for order assertions."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"read_order_{uuid4().hex[:8]}",
            description="aggregated-data read order",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Read Order Graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        await async_db_session.commit()
        return dashboard, graph

    def _aggregates(self, graph_id, order: list[str]) -> list[dict]:
        """Build aggregates in the given chart order for one graph."""
        return [
            {
                "graph_id": graph_id,
                "dims": {"category": category},
                "metrics": {"sales_sum": index + 1},
            }
            for index, category in enumerate(order)
        ]

    async def test_get_by_graph_id_returns_stored_chart_order(
        self, async_db_session
    ) -> None:
        """The read order reproduces the (non-alphabetical) insertion order."""
        dashboard, graph = await self._make_dashboard_and_graph(async_db_session)
        # A deliberately non-alphabetical chart order: colour total desc.
        stored_order = ["Gamma", "Beta", "Alpha"]

        await StorageManager(async_db_session).save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=self._aggregates(graph.id, stored_order),
            clear_old=True,
        )

        rows = await AggregatedDataRepository().get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
        )

        assert [row.dims["category"] for row in rows] == stored_order

    async def test_get_by_dashboard_id_returns_stored_chart_order(
        self, async_db_session
    ) -> None:
        """The dashboard-wide read order matches the insertion order."""
        dashboard, graph = await self._make_dashboard_and_graph(async_db_session)
        stored_order = ["Gamma", "Beta", "Alpha"]

        await StorageManager(async_db_session).save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=self._aggregates(graph.id, stored_order),
            clear_old=True,
        )

        rows = await AggregatedDataRepository().get_by_dashboard_id(
            dashboard_id=dashboard.id,
            db=async_db_session,
        )

        assert [row.dims["category"] for row in rows] == stored_order

    async def test_get_dims_values_returns_stored_chart_order(
        self, async_db_session
    ) -> None:
        """Unique dim values follow the stored row order, not alphabetical."""
        dashboard, graph = await self._make_dashboard_and_graph(async_db_session)
        stored_order = ["Gamma", "Beta", "Alpha"]

        await StorageManager(async_db_session).save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=self._aggregates(graph.id, stored_order),
            clear_old=True,
        )

        values = await AggregatedDataRepository().get_dims_values(
            graph_id=graph.id,
            dim_name="category",
            db=async_db_session,
        )

        assert values == stored_order

    async def test_get_dims_values_deduplicates_shared_value_first_seen_order(
        self, async_db_session
    ) -> None:
        """A value shared across composite dims appears once, at first position.

        Two rows can share one ``dim_name`` value across different composite
        ``dims``. The previous ``DISTINCT`` deduplicated them; the ordered
        rewrite must keep that uniqueness while returning first-occurrence
        order. Without deduplication this would return ``["A", "A", "B"]``.
        """
        dashboard, graph = await self._make_dashboard_and_graph(async_db_session)

        await StorageManager(async_db_session).save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"category": "A", "region": "North"},
                    "metrics": {"sales_sum": 1},
                },
                {
                    "graph_id": graph.id,
                    "dims": {"category": "A", "region": "South"},
                    "metrics": {"sales_sum": 2},
                },
                {
                    "graph_id": graph.id,
                    "dims": {"category": "B", "region": "North"},
                    "metrics": {"sales_sum": 3},
                },
            ],
            clear_old=True,
        )

        values = await AggregatedDataRepository().get_dims_values(
            graph_id=graph.id,
            dim_name="category",
            db=async_db_session,
        )

        # A appears once only, at its first-seen position.
        assert values == ["A", "B"]

    async def test_overwrite_mode_regenerates_order_after_reupload(
        self, async_db_session
    ) -> None:
        """Overwrite re-upload deletes and re-inserts, so the order regenerates.

        A second overwrite with a different chart order must be readable in the
        new order. This is the case ``ORDER BY id`` is correct for: the clear
        removes the old rows, so the fresh ids track the fresh chart order.
        """
        dashboard, graph = await self._make_dashboard_and_graph(async_db_session)
        manager = StorageManager(async_db_session)

        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=self._aggregates(graph.id, ["Alpha", "Beta"]),
            clear_old=True,
        )
        # Re-upload with the order reversed and one row replaced.
        second_order = ["Gamma", "Beta"]
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=self._aggregates(graph.id, second_order),
            clear_old=True,
        )

        repo = AggregatedDataRepository()
        rows = await repo.get_by_graph_id(
            graph_id=graph.id, db=async_db_session, dashboard_id=dashboard.id
        )
        assert [row.dims["category"] for row in rows] == second_order

        values = await repo.get_dims_values(
            graph_id=graph.id, dim_name="category", db=async_db_session
        )
        assert values == second_order

    async def test_append_mode_upsert_keeps_stale_id_order(
        self, async_db_session
    ) -> None:
        """Append mode divergence is explicit: ``ORDER BY id`` != fresh chart order.

        This test asserts the CURRENT, DOCUMENTED limitation of the interim
        ordering, not the desired future behaviour. In append mode
        ``_bulk_upsert`` keeps an existing row's ``id`` and gives new rows
        larger ids, so a monotonic ``id`` cannot reproduce a freshly computed
        chart order. Phase 14 adds ``aggregated_data.ordinal`` (``C05-5``) to
        close this; when it does, this test is what tells you the behaviour
        changed -- do not "fix" it by asserting the future order before the
        column exists.
        """
        dashboard, graph = await self._make_dashboard_and_graph(async_db_session)
        manager = StorageManager(async_db_session)

        # First append: id order becomes [Beta, Alpha, Gamma].
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=self._aggregates(graph.id, ["Beta", "Alpha", "Gamma"]),
            clear_old=False,
        )

        # Second append computes a DIFFERENT chart order and upserts among the
        # existing rows: the re-ranked existing rows keep their old ids.
        # A single-running colour total makes the fresh chart order
        # [Delta, Alpha, Beta, Gamma] (Delta largest). With an `ordinal` column
        # the reader would return that; with `ORDER BY id` it cannot, because
        # Beta still owns the smallest id and Delta gets the largest.
        fresh_chart_order = ["Delta", "Alpha", "Beta", "Gamma"]
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=self._aggregates(graph.id, fresh_chart_order),
            clear_old=False,
        )

        rows = await AggregatedDataRepository().get_by_graph_id(
            graph_id=graph.id, db=async_db_session, dashboard_id=dashboard.id
        )
        id_order = [row.dims["category"] for row in rows]

        # All four rows are present ...
        assert set(id_order) == set(fresh_chart_order)
        # ... but the stored-id order does NOT match the fresh chart order:
        # Beta keeps the first position it obtained on the first append, and
        # Delta, though first in the new chart order, sorts last. This is the
        # append divergence the phase-14 `ordinal` column exists to remove.
        assert id_order == ["Beta", "Alpha", "Gamma", "Delta"]
        assert id_order != fresh_chart_order


class TestAggregatedDataFilterNullArms:
    """DP-103: read-path predicates match the JSON-null dimension identity.

    ``->>`` on a JSON ``null`` yields SQL ``NULL``, and ``NULL = x`` / ``NULL IN
    (...)`` never match, so a null-identity row would silently vanish from every
    filtered read without the ``or_(..., dims[key].astext.is_(None))`` arm. The
    scalar filter, the list filter, the count and the dormant ``get_dims_values``
    / ``count_dims_values`` must all treat the null identity consistently.
    """

    async def _seed_null_and_empty(self, async_db_session) -> tuple[object, object]:
        """Store one JSON-null row and one empty-string row for a fresh graph."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"null_arms_{uuid4().hex[:8]}",
            description="DP-103 null arms",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Null Arms Graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["region"],
            metrics=["revenue"],
        )
        await async_db_session.commit()

        manager = StorageManager(async_db_session)
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"region": None},
                    "metrics": {"revenue_sum": 100},
                }
            ],
            clear_old=True,
        )
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"region": ""},
                    "metrics": {"revenue_sum": 999},
                }
            ],
            clear_old=False,
        )
        return dashboard, graph

    async def test_scalar_filter_matches_only_its_own_identity(
        self, async_db_session
    ) -> None:
        """The scalar null arm: a null filter matches the null row only."""
        dashboard, graph = await self._seed_null_and_empty(async_db_session)
        repo = AggregatedDataRepository()

        null_rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": None},
        )
        assert len(null_rows) == 1
        assert null_rows[0].dims["region"] is None

        empty_rows = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": ""},
        )
        assert len(empty_rows) == 1
        assert empty_rows[0].dims["region"] == ""

    async def test_list_filter_matches_only_its_own_identity(
        self, async_db_session
    ) -> None:
        """The list null arm: a list filter also selects the null row."""
        dashboard, graph = await self._seed_null_and_empty(async_db_session)
        repo = AggregatedDataRepository()

        null_list = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": [None]},
        )
        assert len(null_list) == 1
        assert null_list[0].dims["region"] is None

        empty_list = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": [""]},
        )
        assert len(empty_list) == 1
        assert empty_list[0].dims["region"] == ""

        # The empty list expresses no constraint: both rows are returned.
        no_constraint = await repo.get_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": []},
        )
        assert len(no_constraint) == 2

    async def test_count_uses_the_same_null_arm(self, async_db_session) -> None:
        """``count_by_graph_id`` agrees with the row read for each identity."""
        dashboard, graph = await self._seed_null_and_empty(async_db_session)
        repo = AggregatedDataRepository()

        null_count = await repo.count_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": None},
        )
        assert null_count == 1

        empty_count = await repo.count_by_graph_id(
            graph_id=graph.id,
            db=async_db_session,
            dashboard_id=dashboard.id,
            filters={"region": ""},
        )
        assert empty_count == 1

    async def test_dormant_dims_methods_treat_null_consistently(
        self, async_db_session
    ) -> None:
        """The dormant ``get_dims_values`` / ``count_dims_values`` stay coherent.

        Both are kept (declared ``@abc.abstractmethod`` on the interface; see
        DP-103 Q2). The null identity is not a filter label: ``get_dims_values``
        excludes it by design (its group-by renders JSON null as SQL NULL and
        the existing value guard drops it), and ``COUNT(DISTINCT ...)`` ignores
        the NULL group, so both report only the concrete ``""`` value.
        """
        dashboard, graph = await self._seed_null_and_empty(async_db_session)
        repo = AggregatedDataRepository()

        values = await repo.get_dims_values(
            graph_id=graph.id,
            dim_name="region",
            db=async_db_session,
        )
        assert values == [""]
        assert None not in values

        count = await repo.count_dims_values(
            graph_id=graph.id,
            dim_name="region",
            db=async_db_session,
        )
        assert count == 1


class TestAggregatedDataRepositoryWriteSurface:
    """DP-110: the repository offers no un-canonicalising aggregate write.

    ``AggregatedDataRepository.bulk_insert`` used to perform a raw ``INSERT``
    that passed each record's ``dims`` through untouched -- no canonicalisation,
    no ``ON CONFLICT``. It is declared on the interface, so it was the
    discoverable name that bypassed the canonical write path. It now refuses and
    writes nothing; the canonical path stays
    ``StorageManager.save_aggregates``.
    """

    async def _make_dashboard_and_graph(self, async_db_session) -> tuple:
        """Create a dashboard and one graph for the write-surface assertions."""
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"write_surface_{uuid4().hex[:8]}",
            description="DP-110 write surface",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Write Surface Graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["region"],
            metrics=["revenue"],
        )
        await async_db_session.commit()
        return dashboard, graph

    async def test_bulk_insert_does_not_bypass_canonicalisation(
        self, async_db_session
    ) -> None:
        """``bulk_insert`` refuses and stores nothing -- no second identity.

        The canonical path stores a missing dimension as a real JSON ``null``
        (DP-103). The repository method must never write the same logical value
        under a different identity; it refuses instead. The assertion is that
        the call raises ``AppException`` and left the store untouched: the
        canonical null row is still the only row, and still reads back its
        canonical form.
        """
        dashboard, graph = await self._make_dashboard_and_graph(async_db_session)

        manager = StorageManager(async_db_session)
        await manager.save_aggregates(
            dashboard_id=dashboard.id,
            aggregates=[
                {
                    "graph_id": graph.id,
                    "dims": {"region": None},
                    "metrics": {"revenue_sum": 100},
                }
            ],
            clear_old=True,
        )

        repo = AggregatedDataRepository()
        with pytest.raises(AppException) as excinfo:
            await repo.bulk_insert(
                db=async_db_session,
                dashboard_id=dashboard.id,
                records=[
                    {
                        "graph_id": graph.id,
                        "dims": {"region": None},
                        "metrics": {"revenue_sum": 999},
                    }
                ],
                clear_old=True,
            )

        # The refusal names the canonical write path.
        assert excinfo.value.code == ErrorCode.INTERNAL_ERROR
        assert "StorageManager" in excinfo.value.detail

        # Nothing was written and nothing was cleared: the canonical row stays
        # the sole row and keeps its canonical JSON-null identity.
        rows = await repo.get_by_dashboard_id(
            dashboard_id=dashboard.id,
            db=async_db_session,
        )
        assert len(rows) == 1
        assert rows[0].dims["region"] is None
        assert rows[0].metrics["revenue_sum"] == 100
