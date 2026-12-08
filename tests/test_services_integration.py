"""Integration tests for all 8 service classes with real database session.

Tests use the async_db_session fixture from conftest.py and real repositories
without mocking. Every service method call explicitly passes db=async_db_session.
"""

from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from mkobi.core.permissions import DashboardSubject
from mkobi.core.security import hash_password
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter as FilterModel
from mkobi.db.models.layout import Layout as LayoutModel
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.db.models.user import User as UserModel
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.filter_repo import FilterRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.layout_repo import LayoutRepository
from mkobi.db.repositories.processing_config_repo import ProcessingConfigRepository
from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import DashboardPermission, ErrorCode, GraphType, UserRole
from mkobi.models.filters import FilterUpdate
from mkobi.models.graph import GraphCreate
from mkobi.models.layout import LayoutUpdate
from mkobi.services.auth_service import AuthService
from mkobi.services.dashboard_service import DashboardService
from mkobi.services.filter_service import FilterService
from mkobi.services.graph_service import GraphService
from mkobi.services.layout_service import LayoutService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.services.processing_config_service import ProcessingConfigService
from mkobi.services.processing_log_service import ProcessingLogService
from mkobi.utils.exceptions import AppException, PermissionDeniedException

# ========== AuthService Integration Tests ==========


@pytest.mark.asyncio
class TestAuthServiceIntegration:
    """Integration tests for AuthService with real database."""

    @pytest.fixture
    def auth_service(self):
        """Create AuthService with real repositories."""
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        user_repo = UserRepository()
        reg_request_repo = RegistrationRequestRepository()
        return AuthService(user_repo, reg_request_repo)

    async def test_register_user_with_db(self, auth_service, async_db_session):
        """Test user registration with real database."""
        unique_email = f"new_user_{uuid4().hex[:8]}@example.com"
        result = await auth_service.register_user(
            email=unique_email,
            password="TestPass123!",
            role="viewer",
            db=async_db_session,
        )
        assert result is not None
        assert result.email == unique_email
        assert result.role == UserRole.VIEWER

    async def test_register_user_invalid_email_raises(
        self, auth_service, async_db_session
    ):
        """Test registration with invalid email raises ValueError."""
        with pytest.raises(ValueError, match="Invalid email format"):
            await auth_service.register_user(
                email="invalid-email",
                password="TestPass123!",
                role="viewer",
                db=async_db_session,
            )

    async def test_register_user_duplicate_email_raises(
        self, auth_service, async_db_session
    ):
        """Test registration with duplicate email raises ValueError."""
        unique_email = f"dup_user_{uuid4().hex[:8]}@example.com"
        # First registration
        await auth_service.register_user(
            email=unique_email,
            password="TestPass123!",
            role="viewer",
            db=async_db_session,
        )
        # Duplicate should raise
        with pytest.raises(ValueError, match="already exists"):
            await auth_service.register_user(
                email=unique_email,
                password="TestPass456!",
                role="admin",
                db=async_db_session,
            )

    async def test_login_user_with_db(self, auth_service, async_db_session):
        """Test login with real database."""
        unique_email = f"login_user_{uuid4().hex[:8]}@example.com"
        password = "TestPass123!"
        # Register user first
        await auth_service.register_user(
            email=unique_email,
            password=password,
            role="viewer",
            db=async_db_session,
        )
        # Login
        result = await auth_service.login_user(
            email=unique_email,
            password=password,
            db=async_db_session,
        )
        assert result is not None
        assert "access_token" in result
        assert result["token_type"] == "bearer"

    async def test_login_user_wrong_password(self, auth_service, async_db_session):
        """Test login with wrong password returns None."""
        unique_email = f"wrong_pass_{uuid4().hex[:8]}@example.com"
        await auth_service.register_user(
            email=unique_email,
            password="CorrectPass123",
            role="viewer",
            db=async_db_session,
        )
        result = await auth_service.login_user(
            email=unique_email,
            password="WrongPass456",
            db=async_db_session,
        )
        assert result is None

    async def test_get_user_by_id_with_db(self, auth_service, async_db_session):
        """Test getting user by ID."""
        unique_email = f"get_by_id_{uuid4().hex[:8]}@example.com"
        user = await auth_service.register_user(
            email=unique_email,
            password="TestPass123!",
            role="viewer",
            db=async_db_session,
        )
        result = await auth_service.get_user_by_id(user.id, db=async_db_session)
        assert result is not None
        assert result.id == user.id
        assert result.email == unique_email


# ========== DashboardService Integration Tests ==========


@pytest.mark.asyncio
class TestDashboardServiceIntegration:
    """Integration tests for DashboardService with real database."""

    @pytest.fixture
    def dashboard_service(self):
        """Create DashboardService with real repositories."""
        dashboard_repo = DashboardRepository()
        access_repo = AccessRepository()
        return DashboardService(dashboard_repo, access_repo)

    @pytest.fixture
    async def owner_id(self, async_db_session):
        """Create and return a valid owner user ID."""
        from mkobi.core.security import hash_password

        unique_email = f"owner_{uuid4().hex[:8]}@example.com"
        user = await UserRepository().create(
            db=async_db_session,
            email=unique_email,
            password_hash=hash_password("TestPass123!"),
            role="admin",
        )
        await async_db_session.commit()
        return user.id

    @pytest.fixture
    async def dashboard(self, dashboard_service, async_db_session, owner_id):
        """Create and return a dashboard for testing."""
        unique_name = f"Test Dashboard {uuid4().hex[:8]}"
        result = await dashboard_service.create_dashboard(
            name=unique_name,
            config={"graph_types": ["bar", "line"]},
            owner_id=owner_id,
            db=async_db_session,
        )
        return result

    async def test_create_dashboard_with_db(
        self, dashboard_service, async_db_session, owner_id
    ):
        """Test dashboard creation with real database."""
        result = await dashboard_service.create_dashboard(
            name="New Dashboard",
            config={"graph_types": ["bar"]},
            owner_id=owner_id,
            description="Test description",
            db=async_db_session,
        )
        assert result is not None
        assert result.name == "New Dashboard"
        assert result.description == "Test description"

    async def test_get_dashboard_with_db(
        self, dashboard_service, async_db_session, dashboard, owner_id
    ):
        """Test getting dashboard by ID."""
        result = await dashboard_service.get_dashboard(
            dashboard_id=dashboard.id,
            user_id=owner_id,
            user_role=UserRole.ADMIN,
            db=async_db_session,
        )
        assert result is not None
        assert result.id == dashboard.id
        # dashboard name now uses unique suffix
        assert result.name.startswith("Test Dashboard")

    async def test_list_dashboards_with_db(
        self, dashboard_service, async_db_session, owner_id
    ):
        """Test listing dashboards."""
        # Create multiple dashboards
        await dashboard_service.create_dashboard(
            name="Dashboard 1",
            config={"graph_types": ["bar"]},
            owner_id=owner_id,
            db=async_db_session,
        )
        await dashboard_service.create_dashboard(
            name="Dashboard 2",
            config={"graph_types": ["line"]},
            owner_id=owner_id,
            db=async_db_session,
        )
        results = await dashboard_service.get_user_dashboards(
            user_id=owner_id,
            user_role=UserRole.ADMIN,
            db=async_db_session,
        )
        assert len(results) >= 2

    async def test_update_dashboard_with_db(
        self, dashboard_service, async_db_session, dashboard, owner_id
    ):
        """Test updating dashboard."""
        unique_name = f"Updated Dashboard {uuid4().hex[:8]}"
        result = await dashboard_service.update_dashboard(
            dashboard_id=dashboard.id,
            db=async_db_session,
            subject=DashboardSubject(user_id=owner_id, role=UserRole.ADMIN),
            update_data={"name": unique_name},
        )
        assert result is not None
        assert result.name == unique_name
        assert result.permission == DashboardPermission.ADMIN

    async def test_update_signature_accepts_a_subject_not_a_permission(self) -> None:
        """The permission label is structurally impossible to supply."""
        import inspect

        params = inspect.signature(DashboardService.update_dashboard).parameters
        assert "subject" in params
        assert "permission" not in params

    async def test_repository_name_lookup_remains(self, async_db_session, dashboard):
        """``DashboardRepository.get_by_name`` stays for internal workflows."""
        found = await DashboardRepository().get_by_name(
            dashboard.name, async_db_session
        )
        assert found is not None
        assert found.id == dashboard.id

    async def test_unrestricted_name_service_read_is_gone(self, dashboard_service):
        """The service-level, unchecked name read was removed."""
        assert not hasattr(dashboard_service, "get_dashboard_by_name")

    async def test_effective_grant_is_consistent_across_surfaces(
        self, dashboard_service, async_db_session, dashboard
    ):
        """Global admin, dashboard admin, editor and viewer resolve one grant."""
        user_repo = UserRepository()
        access_repo = AccessRepository()

        async def make_user(role):
            user = await user_repo.create(
                db=async_db_session,
                email=f"grant_{uuid4().hex[:8]}@example.com",
                password_hash=hash_password("TestPass123!"),
                role=role,
            )
            await async_db_session.flush()
            return user

        global_admin = await make_user(UserRole.ADMIN)
        dashboard_admin = await make_user(UserRole.VIEWER)
        editor = await make_user(UserRole.EDITOR)
        viewer = await make_user(UserRole.VIEWER)

        for user, permission in (
            (dashboard_admin, DashboardPermission.ADMIN),
            (editor, DashboardPermission.EDIT),
            (viewer, DashboardPermission.VIEW),
        ):
            await access_repo.grant_access(
                db=async_db_session,
                user_id=user.id,
                dashboard_id=dashboard.id,
                permission=permission,
            )
        await async_db_session.flush()

        principals = (
            (global_admin, UserRole.ADMIN, DashboardPermission.ADMIN),
            (dashboard_admin, UserRole.VIEWER, DashboardPermission.ADMIN),
            (editor, UserRole.EDITOR, DashboardPermission.EDIT),
            (viewer, UserRole.VIEWER, DashboardPermission.VIEW),
        )
        for user, role, expected in principals:
            listed = await dashboard_service.get_user_dashboards(
                user_id=user.id, db=async_db_session, user_role=role
            )
            listed_row = next((row for row in listed if row.id == dashboard.id), None)
            assert listed_row is not None, f"{role} cannot see the dashboard"
            assert listed_row.permission is expected

            detail = await dashboard_service.get_dashboard(
                dashboard.id, user_id=user.id, user_role=role, db=async_db_session
            )
            assert detail is not None
            assert detail.permission is expected

            subject = DashboardSubject(user_id=user.id, role=role)
            if expected is DashboardPermission.VIEW:
                with pytest.raises(PermissionDeniedException):
                    await dashboard_service.update_dashboard(
                        dashboard.id,
                        async_db_session,
                        subject,
                        update_data={"description": "viewer refused"},
                    )
            else:
                updated = await dashboard_service.update_dashboard(
                    dashboard.id,
                    async_db_session,
                    subject,
                    update_data={"description": f"by-{expected.value}"},
                )
                assert updated is not None
                assert updated.permission is expected

    async def test_delete_dashboard_with_db(
        self, dashboard_service, async_db_session, owner_id
    ):
        """Test deleting dashboard."""
        dashboard = await dashboard_service.create_dashboard(
            name="To Delete",
            config={"graph_types": ["bar"]},
            owner_id=owner_id,
            db=async_db_session,
        )
        result = await dashboard_service.delete_dashboard(
            dashboard_id=dashboard.id,
            db=async_db_session,
        )
        assert result is True
        # Verify it's gone
        fetched = await dashboard_service.get_dashboard(
            dashboard_id=dashboard.id,
            user_id=owner_id,
            user_role=UserRole.ADMIN,
            db=async_db_session,
        )
        assert fetched is None


# ========== Layout reference race Integration Tests ==========


@pytest.mark.asyncio
class TestDashboardLayoutReferenceRace:
    """A layout that vanishes mid-bind rolls back and reports the typed 404."""

    async def _seed(self, async_session_maker):
        """Commit an administrator, a dashboard and an unbound layout."""
        async with async_session_maker() as seed:
            admin = await UserRepository().create(
                db=seed,
                email=f"race_admin_{uuid4().hex[:8]}@example.com",
                password_hash=hash_password("TestPass123!"),
                role="admin",
            )
            await seed.flush()
            layout = LayoutModel(
                name=f"race-layout-{uuid4().hex[:8]}", definition={"grid": []}
            )
            seed.add(layout)
            await seed.flush()
            dashboard = await DashboardRepository().create(
                db=seed,
                name=f"race-dashboard-{uuid4().hex[:8]}",
                created_by=admin.id,
            )
            await seed.commit()
            return admin.id, layout.id, dashboard.id

    async def _cleanup(self, async_session_maker, admin_id, layout_id, dashboard_id):
        async with async_session_maker() as cleanup:
            await cleanup.execute(delete(Dashboard).where(Dashboard.id == dashboard_id))
            await cleanup.execute(
                delete(LayoutModel).where(LayoutModel.id == layout_id)
            )
            await cleanup.execute(delete(UserModel).where(UserModel.id == admin_id))
            await cleanup.commit()

    async def _assert_destination_unbound(self, async_session_maker, dashboard_id):
        async with async_session_maker() as observer:
            row = await observer.get(Dashboard, dashboard_id)
            assert row is not None
            assert row.layout_id is None, "a rolled-back bind must not persist"

    async def test_bind_layout_fk_race_at_flush_rolls_back(
        self, async_db_session, async_session_maker, monkeypatch
    ):
        """The pre-write read succeeds, the layout is deleted before flush."""
        admin_id, layout_id, dashboard_id = await self._seed(async_session_maker)
        guard = ManagedDashboardGuard(
            actor_user_id=admin_id,
            layout_repo=LayoutRepository(),
            access_repo=AccessRepository(),
        )

        async def vanish(layout_id_arg, db):
            async with async_session_maker() as killer:
                await killer.execute(
                    delete(LayoutModel).where(LayoutModel.id == layout_id_arg)
                )
                await killer.commit()
            return []

        monkeypatch.setattr(guard.layout_repo, "get_dashboard_ids_for_layout", vanish)
        service = DashboardService(DashboardRepository(), AccessRepository(), guard)
        try:
            with pytest.raises(AppException) as refusal:
                await service.update_dashboard(
                    dashboard_id,
                    async_db_session,
                    DashboardSubject(user_id=admin_id, role=UserRole.ADMIN),
                    update_data={"layout_id": layout_id},
                )
            assert refusal.value.code is ErrorCode.LAYOUT_NOT_FOUND
            await self._assert_destination_unbound(async_session_maker, dashboard_id)
        finally:
            await self._cleanup(async_session_maker, admin_id, layout_id, dashboard_id)

    async def test_bind_layout_fk_race_at_commit_rolls_back(
        self, async_db_session, async_session_maker, monkeypatch
    ):
        """The write is deferred to commit, where the layout is already gone."""
        admin_id, layout_id, dashboard_id = await self._seed(async_session_maker)
        repo = DashboardRepository()

        async def delete_then_defer_update(id, db, **kwargs):
            row = await db.get(Dashboard, id)
            assert row is not None
            for key, value in kwargs.items():
                setattr(row, key, value)
            async with async_session_maker() as killer:
                await killer.execute(
                    delete(LayoutModel).where(LayoutModel.id == layout_id)
                )
                await killer.commit()
            return row

        monkeypatch.setattr(repo, "update", delete_then_defer_update)
        guard = ManagedDashboardGuard(
            actor_user_id=admin_id,
            layout_repo=LayoutRepository(),
            access_repo=AccessRepository(),
        )
        service = DashboardService(repo, AccessRepository(), guard)
        try:
            with pytest.raises(AppException) as refusal:
                await service.update_dashboard(
                    dashboard_id,
                    async_db_session,
                    DashboardSubject(user_id=admin_id, role=UserRole.ADMIN),
                    update_data={"layout_id": layout_id},
                )
            assert refusal.value.code is ErrorCode.LAYOUT_NOT_FOUND
            await self._assert_destination_unbound(async_session_maker, dashboard_id)
        finally:
            await self._cleanup(async_session_maker, admin_id, layout_id, dashboard_id)


class _FakeAsyncpgForeignKeyError(Exception):
    """Minimal asyncpg-shaped error carrying the PostgreSQL constraint identity."""

    def __init__(
        self,
        *,
        sqlstate: str = "23503",
        constraint_name: str | None = None,
        table_name: str | None = None,
        column_name: str | None = None,
    ) -> None:
        super().__init__("foreign key violation")
        self.sqlstate = sqlstate
        self.constraint_name = constraint_name
        self.table_name = table_name
        self.column_name = column_name


class _FakeAsyncpgAdapterError(Exception):
    """Minimal SQLAlchemy asyncpg adapter wrapper: only sqlstate/pgcode copied."""

    def __init__(self, asyncpg_error: BaseException, sqlstate: str) -> None:
        super().__init__("adapter error")
        self.pgcode = sqlstate
        self.sqlstate = sqlstate
        self.__cause__ = asyncpg_error


def _foreign_key_integrity_error(
    *,
    constraint: str | None,
    table: str | None,
    column: str | None = None,
    sqlstate: str = "23503",
    statement: str = "INSERT INTO dashboard_access (user_id, dashboard_id) VALUES (...)",
) -> IntegrityError:
    """An ``IntegrityError`` in the real adapter shape: identity on the cause."""
    asyncpg_error = _FakeAsyncpgForeignKeyError(
        sqlstate=sqlstate,
        constraint_name=constraint,
        table_name=table,
        column_name=column,
    )
    adapter_error = _FakeAsyncpgAdapterError(asyncpg_error, sqlstate)
    return IntegrityError(statement, {}, adapter_error)


class TestReferenceIntegrityClassifier:
    """Only the two referenced foreign keys become a typed missing reference.

    Each synthetic failure mirrors the real driver shape: SQLAlchemy wraps an
    asyncpg adapter error that copies only ``sqlstate``/``pgcode``, and the
    PostgreSQL constraint identity lives on the asyncpg error the adapter was
    raised from (``orig.__cause__``).
    """

    @staticmethod
    def _classify(exc: IntegrityError, *, layout: bool) -> bool:
        from mkobi.services.dashboard_service import _is_named_foreign_key_violation

        if layout:
            return _is_named_foreign_key_violation(
                exc,
                constraint="dashboards_layout_id_fkey",
                table="dashboards",
                column="layout_id",
            )
        return _is_named_foreign_key_violation(
            exc,
            constraint="dashboard_access_user_id_fkey",
            table="dashboard_access",
            column="user_id",
        )

    def test_a_vanished_dashboard_is_not_the_granted_user(self) -> None:
        """Granting to a user while the dashboard vanished is not USER_NOT_FOUND."""
        exc = _foreign_key_integrity_error(
            constraint="dashboard_access_dashboard_id_fkey",
            table="dashboard_access",
        )
        assert self._classify(exc, layout=False) is False

    def test_a_vanished_owner_is_not_the_bound_layout(self) -> None:
        """Creating with a vanished owner is not LAYOUT_NOT_FOUND."""
        exc = _foreign_key_integrity_error(
            constraint="dashboards_created_by_fkey", table="dashboards"
        )
        assert self._classify(exc, layout=True) is False

    def test_a_vanished_user_is_still_the_granted_user(self) -> None:
        """The real user reference still becomes USER_NOT_FOUND."""
        exc = _foreign_key_integrity_error(
            constraint="dashboard_access_user_id_fkey", table="dashboard_access"
        )
        assert self._classify(exc, layout=False) is True

    def test_a_vanished_layout_is_still_the_bound_layout(self) -> None:
        """The real layout reference still becomes LAYOUT_NOT_FOUND."""
        exc = _foreign_key_integrity_error(
            constraint="dashboards_layout_id_fkey", table="dashboards"
        )
        assert self._classify(exc, layout=True) is True

    def test_an_unrelated_or_non_foreign_key_failure_is_not_matched(self) -> None:
        """Any other integrity failure keeps propagating."""
        unrelated = _foreign_key_integrity_error(
            constraint="graphs_dashboard_id_fkey", table="graphs"
        )
        assert self._classify(unrelated, layout=True) is False
        assert self._classify(unrelated, layout=False) is False

        check = _foreign_key_integrity_error(
            constraint="ck_dashboards", table="dashboards", sqlstate="23514"
        )
        assert self._classify(check, layout=True) is False

    def test_a_failure_without_provable_identity_is_not_converted(self) -> None:
        """Fail-safe: a statement and its parameters alone never prove the FK."""
        exc = _foreign_key_integrity_error(
            constraint=None,
            table=None,
            statement="INSERT INTO dashboard_access (user_id, dashboard_id) VALUES (...)",
        )
        assert self._classify(exc, layout=False) is False

    def test_table_and_column_prove_the_reference_without_a_constraint_name(
        self,
    ) -> None:
        """A driver that omits the name still identifies the exact reference."""
        exc = _foreign_key_integrity_error(
            constraint=None, table="dashboard_access", column="user_id"
        )
        assert self._classify(exc, layout=False) is True

        sibling = _foreign_key_integrity_error(
            constraint=None, table="dashboard_access", column="dashboard_id"
        )
        assert self._classify(sibling, layout=False) is False


# ========== GraphService Integration Tests ==========


@pytest.mark.asyncio
class TestGraphServiceIntegration:
    """Integration tests for GraphService with real database."""

    @pytest.fixture
    def graph_service(self):
        """Create GraphService with real repository."""
        return GraphService(GraphRepository())

    @pytest.fixture
    def dashboard_service(self):
        """Create DashboardService with real repositories."""
        return DashboardService(DashboardRepository(), AccessRepository())

    @pytest.fixture
    async def dashboard_id(self, async_db_session):
        """Create and return a valid dashboard ID."""
        from mkobi.core.security import hash_password

        user_repo = UserRepository()
        unique_email = f"owner_{uuid4().hex[:8]}@example.com"
        user = await user_repo.create(
            db=async_db_session,
            email=unique_email,
            password_hash=hash_password("TestPass123!"),
            role="admin",
        )
        dashboard_repo = DashboardRepository()
        access_repo = AccessRepository()
        dashboard_service = DashboardService(dashboard_repo, access_repo)
        dashboard = await dashboard_service.create_dashboard(
            name=f"Test Dashboard {uuid4().hex[:8]}",
            config={"graph_types": ["bar"]},
            owner_id=user.id,
            db=async_db_session,
        )
        await async_db_session.commit()
        return dashboard.id

    @pytest.fixture
    async def graph(self, graph_service, async_db_session, dashboard_id):
        """Create and return a graph for testing."""
        data = GraphCreate(
            name="Test Graph",
            type="bar",
            dashboard_id=dashboard_id,
            config={},
            dimensions=["dim1"],
            metrics=["metric1"],
        )
        return await graph_service.create(data, db=async_db_session)

    async def test_create_graph_with_db(
        self, graph_service, async_db_session, dashboard_id
    ):
        """Test graph creation with real database."""
        data = GraphCreate(
            name="New Graph",
            type="bar",
            dashboard_id=dashboard_id,
            config={"title": "test config"},
            dimensions=["dim1", "dim2"],
            metrics=["metric1"],
        )
        result = await graph_service.create(data, db=async_db_session)
        assert result is not None
        assert result.name == "New Graph"
        assert result.type == GraphType.BAR

    async def test_get_graph_with_db(self, graph_service, async_db_session, graph):
        """Test getting graph by ID."""
        result = await graph_service.get(graph.id, db=async_db_session)
        assert result is not None
        assert result.id == graph.id
        assert result.name == "Test Graph"

    async def test_update_graph_with_db(self, graph_service, async_db_session, graph):
        """Test updating graph."""
        from mkobi.models.graph import GraphUpdate

        result = await graph_service.update(
            graph.id,
            GraphUpdate(
                name="Updated Graph",
                type=None,
                config=None,
                dimensions=None,
                metrics=None,
            ),
            db=async_db_session,
        )
        assert result is not None
        assert result.name == "Updated Graph"

    async def test_delete_graph_with_db(
        self, graph_service, async_db_session, dashboard_id
    ):
        """Test deleting graph."""
        data = GraphCreate(
            name="To Delete Graph",
            type="bar",
            dashboard_id=dashboard_id,
            config={},
            dimensions=["dim1"],
            metrics=["metric1"],
        )
        graph = await graph_service.create(data, db=async_db_session)
        result = await graph_service.delete(graph.id, db=async_db_session)
        assert result is True

    async def test_list_by_dashboard_with_db(
        self, graph_service, async_db_session, dashboard_id
    ):
        """Test listing graphs by dashboard."""
        # Create multiple graphs
        await graph_service.create(
            GraphCreate(
                name="Graph 1",
                type="bar",
                dashboard_id=dashboard_id,
                config={},
                dimensions=[],
                metrics=[],
            ),
            db=async_db_session,
        )
        await graph_service.create(
            GraphCreate(
                name="Graph 2",
                type="line",
                dashboard_id=dashboard_id,
                config={},
                dimensions=[],
                metrics=[],
            ),
            db=async_db_session,
        )
        results = await graph_service.list_by_dashboard(
            dashboard_id, db=async_db_session
        )
        assert len(results) == 2


# ========== FilterService Integration Tests ==========


@pytest.mark.asyncio
class TestFilterServiceIntegration:
    """Integration tests for FilterService with real database."""

    @pytest.fixture
    def filter_service(self):
        """Create FilterService with real repository."""
        return FilterService(FilterRepository())

    @pytest.fixture
    async def test_filter(self, filter_service, async_db_session, async_session_maker):
        """Create and return a filter for testing.

        ``create_filter`` now commits, so the row is durable and survives the
        ``async_db_session`` teardown rollback. Clean it up through a fresh
        session to keep later tests from colliding on the name.
        """
        created = await filter_service.create_filter(
            name="Test Filter",
            type_="select",
            config={"field": "category"},
            db=async_db_session,
        )
        yield created
        async with async_session_maker() as fresh:
            await fresh.execute(delete(FilterModel).where(FilterModel.id == created.id))
            await fresh.commit()

    async def test_create_filter_with_db(
        self, filter_service, async_db_session, async_session_maker
    ):
        """Test filter creation and its durability.

        A fresh session sees only committed rows, so the re-read below fails
        (returns None) if the service omits its commit -- the discarded-write
        guard.
        """
        unique_name = f"New Filter {uuid4().hex[:8]}"
        result = await filter_service.create_filter(
            name=unique_name,
            type_="select",
            config={"field": "status"},
            db=async_db_session,
        )
        assert result is not None
        assert result.name == unique_name

        async with async_session_maker() as fresh:
            persisted = (
                await fresh.execute(
                    select(FilterModel.id).where(FilterModel.id == result.id)
                )
            ).scalar_one_or_none()
        assert persisted == result.id

        # Committed rows survive the async_db_session teardown rollback: clean
        # up fresh.
        async with async_session_maker() as fresh:
            await fresh.execute(delete(FilterModel).where(FilterModel.id == result.id))
            await fresh.commit()

    async def test_create_filter_invalid_type(self, filter_service, async_db_session):
        """Test filter creation with invalid type raises."""
        with pytest.raises(ValueError, match="Invalid filter type"):
            await filter_service.create_filter(
                name="Bad Filter",
                type_="invalid_type",
                config={"field": "status"},
                db=async_db_session,
            )

    async def test_get_filter_with_db(
        self, filter_service, async_db_session, test_filter
    ):
        """Test getting filter by ID."""
        result = await filter_service.get_filter_by_id(
            test_filter.id, db=async_db_session
        )
        assert result is not None
        assert result.id == test_filter.id

    async def test_update_filter_with_db(
        self, filter_service, async_db_session, test_filter
    ):
        """Test updating filter."""
        unique_name = f"Updated Filter {uuid4().hex[:8]}"
        result = await filter_service.update_filter(
            test_filter.id,
            FilterUpdate(name=unique_name),
            db=async_db_session,
        )
        assert result is not None
        assert result.name.startswith("Updated Filter")

    async def test_delete_filter_with_db(self, filter_service, async_db_session):
        """Test deleting filter."""
        new_filter = await filter_service.create_filter(
            name="To Delete Filter",
            type_="select",
            config={"field": "test"},
            db=async_db_session,
        )
        result = await filter_service.delete_filter(new_filter.id, db=async_db_session)
        assert result is True


# ========== LayoutService Integration Tests ==========


@pytest.mark.asyncio
class TestLayoutServiceIntegration:
    """Integration tests for LayoutService with real database."""

    @pytest.fixture
    def layout_service(self):
        """Create LayoutService with real repository."""
        return LayoutService(LayoutRepository())

    @pytest.fixture
    async def layout(self, layout_service, async_db_session):
        """Create and return a layout for testing."""
        return await layout_service.create_layout(
            name=f"Test Layout {uuid4().hex[:8]}",
            definition={"test": "definition"},
            db=async_db_session,
        )

    async def test_create_layout_with_db(self, layout_service, async_db_session):
        """Test layout creation."""
        result = await layout_service.create_layout(
            name=f"New Layout {uuid4().hex[:8]}",
            definition={"grid": [[1, 2], [3, 4]]},
            db=async_db_session,
        )
        assert result is not None
        assert result.name.startswith("New Layout")

    async def test_create_layout_duplicate_name(self, layout_service, async_db_session):
        """Test layout creation propagates the unique-index violation.

        The service no longer pre-checks the name, so the duplicate is detected
        by the database and surfaces as an ``IntegrityError``.
        """
        unique_name = f"Duplicate Layout {uuid4().hex[:8]}"
        try:
            await layout_service.create_layout(
                name=unique_name,
                definition={"test": "def"},
                db=async_db_session,
            )
            with pytest.raises(IntegrityError) as exc_info:
                await layout_service.create_layout(
                    name=unique_name,
                    definition={"test": "def2"},
                    db=async_db_session,
                )
            # The violation is the name unique index, not some other constraint.
            assert "idx_layouts_name" in str(exc_info.value.orig)
        finally:
            # The first create committed; the fixture teardown cannot undo it.
            await async_db_session.execute(
                delete(LayoutModel).where(LayoutModel.name == unique_name)
            )
            await async_db_session.commit()

    async def test_get_layout_with_db(self, layout_service, async_db_session, layout):
        """Test getting layout by ID."""
        result = await layout_service.get_layout(layout.id, db=async_db_session)
        assert result is not None
        assert result.id == layout.id

    async def test_update_layout_with_db(
        self, layout_service, async_db_session, layout
    ):
        """Test updating layout."""
        result = await layout_service.update_layout(
            layout.id,
            LayoutUpdate(name=f"Updated Layout {uuid4().hex[:8]}"),
            db=async_db_session,
        )
        assert result is not None
        assert result.name.startswith("Updated Layout")

    async def test_delete_layout_with_db(self, layout_service, async_db_session):
        """Test deleting layout."""
        new_layout = await layout_service.create_layout(
            name=f"To Delete Layout {uuid4().hex[:8]}",
            definition={"test": "def"},
            db=async_db_session,
        )
        result = await layout_service.delete_layout(new_layout.id, db=async_db_session)
        assert result is True


# ========== ProcessingConfigService Integration Tests ==========


@pytest.mark.asyncio
class TestProcessingConfigServiceIntegration:
    """Integration tests for ProcessingConfigService with real database."""

    @pytest.fixture
    def config_service(self):
        """Create ProcessingConfigService with real repository."""
        return ProcessingConfigService(ProcessingConfigRepository())

    @pytest.fixture
    def dashboard_service(self):
        """Create DashboardService with real repositories."""
        return DashboardService(DashboardRepository(), AccessRepository())

    @pytest.fixture
    async def dashboard_id(self, async_db_session):
        """Create and return a valid dashboard ID."""
        from mkobi.core.security import hash_password

        user_repo = UserRepository()
        unique_email = f"owner_{uuid4().hex[:8]}@example.com"
        user = await user_repo.create(
            db=async_db_session,
            email=unique_email,
            password_hash=hash_password("TestPass123!"),
            role="admin",
        )
        dashboard_repo = DashboardRepository()
        access_repo = AccessRepository()
        dashboard_service = DashboardService(dashboard_repo, access_repo)
        dashboard = await dashboard_service.create_dashboard(
            name=f"Config Test Dashboard {uuid4().hex[:8]}",
            config={"graph_types": ["bar"]},
            owner_id=user.id,
            db=async_db_session,
        )
        await async_db_session.commit()
        return dashboard.id

    @pytest.fixture
    def valid_settings(self):
        """Return valid processing settings as the strict boundary model."""
        from mkobi.models.types import ProcessingSettingsModel

        return ProcessingSettingsModel(separator=",", encoding="UTF-8")

    async def test_create_config_with_db(
        self,
        config_service,
        async_db_session,
        async_session_maker,
        dashboard_id,
        valid_settings,
    ):
        """Test processing config creation and its durability.

        A fresh session sees only committed rows, so the re-read below fails
        (returns None) if the service omits its commit -- this is the
        discarded-write guard.
        """
        result = await config_service.create_processing_config(
            dashboard_id=dashboard_id,
            settings=valid_settings,
            db=async_db_session,
        )
        assert result is not None
        assert result.dashboard_id == dashboard_id

        # A discarded write must fail here: a fresh session sees only committed
        # rows, so a missing commit makes this read return None.
        async with async_session_maker() as fresh:
            persisted = (
                await fresh.execute(
                    select(ProcessingConfig.dashboard_id).where(
                        ProcessingConfig.dashboard_id == dashboard_id
                    )
                )
            ).scalar_one_or_none()
        assert persisted == dashboard_id

        # Committed rows survive the async_db_session teardown rollback: clean
        # up through a fresh session.
        async with async_session_maker() as fresh:
            await fresh.execute(
                delete(ProcessingConfig).where(
                    ProcessingConfig.dashboard_id == dashboard_id
                )
            )
            await fresh.commit()

    async def test_delete_config_is_durable(
        self,
        config_service,
        async_db_session,
        async_session_maker,
        dashboard_id,
        valid_settings,
    ):
        """A DELETE removes the row durably, visible from a fresh session."""
        await config_service.upsert(
            dashboard_id=dashboard_id, db=async_db_session, settings=valid_settings
        )
        deleted = await config_service.delete(dashboard_id, db=async_db_session)
        assert deleted is True

        async with async_session_maker() as fresh:
            still_there = (
                await fresh.execute(
                    select(ProcessingConfig.dashboard_id).where(
                        ProcessingConfig.dashboard_id == dashboard_id
                    )
                )
            ).scalar_one_or_none()
        assert still_there is None

    async def test_upsert_update_is_durable(
        self,
        config_service,
        async_db_session,
        async_session_maker,
        dashboard_id,
        valid_settings,
    ):
        """The upsert-update branch commits: a fresh session sees the new settings."""
        from mkobi.models.types import ProcessingSettingsModel

        await config_service.upsert(
            dashboard_id=dashboard_id, db=async_db_session, settings=valid_settings
        )
        updated_settings = ProcessingSettingsModel(separator=";", encoding="UTF-8")
        await config_service.upsert(
            dashboard_id=dashboard_id, db=async_db_session, settings=updated_settings
        )

        async with async_session_maker() as fresh:
            stored = (
                await fresh.execute(
                    select(ProcessingConfig.settings).where(
                        ProcessingConfig.dashboard_id == dashboard_id
                    )
                )
            ).scalar_one_or_none()
        assert stored is not None
        assert stored["separator"] == ";"

        # Clean up the committed row through a fresh session.
        async with async_session_maker() as fresh:
            await fresh.execute(
                delete(ProcessingConfig).where(
                    ProcessingConfig.dashboard_id == dashboard_id
                )
            )
            await fresh.commit()

    async def test_create_config_invalid_settings(
        self, config_service, async_db_session, dashboard_id
    ):
        """Test config creation with empty settings raises."""
        from mkobi.models.types import ProcessingSettingsModel

        # An empty model should raise ValueError at the service boundary.
        with pytest.raises(ValueError, match="Settings cannot be empty"):
            await config_service.create_processing_config(
                dashboard_id=dashboard_id,
                settings=ProcessingSettingsModel(),
                db=async_db_session,
            )

    async def test_create_config_non_model_settings(
        self, config_service, async_db_session, dashboard_id
    ):
        """Test config creation with a non-model settings value raises."""
        with pytest.raises(
            ValueError, match="Settings must be a ProcessingSettingsModel"
        ):
            await config_service.create_processing_config(
                dashboard_id=dashboard_id,
                settings="not a model",  # type: ignore[arg-type]
                db=async_db_session,
            )

    async def test_create_config_invalid_separator_type(
        self, async_db_session, dashboard_id
    ):
        """A non-string separator is rejected by the boundary model."""
        from pydantic import ValidationError

        from mkobi.models.types import ProcessingSettingsModel

        with pytest.raises(ValidationError):
            ProcessingSettingsModel.model_validate({"separator": 123})

    async def test_create_config_invalid_decimal_separator_type(
        self, async_db_session, dashboard_id
    ):
        """A non-string decimal_separator is rejected by the boundary model."""
        from pydantic import ValidationError

        from mkobi.models.types import ProcessingSettingsModel

        with pytest.raises(ValidationError):
            ProcessingSettingsModel.model_validate({"decimal_separator": ["comma"]})

    async def test_create_config_invalid_column_types_type(
        self, async_db_session, dashboard_id
    ):
        """A non-dict column_types is rejected by the boundary model."""
        from pydantic import ValidationError

        from mkobi.models.types import ProcessingSettingsModel

        with pytest.raises(ValidationError):
            ProcessingSettingsModel.model_validate({"column_types": "not_a_dict"})

    async def test_create_config_invalid_date_format_type(
        self, async_db_session, dashboard_id
    ):
        """A non-string date_format is rejected by the boundary model."""
        from pydantic import ValidationError

        from mkobi.models.types import ProcessingSettingsModel

        with pytest.raises(ValidationError):
            ProcessingSettingsModel.model_validate({"date_format": 2024})

    async def test_create_config_valid_type_settings(
        self, config_service, async_db_session, async_session_maker, dashboard_id
    ):
        """Test config creation with valid typed settings passes validation."""
        from mkobi.models.types import ProcessingSettingsModel

        valid_settings = ProcessingSettingsModel(
            separator=",",
            decimal_separator=".",
            column_types={"col1": "str", "col2": "int"},
            date_format="%Y-%m-%d",
        )
        result = await config_service.create_processing_config(
            dashboard_id=dashboard_id,
            settings=valid_settings,
            db=async_db_session,
        )
        assert result is not None
        assert result.dashboard_id == dashboard_id

        # The create committed; clean up through a fresh session.
        async with async_session_maker() as fresh:
            await fresh.execute(
                delete(ProcessingConfig).where(
                    ProcessingConfig.dashboard_id == dashboard_id
                )
            )
            await fresh.commit()

    async def test_create_config_missing_fields_no_type_validation(
        self, config_service, async_db_session, async_session_maker, dashboard_id
    ):
        """Test that missing optional fields are not type-validated (pass validation)."""
        from mkobi.models.types import ProcessingSettingsModel

        result = await config_service.create_processing_config(
            dashboard_id=dashboard_id,
            settings=ProcessingSettingsModel(encoding="UTF-8"),
            db=async_db_session,
        )
        assert result is not None

        # The create committed; clean up through a fresh session.
        async with async_session_maker() as fresh:
            await fresh.execute(
                delete(ProcessingConfig).where(
                    ProcessingConfig.dashboard_id == dashboard_id
                )
            )
            await fresh.commit()

    async def test_get_config_with_db(
        self,
        config_service,
        async_db_session,
        async_session_maker,
        dashboard_id,
        valid_settings,
    ):
        """Test getting config by dashboard ID."""
        await config_service.create_processing_config(
            dashboard_id=dashboard_id,
            settings=valid_settings,
            db=async_db_session,
        )
        result = await config_service.get_processing_config_by_dashboard(
            dashboard_id, db=async_db_session
        )
        assert result is not None
        assert result.dashboard_id == dashboard_id
        # Delete the committed row through a fresh session.
        async with async_session_maker() as fresh:
            await fresh.execute(
                delete(ProcessingConfig).where(
                    ProcessingConfig.dashboard_id == dashboard_id
                )
            )
            await fresh.commit()

    async def test_update_config_with_db(
        self,
        config_service,
        async_db_session,
        async_session_maker,
        dashboard_id,
        valid_settings,
    ):
        """Test updating processing config."""
        from mkobi.models.types import ProcessingSettingsModel

        await config_service.create_processing_config(
            dashboard_id=dashboard_id,
            settings=valid_settings,
            db=async_db_session,
        )
        updated_settings = ProcessingSettingsModel(separator=";", encoding="UTF-8")
        result = await config_service.update_processing_config(
            dashboard_id=dashboard_id,
            settings=updated_settings,
            db=async_db_session,
        )
        assert result is not None
        # Both writes committed; clean up through a fresh session.
        async with async_session_maker() as fresh:
            await fresh.execute(
                delete(ProcessingConfig).where(
                    ProcessingConfig.dashboard_id == dashboard_id
                )
            )
            await fresh.commit()

    async def test_delete_config_with_db(
        self,
        config_service,
        async_db_session,
        async_session_maker,
        dashboard_id,
        valid_settings,
    ):
        """Test deleting processing config."""
        await config_service.create_processing_config(
            dashboard_id=dashboard_id,
            settings=valid_settings,
            db=async_db_session,
        )
        result = await config_service.delete_processing_config(
            dashboard_id, db=async_db_session
        )
        assert result is True

        # The delete committed; a fresh session must not see the row.
        async with async_session_maker() as fresh:
            gone = (
                await fresh.execute(
                    select(ProcessingConfig.dashboard_id).where(
                        ProcessingConfig.dashboard_id == dashboard_id
                    )
                )
            ).scalar_one_or_none()
        assert gone is None


# ========== ProcessingLogService Integration Tests ==========


@pytest.mark.asyncio
class TestProcessingLogServiceIntegration:
    """Integration tests for ProcessingLogService with real database."""

    @pytest.fixture
    def log_service(self):
        """Create ProcessingLogService with real repository."""
        return ProcessingLogService(ProcessingLogRepository())

    @pytest.fixture
    def dashboard_service(self):
        """Create DashboardService with real repositories."""
        dashboard_repo = DashboardRepository()
        access_repo = AccessRepository()
        return DashboardService(dashboard_repo, access_repo)

    @pytest.fixture
    async def owner_id(self, async_db_session):
        """Create and return a valid owner user ID."""
        unique_email = f"owner_{uuid4().hex[:8]}@example.com"
        user = await UserRepository().create(
            db=async_db_session,
            email=unique_email,
            password_hash=hash_password("TestPass123!"),
            role="admin",
        )
        await async_db_session.commit()
        return user.id

    @pytest.fixture
    async def dashboard_id(self, dashboard_service, async_db_session, owner_id):
        """Create and return a valid dashboard ID."""
        unique_name = f"Test Dashboard {uuid4().hex[:8]}"
        dashboard = await dashboard_service.create_dashboard(
            name=unique_name,
            config={"graph_types": ["bar"]},
            owner_id=owner_id,
            db=async_db_session,
        )
        return dashboard.id

    async def test_create_log_with_db(
        self, log_service, async_db_session, dashboard_id
    ):
        """Test processing log creation."""
        result = await log_service.create_processing_log(
            dashboard_id=dashboard_id,
            status="started",
            message="Processing started",
            db=async_db_session,
        )
        assert result is not None
        assert result.status.value == "started"

    async def test_get_log_with_db(self, log_service, async_db_session, dashboard_id):
        """Test getting processing log."""
        await log_service.create_processing_log(
            dashboard_id=dashboard_id,
            status="started",
            message="Test log",
            db=async_db_session,
        )
        result = await log_service.get_processing_logs_by_dashboard(
            dashboard_id, db=async_db_session
        )
        assert len(result) == 1
        assert result[0].dashboard_id == dashboard_id

    async def test_update_log_status_with_db(
        self, log_service, async_db_session, dashboard_id
    ):
        """Test updating log status."""
        log = await log_service.create_processing_log(
            dashboard_id=dashboard_id,
            status="started",
            message="Starting",
            db=async_db_session,
        )
        # Follow proper state transitions: started -> uploaded -> processing -> completed
        await log_service.update_processing_log(
            log_id=log.id,
            status="uploaded",
            message="File uploaded",
            finished_at=None,
            db=async_db_session,
        )
        await log_service.update_processing_log(
            log_id=log.id,
            status="processing",
            message="Processing",
            finished_at=None,
            db=async_db_session,
        )
        result = await log_service.update_processing_log(
            log_id=log.id,
            status="completed",
            message="Completed",
            finished_at=None,
            db=async_db_session,
        )
        assert result is not None
        assert result.status.value == "completed"


# ========== DataService Integration Tests ==========


@pytest.mark.asyncio
class TestDataServiceIntegration:
    """Integration tests for DataService with real database."""

    @pytest.fixture
    def data_service(self):
        """Create DataService with real repositories."""
        from mkobi.services.data_service import DataService

        return DataService(
            agg_repo=AggregatedDataRepository(),
            log_repo=ProcessingLogRepository(),
            graph_repo=GraphRepository(),
        )

    async def test_get_processing_status_missing_task(
        self, data_service, async_db_session
    ):
        """Test getting processing status for non-existent task."""
        with pytest.raises(ValueError, match="not found"):
            await data_service.get_processing_status(
                task_id=uuid4(),
                user_id=uuid4(),
                db=async_db_session,
            )

    async def test_get_aggregated_data_empty(self, data_service, async_db_session):
        """Test getting aggregated data for non-existent graph."""
        result = await data_service.get_aggregated_data(
            dashboard_id=uuid4(),
            graph_id=uuid4(),
            db=async_db_session,
        )
        assert result == []

    async def test_get_available_metrics_empty(self, data_service, async_db_session):
        """Test getting available metrics for non-existent dashboard."""
        result = await data_service.get_available_metrics(
            dashboard_id=uuid4(),
            db=async_db_session,
        )
        assert result == []

    async def test_get_available_dimensions_empty(self, data_service, async_db_session):
        """Test getting available dimensions for non-existent dashboard."""
        result = await data_service.get_available_dimensions(
            dashboard_id=uuid4(),
            db=async_db_session,
        )
        assert result == []


# ========== Registration Approval Flow Integration Tests ==========


@pytest.mark.asyncio
class TestRegistrationApprovalFlow:
    """Integration tests for registration approval flow via admin API."""

    @pytest.fixture
    async def registration_request_repo(self):
        """Create registration request repository."""
        from mkobi.db.repositories.registration_request_repo import (
            RegistrationRequestRepository,
        )

        return RegistrationRequestRepository()

    async def test_approve_registration_creates_user_with_temp_password(
        self,
        async_client,
        auth_headers,
        async_db_session,
        registration_request_repo,
    ):
        """Verify approving registration creates user with temp password."""
        unique_email = f"approve_{uuid4().hex[:8]}@example.com"

        # Create registration request via public endpoint
        create_response = await async_client.post(
            "/auth/register-request",
            json={"email": unique_email},
        )
        assert create_response.status_code == 201

        # Get the request from DB to get its ID
        requests = await registration_request_repo.get_all(async_db_session)
        req = next((r for r in requests if r.email == unique_email), None)
        assert req is not None, "Registration request should be created"

        # Approve via admin endpoint
        approve_response = await async_client.post(
            f"/admin/registration-requests/{req.id}/approve",
            headers=auth_headers,
        )
        assert approve_response.status_code == 200

        # Verify response contains retrieval_token (not temp_password)
        data = approve_response.json()
        assert "retrieval_token" in data
        assert "user_id" in data
        assert "temp_password" not in data
        assert data["message"] == "Registration request approved"

        # Verify user exists in DB
        user = await UserRepository().get_by_email(unique_email, db=async_db_session)
        assert user is not None, "User should be created after approval"

        # Verify user has viewer role (default for approved registrations)
        assert user.role == UserRole.VIEWER

    async def test_reject_registration_does_not_create_user(
        self,
        async_client,
        auth_headers,
        async_db_session,
        registration_request_repo,
    ):
        """Verify rejecting registration does not create a user."""
        unique_email = f"reject_{uuid4().hex[:8]}@example.com"

        # Create registration request via public endpoint
        create_response = await async_client.post(
            "/auth/register-request",
            json={"email": unique_email},
        )
        assert create_response.status_code == 201

        # Get the request from DB to get its ID
        requests = await registration_request_repo.get_all(async_db_session)
        req = next((r for r in requests if r.email == unique_email), None)
        assert req is not None, "Registration request should be created"

        # Reject via admin endpoint
        reject_response = await async_client.post(
            f"/admin/registration-requests/{req.id}/reject",
            headers=auth_headers,
        )
        assert reject_response.status_code == 200

        # Verify response
        data = reject_response.json()
        assert data["message"] == "Registration request rejected"

        # Verify user does NOT exist in DB
        user = await UserRepository().get_by_email(unique_email, db=async_db_session)
        assert user is None, "User should NOT be created after rejection"

    async def test_approved_user_can_login_with_temp_password(
        self,
        async_client,
        auth_headers,
        async_db_session,
        registration_request_repo,
    ):
        """Verify user can login with temp password after approval."""
        from mkobi.main import app

        unique_email = f"logintemp_{uuid4().hex[:8]}@example.com"

        # Create registration request via public endpoint
        create_response = await async_client.post(
            "/auth/register-request",
            json={"email": unique_email},
        )
        assert create_response.status_code == 201

        # Get the request from DB to get its ID
        requests = await registration_request_repo.get_all(async_db_session)
        req = next((r for r in requests if r.email == unique_email), None)
        assert req is not None, "Registration request should be created"

        # Approve via admin endpoint - get retrieval_token
        approve_response = await async_client.post(
            f"/admin/registration-requests/{req.id}/approve",
            headers=auth_headers,
        )
        assert approve_response.status_code == 200

        retrieval_token = approve_response.json()["retrieval_token"]

        # Claim the temporary password through the same store the endpoints
        # used. The plaintext lives in the issuer's memory behind an opaque
        # Redis locator, so a fresh store cannot read it.
        store = app.state.temp_password_store
        temp_password = await store.retrieve(retrieval_token)
        assert temp_password is not None, "Temp password should be claimable once"

        # Login with the temp password
        login_response = await async_client.post(
            "/auth/login",
            json={
                "email": unique_email,
                "password": temp_password,
            },
        )
        assert login_response.status_code == 200

        # Verify successful login returns tokens
        login_data = login_response.json()
        assert "access_token" in login_data
        assert login_data["token_type"] == "bearer"
        assert "user" in login_data
        assert login_data["user"]["email"] == unique_email
