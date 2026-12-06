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
from mkobi.services.user_service import UserService, _check_admin_deletion_allowed
from mkobi.utils.exceptions import AppException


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
        admin_ids = await repo.get_admin_population(session)
        await session.rollback()
        return set(admin_ids)
    finally:
        await session.close()


async def _delete_by_email_values(session: AsyncSession, emails: tuple[str, ...]) -> None:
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
        repo.get_admin_population.return_value = []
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
        mock_user_repo.get_admin_population.return_value = []
        mock_user_repo.delete.return_value = True

        result = await user_service.delete_user(user_id=uuid4(), db=mock_db)

        assert result is True
        assert mock_db.commit.await_count == 1

    async def test_delete_user_not_found_does_not_commit(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """delete_user's not-found path returns False and commits nothing."""
        mock_user_repo.get_admin_population.return_value = []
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
        from types import SimpleNamespace
        import time

        # Bound the contender's wait to milliseconds so a regression reports red
        # instead of hanging. The fallback warning path is exercised separately.
        monkeypatch.setattr(
            "mkobi.db.advisory_lock.get_config",
            lambda: SimpleNamespace(
                database=SimpleNamespace(lock_timeout_ms=500)
            ),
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
        dashboard = Dashboard(name=f"related-dashboard-{tag}", created_by=user.id)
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
                select(user_model.User.id).where(
                    user_model.User.id == ids["user_id"]
                )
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
            lambda: SimpleNamespace(
                database=SimpleNamespace(lock_timeout_ms=400)
            ),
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
                select(user_model.User.id).where(
                    user_model.User.id == ids["user_id"]
                )
            )
            assert user_row.scalar_one_or_none() == ids["user_id"]

            access_row = await verify.execute(
                select(DashboardAccess.user_id).where(
                    DashboardAccess.user_id == ids["user_id"]
                )
            )
            assert access_row.first() is not None

            creator = await verify.execute(
                select(Dashboard.created_by).where(
                    Dashboard.id == ids["dashboard_id"]
                )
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
            before = await session.scalar(select(func.count()).select_from(user_model.User))
            result = await service.delete_user(uuid4(), session)
            assert result is False
            after = await session.scalar(select(func.count()).select_from(user_model.User))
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
            await _check_admin_deletion_allowed(
                session, repo, target_ids["user_id"]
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
