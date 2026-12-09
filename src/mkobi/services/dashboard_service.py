"""Dashboard management service.

Provides business logic for CRUD operations with dashboards.

All operations are performed through injected repositories with validation,
permission checking, and logging.

Implements IDashboardService interface for dependency injection.
"""

import json
import logging
from typing import Any, cast
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.core.permissions import (
    PERMISSION_LEVELS,
    DashboardSubject,
    normalise_role,
    resolve_effective_permission,
)
from mkobi.db.models import dashboard as dashboard_model
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.interfaces.repository_interfaces import (
    IAccessRepository,
    IDashboardRepository,
)
from mkobi.interfaces.service_interfaces import IDashboardService
from mkobi.models.dashboard import (
    DashboardConfig,
    DashboardRead,
    DashboardSummary,
    EffectiveFilters,
)
from mkobi.models.enums import DashboardPermission, ErrorCode, UserRole
from mkobi.models.layout import LayoutRead
from mkobi.services.effective_filters import (
    publish_filter_readiness,
    resolve_effective_filters,
)
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    package_binding,
)
from mkobi.utils.exceptions import AppException, PermissionDeniedException

logger = logging.getLogger(__name__)


# PostgreSQL's ``foreign_key_violation`` SQLSTATE. Only the two referenced
# constraints below are classified; every other integrity violation keeps its
# existing mapping (or reaches the central 500 contract).
_FOREIGN_KEY_VIOLATION_SQLSTATE = "23503"
_LAYOUT_REFERENCE_CONSTRAINT = "dashboards_layout_id_fkey"
_LAYOUT_REFERENCE_TABLE = "dashboards"
_LAYOUT_REFERENCE_COLUMN = "layout_id"
_USER_REFERENCE_CONSTRAINT = "dashboard_access_user_id_fkey"
_USER_REFERENCE_TABLE = "dashboard_access"
_USER_REFERENCE_COLUMN = "user_id"


def _driver_error_chain(exc: IntegrityError) -> list[object]:
    """The wrapped driver errors, walking from SQLAlchemy's ``orig`` outward.

    ``sqlalchemy.exc.IntegrityError.orig`` is the DBAPI adapter error. For
    asyncpg that adapter wrapper copies only ``sqlstate``/``pgcode``; the
    PostgreSQL ``constraint_name``/``table_name``/``column_name`` fields live on
    the asyncpg error it was raised from (``orig.__cause__``). The chain is
    bounded so a cyclic or pathologically deep cause graph cannot loop.
    """
    chain: list[object] = []
    current: object | None = getattr(exc, "orig", None)
    while current is not None and len(chain) < 8:
        if any(current is seen for seen in chain):
            break
        chain.append(current)
        current = getattr(current, "__cause__", None)
    return chain


def _driver_text(cause: object, attribute: str) -> str | None:
    """A non-empty string attribute of a driver error, else ``None``."""
    value = getattr(cause, attribute, None)
    if isinstance(value, str) and value:
        return value
    return None


def _driver_sqlstate(exc: IntegrityError) -> str | None:
    """The SQLSTATE from the first driver error in the chain that carries one."""
    for cause in _driver_error_chain(exc):
        for attribute in ("sqlstate", "pgcode"):
            value = _driver_text(cause, attribute)
            if value is not None:
                return value
    return None


def _reference_identity(
    exc: IntegrityError,
) -> tuple[str | None, str | None, str | None]:
    """The first constraint/table/column identity carried by the driver chain.

    Each field is resolved independently, so a partially populated wrapper still
    contributes and the asyncpg cause supplies the rest.
    """
    constraint = table = column = None
    for cause in _driver_error_chain(exc):
        if constraint is None:
            constraint = _driver_text(cause, "constraint_name")
        if table is None:
            table = _driver_text(cause, "table_name")
        if column is None:
            column = _driver_text(cause, "column_name")
    return constraint, table, column


def _is_named_foreign_key_violation(
    exc: IntegrityError,
    *,
    constraint: str,
    table: str,
    column: str,
) -> bool:
    """Prove the failure is the named reference foreign key and nothing else.

    The reference is identified from the driver error itself: the asyncpg
    exception carries ``constraint_name``/``table_name``/``column_name`` even
    when the SQLAlchemy adapter dropped the constraint name from its wrapper. A
    different SQLSTATE, constraint, table or column is never matched.

    Fail-safe: when the specific reference cannot be proven the failure is not
    converted, so an unrelated integrity violation stays visible instead of
    being reported as a missing sibling reference.
    """
    if getattr(exc, "is_disconnect", False):
        return False
    if _driver_sqlstate(exc) != _FOREIGN_KEY_VIOLATION_SQLSTATE:
        return False
    found_constraint, found_table, found_column = _reference_identity(exc)
    if found_constraint is not None:
        return found_constraint == constraint
    # Without a constraint name the reference is proven only by the exact table
    # *and* column: a table alone cannot separate sibling foreign keys (for
    # example ``dashboards.layout_id`` from ``dashboards.created_by``).
    if found_table is None or found_column is None:
        return False
    return found_table == table and found_column == column


def _resolve_permission(permission: DashboardPermission | str) -> DashboardPermission:
    """Normalise and validate a dashboard permission name.

    Accepts either a :class:`DashboardPermission` member or the stored string.
    The string is normalised (``strip()`` + ``lower()``) and resolved against
    the enum. An unrecognised name **fails loudly** with :class:`AppException`
    and ``VALIDATION_ERROR`` rather than being silently accepted under the
    requested name.

    Args:
        permission: Access level as an enum member or a string.

    Returns:
        The matching DashboardPermission member.

    Raises:
        AppException: If the name is not a member of DashboardPermission.
    """
    if isinstance(permission, DashboardPermission):
        return permission
    normalised = str(permission).strip().lower()
    try:
        return DashboardPermission(normalised)
    except ValueError:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail=f"Invalid access level: '{permission}'",
        ) from None


class DashboardService(IDashboardService):
    """Dashboard service class."""

    def __init__(
        self,
        dashboard_repo: IDashboardRepository,
        access_repo: IAccessRepository,
        guard: ManagedDashboardGuard | None = None,
        dashboard_filter_repo: DashboardFilterRepository | None = None,
        dashboard_filter_values_repo: DashboardFilterValuesRepository | None = None,
        aggregated_data_repo: AggregatedDataRepository | None = None,
    ) -> None:
        """Initialize service with injected repositories.

        Args:
            dashboard_repo: Dashboard repository instance.
            access_repo: Access repository instance.
            guard: Managed-dashboard guard; a default one is built from
                ``dashboard_repo`` when omitted.
            dashboard_filter_repo: Repository owning the bound-filter read. A
                default instance is built when omitted, so existing direct
                constructions keep working and ``api/deps.py`` needs no change.
            dashboard_filter_values_repo: Repository owning the published-option
                existence probe (the readiness rule's first arm). A stateless
                default instance is built when omitted.
            aggregated_data_repo: Repository owning the aggregate presence probe
                (the readiness rule's degraded arm). A stateless default
                instance is built when omitted.
        """
        self.guard = guard or ManagedDashboardGuard(dashboard_repo=dashboard_repo)
        self.dashboard_repo = dashboard_repo
        self.access_repo = access_repo
        self.dashboard_filter_repo = (
            dashboard_filter_repo or DashboardFilterRepository()
        )
        self.dashboard_filter_values_repo = (
            dashboard_filter_values_repo or DashboardFilterValuesRepository()
        )
        self.aggregated_data_repo = aggregated_data_repo or AggregatedDataRepository()
        logger.debug("DashboardService initialized with injected repositories")

    async def create_dashboard(
        self,
        name: str,
        config: dict[str, Any],
        owner_id: UUID,
        db: AsyncSession,
        description: str | None = None,
        layout_id: UUID | None = None,
    ) -> DashboardRead:
        """Create new dashboard.

        Args:
            name: Dashboard name.
            config: Dashboard configuration in JSON-compatible dict format.
            owner_id: Owner user identifier.
            db: Async database session.
            description: Optional dashboard description.
            layout_id: Optional layout identifier.

        Returns:
            DashboardRead: Created dashboard model.

        Raises:
            ValueError: If configuration is incorrect.
            SQLAlchemyError: On database error.
        """
        self.guard.reject_metadata(config)
        await self.guard.authorize(db, required=False)
        await self.guard.attachment(layout_id, db, layout=True)
        config_obj = DashboardConfig(**config)
        self._validate_config(config_obj)

        try:
            # Create dashboard through repository
            dashboard_obj = await self.dashboard_repo.create(
                db=db,
                name=name,
                config=config_obj.model_dump(),
                created_by=owner_id,
                description=description,
                layout_id=layout_id,
            )

            if dashboard_obj is None:
                raise ValueError("Failed to create dashboard")

            logger.info(
                "Dashboard created: id=%s, name=%s",
                dashboard_obj.id,
                dashboard_obj.name,
            )

            # Grant admin permission to owner if access_repo is available
            if self.access_repo is not None:
                await self.access_repo.grant_access(
                    db=db,
                    user_id=owner_id,
                    dashboard_id=dashboard_obj.id,
                    permission=DashboardPermission.ADMIN,
                )

            logger.info(
                "Admin access granted: user_id=%s, dashboard_id=%s",
                owner_id,
                dashboard_obj.id,
            )

            # Convert to Pydantic model with layout data
            return await self._dashboard_to_read(
                dashboard_obj, db, DashboardPermission.ADMIN
            )

        except ValueError:
            # Validation errors don't require rollback (transaction not started)
            raise
        except IntegrityError as exc:
            await db.rollback()
            if layout_id is not None and _is_named_foreign_key_violation(
                exc,
                constraint=_LAYOUT_REFERENCE_CONSTRAINT,
                table=_LAYOUT_REFERENCE_TABLE,
                column=_LAYOUT_REFERENCE_COLUMN,
            ):
                logger.warning(
                    "Referenced layout vanished while binding: layout_id=%s",
                    layout_id,
                )
                raise AppException(
                    code=ErrorCode.LAYOUT_NOT_FOUND,
                    detail="Layout not found",
                    details={"layout_id": str(layout_id)},
                ) from exc
            raise
        except Exception as e:
            await db.rollback()
            logger.error(
                "Error creating dashboard name=%s, owner_id=%s: %s",
                name,
                owner_id,
                e,
            )
            raise

    async def get_dashboard(
        self,
        dashboard_id: UUID,
        user_id: UUID,
        db: AsyncSession,
        user_role: str | None = None,
    ) -> DashboardRead | None:
        """Get a dashboard by ID with access control.

        Args:
            dashboard_id: UUID of the dashboard to retrieve.
            user_id: UUID of the requesting user.
            db: Async database session.
            user_role: Role of the requesting user (for the admin override).

        Returns:
            DashboardRead if the dashboard exists and access is allowed.
            None if the dashboard does not exist.

        Raises:
            PermissionDeniedException: If the dashboard exists but the user
                does not have access to it.
            AppException: ``VALIDATION_ERROR`` if ``user_role`` is not a role.
        """
        role = normalise_role(user_role)
        dashboard_obj = await self.dashboard_repo.get(dashboard_id, db)
        if dashboard_obj is None:
            logger.warning("Dashboard not found: id=%s", dashboard_id)
            return None

        stored_permission = None
        if self.access_repo is not None:
            stored_permission = await self.access_repo.check_access(
                user_id, dashboard_id, db
            )

        effective = resolve_effective_permission(role, stored_permission)
        if effective is None:
            logger.warning(
                "Access denied: user_id=%s, dashboard_id=%s",
                user_id,
                dashboard_id,
            )
            raise PermissionDeniedException("Access denied")

        logger.info(
            "Dashboard accessed: id=%s, user_id=%s, permission=%s, provenance=%s",
            dashboard_id,
            user_id,
            effective.permission,
            effective.provenance,
        )

        try:
            return await self._dashboard_to_read(
                dashboard_obj, db, effective.permission
            )
        except Exception as e:
            logger.error(
                "Error in get_dashboard for dashboard_id=%s: %s",
                dashboard_obj.id,
                e,
                exc_info=True,
            )
            raise

    async def get_user_dashboards(
        self,
        user_id: UUID,
        db: AsyncSession,
        user_role: str | None = None,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[DashboardSummary]:
        """Get user dashboards with their resolved access permission.

        Every row reports the same effective grant the detail and update
        surfaces resolve for this principal: a global administrator reports the
        ``ADMIN`` override even without a stored access row, and everyone else
        reports exactly the stored dashboard grant.

        Args:
            user_id: User ID.
            db: Async database session.
            user_role: User role (for the admin override).
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            list[DashboardSummary]: List of user dashboards with permission.

        Raises:
            AppException: ``VALIDATION_ERROR`` if ``user_role`` is not a role.
        """
        role = normalise_role(user_role)
        is_admin = role is UserRole.ADMIN

        dashboards_with_permission = await self.dashboard_repo.get_by_user(
            user_id, db, is_admin=is_admin, limit=limit, skip=skip
        )
        result: list[DashboardSummary] = []
        for dashboard, stored_permission in dashboards_with_permission:
            effective = resolve_effective_permission(role, stored_permission)
            if effective is None:
                # The access query only returns dashboards with a stored grant
                # for non-admins, so this is unreachable; skipping rather than
                # inventing a permission keeps the resolver the only authority.
                logger.warning(
                    "Skipping dashboard without a resolved grant: "
                    "dashboard_id=%s, user_id=%s",
                    dashboard.id,
                    user_id,
                )
                continue
            result.append(
                DashboardSummary(
                    id=dashboard.id,
                    name=dashboard.name,
                    description=dashboard.description,
                    permission=effective.permission,
                    created_at=dashboard.created_at,
                )
            )
        return result

    async def update_dashboard(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        subject: DashboardSubject,
        update_data: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> DashboardRead | None:
        """Update dashboard for an authenticated subject.

        Authorization is resolved from the subject *before* the dashboard row is
        read, so a caller without edit rights is refused whether or not the
        dashboard exists. The response reports the same effective grant the list
        and detail surfaces resolve for this principal. There is no
        caller-supplied permission label anywhere on this path.

        Args:
            dashboard_id: Dashboard ID.
            db: Async database session.
            subject: Authenticated principal (identity and role).
            update_data: Data for update (config, layout_id, etc.).
            config: Configuration (optional, for backward compatibility).

        Returns:
            DashboardRead or None if not found.
        """
        stored_permission = None
        if self.access_repo is not None:
            stored_permission = await self.access_repo.check_access(
                subject.user_id, dashboard_id, db
            )
        effective = resolve_effective_permission(subject.role, stored_permission)
        if (
            effective is None
            or PERMISSION_LEVELS[effective.permission]
            < PERMISSION_LEVELS[DashboardPermission.EDIT]
        ):
            logger.warning(
                "Update denied: user_id=%s, dashboard_id=%s",
                subject.user_id,
                dashboard_id,
            )
            raise PermissionDeniedException("Access denied")

        await self.guard.mutation(dashboard_id, db, DashboardPermission.EDIT)
        if update_data is None:
            data = {}
        elif hasattr(update_data, "model_dump"):
            data = update_data.model_dump(exclude_unset=True)
        elif hasattr(update_data, "dict"):
            data = update_data.dict(exclude_unset=True)
        else:
            data = dict(update_data)

        # Handle config parameter if provided
        if config is not None:
            data["config"] = config

        if not data:
            logger.warning(
                "No data for dashboard update: dashboard_id=%s", dashboard_id
            )
            return None

        self.guard.reject_metadata(data.get("config"))
        if "layout_id" in data:
            await self.guard.attachment(data["layout_id"], db, layout=True)

        # Validate configuration if provided
        config_to_validate = data.get("config")
        if config_to_validate:
            if isinstance(config_to_validate, dict):
                config_to_validate = DashboardConfig(**config_to_validate)
            self._validate_config(config_to_validate)

        bound_layout_id = data.get("layout_id")
        try:
            updated = await self.dashboard_repo.update(
                dashboard_id,
                db,
                **data,
            )
            if updated is None:
                return None
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            # The foreign key stays authoritative: a layout that vanished
            # between the pre-write read and the flush/commit is reported as the
            # typed missing reference, never as an unrelated conflict or a 500.
            if bound_layout_id is not None and _is_named_foreign_key_violation(
                exc,
                constraint=_LAYOUT_REFERENCE_CONSTRAINT,
                table=_LAYOUT_REFERENCE_TABLE,
                column=_LAYOUT_REFERENCE_COLUMN,
            ):
                logger.warning(
                    "Referenced layout vanished while binding: layout_id=%s",
                    bound_layout_id,
                )
                raise AppException(
                    code=ErrorCode.LAYOUT_NOT_FOUND,
                    detail="Layout not found",
                    details={"layout_id": str(bound_layout_id)},
                ) from exc
            raise

        return await self._dashboard_to_read(updated, db, effective.permission)

    async def delete_dashboard(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> bool:
        """Delete a dashboard and its verified unreferenced owned globals atomically."""
        try:
            dashboard = await self.guard.lock_dashboard(
                dashboard_id, db, load_relationships=False
            )
            if dashboard is None:
                return False
            captured = await self.guard.capture_owned_globals(dashboard, db)
            result = await self.dashboard_repo.delete(dashboard_id, db)
            await db.flush()
            await self.guard.cleanup_owned_globals(captured, db)
            await db.commit()
            return bool(result)
        except Exception:
            await db.rollback()
            raise

    async def get_all_dashboards(
        self,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[DashboardRead]:
        """Get dashboards, optionally bounded.

        The admin list maps every row through ``_dashboard_to_read`` only to be
        projected into ``DashboardAdmin``, which drops ``config`` entirely. It
        therefore opts out of the effective-filter projection explicitly: one
        binding statement per dashboard for a payload nobody reads would be the
        read-budget regression the performance plans close.

        Args:
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            list[DashboardRead]: List of dashboards without the projection.
        """
        dashboards = await self.dashboard_repo.get_all(db, limit=limit, skip=skip)
        result = []
        for dashboard in dashboards:
            result.append(
                await self._dashboard_to_read(
                    dashboard,
                    db,
                    DashboardPermission.VIEW,
                    include_effective_filters=False,
                )
            )
        return result

    async def grant_access(
        self,
        dashboard_id: UUID,
        user_id: UUID,
        permission: DashboardPermission,
        db: AsyncSession,
    ) -> bool:
        """Grant user access to dashboard.

        Args:
            dashboard_id: Dashboard ID.
            user_id: User ID.
            permission: Access level (``DashboardPermission`` member).
            db: Async database session.

        Returns:
            bool: True if access granted.
        """
        resolved_permission = _resolve_permission(permission)

        # Check dashboard existence. A missing dashboard is a not-found at the
        # boundary, not a validation fault: the caller named a resource that is
        # not there. Raising the project's not-found exception keeps the route
        # from having to translate a bare ValueError, and it is reachable by an
        # administrator because the admin-role bypass grants before existence is
        # ever consulted.
        dashboard_obj = await self.dashboard_repo.get(dashboard_id, db)
        if dashboard_obj is None:
            raise AppException(
                code=ErrorCode.DASHBOARD_NOT_FOUND,
                detail="Dashboard not found",
                details={"dashboard_id": str(dashboard_id)},
            )

        if self.access_repo is None:
            raise ValueError("access_repo is required for grant_access")

        # Grant access through repository. The user foreign key stays
        # authoritative: an unknown or concurrently removed user is reported as
        # the typed missing reference, never as an unrelated conflict or a 500.
        try:
            await self.access_repo.grant_access(
                db=db,
                user_id=user_id,
                dashboard_id=dashboard_id,
                permission=resolved_permission,
            )
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            if _is_named_foreign_key_violation(
                exc,
                constraint=_USER_REFERENCE_CONSTRAINT,
                table=_USER_REFERENCE_TABLE,
                column=_USER_REFERENCE_COLUMN,
            ):
                logger.warning(
                    "Referenced user vanished while granting access: user_id=%s",
                    user_id,
                )
                raise AppException(
                    code=ErrorCode.USER_NOT_FOUND,
                    detail="User not found",
                    details={"user_id": str(user_id)},
                ) from exc
            raise

        logger.info(
            "Access granted: user_id=%s, dashboard_id=%s, permission=%s",
            user_id,
            dashboard_id,
            permission,
        )

        return True

    async def revoke_access(
        self,
        dashboard_id: UUID,
        user_id: UUID,
        db: AsyncSession,
    ) -> bool:
        """Revoke user access to dashboard.

        Args:
            dashboard_id: Dashboard ID.
            user_id: User ID.
            db: Async database session.

        Returns:
            True if access was revoked, False if record not found.
        """
        if self.access_repo is None:
            raise ValueError("access_repo is required for revoke_access")

        result = await self.access_repo.revoke_access(
            user_id=user_id, dashboard_id=dashboard_id, db=db
        )

        if result:
            await db.commit()
            logger.info(
                "Access revoked: user_id=%s, dashboard_id=%s",
                user_id,
                dashboard_id,
            )
        else:
            logger.warning(
                "Access record not found for revocation: user_id=%s, dashboard_id=%s",
                user_id,
                dashboard_id,
            )

        return bool(result)

    async def get_dashboard_access_list(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        limit: int | None = None,
        skip: int = 0,
    ) -> list[dict[str, Any]]:
        """Get access records for a dashboard, optionally bounded.

        Args:
            dashboard_id: Dashboard ID.
            db: Async database session.
            limit: Optional maximum number of rows; ``None`` returns all.
            skip: Number of rows to skip (offset).

        Returns:
            List of access records as dictionaries.
        """
        if self.access_repo is None:
            raise ValueError("access_repo is required for get_dashboard_access_list")

        try:
            access_records = await self.access_repo.get_by_dashboard(
                dashboard_id=dashboard_id, db=db, limit=limit, skip=skip
            )

            return [
                {
                    "user_id": str(record.user_id),
                    "dashboard_id": str(record.dashboard_id),
                    "permission": record.permission,
                }
                for record in access_records
            ]
        except Exception as e:
            logger.error(
                "Error getting access list for dashboard id=%s: %s",
                dashboard_id,
                e,
            )
            raise

    # --- Helper methods ---

    def _validate_config(self, config: DashboardConfig) -> None:
        """Validate dashboard configuration."""
        if not config.graph_types:
            logger.error("Dashboard configuration missing graph types")
            raise ValueError(
                "Dashboard configuration must contain at least one graph type"
            )

    async def _dashboard_to_read(
        self,
        dashboard_obj: dashboard_model.Dashboard,
        db: AsyncSession,
        permission: DashboardPermission | None = None,
        *,
        include_effective_filters: bool = True,
    ) -> DashboardRead:
        """Convert dashboard ORM model to Pydantic DashboardRead model.

        This method injects the `permission` field into DashboardRead, which is NOT
        present in the database schema. The permission is determined at runtime based
        on the requesting user's access level and passed explicitly to this method.

        It is also the assembly anchor of the additive effective-filter
        projection (reconciliation F2: the route stays a thin wrapper). The
        projection is assembled from the stored config plus one dashboard-scoped
        binding read, and published as ``DashboardRead.effective_filters``. It
        never mutates the stored ``config`` and never raises because of an
        unmappable or conflicting stored definition: conflicts are data.

        Args:
            dashboard_obj: Dashboard ORM model instance from database.
            db: Async database session used for the one binding read.
            permission: User's permission level for this dashboard. If not provided,
                defaults to DashboardPermission.VIEW.
            include_effective_filters: ``False`` opts a caller out (the admin
                list, whose payload drops ``config``); it publishes ``None`` and
                issues no additional statement.

        Returns:
            DashboardRead: Pydantic model with permission and projection injected.
        """
        # Handle config which might be None or empty dict
        config_data = dashboard_obj.config
        if config_data is None or config_data == {}:
            config = DashboardConfig(graph_types=["bar"])
        else:
            config = DashboardConfig.model_validate_json(json.dumps(config_data))

        # Use default permission if not provided
        perm_value = permission if permission is not None else DashboardPermission.VIEW

        effective_filters = await self._effective_filters(
            dashboard_obj.id, config_data, config, db, include_effective_filters
        )

        dashboard_dict = {
            "id": dashboard_obj.id,
            "name": dashboard_obj.name,
            "description": dashboard_obj.description,
            "config": config,
            "permission": perm_value,
            "effective_filters": effective_filters,
            "layout_id": dashboard_obj.layout_id,
            "created_at": dashboard_obj.created_at,
            "updated_at": dashboard_obj.updated_at,
        }
        # Add layout if present
        if dashboard_obj.layout:
            dashboard_dict["layout"] = LayoutRead.model_validate(dashboard_obj.layout)
        return cast(DashboardRead, DashboardRead.model_validate(dashboard_dict))

    async def _effective_filters(
        self,
        dashboard_id: UUID,
        config_data: dict[str, Any] | None,
        config: DashboardConfig,
        db: AsyncSession,
        include: bool,
    ) -> EffectiveFilters | None:
        """Resolve the effective-filter projection, or ``None`` when not applicable.

        A package-bound dashboard publishes ``None`` and issues no binding
        query: the package binding and the managed query API stay authoritative,
        and resolving package-owned filter rows as legacy definitions would
        publish a second, duplicate contract for the same fields.

        The standalone path publishes the readiness verdict per definition from
        the one rule in ``services.effective_filters``: the option vocabulary is
        probed once for every published definition (one grouped statement) and
        the aggregate presence statement is issued only for a definition the
        vocabulary is silent about. Nothing is cached, so a rebuild needs no
        invalidation protocol on the server; the client still invalidates the
        cached detail on upload completion, because it would otherwise keep
        rendering the availability the previous generation published.
        """
        if not include:
            return None
        if package_binding(config_data) is not None:
            return None
        bound = await self.dashboard_filter_repo.get_bound_filter_definitions(
            dashboard_id, db
        )
        resolved = resolve_effective_filters(config.filters, bound)
        definitions = await publish_filter_readiness(
            resolved.definitions,
            dashboard_id=dashboard_id,
            bound_filters=bound,
            vocabulary=self.dashboard_filter_values_repo,
            presence=self.aggregated_data_repo,
            db=db,
        )
        return EffectiveFilters(definitions=definitions, conflicts=resolved.conflicts)
