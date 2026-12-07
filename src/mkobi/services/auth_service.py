"""User authentication and registration service.

Provides business logic for registration, authentication and authorization
users in the BI Dashboard system. Uses class-based approach.
"""

from __future__ import annotations

import re
import secrets
import string
from typing import TYPE_CHECKING, Any, cast

from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.core import security
from mkobi.core.logging_config import get_logger
from mkobi.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from mkobi.interfaces.repository_interfaces import (
    IRegistrationRequestRepository,
    IUserRepository,
    RegistrationTransition,
)
from mkobi.interfaces.service_interfaces import IAuthService
from mkobi.utils.exceptions import AppException
from mkobi.utils.validators import EMAIL_REGEX, canonical_email, validate_password_or_raise
from mkobi.models.enums import ErrorCode, RegistrationStatus, UserRole
from mkobi.models.user import UserRead

if TYPE_CHECKING:
    from mkobi.core.temp_password_store import TempPasswordStore

logger = get_logger(__name__)

# PostgreSQL's ``unique_violation`` SQLSTATE. A duplicate user email surfaces as
# this code; every other integrity violation (foreign key, check, not-null) must
# keep propagating to the central server-error contract.
_UNIQUE_VIOLATION_SQLSTATE = "23505"

# The users table's email uniqueness is the ``idx_users_email`` unique index, not
# an inline table constraint. Used only when the driver surfaces a constraint
# name; the statement prefix is the fallback identity.
_USERS_EMAIL_UNIQUE_INDEX = "idx_users_email"


class DuplicateUserEmailError(ValueError):
    """A user with the given email already exists.

    Subclasses ``ValueError`` so the legacy direct-registration route keeps its
    existing validation mapping; the approval path classifies it as a typed
    duplicate refusal instead.
    """


def _is_users_email_unique_violation(exc: IntegrityError) -> bool:
    """Prove the integrity error is the users email uniqueness, else fail safe.

    SQLAlchemy's asyncpg dialect may drop ``constraint_name`` from the wrapped
    driver error, so the failing statement is the secondary identity. A check
    or foreign-key violation carries a different SQLSTATE and is never matched.
    """
    if getattr(exc.orig, "sqlstate", None) != _UNIQUE_VIOLATION_SQLSTATE:
        return False
    constraint = getattr(exc.orig, "constraint_name", None)
    if isinstance(constraint, str):
        return constraint == _USERS_EMAIL_UNIQUE_INDEX
    statement = (exc.statement or "").lstrip().lower()
    return statement.startswith(("insert into users ", "insert into users("))

# Valid cost-12 bcrypt hash of a fixed non-secret dummy string. Its only purpose
# is to make the non-existent-email login path perform the same key derivation
# as a real verification, so the two paths cannot be distinguished by response
# time. The dummy plaintext is not stored. Generated once and committed; it must
# never be regenerated at runtime, which would both add a cost-12 derivation to
# every process start and make the constant non-constant.
_DUMMY_PASSWORD_HASH = "$2b$12$vNKtxKOiBRMxgsZqwWX2zuym7MKzqy9J.nxNv7egmCy.s4Cr0xDEq"


class AuthService(IAuthService):
    """User authentication and registration service.

    Implements IAuthService interface. Uses class-based approach
    for all authentication and registration operations.
    """

    def __init__(
        self,
        user_repo: IUserRepository,
        reg_request_repo: IRegistrationRequestRepository,
        config: Any | None = None,
        temp_password_store: TempPasswordStore | None = None,
    ) -> None:
        self.user_repo = user_repo
        self.reg_request_repo = reg_request_repo
        self.temp_password_store = temp_password_store
        # Store config and preprocess blocked domains for efficient lookup
        if config is None:
            from mkobi.config import get_config
            config = get_config()
        self.config = config
        self.blocked_domains_set = set(domain.lower() for domain in config.email.blocked_domains)

    def _validate_role(self, role: str) -> None:
        """Validate that role is allowed.

        Args:
            role: User role to validate.

        Raises:
            ValueError: If role is not in allowed list.
        """
        try:
            UserRole(role)
        except ValueError as err:
            logger.error(
                "Invalid role",
                extra={"role": role, "allowed_roles": [e.value for e in UserRole]},
            )
            raise ValueError(
                f"Invalid role: '{role}'. "
                f"Allowed values: {', '.join([e.value for e in UserRole])}"
            ) from err

    def _validate_email_format(self, email: str) -> str:
        """Validate email format using regular expression.

        Args:
            email: Email to validate.

        Returns:
            str: Valid email.

        Raises:
            ValueError: If email has incorrect format.
        """
        if not EMAIL_REGEX.match(email):
            logger.error("Invalid email format", extra={"email": email})
            raise ValueError(f"Invalid email format: '{email}'")
        return email

    async def _check_email_uniqueness(self, email: str, db: AsyncSession) -> None:
        """Check that email is not used by another user.

        Args:
            email: Email to check for uniqueness.
            db: Async database session.

        Raises:
            ValueError: If user with such email already exists.
        """
        existing_user = await self.user_repo.get_by_email(email=email, db=db)
        if existing_user is not None:
            logger.warning(
                "Registration attempt with existing email", extra={"email": email}
            )
            raise DuplicateUserEmailError(
                f"User with email '{email}' already exists"
            )

    async def register_user(
        self,
        email: str,
        password: str,
        db: AsyncSession,
        role: str = "viewer",
        *,
        commit: bool = True,
    ) -> UserRead:
        """Register new user.

        Args:
            email: User email (will be validated).
            password: User password (will be hashed).
            db: Async database session.
            role: User role (admin, editor, viewer).
            commit: When ``True`` (default) the created user is committed before
                this method returns. A caller that owns a larger transaction
                (for example ``approve_registration_request``, which writes the
                user, the flag and the request status as one unit of work)
                passes ``False`` so the write stays pending for that caller to
                commit once.

        Returns:
            UserRead: Model without password.

        Raises:
            ValueError: If email is invalid, role is invalid,
                password does not meet strength requirements,
                or user already exists.
        """
        self._validate_role(role)
        self._validate_email_format(email)
        email = canonical_email(email)
        validate_password_or_raise(password)
        logger.info("Starting user registration", extra={"email": email, "role": role})

        await self._check_email_uniqueness(email, db)

        try:
            password_hash = hash_password(password)
            logger.info("Password successfully hashed", extra={"email": email})

            user = await self.user_repo.create(
                db=db,
                email=email,
                password_hash=password_hash,
                role=role,
            )
            if user is None:
                raise ValueError("Error creating user")

            if commit:
                await db.commit()

            logger.info(
                "User successfully registered",
                extra={"id": str(user.id), "email": email, "role": role},
            )
            return cast(UserRead, UserRead.model_validate(user))
        except Exception as e:
            logger.error(
                "Error during user registration",
                extra={"email": email, "error": str(e)},
            )
            raise

    async def login_user(
        self,
        email: str,
        password: str,
        db: AsyncSession,
    ) -> dict[str, Any] | None:
        """Authenticate user by email and password.

        Args:
            email: User email.
            password: User password.
            db: Async database session.

        Returns:
            dict: Token data with user data if authentication successful, None otherwise.
        """
        email = canonical_email(email)
        logger.info("Attempting user authentication", extra={"email": email})

        user_obj = await self.user_repo.get_by_email_with_hash(email=email, db=db)
        if user_obj is None:
            # Perform a real cost-12 bcrypt verification against a fixed dummy
            # hash to prevent a timing side-channel attack. Without equal work,
            # an attacker can distinguish "user not found" (fast) from "wrong
            # password" (slow bcrypt verify) by measuring response time. The
            # constant is a valid digest, so this performs the same key
            # derivation as the real branch below.
            verify_password(password, _DUMMY_PASSWORD_HASH)
            return None

        if not verify_password(password, user_obj.password_hash):
            return None

        # is_active is authoritative at login: a deactivated row is refused here
        # exactly as a wrong password is, with the same None contract that
        # api/routes/auth.py::_handle_login turns into AUTHENTICATION_FAILED.
        # Compare the ORM row, not the projected UserRead.
        if not user_obj.is_active:
            logger.info(
                "Login refused for deactivated user", extra={"email": email}
            )
            return None

        logger.info("User successfully authenticated", extra={"email": email})
        user_read = cast(UserRead, UserRead.model_validate(user_obj))
        # A login opens exactly one session family, so the origin is read once
        # here and shared by the access token minted below and the refresh token
        # minted by the route. Reading it twice could place the refresh origin
        # after a withdrawal marker that the access token precedes. The module
        # attribute is read at call time so the one clock seam stays patchable.
        session_started_at = security.current_time_millis()
        return {
            "access_token": create_access_token(
                {
                    "user_id": str(user_obj.id),
                    "email": email,
                    "role": user_obj.role,
                },
                session_started_at=session_started_at,
            ),
            "session_started_at": session_started_at,
            "token_type": "bearer",
            "user": user_read,
        }


    def create_access_token(self, user_id: UUID, role: str) -> str:
        """Create access token for user.

        Args:
            user_id: User ID.
            role: User role.

        Returns:
            str: JWT token string.
        """
        return str(create_access_token({"user_id": str(user_id), "email": "", "role": role}))

    async def get_user_by_id(
        self, user_id: UUID, db: AsyncSession
    ) -> UserRead | None:
        """Get user by ID.

        Args:
            user_id: User ID.
            db: Async database session.

        Returns:
            UserRead: User model without password, or None.
        """
        logger.info("Getting user by id", extra={"user_id": str(user_id)})

        user_obj = await self.user_repo.get(user_id, db)
        if user_obj is None:
            logger.warning("User not found", extra={"user_id": str(user_id)})
            return None

        return cast(UserRead, UserRead.model_validate(user_obj))

    async def create_user(
        self,
        email: str,
        password: str,
        role: UserRole,
        db: AsyncSession,
        *,
        commit: bool = True,
    ) -> UserRead:
        """Create new user (admin only), classifying the email duplicate.

        Args:
            email: User email.
            password: User password.
            role: User role.
            db: Async database session.
            commit: Forwarded to ``register_user``. When ``True`` (default) the
                user is committed here. When ``False`` the write is left pending
                and the caller owns the commit — ``approve_registration_request``
                uses this to commit the user together with the flag and request
                status as one transaction.

        Returns:
            UserRead: Created user model.

        Raises:
            AppException: ``DUPLICATE_RESOURCE`` (409) when the email is already
                taken, whether the pre-check saw it or a concurrent writer won
                the unique-index race. The transaction is rolled back first, so
                the caller's earlier uncommitted work (the pending claim) is
                discarded with it and the request returns to ``PENDING``.
            IntegrityError, SQLAlchemyError: Any other database failure is
                re-raised unchanged for the central server-error contract.
        """
        try:
            return await self.register_user(email, password, db, role, commit=commit)
        except DuplicateUserEmailError as exc:
            await db.rollback()
            raise self._duplicate_user_refusal(email) from exc
        except IntegrityError as exc:
            await db.rollback()
            if _is_users_email_unique_violation(exc):
                raise self._duplicate_user_refusal(email) from exc
            raise

    @staticmethod
    def _duplicate_user_refusal(email: str) -> AppException:
        """Build the existing duplicate-user refusal (409, ``DUPLICATE_RESOURCE``)."""
        logger.warning("User email already exists", extra={"email": email})
        return AppException(
            code=ErrorCode.DUPLICATE_RESOURCE,
            detail="User with this email already exists",
        )

    async def register_request(
        self, email: str, ip: str | None, db: AsyncSession
    ) -> dict[str, Any]:
        """Create registration request.

        Args:
            email: User email.
            db: Async database session.
            ip: Client IP address.

        Returns:
            dict: Created request data.

        Raises:
            ValueError: If request with this email already exists.
        """
        logger.info("Creating registration request", extra={"email": email, "ip": ip})

        # Guard against malformed email addresses
        if '@' not in email:
            logger.warning(
                "Registration attempt with invalid email (missing '@')",
                extra={"email": email}
            )
            raise ValueError("Invalid email format")

        # One canonical identity for the duplicate checks and the stored row.
        email = canonical_email(email)
        email_domain = email.split('@', 1)[1]

        # Check if request with this email already exists (before domain check)
        existing_request = await self.reg_request_repo.get_by_email(email, db)
        if existing_request is not None:
            if existing_request.status in (
                RegistrationStatus.PENDING,
                RegistrationStatus.APPROVED,
            ):
                logger.warning(
                    "Registration request already exists (active)",
                    extra={"email": email, "status": existing_request.status.value}
                )
                raise ValueError("Unable to process registration request")
            if existing_request.status == RegistrationStatus.REJECTED:
                logger.warning(
                    "Registration request already exists (rejected)",
                    extra={"email": email, "status": existing_request.status.value}
                )
                raise ValueError("Unable to process registration request")

        # Check if email domain is blocked
        if email_domain in self.blocked_domains_set:
            logger.warning(
                "Registration attempt with blocked email domain",
                extra={"email": email, "domain": email_domain}
            )
            raise ValueError("Unable to process registration request")

        # Check if user with this email already exists
        existing_user = await self.user_repo.get_by_email(email=email, db=db)
        if existing_user is not None:
            logger.warning("User already exists", extra={"email": email})
            raise ValueError("Unable to process registration request")

        try:
            req = await self.reg_request_repo.create(email, ip, db)
            if req is None:
                # The insert is the authority: a concurrent submission of the
                # same address lost the unique-key race and is refused exactly
                # as the friendly pre-check above refuses a duplicate.
                logger.warning(
                    "Registration request insert conflict",
                    extra={"email": email},
                )
                raise ValueError("Unable to process registration request")

            await db.commit()  # Commit the transaction

            logger.info(
                "Registration request created",
                extra={"id": str(req.id), "email": email},
            )

            return {
                "id": req.id,
                "email": req.email,
                "status": req.status.value,
            }
        except Exception as e:
            logger.error(
                "Error creating registration request",
                extra={"email": email, "error": str(e)},
            )
            raise

    async def change_password(
        self,
        user_id: UUID,
        current_password: str,
        new_password: str,
        db: AsyncSession,
    ) -> bool:
        """Change user password.

        Args:
            user_id: User ID.
            current_password: Current password for verification.
            new_password: New password to set.
            db: Async database session.

        Returns:
            True if password changed successfully.

        Raises:
            ValueError: If current password is wrong or new password equals current.
        """
        logger.info("Password change attempt", extra={"user_id": str(user_id)})

        # Get user by ID with hash for verification
        user_obj = await self.user_repo.get_with_hash(user_id, db)
        if user_obj is None:
            logger.warning("User not found for password change", extra={"user_id": str(user_id)})
            raise ValueError("User not found")

        if not verify_password(current_password, user_obj.password_hash):
            logger.warning(
                "Incorrect current password during change",
                extra={"user_id": str(user_id)},
            )
            raise ValueError("Current password is incorrect")

        if current_password == new_password:
            logger.warning(
                "New password same as current",
                extra={"user_id": str(user_id)},
            )
            raise ValueError("New password must be different from current password")

        password_hash = hash_password(new_password)
        await self.user_repo.update(
            user_id, db, password_hash=password_hash, force_password_change=False
        )
        await db.commit()

        logger.info("Password changed successfully", extra={"user_id": str(user_id)})
        return True

    def _generate_temp_password(self, length: int = 16) -> str:
        """Generate a cryptographically secure 16-char password with letters + digits.

        Ensures at least one letter and one digit. Up to 3 attempts
        to produce a password passing Pydantic validation.
        """
        alphabet = string.ascii_letters + string.digits
        for _attempt in range(3):
            password = "".join(secrets.choice(alphabet) for _ in range(length))
            if re.search(r"[a-zA-Z]", password) and re.search(r"\d", password):
                return password
        # Fallback (astronomically unlikely to reach)
        password = secrets.choice(string.ascii_letters) + secrets.choice(string.digits)
        password += "".join(secrets.choice(alphabet) for _ in range(length - 2))
        # Shuffle to avoid predictable positions
        password_list = list(password)
        secrets.SystemRandom().shuffle(password_list)
        return "".join(password_list)

    async def reset_password_admin(
        self,
        user_id: UUID,
        admin_user_id: UUID,
        db: AsyncSession,
    ) -> dict[str, Any] | None:
        """Admin-triggered password reset.

        Generates a temp password, hashes it, saves it to the user record, sets
        the force_password_change flag, commits, and only then hands the temp
        password to the credential store so it is never retrievable before the
        commit that makes it valid.

        The store holds the plaintext in this process's memory and publishes an
        opaque locator in Redis; it fails open by design and never raises, but it
        reports whether publication was attempted without a fault. This method
        propagates that verdict as ``credential_stored`` in the result and logs
        an ERROR naming the affected user and the administrator when it is False.

        Returns:
            dict with message, user_id, retrieval_token and credential_stored
            on success. None if user not found.

        Raises:
            ValueError: If admin resets own password.
        """
        logger.info(
            "Admin password reset: user_id=%s, admin_id=%s",
            user_id, admin_user_id,
        )

        if user_id == admin_user_id:
            logger.warning(
                "Admin attempted self-password-reset: %s", admin_user_id,
            )
            raise ValueError("Admin cannot reset own password")

        user_obj = await self.user_repo.get_with_hash(user_id, db)
        if user_obj is None:
            logger.warning(
                "User not found for password reset: %s", user_id,
            )
            return None

        temp_password = self._generate_temp_password()
        validate_password_or_raise(temp_password)
        password_hash = hash_password(temp_password)

        await self.user_repo.update(
            user_id, db,
            password_hash=password_hash,
            force_password_change=True,
        )
        await db.commit()

        # Durable side effect placed after the commit on purpose: only now is
        # the credential tied to a committed user record.
        retrieval_token = str(uuid4())
        credential_stored = False
        if self.temp_password_store is not None:
            credential_stored = await self.temp_password_store.store(
                retrieval_token, temp_password
            )
        else:
            logger.error(
                "Password reset: no temp password store wired; credential not "
                "stored: user_id=%s, admin_id=%s",
                user_id,
                admin_user_id,
            )
        if self.temp_password_store is not None and not credential_stored:
            logger.error(
                "Password reset: credential publication failed; credential not "
                "stored: user_id=%s, admin_id=%s",
                user_id,
                admin_user_id,
            )

        logger.info(
            "Password reset successful: user_id=%s, admin_id=%s",
            user_id,
            admin_user_id,
        )
        return {
            "message": "Password reset successfully",
            "user_id": str(user_id),
            "retrieval_token": retrieval_token,
            "credential_stored": credential_stored,
        }

    async def approve_registration_request(
        self,
        request_id: UUID,
        admin_user_id: UUID,
        db: AsyncSession,
    ) -> dict[str, Any] | RegistrationTransition:
        """Approve a pending registration request and provision the user.

        The conditional status transition is the decision point and runs FIRST:
        only the caller whose ``UPDATE ... WHERE status = 'PENDING'`` returns a
        row may provision. A competing approval or rejection therefore stops
        here with a typed refusal (``ABSENT`` or ``NOT_PENDING``) that the
        endpoint maps, and provisions nothing.

        The winner's user row, password flag and request status are ONE unit of
        work, committed EXACTLY ONCE by the single ``await db.commit()`` below.
        The user row is created with the commit suppressed
        (``create_user(..., commit=False)``). Any failure between the claim and
        that commit rolls the claim back with the user, so a retry sees the
        request still ``PENDING`` and no orphan account exists.

        The credential store is a non-transactional side effect, so it runs
        after the commit that makes both the user and the decision durable. It
        keeps the plaintext in this process's memory and publishes an opaque
        Redis locator; it fails open by design and never raises, but reports
        whether publication was attempted without a fault as
        ``credential_stored``.

        Returns:
            dict with message, user_id, retrieval_token and credential_stored
            on success. A ``RegistrationTransition`` refusal when the request
            is ``ABSENT`` or ``NOT_PENDING``; the endpoint maps those to
            ``NOT_FOUND`` and ``DUPLICATE_RESOURCE`` respectively.
        """
        logger.info(
            "Approving registration request: id=%s, admin_id=%s",
            request_id, admin_user_id,
        )

        transition = await self.reg_request_repo.update_status(
            request_id=request_id,
            status=RegistrationStatus.APPROVED,
            db=db,
            reviewed_by=admin_user_id,
        )
        if not transition.is_claimed:
            logger.warning(
                "Registration approval did not claim the request: id=%s outcome=%s",
                request_id,
                transition.outcome.value,
            )
            return transition

        email = transition.email
        if email is None:
            await db.rollback()
            raise AppException(
                code=ErrorCode.INTERNAL_ERROR,
                detail="Registration request has no email",
            )

        try:
            temp_password = self._generate_temp_password()
            user = await self.create_user(
                email=email,
                password=temp_password,
                role=UserRole.VIEWER,
                db=db,
                commit=False,
            )

            # User must change the temporary password on first login.
            await self.user_repo.update(user.id, db, force_password_change=True)

            # The ONE commit for all three rows: user, flag and request status.
            await db.commit()
        except Exception:
            # Nothing after the claim is durable until the commit. Rolling back
            # here returns the request to PENDING so a retry can succeed.
            await db.rollback()
            raise

        # Durable side effect placed after the commit on purpose: only now is
        # the credential tied to a user that exists.
        retrieval_token = str(uuid4())
        credential_stored = False
        if self.temp_password_store is not None:
            credential_stored = await self.temp_password_store.store(
                retrieval_token, temp_password
            )
        else:
            logger.error(
                "Registration approval: no temp password store wired; credential "
                "not stored: user_id=%s, admin_id=%s",
                user.id,
                admin_user_id,
            )
        if self.temp_password_store is not None and not credential_stored:
            logger.error(
                "Registration approval: credential publication failed; credential "
                "not stored: user_id=%s, admin_id=%s",
                user.id,
                admin_user_id,
            )

        logger.info(
            "Registration request approved: id=%s, user_id=%s",
            request_id, user.id,
        )
        return {
            "message": "Registration request approved",
            "user_id": str(user.id),
            "retrieval_token": retrieval_token,
            "credential_stored": credential_stored,
        }
