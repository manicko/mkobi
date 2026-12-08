"""Commit-free coordination, ownership and compatibility checks for managed instances."""

from typing import Any, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.core.permissions import LayoutReadability, resolve_layout_readability
from mkobi.db.advisory_lock import acquire_dashboard_rebuild_lock
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.db.models.user import User
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.filter_repo import FilterRepository
from mkobi.db.repositories.layout_repo import LayoutRepository
from mkobi.interfaces.repository_interfaces import (
    IAccessRepository,
    IDashboardRepository,
    IFilterRepository,
    ILayoutRepository,
)
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageDataState,
)
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    PackageDataStatus,
    UserRole,
)
from mkobi.utils.exceptions import AppException


def package_binding(config: dict[str, Any] | None) -> DashboardPackageBinding | None:
    """Revalidate stored JSON via JSON mode, including strict B01 resource models."""
    import json

    value = config.get("package_binding") if isinstance(config, dict) else None
    return (
        DashboardPackageBinding.model_validate_json(json.dumps(value))
        if value
        else None
    )


def package_data_state(config: dict[str, Any] | None) -> DashboardPackageDataState:
    """Read the separate publication state without inventing a published contract."""
    value = config.get("package_data_state") if isinstance(config, dict) else None
    return cast(
        DashboardPackageDataState, DashboardPackageDataState.model_validate(value or {})
    )


def owned_name(dashboard_id: UUID, local_key: str) -> str:
    """Global host objects belong to a specific dashboard namespace."""
    return f"pkg.{dashboard_id}.{local_key}"


def assert_readable_configuration(
    config: dict[str, Any] | None,
) -> None:
    """Refuse serving stale aggregates/options under an incompatible definition.

    This is the pure compatibility condition behind
    :meth:`ManagedDashboardGuard.readable`: it inspects only the stored config
    and raises the same ``DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`` when the published
    data state is incompatible with the activated binding. Factoring it out lets
    the managed query snapshot re-check the identical condition against a
    scalar-loaded config without duplicating the rule, while
    :meth:`readable` keeps its exact exception and status for its legacy
    callers. It reads nothing from the session, so it holds no lock and performs
    no I/O.
    """
    binding = package_binding(config)
    state = package_data_state(config)
    if binding and (
        state.status == PackageDataStatus.REUPLOAD_REQUIRED
        or (
            state.published_contract_fingerprint is not None
            and state.published_contract_fingerprint
            != binding.data_contract_fingerprint
        )
    ):
        raise AppException(
            code=ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE,
            detail="Dashboard data requires reupload",
        )


async def read_dashboard_config(
    dashboard_id: UUID,
    db: AsyncSession,
) -> dict[str, Any] | None:
    """Read one dashboard's stored config and apply the compatibility rule.

    This is the single owner of the scalar-config read: both
    :meth:`ManagedDashboardGuard.readable` and
    ``DataService.dashboard_config`` call it, so the projection that tasks
    189/190 fought to make scalar cannot be turned back into an entity load at
    one site while the other stays scalar. The rule reads only
    ``Dashboard.config``, so it projects that single column by primary key
    instead of loading the entity; loading the entity fires every ``selectin``
    default on ``Dashboard`` (accesses, users, layout, graphs, aggregates,
    filters, processing config/logs and filter values), turning a read into the
    cascade those tasks bounded.

    A missing dashboard and a stored ``NULL`` config both yield ``None``;
    :func:`assert_readable_configuration` treats ``None`` as "no binding", so
    both short-circuit exactly as the pre-consolidation code did.

    It is deliberately narrow: no authorization, no coordination lock and no
    transaction ownership, because the two callers differ on exactly those --
    ``readable`` is reachable from read paths that check access separately, and
    ``DataService.dashboard_config`` runs after the route has already answered
    authentication. It owns the read and the rule, nothing else.
    """
    row = (
        await db.execute(select(Dashboard.config).where(Dashboard.id == dashboard_id))
    ).one_or_none()
    config = row.config if row is not None else None
    assert_readable_configuration(config)
    return config


class ManagedDashboardGuard:
    """Share the rebuild lock through the caller's eventual commit or rollback."""

    def __init__(
        self,
        actor_user_id: UUID | None = None,
        dashboard_repo: IDashboardRepository | None = None,
        dashboard_filter_repo: DashboardFilterRepository | None = None,
        filter_repo: IFilterRepository | None = None,
        layout_repo: ILayoutRepository | None = None,
        access_repo: IAccessRepository | None = None,
    ) -> None:
        self.actor_user_id = actor_user_id
        self.dashboard_repo = dashboard_repo or DashboardRepository()
        self.dashboard_filter_repo = (
            dashboard_filter_repo or DashboardFilterRepository()
        )
        self.filter_repo = filter_repo or FilterRepository()
        self.layout_repo = layout_repo or LayoutRepository()
        self.access_repo = access_repo or AccessRepository()

    async def authorize(
        self,
        db: AsyncSession,
        dashboard_id: UUID | None = None,
        permission: DashboardPermission = DashboardPermission.ADMIN,
        *,
        required: bool = True,
    ) -> None:
        """Column queries bypass stale ORM identity-map user and ACL snapshots."""
        if self.actor_user_id is None:
            if required:
                raise AppException(
                    code=ErrorCode.PERMISSION_DENIED,
                    detail="Authenticated actor required",
                )
            return
        row = (
            await db.execute(
                select(User.role, User.is_active, User.force_password_change).where(
                    User.id == self.actor_user_id
                )
            )
        ).one_or_none()
        if row is None or not row.is_active or row.force_password_change:
            raise AppException(
                code=ErrorCode.PERMISSION_DENIED,
                detail="Active authorized actor required",
            )
        if row.role == UserRole.ADMIN:
            return
        if dashboard_id is not None:
            effective = await db.scalar(
                select(DashboardAccess.permission).where(
                    DashboardAccess.user_id == self.actor_user_id,
                    DashboardAccess.dashboard_id == dashboard_id,
                )
            )
            levels = {
                DashboardPermission.VIEW: 0,
                DashboardPermission.EDIT: 1,
                DashboardPermission.ADMIN: 2,
            }
            if effective is not None and levels[effective] >= levels[permission]:
                return
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Insufficient package or dashboard permission",
        )

    async def lock_dashboard(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        permission: DashboardPermission = DashboardPermission.ADMIN,
        *,
        authorize: bool = True,
        timeout_ms: int | None = None,
        load_relationships: bool = True,
    ) -> Dashboard | None:
        """Authoritative reload follows bounded coordination, never the reverse."""
        if timeout_ms is None:
            await acquire_dashboard_rebuild_lock(db, dashboard_id)
        else:
            await acquire_dashboard_rebuild_lock(
                db, dashboard_id, timeout_ms=timeout_ms
            )
        query = select(Dashboard).where(Dashboard.id == dashboard_id)
        if not load_relationships:
            query = query.options(raiseload("*"))
        # The typecheck gate runs with follow_imports = "skip", so SQLAlchemy
        # results are Any here; the annotation asserts the runtime model contract.
        dashboard: Dashboard | None = await db.scalar(
            query.execution_options(populate_existing=True)
        )
        if authorize:
            await self.authorize(db, dashboard_id, permission, required=False)
        return dashboard

    @staticmethod
    def reject_reserved_name(name: str | None) -> None:
        """Reserve the complete owned namespace even for system administrators."""
        if isinstance(name, str) and name.startswith("pkg."):
            raise AppException(
                code=ErrorCode.PERMISSION_DENIED,
                detail="Package-owned names are reserved",
            )

    @staticmethod
    def reject_metadata(config: dict[str, Any] | None) -> None:
        """Generic configuration cannot supply lifecycle state, including explicit nulls."""
        if config and any(
            config.get(key) is not None
            for key in ("package_binding", "package_data_state")
        ):
            raise AppException(
                code=ErrorCode.PERMISSION_DENIED,
                detail="Package metadata requires package apply",
            )

    async def mutation(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        permission: DashboardPermission = DashboardPermission.ADMIN,
    ) -> Dashboard | None:
        """Protect all generic dashboard-owned mutations, including legacy aliases.

        The reload refuses every relationship. The returned instance is a
        scalar-only handle: accessing any relationship on it raises
        ``InvalidRequestError``, and the refusal sticks — collections that were
        loaded before the reload are expired rather than left populated — until
        the dashboard is loaded again. Callers must not traverse relationships;
        re-select or refresh the dashboard if one is genuinely needed. This
        check reads one scalar (``Dashboard.config``) and every caller only
        tests the returned object for absence, so loading the entity's
        ``selectin`` tree would materialise the dashboard's aggregate rows and
        the graphs that own them — for ``POST /api/v1/graphs`` that is a
        dashboard-wide read before the insert. Coordination, authorization, the
        package-managed refusal, transaction ownership and error behaviour are
        unchanged; ``lock_dashboard``'s metadata-only form is the one package
        apply already uses.
        """
        dashboard = await self.lock_dashboard(
            dashboard_id, db, permission, load_relationships=False
        )
        if dashboard is not None and package_binding(dashboard.config) is not None:
            raise AppException(
                code=ErrorCode.PERMISSION_DENIED,
                detail="Use package apply to change managed definitions",
            )
        return dashboard

    async def global_mutation(
        self,
        object_id: UUID,
        db: AsyncSession,
        *,
        layout: bool = False,
        name: str | None = None,
    ) -> None:
        """Inspect every shared reference and acquire dashboard locks in UUID order."""
        self.reject_reserved_name(name)
        repo = self.layout_repo if layout else self.filter_repo
        obj = await repo.get(object_id, db)
        if obj is not None:
            await db.refresh(obj)
            self.reject_reserved_name(obj.name)
        references = (
            await self.layout_repo.get_dashboard_ids_for_layout(object_id, db)
            if layout
            else await self.dashboard_filter_repo.get_filter_dashboards(object_id, db)
        )
        for dashboard_id in sorted(set(references), key=str):
            await self.mutation(dashboard_id, db)
        current = (
            await self.layout_repo.get_dashboard_ids_for_layout(object_id, db)
            if layout
            else await self.dashboard_filter_repo.get_filter_dashboards(object_id, db)
        )
        if set(current) != set(references):
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="References changed; retry mutation",
            )
        await self.authorize(db, required=False)

    async def attachment(
        self, object_id: UUID | None, db: AsyncSession, *, layout: bool = False
    ) -> None:
        """Owned globals cannot be attached through generic dashboard/binding operations.

        For a layout the object must exist and the actor must be able to read it
        against its **whole** referencing set: a global administrator may bind
        any layout, including an unbound draft, and everyone else needs ``VIEW``
        on at least one referencing dashboard. The reserved ``pkg.`` namespace is
        refused first. Package-owned application keeps its own service path and
        never calls this gate, and the filter-binding contract is unchanged.
        """
        if object_id is None:
            return
        obj = await (self.layout_repo if layout else self.filter_repo).get(
            object_id, db
        )
        if obj is not None:
            await db.refresh(obj)
            self.reject_reserved_name(obj.name)
        if not layout:
            return
        if obj is None:
            raise AppException(
                code=ErrorCode.LAYOUT_NOT_FOUND, detail="Layout not found"
            )
        await self.authorize_layout_reference(object_id, db)

    async def authorize_layout_reference(
        self, layout_id: UUID, db: AsyncSession
    ) -> None:
        """Require existing read access before a generic dashboard binds a layout.

        The whole referencing set is read once and intersected with the actor's
        grant set in one query, so the verdict never costs a query per
        dashboard. A global administrator passes immediately, including for an
        unbound draft. For everyone else an unbound layout and a referenced but
        unreadable layout are both refused: the layout exists, so the refusal is
        a ``403`` rather than a not-found that would hide it.
        """
        if self.actor_user_id is None:
            raise AppException(
                code=ErrorCode.PERMISSION_DENIED,
                detail="Authenticated actor required",
            )
        role = await db.scalar(select(User.role).where(User.id == self.actor_user_id))
        references = set(
            await self.layout_repo.get_dashboard_ids_for_layout(layout_id, db)
        )
        accessible: set[UUID] = set()
        if role != UserRole.ADMIN and references:
            accessible = await self.access_repo.get_accessible_dashboard_ids(
                self.actor_user_id, list(references), db
            )
        if (
            resolve_layout_readability(role, references, accessible)
            is not LayoutReadability.READABLE
        ):
            raise AppException(
                code=ErrorCode.PERMISSION_DENIED,
                detail="You do not have read access to this layout",
            )

    async def readable(self, dashboard_id: UUID, db: AsyncSession) -> None:
        """Never serve stale aggregates or options under an incompatible definition.

        The rule and its single-column projection live in
        :func:`read_dashboard_config`, which both this guard and
        ``DataService.dashboard_config`` call. This method adds nothing to it:
        no access check, no lock, no commit -- its callers answer those on their
        own paths, and this call keeps their established exception and ordering.
        """
        await read_dashboard_config(dashboard_id, db)

    async def legacy_upload(
        self, dashboard_id: UUID, db: AsyncSession
    ) -> Dashboard | None:
        """Used at admission and independently under the worker rebuild lock."""
        # The typecheck gate runs with follow_imports = "skip", so SQLAlchemy
        # results are Any here; the annotation asserts the runtime model contract.
        dashboard: Dashboard | None = await db.scalar(
            select(Dashboard)
            .where(Dashboard.id == dashboard_id)
            .execution_options(populate_existing=True)
        )
        if dashboard is not None:
            if package_binding(dashboard.config) is not None:
                raise AppException(
                    code=ErrorCode.PERMISSION_DENIED,
                    detail="Managed dashboard ingestion is not available through legacy uploads",
                )
        return dashboard

    async def capture_owned_globals(
        self, dashboard: Dashboard, db: AsyncSession
    ) -> tuple[list[UUID], list[UUID]]:
        """Capture only mapped objects verified against their instance ownership.

        The check needs two scalars per owned global -- its id and its name -- so
        it projects them by primary key instead of loading the entity. Loading a
        ``Filter`` or ``Layout`` fires the mapper's ``selectin`` back-reference to
        ``dashboards``, and each loaded ``Dashboard`` re-fires its nine
        ``selectin`` relationships, including the retained aggregate volume. A
        missing object is skipped and an ownership mismatch raises the same
        ``Package ownership drift`` error as the entity read did. Authorization
        stays unchanged.
        """
        binding = package_binding(dashboard.config)
        filters: list[UUID] = []
        layouts: list[UUID] = []
        if binding is not None:
            await self.authorize(db, dashboard.id)
            for mapping, model, captured in (
                (binding.runtime_ids.filters, Filter, filters),
                (binding.runtime_ids.layouts, Layout, layouts),
            ):
                for key, object_id in mapping.items():
                    row = (
                        await db.execute(
                            select(model.id, model.name).where(model.id == object_id)
                        )
                    ).one_or_none()
                    if row is None:
                        continue
                    if row.name != owned_name(dashboard.id, key):
                        raise AppException(
                            code=ErrorCode.VALIDATION_ERROR,
                            detail="Package ownership drift",
                        )
                    captured.append(object_id)
        return filters, layouts

    async def cleanup_owned_globals(
        self,
        captured: tuple[list[UUID], list[UUID]],
        db: AsyncSession,
    ) -> None:
        """Delete only captured owned globals with no remaining references; caller commits."""
        filters, layouts = captured
        for object_id in filters:
            if not await self.dashboard_filter_repo.get_filter_dashboards(
                object_id, db
            ):
                await self.filter_repo.delete(object_id, db)
        for object_id in layouts:
            if not await self.layout_repo.get_dashboard_ids_for_layout(object_id, db):
                await self.layout_repo.delete(object_id, db)
