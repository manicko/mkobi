"""Repository for user operations.

Provides CRUD methods for User model.
All methods use contextual session management and handle errors.
"""

import logging
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete as sa_delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.db.models import user as user_model
from mkobi.interfaces.repository_interfaces import IUserRepository
from mkobi.models.enums import UserRole
from mkobi.models.user import UserRead
from mkobi.utils.validators import canonical_email

logger = logging.getLogger(__name__)


def _identity_select():
    """A user select that refuses to load any relationship.

    ``User.dashboards``/``accesses``/``reviewed_registration_requests`` are all
    ``lazy="selectin"``, and ``Dashboard.aggregated_data`` and
    ``Graph.aggregated_data`` are too, so an unadorned identity select for a user
    who owns a dashboard eagerly materialises that dashboard's whole aggregate
    set -- on the representative publication, two ``aggregated_data`` reads of
    132,104 rows for one login.

    No identity or credential caller reads a relationship: verification, role,
    active and forced-password-change checks, token revocation and rate limiting
    all use scalar columns (or Redis). ``raiseload`` therefore keeps the read at
    the single identity statement and turns any future relationship access into
    an ``InvalidRequestError`` instead of a silent full-table load.
    """
    return select(user_model.User).options(raiseload("*"))


async def _select_identity_by_email(
    db: AsyncSession, email: str
) -> user_model.User | None:
    """Resolve a user identity by email, canonical first then legacy-tolerant.

    Writers store the canonical address, so the first statement is the exact
    comparison over that value and uses the existing unique index. A row
    written before the canonical writers existed may still carry the submitted
    case; that is what the second, read-only statement finds. It is a
    compatibility read, not a second storage rule: it never rewrites a row,
    adds no index, and becomes a no-op once the identity migration has
    canonicalized existing rows.

    A case-insensitive read can match two legacy rows that differ only by case.
    The migration preflight refuses such a collision before any rewrite, so a
    compliant deployment never has one; if one is nevertheless present the
    lookup logs and resolves to no account rather than choosing arbitrarily.
    """
    canonical = canonical_email(email)
    result = await db.execute(
        _identity_select().where(user_model.User.email == canonical)
    )
    user = result.scalar_one_or_none()
    if user is not None:
        return cast(user_model.User, user)
    legacy = await db.execute(
        _identity_select()
        .where(func.lower(user_model.User.email) == canonical)
        .limit(2)
    )
    matches = list(legacy.scalars().all())
    if len(matches) > 1:
        logger.error(
            "Ambiguous legacy account identity: an email lookup matched "
            "more than one stored value"
        )
        return None
    return cast(user_model.User, matches[0]) if matches else None


class UserRepository(IUserRepository):
    """Repository for user operations.

    Provides methods for creating, reading, updating and deleting
    users in the database. All operations are performed within a
    separate database session with automatic transaction management.
    Implements IUserRepository interface.
    """

    async def get(self, id: UUID, db: AsyncSession) -> UserRead | None:
        """Get user by ID.

        Args:
            id: User identifier (UUID).
            db: Async database session.

        Returns:
            UserRead model or None if not found.
        """
        try:
            result = await db.execute(
                _identity_select().where(user_model.User.id == id)
            )
            user = result.scalar_one_or_none()
            if user:
                logger.info("User retrieved: id=%s", id)
                return cast(UserRead, UserRead.model_validate(user))
            logger.warning("User not found: id=%s", id)
            return None
        except SQLAlchemyError as e:
            logger.error("Error getting user id=%s: %s", id, e)
            raise

    async def get_by_email(self, email: str, db: AsyncSession) -> UserRead | None:
        """Get user by email.

        The argument is normalized to the canonical account identity
        (surrounding whitespace stripped, address lower-cased) and compared
        exactly with the stored canonical value first. A read-only legacy
        fallback resolves a row written before the canonical writers existed,
        without rewriting it.

        Args:
            email: User email.
            db: Async database session.

        Returns:
            UserRead model or None if not found.
        """
        canonical = canonical_email(email)
        try:
            user = await _select_identity_by_email(db, canonical)
            if user:
                logger.info("User retrieved by email: %s", canonical)
                return cast(UserRead, UserRead.model_validate(user))
            logger.warning("User not found by email: %s", canonical)
            return None
        except SQLAlchemyError as e:
            logger.error("Error getting user email=%s: %s", canonical, e)
            raise

    async def get_by_email_with_hash(
        self, email: str, db: AsyncSession
    ) -> user_model.User | None:
        """Get user by email with password hash for authentication.

        The lookup uses the canonical account identity (stripped and
        lower-cased), so a case-varied sign-in attempt resolves the stored
        canonical row; a pre-migration row that still carries mixed case is
        found by the same read-only legacy fallback, so a renamed bootstrap
        account can sign in before the identity migration runs.

        Args:
            email: User email.
            db: Async database session.

        Returns:
            User DB model with password_hash or None if not found.
        """
        canonical = canonical_email(email)
        try:
            user = await _select_identity_by_email(db, canonical)
            if user:
                logger.info("User retrieved by email (with hash): %s", canonical)
                return user
            logger.warning("User not found by email: %s", canonical)
            return None
        except SQLAlchemyError as e:
            logger.error("Error getting user email=%s: %s", canonical, e)
            raise

    async def get_with_hash(self, id: UUID, db: AsyncSession) -> user_model.User | None:
        """Get user by ID with password hash for password change.

        Args:
            id: User identifier (UUID).
            db: Async database session.

        Returns:
            User DB model with password_hash or None if not found.
        """
        try:
            result = await db.execute(
                _identity_select().where(user_model.User.id == id)
            )
            user: user_model.User | None = cast(
                user_model.User | None, result.scalar_one_or_none()
            )
            if user:
                logger.info("User retrieved by id (with hash): %s", id)
                return user
            logger.warning("User not found by id: %s", id)
            return None
        except SQLAlchemyError as e:
            logger.error("Error getting user id=%s: %s", id, e)
            raise

    async def get_all(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[UserRead]:
        """Get users, optionally bounded.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of UserRead models.
        """
        try:
            query = _identity_select()
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            users = list(result.scalars().all())
            logger.info("Users list retrieved, count: %s", len(users))
            return [UserRead.model_validate(u) for u in users]
        except SQLAlchemyError as e:
            logger.error("Error getting users list: %s", e)
            raise

    async def get_active_admin_population(self, db: AsyncSession) -> list[UUID]:
        """Return the identifiers of every active administrator as scalars.

        "Active administrator" means ``role == ADMIN`` and ``is_active`` true.
        An inactive administrator does not count toward availability, so the
        last-active-administrator invariant reads this predicate rather than the
        total administrator population.

        No row lock is taken here. Serialization of administrator-population
        transitions comes from the caller's transaction-scoped advisory lock
        (``acquire_admin_population_lock``); the caller must hold that lock
        before calling this read. An earlier ``SELECT … FOR UPDATE`` form
        asserted a lock this read does not take, so the method does not carry a
        name that promises one.

        Args:
            db: Async database session.

        Returns:
            List of active administrator user identifiers (UUIDs).
        """
        try:
            result = await db.execute(
                select(user_model.User.id)
                .where(user_model.User.role == UserRole.ADMIN)
                .where(user_model.User.is_active.is_(True))
                .order_by(user_model.User.id)
            )
            admin_ids = list(result.scalars().all())
            logger.info(
                "Active administrator population read, count: %s", len(admin_ids)
            )
            return admin_ids
        except SQLAlchemyError as e:
            logger.error("Error reading active administrator population: %s", e)
            raise

    async def other_users_exist(self, exclude_id: UUID, db: AsyncSession) -> bool:
        """Return True when at least one user other than ``exclude_id`` exists.

        A scalar existence probe with no row lock and no relationship load; the
        caller holds the administrator-population advisory lock.

        Args:
            exclude_id: The user being deleted, excluded from the probe.
            db: Async database session.

        Returns:
            bool: True if any other user row exists.
        """
        try:
            result = await db.execute(
                select(user_model.User.id)
                .where(user_model.User.id != exclude_id)
                .limit(1)
            )
            exists = result.first() is not None
            logger.info("Other users exist (excluding %s): %s", exclude_id, exists)
            return exists
        except SQLAlchemyError as e:
            logger.error("Error checking for other users: %s", e)
            raise

    async def create(self, db: AsyncSession, **kwargs: Any) -> UserRead | None:
        """Create new user.

        A supplied ``email`` is stored in canonical form (stripped and
        lower-cased) so every writer persists the same identity the lookups
        compare against.

        Args:
            db: Async database session.
            **kwargs: User parameters (email, password_hash, role).

        Returns:
            Created UserRead model with ID or None on error.
        """
        if "email" in kwargs:
            kwargs["email"] = canonical_email(kwargs["email"])
        try:
            user_obj = user_model.User(**kwargs)
            db.add(user_obj)
            await db.flush()
            await db.refresh(user_obj)
            logger.info("User created: id=%s, email=%s", user_obj.id, user_obj.email)
            return cast(UserRead, UserRead.model_validate(user_obj))
        except SQLAlchemyError as e:
            logger.error("Error creating user: %s", e)
            raise

    async def update(
        self, id: UUID, db: AsyncSession, **kwargs: Any
    ) -> UserRead | None:
        """Update user data.

        A supplied ``email`` is written in canonical form (stripped and
        lower-cased), matching every other identity writer and lookup.

        Args:
            id: User identifier (UUID).
            db: Async database session.
            **kwargs: Fields to update.

        Returns:
            Updated UserRead model or None if not found.
        """
        if "email" in kwargs:
            kwargs["email"] = canonical_email(kwargs["email"])
        try:
            result = await db.execute(
                select(user_model.User).where(user_model.User.id == id)
            )
            user_obj = result.scalar_one_or_none()
            if not user_obj:
                logger.warning("User not found for update: id=%s", id)
                return None
            for key, value in kwargs.items():
                if hasattr(user_obj, key):
                    setattr(user_obj, key, value)
            await db.flush()
            await db.refresh(user_obj)
            logger.info("User updated: id=%s", id)
            return cast(UserRead, UserRead.model_validate(user_obj))
        except SQLAlchemyError as e:
            logger.error("Error updating user id=%s: %s", id, e)
            raise

    async def delete(self, id: UUID, db: AsyncSession) -> bool:
        """Delete user with a single database-level statement.

        Issues ``DELETE FROM users WHERE id = :id RETURNING id``. The database
        foreign keys supply the row dispositions: ``dashboard_access`` rows
        ``CASCADE``, and the nullable attribution columns (dashboard creator,
        registration reviewer, ingestion uploader) are ``SET NULL``. No Python
        cascade and no relationship loading are involved.

        Args:
            id: User identifier (UUID).
            db: Async database session.

        Returns:
            True if a row was deleted, False if the user was not found.
        """
        try:
            result = await db.execute(
                sa_delete(user_model.User)
                .where(user_model.User.id == id)
                .returning(user_model.User.id)
            )
            if result.scalar_one_or_none() is None:
                logger.warning("User not found for deletion: id=%s", id)
                return False
            logger.info("User deleted: id=%s", id)
            return True
        except SQLAlchemyError as e:
            logger.error("Error deleting user id=%s: %s", id, e)
            raise
