"""User management service.

Provides business logic for CRUD operations with users.

All operations are performed through injected UserRepository with validation,
permission checking, and logging.

Implements IUserService interface for dependency injection.
"""

import logging
from uuid import UUID
from typing import cast

from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.core.security import hash_password
from mkobi.db.advisory_lock import acquire_admin_population_lock, is_lock_timeout_error
from mkobi.interfaces import IUserService
from mkobi.interfaces.repository_interfaces import IUserRepository
from mkobi.models.enums import ErrorCode, UserRole
from mkobi.models.user import UserRead
from mkobi.utils.exceptions import AppException
from mkobi.utils.validators import canonical_email

logger = logging.getLogger(__name__)


# Allowed roles in the system (defined in UserRole)
def _validate_role(role: UserRole) -> None:
    """Validate that role is allowed.

    Args:
        role: User role to check.

    Raises:
        ValueError: If role is not in the allowed list.
    """
    try:
        # role is already UserRole, so no need to validate, but keep for safety
        UserRole(role)
    except ValueError as err:
        logger.error(
            "Invalid role: '%s'. Allowed roles: %s",
            role,
            sorted([e.value for e in UserRole]),
        )
        raise ValueError(
            f"Invalid role: '{role}'. "
            f"Allowed values: {', '.join(sorted([e.value for e in UserRole]))}"
        ) from err


async def _enforce_last_active_admin(
    db: AsyncSession,
    user_repo: IUserRepository,
    user_id: UUID,
    *,
    projected_role: UserRole | None = None,
    projected_is_active: bool | None = None,
    removing: bool = False,
) -> UserRead | None:
    """Serialize an administrative transition and refuse losing the last active admin.

    Acquires the administrator-population advisory lock **before any read**, so a
    concurrent administrator transition cannot interleave between this guard and
    the caller's write. The lock is transaction-scoped and held until the caller
    commits (or rolls back), so the read and the write it guards are one atomic
    decision.

    The projected state is the target's state *after* the caller's write:
    ``projected_role`` for a role change, ``projected_is_active`` for an
    active-state change, or ``removing=True`` for a deletion. The guard refuses
    only a transition that actually removes an active administrator; a change
    that cannot reduce the active-administrator population is always allowed, so
    ordinary viewer/editor updates are unaffected.

    Args:
        db: Async database session; the caller's transaction must be open.
        user_repo: Injected user repository.
        user_id: The target user identifier.
        projected_role: The role the target will have after the transition.
        projected_is_active: The active state the target will have after the
            transition.
        removing: True when the transition deletes the target.

    Returns:
        The current target state, or ``None`` when no such user exists.

    Raises:
        AppException: ``PERMISSION_DENIED`` when the transition would remove the
            last active administrator while user records remain. The transaction
            is rolled back before the problem is raised, releasing the lock.
    """
    await acquire_admin_population_lock(db)
    target = cast(UserRead | None, await user_repo.get(user_id, db))
    if target is None:
        return None

    active_admin_ids = set(await user_repo.get_active_admin_population(db))
    target_was_active = user_id in active_admin_ids

    if removing:
        target_will_be_active = False
        target_remains = False
    else:
        next_role = projected_role if projected_role is not None else target.role
        next_is_active = (
            projected_is_active
            if projected_is_active is not None
            else target.is_active
        )
        target_will_be_active = next_role == UserRole.ADMIN and next_is_active
        target_remains = True

    if not (target_was_active and not target_will_be_active):
        # The transition does not remove an active administrator.
        return target

    # Projected active-administrator count after the caller's write.
    post_active_admin_count = (
        len(active_admin_ids)
        - int(target_was_active)
        + int(target_will_be_active)
    )
    if post_active_admin_count > 0:
        # Another active administrator remains.
        return target

    users_remaining = target_remains or await user_repo.other_users_exist(user_id, db)
    if not users_remaining:
        # Deleting the final user is allowed and leaves the installation empty.
        return target

    logger.error(
        "Refusing administrator transition that would leave no active "
        "administrator: id=%s",
        user_id,
    )
    await db.rollback()
    raise AppException(
        code=ErrorCode.PERMISSION_DENIED,
        detail=(
            "Cannot remove the last active administrator while users remain. "
            "Assign another active administrator first."
        ),
    )


class UserService(IUserService):
    """User management service.

    Implements IUserService interface for working with users.
    """

    def __init__(self, user_repo: IUserRepository) -> None:
        """Initialize service with injected repository.

        Args:
            user_repo: User repository instance implementing IUserRepository.
        """
        self.user_repo = user_repo
        logger.debug("UserService initialized with injected repository")

    async def get_user_by_id(self, user_id: UUID, db: AsyncSession) -> UserRead | None:
        """Get user by ID.

        Args:
            user_id: User identifier.
            db: Async database session.

        Returns:
            UserRead or None if not found.
        """
        user_obj = await self.user_repo.get(user_id, db)
        if user_obj:
            logger.info("User retrieved: id=%s", user_id)
            return cast(UserRead, UserRead.model_validate(user_obj))
        else:
            logger.warning("User not found: id=%s", user_id)
            return None

    async def get_user_by_email(self, email: str, db: AsyncSession) -> UserRead | None:
        """Get user by email.

        The argument is normalized to the canonical account identity before the
        repository lookup, so a case-varied argument resolves the stored row.

        Args:
            email: User email to search.
            db: Async database session.

        Returns:
            UserRead or None if not found.
        """
        email = canonical_email(email)
        user_obj = await self.user_repo.get_by_email(email, db)
        if user_obj:
            logger.info("User found by email: %s", email)
            return cast(UserRead, UserRead.model_validate(user_obj))
        else:
            logger.warning("User not found by email: %s", email)
            return None

    async def create_user(
        self, email: str, password: str, role: UserRole, db: AsyncSession
    ) -> UserRead:
        """Create new user.

        Validates email and role, checks email uniqueness,
        hashes password and saves user to database.

        Args:
            email: User email. Must be valid and unique.
            password: User password. Will be hashed before saving.
            role: User role.
            db: Async database session.

        Returns:
            Created user data. The row is committed before this method returns.

        Raises:
            ValueError: If email is incorrect or email is already taken.
            SQLAlchemyError: On database error.
        """
        email = canonical_email(email)
        logger.info("Starting user creation: email=%s, role=%s", email, role)

        # Check email uniqueness
        existing_user = await self.user_repo.get_by_email(email, db)
        if existing_user is not None:
            logger.warning("Attempt to create user with existing email: %s", email)
            raise ValueError(f"User with email '{email}' already exists")

        # Password hashing
        password_hash = hash_password(password)
        logger.info("Password hashed successfully for user: %s", email)

        # Create user through repository
        try:
            user_obj = await self.user_repo.create(
                db=db,
                email=email,
                password_hash=password_hash,
                role=role,
            )
        except IntegrityError:
            # The pre-check above cannot see a concurrent insert. A unique-index
            # conflict on users.email is only raised once the competing
            # transaction has committed, so the winner is visible on the re-read.
            # Roll back first: the aborted transaction must not poison the session.
            # This discards *any* uncommitted work on the caller's session, not
            # only the failed insert, so a future multi-write caller must commit
            # its earlier writes before calling create_user.
            await db.rollback()
            winner = await self.user_repo.get_by_email(email, db)
            if winner is not None:
                logger.warning(
                    "Unique-index conflict on users.email: %s", email
                )
                raise ValueError(f"User with email '{email}' already exists") from None
            # Not the duplicate-email race: surface the driver error unchanged.
            raise

        if user_obj is None:
            raise ValueError("Failed to create user")

        await db.commit()

        logger.info(
            "User created successfully: id=%s, email=%s, role=%s",
            user_obj.id,
            email,
            role,
        )

        # Convert to Pydantic model (without password_hash)
        return cast(UserRead, UserRead.model_validate(user_obj))

    async def update_user_role(
        self, user_id: UUID, role: UserRole, db: AsyncSession
    ) -> UserRead | None:
        """Update user role.

        Acquires the administrator-population lock, refuses a demotion that would
        leave no active administrator while users remain, then updates the role.

        Args:
            user_id: User identifier.
            role: New user role.
            db: Async database session.

        Returns:
            UserRead of updated user or None if user not found. The new role is
            committed before the method returns on the success path.

        Raises:
            AppException: ``PERMISSION_DENIED`` when the demotion would leave no
                active administrator while users remain; ``SERVICE_UNAVAILABLE``
                when the bounded population-lock wait elapses (SQLSTATE
                ``55P03``); the transaction is rolled back before either problem
                is raised.
            SQLAlchemyError: On any other database error.
        """
        logger.info("Updating user role: id=%s, new_role=%s", user_id, role)

        try:
            target = await _enforce_last_active_admin(
                db, self.user_repo, user_id, projected_role=role
            )
            if target is None:
                logger.warning("User not found: id=%s", user_id)
                return None

            updated_user = await self.user_repo.update(id=user_id, db=db, role=role)

            if updated_user:
                await db.commit()
                logger.info(
                    "User role updated: id=%s, old_role=%s, new_role=%s",
                    user_id,
                    target.role,
                    role,
                )
                return cast(UserRead, UserRead.model_validate(updated_user))
            logger.warning("Failed to update user role: id=%s", user_id)
            return None
        except DBAPIError as exc:
            if is_lock_timeout_error(exc):
                # The aborted transaction must be rolled back before the retryable
                # problem is raised, so the caller is not handed a poisoned session.
                await db.rollback()
                logger.warning(
                    "Timed out waiting for the administrator lock during a role "
                    "update: id=%s",
                    user_id,
                )
                raise AppException(
                    code=ErrorCode.SERVICE_UNAVAILABLE,
                    detail=(
                        "User management is temporarily unavailable. "
                        "Try again shortly."
                    ),
                ) from exc
            raise

    async def update_user_active_status(
        self, user_id: UUID, is_active: bool, db: AsyncSession
    ) -> UserRead | None:
        """Update user active status (deactivate/reactivate user).

        Acquires the administrator-population lock, refuses a deactivation that
        would leave no active administrator while users remain, then updates the
        active state.

        Args:
            user_id: User identifier.
            is_active: New active status.
            db: Async database session.

        Returns:
            UserRead of updated user or None if user not found. The new active
            status is committed before the method returns on the success path.

        Raises:
            AppException: ``PERMISSION_DENIED`` when the deactivation would leave
                no active administrator while users remain; ``SERVICE_UNAVAILABLE``
                when the bounded population-lock wait elapses (SQLSTATE
                ``55P03``); the transaction is rolled back before either problem
                is raised.
            SQLAlchemyError: On any other database error.
        """
        logger.info("Updating user active status: id=%s, is_active=%s", user_id, is_active)

        try:
            target = await _enforce_last_active_admin(
                db, self.user_repo, user_id, projected_is_active=is_active
            )
            if target is None:
                logger.warning("User not found: id=%s", user_id)
                return None

            updated_user = await self.user_repo.update(
                id=user_id, db=db, is_active=is_active
            )

            if updated_user:
                await db.commit()
                logger.info(
                    "User active status updated: id=%s, is_active=%s",
                    user_id,
                    is_active,
                )
                return cast(UserRead, UserRead.model_validate(updated_user))
            logger.warning("Failed to update user active status: id=%s", user_id)
            return None
        except DBAPIError as exc:
            if is_lock_timeout_error(exc):
                # The aborted transaction must be rolled back before the retryable
                # problem is raised, so the caller is not handed a poisoned session.
                await db.rollback()
                logger.warning(
                    "Timed out waiting for the administrator lock during an "
                    "active-status update: id=%s",
                    user_id,
                )
                raise AppException(
                    code=ErrorCode.SERVICE_UNAVAILABLE,
                    detail=(
                        "User management is temporarily unavailable. "
                        "Try again shortly."
                    ),
                ) from exc
            raise

    async def delete_user(self, user_id: UUID, db: AsyncSession) -> bool:
        """Delete user from system.

        Serializes the administrator-population guard through the transaction
        advisory lock, refuses a deletion that would remove the last active
        administrator while users remain, and deletes with one database-level
        statement whose foreign keys supply the related-row dispositions.

        Args:
            user_id: User identifier to delete.
            db: Async database session.

        Returns:
            True if deletion successful, False if user not found.

        Raises:
            AppException: ``PERMISSION_DENIED`` when the deletion would remove
                the last active administrator while users remain;
                ``SERVICE_UNAVAILABLE`` when the bounded lock wait elapses
                (SQLSTATE ``55P03``); the transaction is rolled back before
                either problem is raised.
            SQLAlchemyError: On any other database error.
        """
        logger.info("Deleting user: id=%s", user_id)

        try:
            await _enforce_last_active_admin(
                db, self.user_repo, user_id, removing=True
            )
            result: bool = await self.user_repo.delete(user_id, db)
        except DBAPIError as exc:
            if is_lock_timeout_error(exc):
                # The aborted transaction must be rolled back before the retryable
                # problem is raised, so the caller is not handed a poisoned session.
                await db.rollback()
                logger.warning(
                    "Timed out waiting for the administrator lock during deletion: id=%s",
                    user_id,
                )
                raise AppException(
                    code=ErrorCode.SERVICE_UNAVAILABLE,
                    detail=(
                        "User management is temporarily unavailable. "
                        "Try again shortly."
                    ),
                ) from exc
            raise

        if result:
            await db.commit()
            logger.info("User deleted successfully: id=%s", user_id)
        else:
            logger.warning("Failed to delete user: id=%s", user_id)

        return result

    async def get_all_users(
        self, db: AsyncSession, limit: int | None = None, skip: int = 0
    ) -> list[UserRead]:
        """Get users in the system, optionally bounded.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of users.

        Raises:
            SQLAlchemyError: On database error.
        """
        logger.info("Getting all users")

        users = await self.user_repo.get_all(db, limit=limit, skip=skip)
        logger.info("Retrieved users: %s", len(users))
        return [UserRead.model_validate(user) for user in users]
