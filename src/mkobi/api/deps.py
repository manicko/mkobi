"""FastAPI dependencies for API routes.

This module provides ready-to-use FastAPI dependencies for use in API routes,
including authentication, authorization and access checks.

Typical usage scenarios:
    - Protect endpoints with authentication
    - Check user roles
    - Check dashboard access
    - Get current user
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Annotated, Any, cast
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard

if TYPE_CHECKING:
    from mkobi.db.repositories.access_repo import AccessRepository
    from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
    from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
    from mkobi.db.repositories.dashboard_query_repo import DashboardQueryRepository
    from mkobi.db.repositories.dashboard_repo import DashboardRepository
    from mkobi.db.repositories.filter_repo import FilterRepository
    from mkobi.db.repositories.graph_repo import GraphRepository
    from mkobi.db.repositories.layout_repo import LayoutRepository
    from mkobi.db.repositories.processing_config_repo import ProcessingConfigRepository
    from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
    from mkobi.db.repositories.registration_request_repo import (
        RegistrationRequestRepository,
    )
    from mkobi.services.auth_service import AuthService
    from mkobi.services.dashboard_query_service import DashboardQueryService
    from mkobi.services.dashboard_service import DashboardService
    from mkobi.services.data_service import DataService
    from mkobi.services.filter_service import FilterService
    from mkobi.services.filter_values_service import FilterValuesService
    from mkobi.services.graph_service import GraphService
    from mkobi.services.layout_service import LayoutService
    from mkobi.services.processing_config_service import ProcessingConfigService
    from mkobi.services.processing_log_service import ProcessingLogService
    from mkobi.services.user_service import UserService

from mkobi.core.permissions import (
    DEPENDENCY_AVAILABILITY_ERRORS,
    AuthenticationError,
    check_dashboard_access,
    check_role,
)
from mkobi.core.redis_client import get_async_redis_client
from mkobi.core.security import (
    InvalidSessionOriginError,
    RevocationStoreUnavailableError,
    are_tokens_revoked,
    decode_token,
    session_origin_from_claims,
)
from mkobi.core.temp_password_store import TempPasswordStore
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.db.session import get_db, get_session  # noqa: F401
from mkobi.interfaces.repository_interfaces import IDashboardFilterValuesRepository
from mkobi.models.enums import DashboardPermission, ErrorCode, UserRole
from mkobi.models.user import UserRead
from mkobi.services.auth_service import AuthService
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# Explicitly define exports for mypy
__all__ = [
    "get_db",
    "get_session",
    "get_current_user_dependency",
    "get_db_dependency",
    "get_identity_session_factory",
    "IdentitySessionFactory",
    "is_password_change_completion_path",
    "require_admin_role",
    "require_editor_role",
    "require_layout_admin_role",
    "require_dashboard_read_access",
    "require_dashboard_write_access",
    "require_dashboard_admin_access",
    "get_dashboard_service",
    "get_managed_dashboard_guard",
    "get_dashboard_package_service",
    "get_ingestion_batch_repository",
    "get_ingestion_batch_service",
    "get_dashboard_query_repository",
    "get_dashboard_query_service",
    "CurrentUser",
    "AdminUser",
    "LayoutAdminUser",
    "EditorUser",
    "get_accessible_dashboard_ids",
    "get_user_repository",
    "get_registration_request_repository",
    "get_dashboard_repository",
    "get_access_repository",
    "get_aggregated_data_repository",
    "get_layout_repository",
    "get_filter_repository",
    "get_dashboard_filter_repository",
    "get_dashboard_filter_values_repository",
    "get_processing_config_repository",
    "get_processing_log_repository",
    "get_graph_repository",
    "get_auth_service",
    "get_temp_password_store",
    "get_user_service",
    "get_filter_service",
    "get_filter_values_service",
    "get_layout_service",
    "get_graph_service",
    "get_data_service",
    "get_processing_config_service",
    "get_processing_log_service",
    "get_token_from_header",
    "check_dashboard_access",
    "get_redis_client_dependency",
]


# --- Base dependencies ---


security = HTTPBearer()

# The identity lookup runs on its own explicitly scoped session, so the factory
# produces an async context manager rather than a request-long session. The
# gate owns the context and closes it before the endpoint's own work begins.
type IdentitySessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


async def get_db_dependency() -> AsyncSession:
    """Database session dependency for FastAPI routes.

    Creates a new session for each request and closes it after completion. It
    does not commit and does not roll back: closing the session is not a
    transaction boundary. The request's unit of work belongs to the service
    layer, whose write methods commit their own transactions.

    Yields:
        AsyncSession: SQLAlchemy async session.

    Example:
        @app.get("/users/")
        async def get_users(db: AsyncSession = Depends(get_db_dependency)):
            result = await db.execute(select(User))
            return result.scalars().all()
    """
    async with get_session() as db:
        yield db


def get_identity_session_factory() -> IdentitySessionFactory:
    """Provide the session factory the auth gate uses for its user lookup.

    The gate needs a detached ``UserRead``, not a request-long transaction. It
    opens one explicitly scoped session after the token and revocation checks,
    reads the user, and closes that session before the endpoint starts its own
    work -- the managed package query, for example, opens a Repeatable Read
    snapshot afterwards. In production this resolves to the same engine and
    session source as :func:`get_db_dependency`, so a single connection is
    checked out and returned by the gate per request.

    It is a factory rather than a yielded dependency on purpose: a yielded
    session would stay open until the response finished, which is the lifetime
    this seam exists to avoid.

    Returns:
        IdentitySessionFactory: An async context manager factory producing the
            session used for the identity lookup alone.

    Note:
        Tests override this dependency. An override that lends the route
        fixture's transaction keeps cleanup ownership with the fixture: the gate
        never commits, rolls back or closes a borrowed session.
    """
    return get_session


# --- Redis dependency ---


async def get_redis_client_dependency() -> Any:
    """Async Redis client dependency for FastAPI routes.

    Returns:
        aioredis.Redis: Asynchronous Redis client instance.
    """
    return get_async_redis_client()


# --- TempPasswordStore dependency ---


def get_temp_password_store(request: Request) -> TempPasswordStore:
    """Provide the process-wide temporary credential store.

    In production this returns the instance ``app.py::lifespan`` created and
    published on application state: exactly one store -- and therefore one
    plaintext holder -- per process, so a credential issued while handling one
    request is claimable by a later one.

    An application started without a lifespan has no lifespan state; the
    ``ASGITransport(app)`` test client is the reference case. The dependency
    then builds the store on first use and caches it on ``app.state`` so every
    later request reuses it. That fallback is the injectable seam: a handler
    still sees one store per application, never a fresh holder per request, and
    tests can override this dependency with a fresh in-memory instance.

    Args:
        request: The current request, used only to reach application state.

    Returns:
        TempPasswordStore: Bound to the process-wide async Redis client and the
        configured TTL.
    """
    from mkobi.config import get_config

    store: TempPasswordStore | None = getattr(
        request.app.state, "temp_password_store", None
    )
    if store is not None:
        return store
    store = TempPasswordStore(
        redis_client=get_async_redis_client(),
        ttl_seconds=get_config().temp_password_ttl_seconds,
    )
    request.app.state.temp_password_store = store
    return store


# --- Dependency Injection for repositories ---


def get_user_repository() -> UserRepository:
    """DI factory for user repository.

    Args:
        db: Async database session.

    Returns:
        IUserRepository: User repository implementation.
    """
    from mkobi.db.repositories.user_repo import UserRepository

    return UserRepository()


def get_dashboard_repository() -> DashboardRepository:
    """DI factory for dashboard repository.

    Returns:
        DashboardRepository: Dashboard repository implementation.
    """
    from mkobi.db.repositories.dashboard_repo import DashboardRepository

    return DashboardRepository()


def get_access_repository() -> AccessRepository:
    """DI factory for access repository.

    Returns:
        AccessRepository: Access repository implementation.
    """
    from mkobi.db.repositories.access_repo import AccessRepository

    return AccessRepository()


def get_aggregated_data_repository() -> AggregatedDataRepository:
    """DI factory for aggregated data repository.

    Returns:
        AggregatedDataRepository: Aggregated data repository implementation.
    """
    from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository

    return AggregatedDataRepository()


def get_layout_repository() -> LayoutRepository:
    """DI factory for layout repository.

    Returns:
        LayoutRepository: Layout repository implementation.
    """
    from mkobi.db.repositories.layout_repo import LayoutRepository

    return LayoutRepository()


def get_filter_repository() -> FilterRepository:
    """DI factory for filter repository.

    Returns:
        FilterRepository: Filter repository implementation.
    """
    from mkobi.db.repositories.filter_repo import FilterRepository

    return FilterRepository()


def get_dashboard_filter_repository() -> DashboardFilterRepository:
    """DI factory for dashboard filter repository.

    Returns:
        DashboardFilterRepository: Dashboard filter repository implementation.
    """
    from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository

    return DashboardFilterRepository()


def get_processing_config_repository() -> ProcessingConfigRepository:
    """DI factory for processing config repository.

    Returns:
        ProcessingConfigRepository: Processing config repository implementation.
    """
    from mkobi.db.repositories.processing_config_repo import ProcessingConfigRepository

    return ProcessingConfigRepository()


def get_processing_log_repository() -> ProcessingLogRepository:
    """DI factory for processing log repository.

    Returns:
        ProcessingLogRepository: Processing log repository implementation.
    """
    from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

    return ProcessingLogRepository()


def get_registration_request_repository() -> RegistrationRequestRepository:
    """DI factory for registration request repository.

    Returns:
        RegistrationRequestRepository: Registration request repository implementation.
    """
    from mkobi.db.repositories.registration_request_repo import (
        RegistrationRequestRepository,
    )

    return RegistrationRequestRepository()


def get_graph_repository() -> GraphRepository:
    """DI factory for graph repository.

    Returns:
        GraphRepository: Graph repository implementation.
    """
    from mkobi.db.repositories.graph_repo import GraphRepository

    return GraphRepository()


def get_dashboard_filter_values_repository() -> IDashboardFilterValuesRepository:
    """DI factory for dashboard filter values repository.

    Returns:
        DashboardFilterValuesRepository: Dashboard filter values repository implementation.
    """
    from mkobi.db.repositories.dashboard_filter_values_repo import (
        DashboardFilterValuesRepository,
    )

    return cast(IDashboardFilterValuesRepository, DashboardFilterValuesRepository())


# --- Dependency Injection for services ---


def get_auth_service(
    user_repo: UserRepository = Depends(get_user_repository),
    reg_request_repo: RegistrationRequestRepository = Depends(
        get_registration_request_repository
    ),
    temp_password_store: TempPasswordStore | None = Depends(get_temp_password_store),
) -> AuthService:
    """DI factory for authentication service.

    Args:
        user_repo: Injected user repository.
        reg_request_repo: Injected registration request repository.
        temp_password_store: Optional temp password store for retrieval tokens.

    Returns:
        AuthService: Authentication service implementation.
    """
    from mkobi.services.auth_service import AuthService

    return AuthService(
        user_repo, reg_request_repo, temp_password_store=temp_password_store
    )


def get_user_service(
    user_repo: UserRepository = Depends(get_user_repository),
) -> UserService:
    """DI factory for user service.

    Args:
        user_repo: Injected user repository.

    Returns:
        UserService: User service implementation.
    """
    from mkobi.services.user_service import UserService

    return UserService(user_repo)


# --- Authentication ---


def get_token_from_header(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> str:
    """Extract token from Authorization header.

    Args:
        credentials: Credentials from header.

    Returns:
        str: JWT token.

    Note:
        An absent header or any non-``bearer`` scheme is refused by the
        ``HTTPBearer`` dependency (an RFC 7807 401) before this function runs,
        so ``credentials.scheme`` is always ``bearer`` here.
    """
    return str(credentials.credentials)


# Paths that stay reachable while a user is under a forced password change.
# Completing the change, refreshing the silent session, logging out, and reading
# the flag that drives the redirect must all survive the gate below; blocking
# any of them would trap the user or break the mechanism the gate depends on.
# These are the full mounted paths, including the /api/v1 prefix that app.py
# applies when it registers the auth router.
_PASSWORD_CHANGE_EXEMPT_PATHS: frozenset[tuple[str, str]] = frozenset({
    ("POST", "/api/v1/auth/change-password"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/auth/me"),
})


def is_password_change_completion_path(method: str, path: str) -> bool:
    """Return True when the request may proceed despite a forced password change.

    The allow-list is enumerated from ``api/routes/auth.py`` rather than inferred.
    It is keyed by HTTP method and full path because ``POST /auth/change-password``
    is the only way to complete the change, ``POST /auth/refresh`` keeps the silent
    refresh alive, ``POST /auth/logout`` lets a trapped user leave, and
    ``GET /auth/me`` is what carries ``force_password_change`` to the SPA so it
    can perform the redirect. The method and path are taken directly rather than
    the whole request so the predicate is callable with no HTTP pipeline.

    Args:
        method: HTTP method of the request.
        path: Request path including the API prefix, for example
            ``/api/v1/auth/me``.

    Returns:
        bool: True if the route is exempt from the forced-change gate.
    """
    return (method, path) in _PASSWORD_CHANGE_EXEMPT_PATHS


# Availability failures the auth gate may publish as a retryable 503 instead of a
# credential verdict. The classification is defined once, in
# ``mkobi.core.permissions.DEPENDENCY_AVAILABILITY_ERRORS``, and shared with the
# dashboard gate: statement construction and mapping defects are excluded there
# and must reach the central 500 handler here too.


async def get_current_user_dependency(
    request: Request,
    token: str = Depends(get_token_from_header),
    identity_session_factory: IdentitySessionFactory = Depends(
        get_identity_session_factory
    ),
    redis_client: Any = Depends(get_redis_client_dependency),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserRead:
    """Get current authenticated user.

    Decodes JWT token, extracts user_id and retrieves user
    data from database. Checks token blacklist for revocation.

    Args:
        token: JWT access token.
        identity_session_factory: Factory for the gate's own short-lived
            session, opened only after the token and revocation checks.
        redis_client: Async Redis client for token blacklist check.
        auth_service: Injected authentication service that owns the user fetch.
        request: Incoming request, used to apply the forced password change gate.

    Returns:
        UserRead: Current user data.

    Raises:
        AppException: If token is invalid, revoked, user not found, or the user
            must complete a forced password change on a non-exempt route. An
            unavailable identity dependency is reported as a retryable 503 with
            no credential challenge; every other defect from the lookup escapes
            unchanged to the central 500 handler.
    """
    try:
        payload = decode_token(token)
        if payload is None:
            logger.warning("Invalid token")
            raise AppException(
                code=ErrorCode.INVALID_TOKEN,
                detail="Invalid token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Check the per-token blacklist and the per-user revocation marker in
        # one pipelined round trip. The verdict semantics are unchanged: a
        # truthy token entry is revoked, and a marker at or after the token's
        # ``iat`` is revoked.
        jti = payload.get("jti")

        user_id_raw = payload.get("user_id")
        if user_id_raw is None:
            logger.warning("Token missing user_id")
            raise AppException(
                code=ErrorCode.INVALID_TOKEN,
                detail="Invalid token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        user_id = UUID(str(user_id_raw))

        # Reject credentials whose session origin is at or before the user's
        # revocation marker. A family authenticated after it (for example, after
        # re-login) is allowed. The origin is the signed
        # ``session_started_at`` claim when present; a legacy access token
        # compares its signed ``iat`` until it expires. A malformed or
        # future-dated origin is an invalid credential, not a silent fallback.
        try:
            authenticated_at = session_origin_from_claims(payload)
        except InvalidSessionOriginError as e:
            logger.warning("Invalid session origin: %s", e)
            raise AppException(
                code=ErrorCode.INVALID_TOKEN,
                detail="Invalid token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from e
        if await are_tokens_revoked(
            redis_client,
            str(jti) if jti else None,
            user_id,
            authenticated_at,
        ):
            logger.warning("Revoked token used: user_id=%s, jti=%s", user_id, jti)
            raise AppException(
                code=ErrorCode.TOKEN_REVOKED,
                detail="Token has been revoked",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except AppException:
        raise
    except AuthenticationError as e:
        logger.warning("Authentication error: %s", e)
        raise AppException(
            code=ErrorCode.AUTHENTICATION_FAILED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"},
        ) from e
    except RevocationStoreUnavailableError as e:
        # A store fault is a dependency outage, not a credential verdict. It must
        # sit above the blanket arm below so a Redis degradation does not surface
        # as a mass 401 sign-out on every request.
        logger.error("Revocation store unavailable: %s", e)
        raise AppException(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable",
        ) from e
    except Exception as e:
        # Token decoding, claim extraction and the revocation lookup are all
        # credential processing: anything unexpected here is still a credential
        # verdict. This blanket arm deliberately does not cover the identity
        # lookup below, whose failures are classified separately.
        logger.error("Error getting current user: %s", e, exc_info=True)
        raise AppException(
            code=ErrorCode.AUTHENTICATION_FAILED,
            detail="Authentication failed",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e

    # The user fetch is business behaviour and is owned by AuthService; the
    # service returns the projection (UserRead) the endpoint contract needs.
    # It runs on its own explicitly scoped session so the connection is
    # returned before the endpoint starts its own work. The session context
    # is closed before any verdict is evaluated: after it closes the gate
    # only reads the detached DTO and never touches the identity session
    # again. The context always closes, including on ``None`` and on error.
    #
    # Only availability failures are classified here: a database that cannot be
    # reached or has exhausted its pool is a retryable 503 without a credential
    # challenge. Statement construction, mapping and unrelated defects from the
    # lookup are not credential verdicts and escape unchanged to the central 500
    # handler -- they must not be masked as a 401 or a 503.
    try:
        async with identity_session_factory() as identity_session:
            user = await auth_service.get_user_by_id(user_id, identity_session)
    except DEPENDENCY_AVAILABILITY_ERRORS as e:
        logger.error("Identity lookup dependency unavailable: %s", e)
        raise AppException(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable",
        ) from e

    if user is None:
        # A deleted user's still-valid access token is refused with 401, not
        # 404: every other refusal on this gate is a credential verdict, and
        # the refresh route answers the identical condition with
        # AUTHENTICATION_FAILED. A 404 would neither match the gate nor be a
        # resource-shaped answer for an authentication failure.
        logger.warning("User not found: user_id=%s", user_id)
        raise AppException(
            code=ErrorCode.AUTHENTICATION_FAILED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        logger.warning("User account deactivated: user_id=%s", user_id)
        raise AppException(
            code=ErrorCode.AUTHENTICATION_FAILED,
            detail="User account is deactivated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Server-side enforcement of the forced password change. The flag is
    # already on the loaded UserRead, so this adds no query. A refused user
    # receives 403 PERMISSION_DENIED rather than 401: the SPA's axios
    # interceptor answers any 401 with a silent refresh and, on failure,
    # signs the user out through the login page, which would turn a refusal
    # into a redirect loop. The allow-list keeps the completion path, the
    # silent refresh, logout, and the flag-carrying /auth/me reachable.
    if user.force_password_change and not is_password_change_completion_path(
        request.method, request.url.path
    ):
        logger.warning(
            "Password change required: user_id=%s path=%s",
            user_id,
            request.url.path,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Password change required",
        )

    logger.info("User authenticated: user_id=%s", user_id)
    return user


# --- Role checks ---


def require_admin_role(
    user: UserRead = Depends(get_current_user_dependency),
) -> UserRead:
    """Require admin role.

    Args:
        user: Current authenticated user.

    Returns:
        UserRead: User if has admin role.

    Raises:
        AppException: If user is not admin.
    """
    if not check_role(user.role, UserRole.ADMIN):
        logger.warning(
            "Admin access denied: user_id=%s, role=%s",
            user.id,
            user.role,
        )
        raise AppException(
            code=ErrorCode.INSUFFICIENT_PERMISSIONS,
            detail="Admin access required",
        )
    return user


def require_layout_admin_role(
    user: UserRead = Depends(get_current_user_dependency),
) -> UserRead:
    """Require the admin role for a layout write.

    This is the layout-scoped twin of :func:`require_admin_role`. Register row
    ``DP-12-C`` normalises the same-class 403 on the layout surface to
    ``PERMISSION_DENIED``, so the three layout writes resolve this dependency
    and answer the policy code with the existing ``"Admin access required"``
    detail. Every other consumer of ``AdminUser`` keeps
    ``INSUFFICIENT_PERMISSIONS``: the ruling is scoped to the layout surface,
    not to the role-prerequisite class in general.

    Args:
        user: Current authenticated user.

    Returns:
        UserRead: User if has the admin role.

    Raises:
        AppException: ``PERMISSION_DENIED`` if the user is not an admin.
    """
    if not check_role(user.role, UserRole.ADMIN):
        logger.warning(
            "Layout admin access denied: user_id=%s, role=%s",
            user.id,
            user.role,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Admin access required",
        )
    return user


def require_editor_role(
    user: UserRead = Depends(get_current_user_dependency),
) -> UserRead:
    """Require editor role or higher.

    Args:
        user: Current authenticated user.

    Returns:
        UserRead: User if has editor role or higher.

    Raises:
        AppException: If user has insufficient permissions.
    """
    if not check_role(user.role, UserRole.EDITOR):
        logger.warning(
            "Editor access denied: user_id=%s, role=%s",
            user.id,
            user.role,
        )
        raise AppException(
            code=ErrorCode.INSUFFICIENT_PERMISSIONS,
            detail="Editor access required",
        )
    return user


# --- Dashboard access checks ---


async def require_dashboard_read_access(
    dashboard_id: UUID,
    user: UserRead = Depends(get_current_user_dependency),
    db: AsyncSession = Depends(get_db_dependency),
) -> UserRead:
    """Require read access to dashboard.

    Args:
        dashboard_id: Dashboard ID (from path).
        user: User (obtained via get_current_user_dependency).
        db: Async database session.

    Returns:
        UserRead: User if has access.

    Raises:
        AppException: If user has no read access.

    Example:
        @app.get("/dashboards/{dashboard_id}")
        async def get_dashboard(
            dashboard_id: UUID,
            user: UserRead = Depends(require_dashboard_read_access),
        ):
            return {"message": "Dashboard data"}
    """
    if not await check_dashboard_access(
        user_id=user.id,
        dashboard_id=dashboard_id,
        required_permission=DashboardPermission.VIEW,
        db=db,
        role=user.role,
    ):
        logger.warning(
            "Read access denied: user_id=%s, dashboard_id=%s",
            user.id,
            dashboard_id,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="You do not have read access to this dashboard",
        )
    return user


async def require_dashboard_write_access(
    dashboard_id: UUID,
    user: UserRead = Depends(get_current_user_dependency),
    db: AsyncSession = Depends(get_db_dependency),
) -> UserRead:
    """Require write (edit) access to dashboard.

    Args:
        dashboard_id: Dashboard ID (from path).
        user: User (obtained via get_current_user_dependency).
        db: Async database session.

    Returns:
        UserRead: User if has write access.

    Raises:
        AppException: If user has no write access.

    Example:
        @app.put("/dashboards/{dashboard_id}")
        async def update_dashboard(
            dashboard_id: UUID,
            user: UserRead = Depends(require_dashboard_write_access),
        ):
            return {"message": "Update allowed"}
    """
    if not await check_dashboard_access(
        user_id=user.id,
        dashboard_id=dashboard_id,
        required_permission=DashboardPermission.EDIT,
        db=db,
        role=user.role,
    ):
        logger.warning(
            "Write access denied: user_id=%s, dashboard_id=%s",
            user.id,
            dashboard_id,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="You do not have write access to this dashboard",
        )
    return user


async def require_dashboard_admin_access(
    dashboard_id: UUID,
    user: UserRead = Depends(get_current_user_dependency),
    db: AsyncSession = Depends(get_db_dependency),
) -> UserRead:
    """Require admin access to dashboard.

    Args:
        dashboard_id: Dashboard ID (from path).
        user: User (obtained via get_current_user_dependency).
        db: Async database session.

    Returns:
        UserRead: User if has admin access.

    Raises:
        AppException: If user has no admin access.

    Example:
        @app.delete("/dashboards/{dashboard_id}")
        async def delete_dashboard(
            dashboard_id: UUID,
            user: UserRead = Depends(require_dashboard_admin_access),
        ):
            return {"message": "Delete allowed"}
    """
    if not await check_dashboard_access(
        user_id=user.id,
        dashboard_id=dashboard_id,
        required_permission=DashboardPermission.ADMIN,
        db=db,
        role=user.role,
    ):
        logger.warning(
            "Admin access denied: user_id=%s, dashboard_id=%s",
            user.id,
            dashboard_id,
        )
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="You do not have admin access to this dashboard",
        )
    return user


def get_managed_dashboard_guard(
    current_user: UserRead = Depends(get_current_user_dependency),
    dashboard_repo: DashboardRepository = Depends(get_dashboard_repository),
    dashboard_filter_repo: DashboardFilterRepository = Depends(
        get_dashboard_filter_repository
    ),
    filter_repo: FilterRepository = Depends(get_filter_repository),
    layout_repo: LayoutRepository = Depends(get_layout_repository),
    access_repo: AccessRepository = Depends(get_access_repository),
) -> ManagedDashboardGuard:
    """Inject actor identity; authorization is freshly queried after coordination."""
    return ManagedDashboardGuard(
        actor_user_id=current_user.id,
        dashboard_repo=dashboard_repo,
        dashboard_filter_repo=dashboard_filter_repo,
        filter_repo=filter_repo,
        layout_repo=layout_repo,
        access_repo=access_repo,
    )


def get_ingestion_batch_repository() -> IngestionBatchRepository:
    """Commit-free durable managed ingestion persistence."""
    return IngestionBatchRepository()


def get_dashboard_query_repository() -> DashboardQueryRepository:
    """Commit-free scalar/CTE reduction repository for managed queries."""
    from mkobi.db.repositories.dashboard_query_repo import DashboardQueryRepository

    return DashboardQueryRepository()


def get_dashboard_query_service(
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
    repository: DashboardQueryRepository = Depends(get_dashboard_query_repository),
) -> DashboardQueryService:
    """Actor-bound managed query service; it owns its own Repeatable Read snapshot.

    The guard carries the authenticated actor UUID taken from the auth request
    session. The service builds its dedicated query session from the default
    factory, so a direct caller cannot substitute an arbitrary auth session.
    """
    from mkobi.services.dashboard_query_service import DashboardQueryService

    return DashboardQueryService(guard, repository=repository)


def get_ingestion_batch_service(
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
    repository: IngestionBatchRepository = Depends(get_ingestion_batch_repository),
) -> IngestionBatchService:
    """Authenticated managed lifecycle service owns short phase commits."""
    return IngestionBatchService(guard, repository)


def get_dashboard_package_service(
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> DashboardPackageService:
    """Build the commit-free authenticated package lifecycle service."""
    return DashboardPackageService(guard)


def get_dashboard_service(
    dashboard_repo: DashboardRepository = Depends(get_dashboard_repository),
    access_repo: AccessRepository = Depends(get_access_repository),
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> DashboardService:
    """DI factory for dashboard service.

    Args:
        dashboard_repo: Injected dashboard repository.
        access_repo: Injected access repository.

    Returns:
        DashboardService: Dashboard service implementation.
    """
    from mkobi.services.dashboard_service import DashboardService

    return DashboardService(dashboard_repo, access_repo, guard=guard)


def get_filter_service(
    filter_repo: FilterRepository = Depends(get_filter_repository),
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> FilterService:
    """DI factory for filter service.

    Args:
        filter_repo: Injected filter repository.

    Returns:
        FilterService: Filter service implementation.
    """
    from mkobi.services.filter_service import FilterService

    return FilterService(filter_repo, guard=guard)


def get_layout_service(
    layout_repo: LayoutRepository = Depends(get_layout_repository),
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> LayoutService:
    """DI factory for layout service.

    Args:
        layout_repo: Injected layout repository.

    Returns:
        LayoutService: Layout service implementation.
    """
    from mkobi.services.layout_service import LayoutService

    return LayoutService(layout_repo, guard=guard)


def get_graph_service(
    graph_repo: GraphRepository = Depends(get_graph_repository),
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> GraphService:
    """DI factory for graph service.

    Args:
        graph_repo: Injected graph repository.

    Returns:
        GraphService: Graph service implementation.
    """
    from mkobi.services.graph_service import GraphService

    return GraphService(graph_repo, guard=guard)


def get_filter_values_service(
    filter_values_repo: IDashboardFilterValuesRepository = Depends(
        get_dashboard_filter_values_repository
    ),
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> FilterValuesService:
    """DI factory for filter values service.

    Args:
        filter_values_repo: Injected dashboard filter values repository.

    Returns:
        FilterValuesService: Filter values service implementation.
    """
    from mkobi.services.filter_values_service import FilterValuesService

    return FilterValuesService(repo=filter_values_repo, guard=guard)


def get_processing_config_service(
    config_repo: ProcessingConfigRepository = Depends(get_processing_config_repository),
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> ProcessingConfigService:
    """DI factory for processing config service.

    Args:
        config_repo: Injected processing config repository.

    Returns:
        ProcessingConfigService: Processing config service implementation.
    """
    from mkobi.services.processing_config_service import ProcessingConfigService

    return ProcessingConfigService(config_repo, guard=guard)


def get_processing_log_service(
    log_repo: ProcessingLogRepository = Depends(get_processing_log_repository),
) -> ProcessingLogService:
    """DI factory for processing log service.

    Args:
        log_repo: Injected processing log repository.

    Returns:
        ProcessingLogService: Processing log service implementation.
    """
    from mkobi.services.processing_log_service import ProcessingLogService

    return ProcessingLogService(log_repo)


def get_data_service(
    agg_repo: AggregatedDataRepository = Depends(get_aggregated_data_repository),
    log_repo: ProcessingLogRepository = Depends(get_processing_log_repository),
    graph_repo: GraphRepository = Depends(get_graph_repository),
    config_service: ProcessingConfigService = Depends(get_processing_config_service),
    dashboard_repo: DashboardRepository = Depends(get_dashboard_repository),
    guard: ManagedDashboardGuard = Depends(get_managed_dashboard_guard),
) -> DataService:
    """DI factory for data service.

    Args:
        agg_repo: Injected aggregated data repository.
        log_repo: Injected processing log repository.
        graph_repo: Injected graph repository.
        config_service: Injected processing config service.
        dashboard_repo: Injected dashboard repository for existence checks.

    Returns:
        DataService: Data service implementation.
    """
    from mkobi.services.data_service import DataService

    return DataService(
        agg_repo, log_repo, graph_repo, config_service, dashboard_repo, guard=guard
    )


async def get_accessible_dashboard_ids(
    user: UserRead = Depends(get_current_user_dependency),
    db: AsyncSession = Depends(get_db_dependency),
    dashboard_service: DashboardService = Depends(get_dashboard_service),
) -> list[UUID] | None:
    """Resolve the dashboard filter a collection route must apply.

    A collection route has no ``dashboard_id`` to bind, so it cannot
    resolve ``require_dashboard_read_access`` or ``check_dashboard_access``:
    both answer a per-dashboard question. This dependency answers the
    set-shaped one, and it is the only place the collection rule is
    written.

    The admin bypass lives here rather than arriving through
    ``check_dashboard_access``, because a collection route never reaches
    ``_check_access_with_session``.

    Args:
        user: Current authenticated user.
        db: Async database session.
        dashboard_service: Injected dashboard service.

    Returns:
        ``None`` when no dashboard filter applies, meaning the caller
        holds the ``admin`` role and is unrestricted. Otherwise the ids of
        the dashboards the caller may see; an empty list means no grant,
        which is an empty collection and not an error.
    """
    if user.role == UserRole.ADMIN:
        logger.info(
            "Accessible dashboards unrestricted by admin bypass: user_id=%s",
            user.id,
        )
        return None

    dashboards = await dashboard_service.get_user_dashboards(
        user_id=user.id,
        user_role=user.role,
        db=db,
    )
    return [dashboard.id for dashboard in dashboards]


# --- Combined dependencies ---


# Typed aliases for convenience
CurrentUser = Annotated[UserRead, Depends(get_current_user_dependency)]
AdminUser = Annotated[UserRead, Depends(require_admin_role)]
# Layout writes only: keeps ``PERMISSION_DENIED`` (DP-12-C) without retyping the
# shared guard every other consumer resolves.
LayoutAdminUser = Annotated[UserRead, Depends(require_layout_admin_role)]
EditorUser = Annotated[UserRead, Depends(require_editor_role)]
