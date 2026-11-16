"""Repository for user operations.

Provides CRUD methods for User model.
All methods use contextual session management and handle errors.
"""

import logging
from uuid import UUID
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.db.models import user as user_model
from mkobi.interfaces.repository_interfaces import IUserRepository
from mkobi.models.enums import UserRole
from mkobi.models.user import UserRead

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

        Args:
            email: User email.
            db: Async database session.

        Returns:
            UserRead model or None if not found.
        """
        try:
            result = await db.execute(
                _identity_select().where(user_model.User.email == email)
            )
            user = result.scalar_one_or_none()
            if user:
                logger.info("User retrieved by email: %s", email)
                return cast(UserRead, UserRead.model_validate(user))
            logger.warning("User not found by email: %s", email)
            return None
        except SQLAlchemyError as e:
            logger.error("Error getting user email=%s: %s", email, e)
            raise
    async def get_by_email_with_hash(self, email: str, db: AsyncSession) -> user_model.User | None:
        """Get user by email with password hash for authentication.

        Args:
            email: User email.
            db: Async database session.

        Returns:
            User DB model with password_hash or None if not found.
        """
        try:
            result = await db.execute(
                _identity_select().where(user_model.User.email == email)
            )
            user: user_model.User | None = cast(user_model.User | None, result.scalar_one_or_none())
            if user:
                logger.info("User retrieved by email (with hash): %s", email)
                return user
            logger.warning("User not found by email: %s", email)
            return None
        except SQLAlchemyError as e:
            logger.error("Error getting user email=%s: %s", email, e)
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
            user: user_model.User | None = cast(user_model.User | None, result.scalar_one_or_none())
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
            query = select(user_model.User)
            if limit is not None:
                query = query.offset(skip).limit(limit)
            result = await db.execute(query)
            users = list(result.scalars().all())
            logger.info("Users list retrieved, count: %s", len(users))
            return [UserRead.model_validate(u) for u in users]
        except SQLAlchemyError as e:
            logger.error("Error getting users list: %s", e)
            raise

    async def get_admins_for_update(self, db: AsyncSession) -> list[user_model.User]:
        """Get admin users with a row lock (SELECT … FOR UPDATE).

        The FOR UPDATE clause is query construction, so it lives here in the
        repository. It locks every admin row for the caller's transaction so a
        concurrent last-admin deletion serializes behind this read: the second
        deleter blocks on the locked rows until the first transaction ends, then
        re-reads the post-commit admin set. Rows are ordered by id so two
        deleters acquire the admin set in the same order and are less likely to
        deadlock. Raw ORM rows are returned (not a read model) so the caller's
        session keeps the locks and can inspect ``role`` directly.

        Args:
            db: Async database session.

        Returns:
            List of locked User DB models with ``role == UserRole.ADMIN``.
        """
        try:
            result = await db.execute(
                select(user_model.User)
                .where(user_model.User.role == UserRole.ADMIN)
                .order_by(user_model.User.id)
                .with_for_update()
            )
            admins = list(result.scalars().all())
            logger.info("Admin users locked for update, count: %s", len(admins))
            return admins
        except SQLAlchemyError as e:
            logger.error("Error locking admin users: %s", e)
            raise

    async def create(
        self, db: AsyncSession, **kwargs: Any
    ) -> UserRead | None:
        """Create new user.

        Args:
            db: Async database session.
            **kwargs: User parameters (email, password_hash, role).

        Returns:
            Created UserRead model with ID or None on error.
        """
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

        Args:
            id: User identifier (UUID).
            db: Async database session.
            **kwargs: Fields to update.

        Returns:
            Updated UserRead model or None if not found.
        """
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
        """Delete user.

        Args:
            id: User identifier (UUID).
            db: Async database session.

        Returns:
            True if deletion successful, False if user not found.
        """
        try:
            result = await db.execute(
                select(user_model.User).where(user_model.User.id == id)
            )
            user_obj = result.scalar_one_or_none()
            if not user_obj:
                logger.warning("User not found for deletion: id=%s", id)
                return False
            await db.delete(user_obj)
            await db.flush()
            logger.info("User deleted: id=%s", id)
            return True
        except SQLAlchemyError as e:
            logger.error("Error deleting user id=%s: %s", id, e)
            raise
