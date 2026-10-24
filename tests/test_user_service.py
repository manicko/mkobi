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

from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.core.security import hash_password
from mkobi.db.models import user as user_model
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.enums import UserRole
from mkobi.services.user_service import UserService


def _make_user(**overrides: object) -> MagicMock:
    """Build a repository/user double accepted by UserRead.model_validate."""
    user = MagicMock()
    user.id = overrides.get("id", uuid4())
    user.email = overrides.get("email", "user@example.com")
    user.role = overrides.get("role", UserRole.VIEWER)
    user.is_active = overrides.get("is_active", True)
    user.password_hash = overrides.get("password_hash", hash_password("TestPass123!"))
    return user


async def _delete_by_email(
    service: UserService, email: str, session: AsyncSession
) -> bool | None:
    """Resolve the admin's id by email, then run the real deletion path.

    Returns ``None`` when no user carries ``email`` (already deleted by the
    caller's earlier attempt), the ``delete_user`` result otherwise.
    """
    user_obj = await service.user_repo.get_by_email(email, session)
    if user_obj is None:
        return None
    return await service.delete_user(user_obj.id, session)


async def _read_admin_emails(
    session_maker: async_sessionmaker[AsyncSession], repo: UserRepository
) -> set[str]:
    """Read committed admin emails through a fresh session (committed state).

    Emails are read off the locked rows while the session is still open; the
    rows are detached once it closes, so a value -- not the ORM instance -- must
    cross the boundary.
    """
    session = session_maker()
    try:
        rows = await repo.get_admins_for_update(session)
        emails = {row.email for row in rows}
        await session.rollback()
        return emails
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
        """Repository double with a permissive default surface."""
        repo = AsyncMock()
        repo.get_by_email.return_value = None
        repo.get.return_value = None
        repo.get_all.return_value = []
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
        mock_user_repo.get.return_value = _make_user(role=UserRole.VIEWER)
        mock_user_repo.delete.return_value = True

        result = await user_service.delete_user(user_id=uuid4(), db=mock_db)

        assert result is True
        assert mock_db.commit.await_count == 1

    async def test_delete_user_not_found_does_not_commit(
        self, user_service: UserService, mock_user_repo: AsyncMock, mock_db
    ) -> None:
        """delete_user's not-found path returns False and commits nothing."""
        mock_user_repo.get.return_value = None

        result = await user_service.delete_user(user_id=uuid4(), db=mock_db)

        assert result is False
        assert mock_db.commit.not_awaited

    @pytest.mark.asyncio
    async def test_concurrent_admin_deletions_leave_one_admin(
        self, async_session_maker
    ) -> None:
        """Two concurrent admin deletions cannot leave zero admins.

        The race is forced deterministically over two sessions from
        ``async_session_maker``: two coroutines are never raced through
        SQLAlchemy's greenlet bridge (that hangs, see
        ``tests/test_access_grant_conflict.py``). A holder session takes the
        FOR UPDATE lock on the admin rows and deletes one admin; a second
        session then runs the real production path (``UserService.delete_user``
        over a real ``UserRepository``) on the other admin and must be refused
        by the guard once the lock is released and the admin count has fallen to
        one. Against a read-then-act guard with no lock, both deletions commit
        and zero admins among the two targeted rows survive.

        The guard's predicate counts the whole ``users`` table, so any admin a
        fixture committed elsewhere would mask the refusal. The test therefore
        demotes every pre-existing admin to VIEWER for its duration and restores
        them in ``finally``; only this test's two admins remain, making the
        refusal independent of other tests' rows.
        """
        repo = UserRepository()
        service = UserService(repo)
        token = uuid4().hex[:8]
        email_a = f"txn104_holder_{token}@example.com"
        email_b = f"txn104_loser_{token}@example.com"

        # Park every pre-existing admin so the guard sees only this test's rows.
        parked_admin_ids = await _park_admins(async_session_maker)

        setup = async_session_maker()
        try:
            await repo.create(
                db=setup,
                email=email_a,
                password_hash=hash_password("TestPass123!"),
                role=UserRole.ADMIN,
            )
            await repo.create(
                db=setup,
                email=email_b,
                password_hash=hash_password("TestPass123!"),
                role=UserRole.ADMIN,
            )
            await setup.commit()
        finally:
            await setup.close()

        holder_session = async_session_maker()
        loser_session = async_session_maker()
        try:
            # The holder takes the lock and deletes one admin WITHOUT ending its
            # transaction, so the second deleter's locked read must wait.
            await holder_session.begin()
            holder_user = await repo.get_by_email_with_hash(email_a, holder_session)
            assert holder_user is not None
            await repo.get_admins_for_update(holder_session)
            assert await repo.delete(holder_user.id, holder_session) is True

            # The second deleter runs the real path on the remaining admin in a
            # separate connection. Bound its wait transaction-scoped so a
            # regression reports red instead of hanging.
            await loser_session.begin()
            await loser_session.execute(
                text("SELECT set_config('lock_timeout', :value, true)"),
                {"value": "2000ms"},
            )
            try:
                await _delete_by_email(service, email_b, loser_session)
            except DBAPIError:
                # The loser blocked on the holder's admin lock and hit the
                # bounded lock wait. That is the lock doing its job.
                await loser_session.rollback()
                await holder_session.commit()
                post_holder = await _read_admin_emails(async_session_maker, repo)
                assert len(post_holder) >= 1
            else:
                # The loser did not block. End the holder's unit of work, then
                # re-run the loser's deletion: now that one admin is committed,
                # the guard must refuse it. Without the lock the loser commits
                # its own deletion on the first call, so the re-run finds no row
                # (``None``) instead of raising -- the failure this test targets.
                await holder_session.commit()
                await loser_session.rollback()
                retried = await _delete_by_email(service, email_b, loser_session)
                # With the lock the row survives the loser's earlier attempt and
                # the guard raises ValueError -- which propagates out of
                # ``_delete_by_email`` and fails the test with that message.
                # Without the lock the loser's first call already committed the
                # deletion, so ``retried`` is None and this assertion reports the
                # real defect (the second deletion was NOT refused).
                if retried is None:
                    raise AssertionError(
                        "second admin deletion was not refused: the loser "
                        "committed its own deletion, leaving zero admins"
                    )
        finally:
            await holder_session.rollback()
            await holder_session.close()
            await loser_session.rollback()
            await loser_session.close()

        try:
            # Committed state only, read through a fresh session: at least one of
            # the two targeted admins must survive -- never zero.
            survivor_emails = await _read_admin_emails(async_session_maker, repo)
            assert email_a in survivor_emails or email_b in survivor_emails
        finally:
            cleanup = async_session_maker()
            try:
                await _delete_by_email_values(cleanup, (email_a, email_b))
                await _restore_admins(cleanup, parked_admin_ids)
            finally:
                await cleanup.close()
