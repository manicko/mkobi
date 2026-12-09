"""Access control and permission checking module.

Provides functions and dependencies for checking user access rights
to dashboards and operations in the BI Dashboard system.

Role hierarchy:
    admin > editor > viewer

Where admin has all rights, editor can read and write,
viewer can only read.
"""

import logging
from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from sqlalchemy.exc import (
    InterfaceError,
    OperationalError,
    TimeoutError as SATimeoutError,
)
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.models.enums import DashboardPermission, ErrorCode, UserRole
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)


# --- Constants ---


# Role hierarchy (from junior to senior)
ROLE_HIERARCHY: list[UserRole] = [UserRole.VIEWER, UserRole.EDITOR, UserRole.ADMIN]

# Access levels - use DashboardPermission
PERMISSION_LEVELS: dict[DashboardPermission, int] = {
    DashboardPermission.VIEW: 1,
    DashboardPermission.EDIT: 2,
    DashboardPermission.ADMIN: 3,
}


# Dependency-availability failures shared by the authentication gate and the
# dashboard access gate. Each member is a transient dependency failure, not a
# defect in the statement or the caller:
#   * ``OperationalError`` -- the driver could not operate the connection
#     (connect/read/write failure, server shutdown, too many connections).
#   * ``InterfaceError`` -- the driver/connection interface broke mid-flight
#     (the connection was dropped or closed underneath the statement).
#   * ``sqlalchemy.exc.TimeoutError`` -- pool checkout exhausted its timeout, so
#     the dependency is unavailable. Aliased to ``SATimeoutError`` so it does not
#     shadow the builtin ``TimeoutError``.
# Statement construction and mapping defects (``StatementError``,
# ``InvalidRequestError``) and every other ``SQLAlchemyError`` are deliberately
# excluded: they are programming faults and must reach the central 500 handler.
# This tuple is the only definition; ``api/deps.py`` imports it for both gates.
DEPENDENCY_AVAILABILITY_ERRORS: tuple[type[BaseException], ...] = (
    OperationalError,
    InterfaceError,
    SATimeoutError,
)


# The one detail the dashboard gate serves when its access read cannot reach the
# dependency. It says which check failed, so an operator does not read a
# dashboard ACL outage as an authentication outage.
ACCESS_CHECK_UNAVAILABLE_DETAIL: str = "Access check is temporarily unavailable"


# --- Effective dashboard permission ---


class PermissionProvenance(StrEnum):
    """Where an effective dashboard grant comes from."""

    GLOBAL_ADMIN = "global_admin"
    DASHBOARD_GRANT = "dashboard_grant"


@dataclass(frozen=True, slots=True)
class EffectivePermission:
    """A resolved dashboard grant together with the reason it was granted."""

    permission: DashboardPermission
    provenance: PermissionProvenance


@dataclass(frozen=True, slots=True)
class DashboardSubject:
    """The authenticated principal the dashboard surfaces authorize.

    This is deliberately the minimum typed value an update needs: who is acting
    and the role the role-based override consults. It carries no permission
    label, so a caller cannot supply one.
    """

    user_id: UUID
    role: UserRole


def normalise_role(role: UserRole | str | None) -> UserRole | None:
    """Resolve one untrusted role value to its typed member.

    This is the single conversion point for a role that arrives as a plain
    string: the value is stripped and lower-cased before the enum lookup, so a
    case-varied ``"ADMIN"`` resolves to :attr:`UserRole.ADMIN` instead of
    silently comparing unequal to it. Every caller downstream receives a typed
    member and can compare with ``is``/``==`` without a normalisation step of
    its own.

    Args:
        role: The role as a member, the stored string, or ``None`` when no role
            was supplied.

    Returns:
        The matching :class:`UserRole` member, or ``None`` for ``None`` input.

    Raises:
        AppException: ``VALIDATION_ERROR`` when the value is not a role. An
            unrecognised role fails loudly instead of being reported as a
            denial, which would tell the caller to ask for a grant they cannot
            obtain.
    """
    if role is None:
        return None
    if isinstance(role, UserRole):
        return role
    normalised = str(role).strip().lower()
    try:
        return UserRole(normalised)
    except ValueError:
        logger.warning("Unknown role supplied: %r", role)
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Invalid role",
        ) from None


def resolve_effective_permission(
    role: UserRole | None,
    stored_permission: DashboardPermission | str | None,
) -> EffectivePermission | None:
    """Resolve one principal's effective grant on one dashboard.

    A global administrator always receives the full ``ADMIN`` grant, whether or
    not a dashboard access row exists; the provenance records that the role
    override, not a stored grant, produced it. Every other principal receives
    exactly the stored dashboard grant, or ``None`` when none is stored.

    This is the single decision point shared by the list, detail and update
    surfaces, so the same principal can never be reported a different
    permission on a different surface.
    """
    if role == UserRole.ADMIN:
        return EffectivePermission(
            permission=DashboardPermission.ADMIN,
            provenance=PermissionProvenance.GLOBAL_ADMIN,
        )
    if stored_permission is None:
        return None
    return EffectivePermission(
        permission=DashboardPermission(stored_permission),
        provenance=PermissionProvenance.DASHBOARD_GRANT,
    )


# --- Layout readability ---


class LayoutReadability(StrEnum):
    """One principal's read verdict for one layout.

    ``UNBOUND`` is deliberately distinct from ``UNREADABLE``: a layout with no
    referencing dashboards is a draft that only a global administrator may see,
    while an ``UNREADABLE`` layout is referenced but by no dashboard this
    principal can view. The read route answers ``404`` and ``403`` respectively.
    """

    READABLE = "readable"
    UNREADABLE = "unreadable"
    UNBOUND = "unbound"


def resolve_layout_readability(
    role: UserRole | None,
    referencing_dashboard_ids: Collection[UUID],
    accessible_dashboard_ids: Collection[UUID],
) -> LayoutReadability:
    """Classify read access against the layout's whole referencing set.

    This is the single policy shared by the layout detail read and the generic
    dashboard bind. A global administrator reads every layout, including an
    unbound draft. Every other principal reads a layout when at least one of the
    dashboards that reference it is in their accessible set; the collection
    filter resolves that same set, so the two surfaces cannot disagree for one
    principal. The caller supplies the whole referencing set and the accessible
    set, both read once, so the verdict never costs a query per dashboard.
    """
    if role == UserRole.ADMIN:
        return LayoutReadability.READABLE
    if not referencing_dashboard_ids:
        return LayoutReadability.UNBOUND
    if set(referencing_dashboard_ids) & set(accessible_dashboard_ids):
        return LayoutReadability.READABLE
    return LayoutReadability.UNREADABLE


# --- Exceptions ---


class DashboardPermissionError(Exception):
    """Exception raised when access rights are insufficient."""

    pass


class AuthenticationError(Exception):
    """Exception raised on authentication error."""

    pass


# --- Helper functions ---


def _get_role_level(role: UserRole) -> int:
    """Get role index in hierarchy.

    Args:
        role: User role (UserRole).

    Returns:
        int: Role index in hierarchy (higher = more rights).

    Raises:
        ValueError: If role is unknown.
    """
    try:
        return ROLE_HIERARCHY.index(role)
    except ValueError as err:
        logger.error("Unknown role: %s", role)
        raise ValueError(f"Unknown role: '{role}'") from err


# --- Main permission check functions ---


def check_role(user_role: UserRole, required_role: UserRole) -> bool:
    """Check if user role is sufficient for the operation.

    Compares user role level with required level.
    Uses hierarchy: admin > editor > viewer.

    Args:
        user_role: User's role (UserRole).
        required_role: Minimum required role (UserRole).

    Returns:
        bool: True if user role is sufficient, False otherwise.

    Example:
        >>> check_role(UserRole.ADMIN, UserRole.VIEWER)
        True
        >>> check_role(UserRole.EDITOR, UserRole.ADMIN)
        False
        >>> check_role(UserRole.VIEWER, UserRole.VIEWER)
        True
    """
    try:
        user_level = _get_role_level(user_role)
        required_level = _get_role_level(required_role)
        has_access = user_level >= required_level
        logger.debug(
            "Role check: user_role=%s (level %d), required_role=%s (level %d) -> %s",
            user_role,
            user_level,
            required_role,
            required_level,
            has_access,
        )
        return has_access
    except ValueError as e:
        # The role comes from a typed column, so a failure here is a statement or
        # mapping defect, not a dependency fault; denying keeps the guard total.
        logger.error("Error checking role: %s", e)
        return False


async def check_dashboard_access(
    user_id: UUID,
    dashboard_id: UUID,
    db: AsyncSession,
    required_permission: DashboardPermission = DashboardPermission.VIEW,
    role: UserRole | None = None,
) -> bool:
    """Check if user has access to dashboard.

    Args:
        user_id: User identifier.
        dashboard_id: Dashboard identifier.
        db: Async database session.
        required_permission: Required access level (view/edit/admin).
        role: The authenticated subject's role, when the caller already holds
            it. Supplying it makes the administrator bypass decision from the
            request's own subject instead of re-reading the user row; omitting
            it keeps the row read (the service path, whose guard carries the
            actor id only).

    Returns:
        True if access exists, False otherwise.
    """
    logger.info(
        "Checking access: user_id=%s, dashboard_id=%s, required=%s",
        user_id,
        dashboard_id,
        required_permission,
    )

    # Validate required permission. ``DashboardPermission`` is a ``StrEnum``, so
    # a bare string compares equal to its member and this guard is well-typed.
    if required_permission not in [e.value for e in DashboardPermission]:
        raise ValueError(f"Allowed values: {[e.value for e in DashboardPermission]}")

    return await _check_access_with_session(
        user_id, dashboard_id, required_permission, db, role
    )


async def _check_access_with_session(
    user_id: UUID,
    dashboard_id: UUID,
    required_permission: DashboardPermission,
    db: AsyncSession,
    role: UserRole | None = None,
) -> bool:
    """Internal function to check access using session.

    Args:
        user_id: User identifier.
        dashboard_id: Dashboard identifier.
        required_permission: Required access level.
        db: Async database session.
        role: The authenticated subject's role, when already known.

    Returns:
        True if access exists, False otherwise.

    Raises:
        AppException: ``SERVICE_UNAVAILABLE`` when the access read cannot reach
            its dependency. Every other exception propagates unchanged so it
            reaches the central 500 handler.
    """
    # Concrete repositories are imported here, not at module load: this module
    # holds the effective-permission vocabulary the interface layer imports, and
    # a module-level repository import would cycle through the interfaces package.
    from mkobi.db.repositories.access_repo import AccessRepository
    from mkobi.db.repositories.user_repo import UserRepository

    try:
        if role is None:
            # No role was supplied, so this caller (``services/data_service.py``)
            # reaches the identity row. That read is deliberate and is kept in
            # step with ``services/managed_dashboard_guard.py``'s per-operation
            # freshness ruling: column queries bypass stale ORM identity-map user
            # and ACL snapshots, so the guard re-reads authorisation instead of
            # trusting a role captured earlier in the request.
            user = await UserRepository().get(id=user_id, db=db)
            role = user.role if user is not None else None

        # Admin bypass: admins can access any dashboard
        if role is UserRole.ADMIN:
            logger.info(
                "Dashboard access granted by admin bypass: user_id=%s, dashboard_id=%s",
                user_id,
                dashboard_id,
            )
            return True

        # Get user access level
        access_repo = AccessRepository()
        permission = await access_repo.check_access(
            user_id=user_id,
            dashboard_id=dashboard_id,
            db=db,
        )

        if permission is None:
            logger.warning(
                "Access not found: user_id=%s, dashboard_id=%s",
                user_id,
                dashboard_id,
            )
            return False

        # Permission hierarchy: admin > edit > view, on the single ladder.
        has_access = (
            PERMISSION_LEVELS[permission] >= PERMISSION_LEVELS[required_permission]
        )

        logger.info(
            "Access check: user_id=%s, dashboard_id=%s, "
            "permission=%s, required=%s -> %s",
            user_id,
            dashboard_id,
            permission,
            required_permission,
            has_access,
        )

        return has_access

    except DEPENDENCY_AVAILABILITY_ERRORS as e:
        # A dependency outage is not a permission verdict: it is a retryable
        # 503 with no ``Retry-After`` header, matching the authentication gate.
        logger.error(
            "Dashboard access check dependency unavailable: "
            "user_id=%s, dashboard_id=%s, required=%s: %s",
            user_id,
            dashboard_id,
            required_permission,
            e,
            exc_info=True,
        )
        raise AppException(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            detail=ACCESS_CHECK_UNAVAILABLE_DETAIL,
        ) from e
