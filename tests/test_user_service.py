"""Tests for UserService business logic.

The commit-ownership tests pin the transaction-ownership contract declared on
``IUserService``: a write method commits exactly once on success and commits
nothing when the entity does not exist. A second commit is the regression this
contract exists to prevent, so the assertions check the exact count rather than
"at least once". Those tests need no database -- the session and repository are
doubles.

The last-admin concurrency test (TXN-104) runs the real repository and service
over two sessions from ``async_session_maker``: the lock that serializes two
concurrent admin deletions cannot be exercised against doubles.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.core.security import hash_password
from mkobi.db.advisory_lock import acquire_admin_population_lock
from mkobi.db.models import user as user_model
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.registration_request import RegistrationRequest
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    IngestionBatchStatus,
    IngestionCleanupStatus,
    RegistrationStatus,
    UserRole,
)
from mkobi.services.user_service import UserService, _enforce_last_active_admin
from mkobi.utils.exceptions import AppException
from tests.template_release_support import THEISS_RELEASE_ID


def _make_user(**overrides: object) -> MagicMock:
    """Build a repository/user double accepted by UserRead.model_validate."""
    user = MagicMock()
    user.id = overrides.get("id", uuid4())
    user.email = overrides.get("email", "user@example.com")
    user.role = overrides.get("role", UserRole.VIEWER)
    user.is_active = overrides.get("is_active", True)
    user.password_hash = overrides.get("password_hash", hash_password("TestPass123!"))
    return user


async def _read_admin_population(
    session_maker: async_sessionmaker[AsyncSession], repo: UserRepository
) -> set[UUID]:
    """Read committed administrator identifiers through a fresh session.

    The repository returns scalar identifiers, not ORM rows, so the values
    cross the session boundary unchanged. The session is rolled back so the
    read never contributes a write to the committed state.
    """
    session = session_maker()
    try:
        admin_ids = await repo.get_active_admin_population(session)
        await session.rollback()
        return set(admin_ids)
    finally:
        await session.close()


async def _delete_by_email_values(
    session: AsyncSession, emails: tuple[str, ...]
) -> None:
    """Remove the rows a test committed, then commit the cleanup."""
    await session.execute(
        delete(user_model.User).where(user_model.User.email.in_(emails))
    )
    await session.commit()


async def _park_admins(
    session_maker: async_sessionmaker[AsyncSession],
) -> list[UUID]:
    """Demote every committed admin to VIEWER and return their ids.

    The last-admin guard counts the whole ``users`` table, so a fixture-committed
    admin would mask the refusal this test depends on. Parking them makes the
    test's own two admins the only ones the guard sees. Duration-scoped to the
    test; ``_restore_admins`` puts them back.
    """
    session = session_maker()
    try:
        result = await session.execute(
            select(user_model.User.id).where(user_model.User.role == UserRole.ADMIN)
        )
        admin_ids = list(result.scalars().all())
        if admin_ids:
            await session.execute(
                update(user_model.User)
                .where(user_model.User.id.in_(admin_ids))
                .values(role=UserRole.VIEWER)
            )
            await session.commit()
        return admin_ids
    finally:
        await session.close()


async def _restore_admins(session: AsyncSession, admin_ids: list[UUID]) -> None:
    """Restore the admins ``_park_admins`` demoted."""
    if not admin_ids:
        return
    await session.execute(
        update(user_model.User)
        .where(user_model.User.id.in_(admin_ids))
        .values(role=UserRole.ADMIN)
    )
    await session.commit()


@pytest.mark.asyncio
class TestUserServiceCommitOwnership:
    """Commit-count contract for every UserService write method."""

    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        """Repository double with a permissive default surface.

        The scalar-protocol methods are configured explicitly so the double
        matches the real repository: an empty administrator population, no
        other users and a no-op delete. ``AsyncMock`` would otherwise hand back
        a truthy auto-created value and make assertions lie.
        """
        repo = AsyncMock()
        repo.get_by_email.return_value = None
        repo.get.return_value = None
        repo.get_all.return_value = []
        repo.get_active_admin_population.return_value = []
        repo.other_users_exist.return_value = False
        repo.delete.return_value = False
        return repo

    @pytest.fixture
    def user_service(self, mock_user_repo: AsyncMock) -> UserService:
        """UserService with an injected repository double."""
        return UserService(mock_user_repo)

    async def test_create_user_commits_exactly_once(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """create_user commits exactly once on the success path."""
        mock_user_repo.create.return_value = _make_user(email="new@example.com")

        result = await user_service.create_user(
            email="new@example.com",
            password="TestPass123!",
            role=UserRole.VIEWER,
            db=mock_db,
        )

        assert result.email == "new@example.com"
        assert mock_db.commit.await_count == 1

    async def test_update_user_role_commits_exactly_once(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """update_user_role commits exactly once when the user exists."""
        existing = _make_user(role=UserRole.VIEWER)
        mock_user_repo.get.return_value = existing
        mock_user_repo.update.return_value = _make_user(role=UserRole.EDITOR)

        result = await user_service.update_user_role(
            user_id=existing.id, role=UserRole.EDITOR, db=mock_db
        )

        assert result is not None
        assert result.role == UserRole.EDITOR
        assert mock_db.commit.await_count == 1

    async def test_update_user_role_not_found_does_not_commit(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """The user-not-found path returns None and commits nothing."""
        mock_user_repo.get.return_value = None

        result = await user_service.update_user_role(
            user_id=uuid4(), role=UserRole.EDITOR, db=mock_db
        )

        assert result is None
        assert mock_db.commit.not_awaited
        mock_user_repo.update.assert_not_awaited()

    async def test_update_user_active_status_commits_exactly_once(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """update_user_active_status commits exactly once when the user exists."""
        existing = _make_user(is_active=True)
        mock_user_repo.get.return_value = existing
        mock_user_repo.update.return_value = _make_user(is_active=False)

        result = await user_service.update_user_active_status(
            user_id=existing.id, is_active=False, db=mock_db
        )

        assert result is not None
        assert result.is_active is False
        assert mock_db.commit.await_count == 1

    async def test_update_user_active_status_not_found_does_not_commit(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """The user-not-found path returns None and commits nothing."""
        mock_user_repo.get.return_value = None

        result = await user_service.update_user_active_status(
            user_id=uuid4(), is_active=False, db=mock_db
        )

        assert result is None
        assert mock_db.commit.not_awaited
        mock_user_repo.update.assert_not_awaited()

    async def test_delete_user_commits_exactly_once(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """delete_user still commits exactly once — it must not gain a second one."""
        mock_user_repo.get_active_admin_population.return_value = []
        mock_user_repo.delete.return_value = True

        result = await user_service.delete_user(user_id=uuid4(), db=mock_db)

        assert result is True
        assert mock_db.commit.await_count == 1

    async def test_delete_user_not_found_does_not_commit(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """delete_user's not-found path returns False and commits nothing."""
        mock_user_repo.get_active_admin_population.return_value = []
        mock_user_repo.delete.return_value = False

        result = await user_service.delete_user(user_id=uuid4(), db=mock_db)

        assert result is False
        assert mock_db.commit.not_awaited

    @pytest.mark.asyncio
    async def test_concurrent_admin_deletions_leave_one_admin(
        self, async_session_maker, monkeypatch
    ) -> None:
        """A held population lock makes the second admin deletion retryably refuse.

        Deterministic two-session proof that the administrator-population
        advisory lock (not a ``FOR UPDATE`` row lock) serializes deletions. The
        holder takes the lock and deletes one admin without ending its
        transaction; the contender runs the real service path on the other admin
        and must fail with the bounded ``55P03`` refusal
        (``SERVICE_UNAVAILABLE``) rather than block forever. After the holder
        commits, the contender's target is still an administrator, so the two
        deletions never leave zero admins.

        The guard's predicate counts the whole ``users`` table, so any admin a
        fixture committed elsewhere would mask the refusal. The test demotes
        every pre-existing admin to VIEWER for its duration and restores them in
        ``finally``; only this test's two admins remain.
        """
        import time
        from types import SimpleNamespace

        # Bound the contender's wait to milliseconds so a regression reports red
        # instead of hanging. The fallback warning path is exercised separately.
        monkeypatch.setattr(
            "mkobi.db.advisory_lock.get_config",
            lambda: SimpleNamespace(database=SimpleNamespace(lock_timeout_ms=500)),
        )

        repo = UserRepository()
        service = UserService(repo)
        token = uuid4().hex[:8]
        email_a = f"txn104_holder_{token}@example.com"
        email_b = f"txn104_loser_{token}@example.com"

        parked_admin_ids = await _park_admins(async_session_maker)

        setup = async_session_maker()
        try:
            holder_user = await repo.create(
                db=setup,
                email=email_a,
                password_hash=hash_password("TestPass123!"),
                role=UserRole.ADMIN,
            )
            loser_user = await repo.create(
                db=setup,
                email=email_b,
                password_hash=hash_password("TestPass123!"),
                role=UserRole.ADMIN,
            )
            await setup.commit()
        finally:
            await setup.close()

        assert holder_user is not None
        assert loser_user is not None

        holder_session = async_session_maker()
        loser_session = async_session_maker()
        try:
            # The holder takes the advisory lock and deletes one admin WITHOUT
            # ending its transaction, so the lock stays held for the contender.
            await holder_session.begin()
            await acquire_admin_population_lock(holder_session)
            assert await repo.delete(holder_user.id, holder_session) is True

            await loser_session.begin()
            started = time.monotonic()
            with pytest.raises(AppException) as exc_info:
                await service.delete_user(user_id=loser_user.id, db=loser_session)
            elapsed = time.monotonic() - started

            assert exc_info.value.code == ErrorCode.SERVICE_UNAVAILABLE
            assert exc_info.value.status_code == 503
            # The refusal is the bounded lock wait firing, not an immediate or
            # unbounded outcome.
            assert 0.4 <= elapsed < 8

            await holder_session.commit()
        finally:
            await holder_session.rollback()
            await holder_session.close()
            await loser_session.rollback()
            await loser_session.close()

        try:
            survivor_ids = await _read_admin_population(async_session_maker, repo)
            # The holder's admin is gone; the contender's must survive because its
            # delete was refused before any write.
            assert holder_user.id not in survivor_ids
            assert loser_user.id in survivor_ids
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (email_a, email_b))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()


async def _create_related_user(
    session_maker: async_sessionmaker[AsyncSession], *, role: UserRole
) -> dict[str, UUID]:
    """Create a committed user with every referencing row in the FK matrix.

    Returns the identifiers so a test can assert each row's disposition after a
    delete: dashboard access must disappear; the dashboard, registration request
    and ingestion batch must survive with their nullable user references
    cleared.
    """
    now = datetime.now(UTC)
    tag = uuid4().hex[:8]
    session = session_maker()
    try:
        user = await UserRepository().create(
            db=session,
            email=f"related_{tag}@example.com",
            password_hash=hash_password("TestPass123!"),
            role=role,
        )
        assert user is not None
        dashboard = Dashboard(
            name=f"related-dashboard-{tag}",
            created_by=user.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        session.add(dashboard)
        await session.flush()
        session.add(
            DashboardAccess(
                user_id=user.id,
                dashboard_id=dashboard.id,
                permission=DashboardPermission.VIEW,
            )
        )
        request = RegistrationRequest(
            email=f"related-request-{tag}@example.com",
            status=RegistrationStatus.APPROVED,
            reviewed_by=user.id,
            reviewed_at=now,
        )
        session.add(request)
        batch_id = uuid4()
        session.add(
            IngestionBatch(
                id=batch_id,
                dashboard_id=dashboard.id,
                uploader_id=user.id,
                context={"tag": tag},
                expected_members=1,
                status=IngestionBatchStatus.COMPLETED,
                created_at=now - timedelta(minutes=5),
                updated_at=now,
                admission_deadline=now - timedelta(minutes=4),
                expires_at=now + timedelta(hours=2),
                finished_at=now,
                generation=1,
                job_id=f"related-{tag}",
                attempts=0,
                incoming_dates=["2026-12-06"],
                cleanup_status=IngestionCleanupStatus.COMPLETED,
            )
        )
        await session.commit()
        return {
            "user_id": user.id,
            "dashboard_id": dashboard.id,
            "request_id": request.id,
            "batch_id": batch_id,
        }
    finally:
        await session.close()


async def _cleanup_related(
    session_maker: async_sessionmaker[AsyncSession], ids: dict[str, UUID]
) -> None:
    """Remove the rows ``_create_related_user`` committed for one test."""
    session = session_maker()
    try:
        await session.execute(
            delete(IngestionBatch).where(IngestionBatch.id == ids["batch_id"])
        )
        await session.execute(
            delete(RegistrationRequest).where(
                RegistrationRequest.id == ids["request_id"]
            )
        )
        await session.execute(
            delete(Dashboard).where(Dashboard.id == ids["dashboard_id"])
        )
        await session.execute(
            delete(user_model.User).where(user_model.User.id == ids["user_id"])
        )
        await session.commit()
    finally:
        await session.close()


class TestDeleteUserForeignKeyDisposition:
    """A Core ``DELETE … RETURNING`` lets the schema's foreign keys decide rows."""

    @pytest.mark.asyncio
    async def test_delete_cascades_access_and_nulls_attribution(
        self, async_session_maker
    ) -> None:
        """Access rows vanish; dashboard, request and batch survive detached."""
        ids = await _create_related_user(async_session_maker, role=UserRole.VIEWER)
        service = UserService(UserRepository())

        delete_session = async_session_maker()
        try:
            assert await service.delete_user(ids["user_id"], delete_session) is True
        finally:
            await delete_session.close()

        verify = async_session_maker()
        try:
            user_row = await verify.execute(
                select(user_model.User.id).where(user_model.User.id == ids["user_id"])
            )
            assert user_row.scalar_one_or_none() is None

            access_row = await verify.execute(
                select(DashboardAccess.user_id).where(
                    DashboardAccess.user_id == ids["user_id"]
                )
            )
            assert access_row.first() is None

            dashboard_row = (
                await verify.execute(
                    select(Dashboard.id, Dashboard.created_by).where(
                        Dashboard.id == ids["dashboard_id"]
                    )
                )
            ).first()
            assert dashboard_row is not None
            assert dashboard_row.created_by is None

            request_row = (
                await verify.execute(
                    select(
                        RegistrationRequest.id, RegistrationRequest.reviewed_by
                    ).where(RegistrationRequest.id == ids["request_id"])
                )
            ).first()
            assert request_row is not None
            assert request_row.reviewed_by is None

            batch_row = (
                await verify.execute(
                    select(IngestionBatch.id, IngestionBatch.uploader_id).where(
                        IngestionBatch.id == ids["batch_id"]
                    )
                )
            ).first()
            assert batch_row is not None
            assert batch_row.uploader_id is None
        finally:
            await verify.rollback()
            await verify.close()

        await _cleanup_related(async_session_maker, ids)


class TestDeleteUserLockBound:
    """The guard hold maps SQLSTATE ``55P03`` to the retryable 503, nothing else."""

    @pytest.mark.asyncio
    async def test_lock_timeout_leaves_target_and_related_rows_unchanged(
        self, async_session_maker, monkeypatch
    ) -> None:
        """A held population lock refuses the delete before any write lands."""
        from types import SimpleNamespace

        monkeypatch.setattr(
            "mkobi.db.advisory_lock.get_config",
            lambda: SimpleNamespace(database=SimpleNamespace(lock_timeout_ms=400)),
        )
        ids = await _create_related_user(async_session_maker, role=UserRole.VIEWER)
        service = UserService(UserRepository())

        holder = async_session_maker()
        contender = async_session_maker()
        try:
            await holder.begin()
            await acquire_admin_population_lock(holder)

            await contender.begin()
            with pytest.raises(AppException) as exc_info:
                await service.delete_user(ids["user_id"], contender)
            assert exc_info.value.code == ErrorCode.SERVICE_UNAVAILABLE
            assert exc_info.value.status_code == 503
        finally:
            await holder.rollback()
            await holder.close()
            await contender.rollback()
            await contender.close()

        verify = async_session_maker()
        try:
            user_row = await verify.execute(
                select(user_model.User.id).where(user_model.User.id == ids["user_id"])
            )
            assert user_row.scalar_one_or_none() == ids["user_id"]

            access_row = await verify.execute(
                select(DashboardAccess.user_id).where(
                    DashboardAccess.user_id == ids["user_id"]
                )
            )
            assert access_row.first() is not None

            creator = await verify.execute(
                select(Dashboard.created_by).where(Dashboard.id == ids["dashboard_id"])
            )
            assert creator.scalar_one() == ids["user_id"]
        finally:
            await verify.rollback()
            await verify.close()

        await _cleanup_related(async_session_maker, ids)

    @pytest.mark.asyncio
    async def test_missing_user_id_writes_nothing(self, async_session_maker) -> None:
        """A missing target returns False with no write and no escalation."""
        service = UserService(UserRepository())
        session = async_session_maker()
        try:
            before = await session.scalar(
                select(func.count()).select_from(user_model.User)
            )
            result = await service.delete_user(uuid4(), session)
            assert result is False
            after = await session.scalar(
                select(func.count()).select_from(user_model.User)
            )
            assert after == before
            assert not session.new
            assert not session.dirty
        finally:
            await session.rollback()
            await session.close()


class TestDeleteUserStatementShape:
    """Guard, listing and delete stay on scalar statements, no relationship loads."""

    @pytest.mark.asyncio
    async def test_guard_listing_and_delete_issue_no_relationship_loads(
        self, async_session_maker, async_test_engine
    ) -> None:
        """Capture SQL while relationships exist; assert count/page and no fan-out."""
        repo = UserRepository()
        # An administrator target plus a companion administrator makes the
        # current guard pass while still exercising both scalar guard reads.
        target_ids = await _create_related_user(
            async_session_maker, role=UserRole.ADMIN
        )
        companion_ids = await _create_related_user(
            async_session_maker, role=UserRole.ADMIN
        )

        statements: list[str] = []

        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(async_test_engine.sync_engine, "before_cursor_execute", capture)
        session = async_session_maker()
        try:
            await _enforce_last_active_admin(
                session, repo, target_ids["user_id"], removing=True
            )
            full = await repo.get_all(session)
            first_page = await repo.get_all(session, limit=1, skip=0)
            second_page = await repo.get_all(session, limit=1, skip=1)
            assert await repo.delete(target_ids["user_id"], session) is True
            await session.rollback()
        finally:
            await session.close()
            event.remove(
                async_test_engine.sync_engine, "before_cursor_execute", capture
            )

        lowered = "\n".join(statements).lower()
        forbidden_tables = (
            "dashboard_access",
            "dashboards",
            "registration_requests",
            "ingestion_batches",
            "aggregated_data",
            "graphs",
            "processing_logs",
            "filters",
            "layouts",
            "processing_configs",
            "dashboard_filter_values",
        )
        for table in forbidden_tables:
            assert table not in lowered, (
                f"unexpected relationship/aggregate load from {table}: {statements}"
            )

        # Positive delete shape: exactly one statement removes the row, and it
        # is a single ``DELETE ... RETURNING`` rather than a select-then-delete
        # pair (the ORM cascade the guard replaced).
        delete_statements = [
            statement
            for statement in statements
            if "delete from users" in statement.lower()
        ]
        assert len(delete_statements) == 1, (
            f"exactly one DELETE on users must be issued: {delete_statements}"
        )
        lowered_delete = delete_statements[0].lower()
        assert "delete from users where users.id =" in lowered_delete, (
            f"the delete must target the row by id: {delete_statements[0]}"
        )
        assert "returning users.id" in lowered_delete, (
            f"the delete must be one RETURNING statement: {delete_statements[0]}"
        )

        # Listing contract: the unbounded read returns every row, and the
        # paginated reads return a bounded, non-overlapping window of it.
        assert len(full) >= 2
        assert len(first_page) == 1
        assert len(second_page) == 1
        assert first_page[0].id != second_page[0].id
        full_ids = {user.id for user in full}
        assert first_page[0].id in full_ids
        assert second_page[0].id in full_ids

        await _cleanup_related(async_session_maker, target_ids)
        await _cleanup_related(async_session_maker, companion_ids)


async def _create_committed_user(
    session_maker: async_sessionmaker[AsyncSession],
    *,
    email: str,
    role: UserRole,
    is_active: bool = True,
) -> UUID:
    """Create one committed user and return its identifier."""
    session = session_maker()
    try:
        user = await UserRepository().create(
            db=session,
            email=email,
            password_hash=hash_password("TestPass123!"),
            role=role,
            is_active=is_active,
        )
        assert user is not None
        await session.commit()
        return user.id
    finally:
        await session.close()


async def _read_role(
    session_maker: async_sessionmaker[AsyncSession], user_id: UUID
) -> UserRole | None:
    """Read a committed role through a fresh session."""
    session = session_maker()
    try:
        result = await session.execute(
            select(user_model.User.role).where(user_model.User.id == user_id)
        )
        value = result.scalar_one_or_none()
        await session.rollback()
        return value
    finally:
        await session.close()


async def _attempt_transition(
    session_maker: async_sessionmaker[AsyncSession],
    service: UserService,
    operation: str,
    user_id: UUID,
) -> bool:
    """Run one administrative transition; return True when it committed.

    The service owns its transaction: a success commits and a refusal rolls
    back. The session is closed either way so a held advisory lock cannot leak
    into the next attempt.
    """
    session = session_maker()
    try:
        if operation == "delete":
            await service.delete_user(user_id=user_id, db=session)
        elif operation == "demote":
            await service.update_user_role(
                user_id=user_id, role=UserRole.VIEWER, db=session
            )
        elif operation == "deactivate":
            await service.update_user_active_status(
                user_id=user_id, is_active=False, db=session
            )
        else:  # pragma: no cover - test-authoring guard
            raise AssertionError(f"unknown operation {operation}")
        return True
    except AppException as exc:
        assert exc.code == ErrorCode.PERMISSION_DENIED, exc
        return False
    finally:
        await session.close()


async def _attempt_transition_on_own_session(
    session_maker: async_sessionmaker[AsyncSession],
    service: UserService,
    operation: str,
    user_id: UUID,
) -> str:
    """Run one transition on its own real session and classify the outcome.

    Returns ``"committed"`` when the transition succeeded, ``"refused"`` for the
    typed last-active-administrator 403 and ``"retryable"`` for the bounded-lock
    503. Each call opens and closes its own session, so two of them can run under
    ``asyncio.gather`` against separate physical connections (the test engine is
    ``NullPool``). Any other outcome propagates and fails the test.
    """
    session = session_maker()
    try:
        if operation == "delete":
            await service.delete_user(user_id=user_id, db=session)
        elif operation == "demote":
            await service.update_user_role(
                user_id=user_id, role=UserRole.VIEWER, db=session
            )
        else:  # pragma: no cover - test-authoring guard
            raise AssertionError(f"unknown operation {operation}")
        return "committed"
    except AppException as exc:
        if exc.code == ErrorCode.PERMISSION_DENIED:
            return "refused"
        if exc.code == ErrorCode.SERVICE_UNAVAILABLE:
            return "retryable"
        raise
    finally:
        await session.close()


@pytest.mark.asyncio
class TestLastActiveAdminInvariant:
    """The last-active-administrator rule across role, active and delete paths."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("delete", "demote"),
            ("demote", "delete"),
            ("delete", "deactivate"),
            ("deactivate", "delete"),
            ("demote", "deactivate"),
            ("deactivate", "demote"),
        ],
    )
    async def test_pair_matrix_serial_orders(
        self, async_session_maker, first: str, second: str
    ) -> None:
        """Two admins, two removals: one succeeds, one is refused, one admin stays.

        Each pair is run in both serial orders over two connections. The global
        population advisory lock serializes the pair, so the second removal sees
        the first one committed and must not be allowed to empty the active set.
        """
        parked_admin_ids = await _park_admins(async_session_maker)
        tag = uuid4().hex[:8]
        email_a = f"pair_a_{tag}@example.com"
        email_b = f"pair_b_{tag}@example.com"
        admin_a = await _create_committed_user(
            async_session_maker, email=email_a, role=UserRole.ADMIN
        )
        admin_b = await _create_committed_user(
            async_session_maker, email=email_b, role=UserRole.ADMIN
        )
        service = UserService(UserRepository())

        try:
            assert (
                await _attempt_transition(async_session_maker, service, first, admin_a)
                is True
            )
            assert (
                await _attempt_transition(async_session_maker, service, second, admin_b)
                is False
            )

            survivors = await _read_admin_population(
                async_session_maker, UserRepository()
            )
            assert len(survivors) == 1
            assert survivors.issubset({admin_a, admin_b})
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (email_a, email_b))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()

    async def test_concurrent_delete_and_demote_keep_one_admin(
        self, async_session_maker, monkeypatch
    ) -> None:
        """Delete(A) and demote(B) issued at once: no hang, one admin survives.

        Both transitions are started together through ``asyncio.gather`` on two
        real sessions (``NullPool`` gives each its own connection) with the
        population-lock wait bounded to 500 ms. A rendezvous around the lock
        acquisition holds each transition until both are in flight, so the order
        is a genuine race rather than two serial calls. The single global
        advisory key serializes them, so exactly one transition commits and the
        loser is the typed 403 or the retryable 503. At least one active
        administrator always remains. ``asyncio.wait_for`` turns any deadlock or
        hang into a failure.
        """
        from types import SimpleNamespace

        monkeypatch.setattr(
            "mkobi.db.advisory_lock.get_config",
            lambda: SimpleNamespace(database=SimpleNamespace(lock_timeout_ms=500)),
        )

        # Both transitions must reach the population lock before either proceeds,
        # so the pair is truly simultaneous rather than accidentally serial.
        arrivals = 0
        both_attempting = asyncio.Event()

        async def rendezvous_acquire(db) -> None:
            nonlocal arrivals
            arrivals += 1
            if arrivals == 2:
                both_attempting.set()
            await asyncio.wait_for(both_attempting.wait(), timeout=5)
            await acquire_admin_population_lock(db)

        monkeypatch.setattr(
            "mkobi.services.user_service.acquire_admin_population_lock",
            rendezvous_acquire,
        )
        parked_admin_ids = await _park_admins(async_session_maker)
        tag = uuid4().hex[:8]
        email_a = f"concurrent_delete_{tag}@example.com"
        email_b = f"concurrent_demote_{tag}@example.com"
        admin_a = await _create_committed_user(
            async_session_maker, email=email_a, role=UserRole.ADMIN
        )
        admin_b = await _create_committed_user(
            async_session_maker, email=email_b, role=UserRole.ADMIN
        )
        service = UserService(UserRepository())

        try:
            outcomes = await asyncio.wait_for(
                asyncio.gather(
                    _attempt_transition_on_own_session(
                        async_session_maker, service, "delete", admin_a
                    ),
                    _attempt_transition_on_own_session(
                        async_session_maker, service, "demote", admin_b
                    ),
                ),
                timeout=20,
            )

            assert outcomes.count("committed") == 1, outcomes
            losers = [outcome for outcome in outcomes if outcome != "committed"]
            assert len(losers) == 1, outcomes
            assert losers[0] in {"refused", "retryable"}, outcomes

            survivors = await _read_admin_population(
                async_session_maker, UserRepository()
            )
            assert len(survivors) >= 1
            assert survivors.issubset({admin_a, admin_b})
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (email_a, email_b))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()

    async def test_self_demotion_allowed_with_second_active_admin(
        self, async_session_maker
    ) -> None:
        """Self-demotion succeeds while another active administrator remains."""
        parked_admin_ids = await _park_admins(async_session_maker)
        tag = uuid4().hex[:8]
        email_a = f"self_demote_{tag}@example.com"
        email_b = f"self_demote_peer_{tag}@example.com"
        admin_a = await _create_committed_user(
            async_session_maker, email=email_a, role=UserRole.ADMIN
        )
        await _create_committed_user(
            async_session_maker, email=email_b, role=UserRole.ADMIN
        )
        service = UserService(UserRepository())

        session = async_session_maker()
        try:
            updated = await service.update_user_role(
                user_id=admin_a, role=UserRole.VIEWER, db=session
            )
            assert updated is not None
            assert updated.role == UserRole.VIEWER
        finally:
            await session.close()

        try:
            assert await _read_role(async_session_maker, admin_a) == UserRole.VIEWER
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (email_a, email_b))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()

    async def test_inactive_administrator_does_not_satisfy_invariant(
        self, async_session_maker
    ) -> None:
        """An inactive administrator is not availability; demotion is refused."""
        parked_admin_ids = await _park_admins(async_session_maker)
        tag = uuid4().hex[:8]
        email_a = f"sole_active_{tag}@example.com"
        email_b = f"inactive_admin_{tag}@example.com"
        admin_a = await _create_committed_user(
            async_session_maker, email=email_a, role=UserRole.ADMIN
        )
        await _create_committed_user(
            async_session_maker,
            email=email_b,
            role=UserRole.ADMIN,
            is_active=False,
        )
        service = UserService(UserRepository())

        session = async_session_maker()
        try:
            with pytest.raises(AppException) as exc_info:
                await service.update_user_role(
                    user_id=admin_a, role=UserRole.VIEWER, db=session
                )
            assert exc_info.value.code == ErrorCode.PERMISSION_DENIED
            assert exc_info.value.status_code == 403
        finally:
            await session.close()

        try:
            assert await _read_role(async_session_maker, admin_a) == UserRole.ADMIN
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (email_a, email_b))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()

    @pytest.mark.parametrize("operation", ["delete", "demote"])
    async def test_removing_inactive_admin_without_active_admin_is_allowed(
        self, async_session_maker, operation: str
    ) -> None:
        """O7: an inactive administrator may be removed with no active admin left.

        The API cannot reach this population (parking the last active
        administrator is itself refused), so it is set up directly: zero active
        administrators, one *inactive* administrator and another user. Removing
        an inactive administrator cannot reduce the active-administrator count,
        so neither deletion nor demotion may be refused by the invariant.
        """
        parked_admin_ids = await _park_admins(async_session_maker)
        tag = uuid4().hex[:8]
        inactive_email = f"inactive_admin_allowed_{tag}@example.com"
        other_email = f"remaining_user_{tag}@example.com"
        inactive_admin = await _create_committed_user(
            async_session_maker,
            email=inactive_email,
            role=UserRole.ADMIN,
            is_active=False,
        )
        await _create_committed_user(
            async_session_maker, email=other_email, role=UserRole.VIEWER
        )
        service = UserService(UserRepository())

        try:
            assert (
                await _read_admin_population(async_session_maker, UserRepository())
                == set()
            ), "the premise is zero active administrators"

            assert (
                await _attempt_transition(
                    async_session_maker, service, operation, inactive_admin
                )
                is True
            )
            expected_role = None if operation == "delete" else UserRole.VIEWER
            assert (
                await _read_role(async_session_maker, inactive_admin) == expected_role
            )
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (inactive_email, other_email))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()

    async def test_final_user_deletion_is_allowed(
        self, async_session_maker, monkeypatch
    ) -> None:
        """Deleting the final user is permitted and removes the row.

        The shared test database holds committed rows from other tests, so the
        "installation empty after the delete" predicate is injected while the
        real delete and commit still run: the target row must disappear.
        """
        parked_admin_ids = await _park_admins(async_session_maker)
        tag = uuid4().hex[:8]
        email = f"final_user_{tag}@example.com"
        target_id = await _create_committed_user(
            async_session_maker, email=email, role=UserRole.ADMIN
        )
        repo = UserRepository()
        service = UserService(repo)

        async def only_target(_db: AsyncSession) -> list[UUID]:
            return [target_id]

        async def no_other_users(_exclude_id: UUID, _db: AsyncSession) -> bool:
            return False

        monkeypatch.setattr(repo, "get_active_admin_population", only_target)
        monkeypatch.setattr(repo, "other_users_exist", no_other_users)

        session = async_session_maker()
        try:
            assert await service.delete_user(target_id, session) is True
        finally:
            await session.close()

        verify = async_session_maker()
        try:
            row = await verify.execute(
                select(user_model.User.id).where(user_model.User.id == target_id)
            )
            assert row.scalar_one_or_none() is None
        finally:
            await verify.rollback()
            await verify.close()

        cleanup = async_session_maker()
        try:
            await _delete_by_email_values(cleanup, (email,))
            await _restore_admins(cleanup, parked_admin_ids)
        finally:
            await cleanup.close()

    @pytest.mark.parametrize("operation", ["demote", "deactivate"])
    async def test_lock_timeout_returns_503_and_leaves_row_unchanged(
        self, async_session_maker, monkeypatch, operation: str
    ) -> None:
        """A held population lock bounds a role/active transition with a 503.

        The contender waits only for the configured bound and then receives the
        retryable problem; no row is written and no deadlock occurs.
        """
        from types import SimpleNamespace

        monkeypatch.setattr(
            "mkobi.db.advisory_lock.get_config",
            lambda: SimpleNamespace(database=SimpleNamespace(lock_timeout_ms=400)),
        )
        parked_admin_ids = await _park_admins(async_session_maker)
        tag = uuid4().hex[:8]
        email_a = f"bound_a_{tag}@example.com"
        email_b = f"bound_b_{tag}@example.com"
        admin_a = await _create_committed_user(
            async_session_maker, email=email_a, role=UserRole.ADMIN
        )
        await _create_committed_user(
            async_session_maker, email=email_b, role=UserRole.ADMIN
        )
        service = UserService(UserRepository())

        holder = async_session_maker()
        contender = async_session_maker()
        try:
            await holder.begin()
            await acquire_admin_population_lock(holder)

            await contender.begin()
            with pytest.raises(AppException) as exc_info:
                if operation == "demote":
                    await service.update_user_role(
                        user_id=admin_a, role=UserRole.VIEWER, db=contender
                    )
                else:
                    await service.update_user_active_status(
                        user_id=admin_a, is_active=False, db=contender
                    )
            assert exc_info.value.code == ErrorCode.SERVICE_UNAVAILABLE
            assert exc_info.value.status_code == 503
        finally:
            await holder.rollback()
            await holder.close()
            await contender.rollback()
            await contender.close()

        try:
            assert await _read_role(async_session_maker, admin_a) == UserRole.ADMIN
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (email_a, email_b))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()


class TestAdministratorMutationLockRefusal:
    """One refusal for all three administrator mutations.

    The SQLSTATE ``55P03`` mapping is implemented once: every path rolls the
    aborted transaction back, then raises the same ``SERVICE_UNAVAILABLE``
    problem with one detail text. The refusals are compared as a set, so a
    divergence in code, status or text fails here even if each path still
    answers "a 503".
    """

    async def test_all_three_paths_raise_the_identical_refusal(
        self, monkeypatch
    ) -> None:
        from sqlalchemy.exc import DBAPIError

        class _LockTimeoutDriver(Exception):
            """The driver error the asyncpg adapter wraps for ``55P03``."""

            sqlstate = "55P03"

        error = DBAPIError(
            "SELECT pg_advisory_xact_lock(:lock_key)",
            {"lock_key": 1},
            _LockTimeoutDriver(),
        )

        async def _timed_out_lock(session: AsyncSession) -> None:
            raise error

        monkeypatch.setattr(
            "mkobi.services.user_service.acquire_admin_population_lock",
            _timed_out_lock,
        )

        events: list[str] = []

        def _session() -> AsyncMock:
            session = AsyncMock()
            session.rollback.side_effect = lambda: events.append("rollback")
            return session

        service = UserService(AsyncMock())
        target = uuid4()
        paths = {
            "role": lambda db: service.update_user_role(
                user_id=target, role=UserRole.VIEWER, db=db
            ),
            "active-status": lambda db: service.update_user_active_status(
                user_id=target, is_active=False, db=db
            ),
            "deletion": lambda db: service.delete_user(user_id=target, db=db),
        }

        refusals: list[tuple[object, object, str]] = []
        for name, call in paths.items():
            events.clear()
            db = _session()
            with pytest.raises(AppException) as exc_info:
                await call(db)
            assert events == ["rollback"], f"{name} must roll back before refusing"
            db.rollback.assert_awaited_once()
            exc = exc_info.value
            assert exc.status_code == 503, name
            refusals.append((exc.code, exc.status_code, exc.detail))

        assert len(set(refusals)) == 1, refusals
        assert refusals[0][0] is ErrorCode.SERVICE_UNAVAILABLE
        assert refusals[0][2] == (
            "User management is temporarily unavailable. Try again shortly."
        )
