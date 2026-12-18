"""Commit-free package preview and reconciliation over flush-only repositories."""

from typing import Any, cast
from uuid import UUID, uuid4, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.config import get_config
from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    PackageChartDefinition,
    stored_graph_identity,
)
from mkobi.dashboard_packages.registry import (
    ensure_package_available,
    load_dashboard_package,
    load_package_release,
)
from mkobi.dashboard_packages.release import (
    ValidatedDashboardPackage,
    validated_release_identifier,
)
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_template_release_repo import (
    DashboardTemplateReleaseRepository,
)
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.processing_config_repo import ProcessingConfigRepository
from mkobi.interfaces.service_interfaces import IDashboardPackageService
from mkobi.models.dashboard import DashboardConfig
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackageApplyResult,
    DashboardPackageBinding,
    DashboardPackageChange,
    DashboardPackageDataState,
    DashboardPackagePreview,
    DashboardPackagePreviewRequest,
    DashboardPackageRuntimeIds,
    definition_fingerprints,
)
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    FilterType,
    GraphType,
    OrientationEnum,
    PackageChartKind,
    PackageControlKind,
    PackageDataStatus,
    PackageDiffAction,
    PackageEntityKind,
)
from mkobi.models.types import ProcessingSettingsModel
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    owned_name,
    package_binding,
    package_data_state,
)
from mkobi.utils.exceptions import AppException

# Labels, package versions and titles deliberately do not participate in identity.
PACKAGE_RUNTIME_NAMESPACE = UUID("14aac124-d472-518d-807c-7157d1066b1c")


def runtime_id(dashboard_id: UUID, package_key: str, kind: str, local_key: str) -> UUID:
    """Derive initial identities from immutable package-local keys."""
    return uuid5(
        PACKAGE_RUNTIME_NAMESPACE, f"{dashboard_id}:{package_key}:{kind}:{local_key}"
    )


# Freshness inspection reads only the columns ownership/diffing needs. Selecting an
# ORM entity would trigger its selectin relationships, materializing retained
# aggregates (Graph.aggregated_data) and the dashboards that own them.
_GRAPH_DIFF_COLUMNS = (
    Graph.dashboard_id,
    Graph.name,
    Graph.type,
    Graph.dimensions,
    Graph.metrics,
    Graph.config,
)
_FILTER_DIFF_COLUMNS = (Filter.name, Filter.type, Filter.config)
_LAYOUT_DIFF_COLUMNS = (Layout.name, Layout.definition)
_PROCESSING_DIFF_COLUMNS = (ProcessingConfig.settings,)


def _stored_graph_local_key(chart: PackageChartDefinition) -> str:
    """The stored graph's local key: an explicit declaration, else the chart's own id."""
    return chart.stored_graph_key


def _graph_projection(
    definition: DashboardPackageDefinition,
) -> dict[str, dict[str, Any]]:
    """Project only declared host keys; complete chart semantics stay in the root snapshot.

    Charts that declare one stored graph share one projection entry, so the
    projection, the runtime-id derivation and duplicate detection are keyed by
    the stored-graph identity rather than by the chart id. The first declaring
    chart names the row; display name and title are not identity, and the
    definition contract already refuses a share whose data identity disagrees.
    """
    measures = {item.id: item.field for item in definition.metrics.measures}
    projected: dict[str, dict[str, Any]] = {}
    shared: dict[
        str, tuple[bool, tuple[str, ...], tuple[str, ...], OrientationEnum]
    ] = {}
    for chart in definition.charts:
        key = _stored_graph_local_key(chart)
        identity = stored_graph_identity(chart)
        if shared.setdefault(key, identity) != identity:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Charts sharing a stored graph must declare one data identity",
            )
        if key in projected:
            continue
        metrics = [measures[item] for item in chart.measure_ids]
        projected[key] = {
            "name": chart.title,
            "type": GraphType.SCATTER
            if chart.kind == PackageChartKind.SCATTER
            else GraphType.BAR,
            "dimensions": chart.dimensions,
            "metrics": metrics,
            "config": {
                "title": chart.title,
                "orientation": chart.orientation,
                "metrics": metrics,
            },
        }
    return projected


def _filter_projection(
    definition: DashboardPackageDefinition, dashboard_id: UUID
) -> dict[str, dict[str, Any]]:
    """Retain field-backed option identities without converting parameters to row predicates."""
    projected: dict[str, dict[str, Any]] = {}
    for control in definition.filters:
        if control.field is None:
            continue
        filter_type = (
            FilterType.DATE
            if control.kind == PackageControlKind.DATE_INTERVAL
            else FilterType.MULTISELECT
            if control.multiple
            else FilterType.SELECT
        )
        projected[control.id] = {
            "name": owned_name(dashboard_id, control.id),
            "type": filter_type,
            "config": {
                "field": control.field,
                "source": "dims",
                "multi": control.multiple,
            },
        }
    return projected


def _graph_runtime_id(change: DashboardPackageChange) -> UUID:
    """Every non-create graph change carries the persisted runtime identity."""
    runtime_id = change.runtime_id
    assert runtime_id is not None
    return runtime_id


def _processing_projection(definition: DashboardPackageDefinition) -> dict[str, Any]:
    """A valid host projection is inspectable but legacy ingestion remains fenced."""
    processing = definition.processing
    return cast(
        dict[str, Any],
        ProcessingSettingsModel(
            separator=processing.delimiter,
            encoding=processing.encoding,
            decimal_separator=processing.decimal_separator,
            date_format=processing.date_format,
            required_columns=[
                item.source for item in processing.fields if item.required
            ],
            renames={item.source: item.field for item in processing.fields},
            groupby=processing.base_grain,
        ).model_dump(mode="json", exclude_none=True),
    )


class DashboardPackageService(IDashboardPackageService):
    """The caller owns commit/rollback, including auth-autobegun HTTP sessions."""

    def __init__(self, guard: ManagedDashboardGuard) -> None:
        self.guard = guard
        self.dashboard_repo = guard.dashboard_repo
        self.graph_repo = GraphRepository()
        self.filter_repo = guard.filter_repo
        self.layout_repo = guard.layout_repo
        self.processing_repo = ProcessingConfigRepository()
        self.bind_repo = guard.dashboard_filter_repo
        self.access_repo = AccessRepository()
        self.release_repo = DashboardTemplateReleaseRepository()

    def _load_definition(self, package_key: str) -> DashboardPackageDefinition:
        """Resolve eligible trusted registry keys only; never caller paths."""
        try:
            ensure_package_available(package_key, get_config().environment)
            return load_dashboard_package(package_key)
        except ValueError as exc:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR, detail=str(exc)
            ) from exc

    async def _resolve_installed_release(
        self, package_key: str, db: AsyncSession
    ) -> tuple[ValidatedDashboardPackage, UUID]:
        """Resolve the admitted registry release and verify its installed row.

        The row must already exist in the migration-owned projection with the
        same key and complete digest; no write happens before this check.
        """
        try:
            release = load_package_release(package_key)
        except ValueError as exc:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR, detail=str(exc)
            ) from exc
        release_id = validated_release_identifier(release)
        installed = await self.release_repo.get(release_id, db)
        if (
            installed is None
            or installed.package_key != release.key
            or installed.release_digest != release.digest
        ):
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Dashboard package release is not installed",
                details={"package_key": package_key},
            )
        return release, release_id

    async def _target(
        self,
        package_key: str,
        dashboard_id: UUID | None,
        db: AsyncSession,
    ) -> Any:
        """Lock before refreshing target binding and repeating authorization."""
        if dashboard_id is None:
            await self.guard.authorize(db)
            return None
        dashboard = await self.guard.lock_dashboard(
            dashboard_id, db, authorize=False, load_relationships=False
        )
        await self.guard.authorize(db, dashboard_id)
        if dashboard is None:
            raise AppException(
                code=ErrorCode.DASHBOARD_NOT_FOUND, detail="Dashboard not found"
            )
        binding = package_binding(dashboard.config)
        if binding is None or binding.package_key != package_key:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Only an existing instance of the same package can be synchronized",
            )
        return dashboard

    async def _runtime_diff(
        self,
        definition: DashboardPackageDefinition,
        dashboard_id: UUID,
        old: DashboardPackageBinding | None,
        db: AsyncSession,
    ) -> tuple[list[DashboardPackageChange], DashboardPackageRuntimeIds]:
        """Inspect actual rows, ownership and associations even when fingerprints match."""
        ids = (
            old.runtime_ids.model_copy(deep=True)
            if old
            else DashboardPackageRuntimeIds()
        )
        changes: list[DashboardPackageChange] = []
        expected_groups = (
            (
                PackageEntityKind.GRAPH,
                ids.graphs,
                _GRAPH_DIFF_COLUMNS,
                _graph_projection(definition),
            ),
            (
                PackageEntityKind.FILTER,
                ids.filters,
                _FILTER_DIFF_COLUMNS,
                _filter_projection(definition, dashboard_id),
            ),
            (
                PackageEntityKind.LAYOUT,
                ids.layouts,
                _LAYOUT_DIFF_COLUMNS,
                {
                    "layout": {
                        "name": owned_name(dashboard_id, "layout"),
                        "definition": definition.layout.model_dump(mode="json"),
                    }
                },
            ),
        )
        keys = {
            PackageEntityKind.GRAPH: Graph.id,
            PackageEntityKind.FILTER: Filter.id,
            PackageEntityKind.LAYOUT: Layout.id,
        }
        for kind, mapping, columns, expected in expected_groups:
            key_column = keys[kind]
            if len(set(mapping.values())) != len(mapping):
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Duplicate runtime identities",
                )
            for key in list(mapping):
                if key not in expected:
                    row = await self._runtime_row(
                        columns, key_column == mapping[key], db
                    )
                    if row is not None:
                        self._verify_owned(row, kind, dashboard_id, key)
                    changes.append(
                        DashboardPackageChange(
                            entity=kind,
                            local_key=key,
                            action=PackageDiffAction.REMOVE,
                            runtime_id=mapping[key],
                            data_impact=kind == PackageEntityKind.GRAPH,
                        )
                    )
            for key, fields in expected.items():
                existed = key in mapping
                identity = mapping.setdefault(
                    key, runtime_id(dashboard_id, definition.manifest.key, kind, key)
                )
                row = await self._runtime_row(columns, key_column == identity, db)
                if row is not None:
                    if not existed:
                        raise AppException(
                            code=ErrorCode.VALIDATION_ERROR,
                            detail="Runtime identity collision",
                        )
                    self._verify_owned(row, kind, dashboard_id, key)
                differs = row is None or any(
                    getattr(row, name) != value for name, value in fields.items()
                )
                if kind == PackageEntityKind.FILTER and row is not None:
                    refs = await self.bind_repo.get_filter_dashboards(identity, db)
                    if set(refs) - {dashboard_id}:
                        raise AppException(
                            code=ErrorCode.VALIDATION_ERROR,
                            detail="Package filter ownership drift",
                        )
                    differs = differs or dashboard_id not in refs
                if kind == PackageEntityKind.LAYOUT and old:
                    layout_id = await db.scalar(
                        select(Dashboard.layout_id).where(Dashboard.id == dashboard_id)
                    )
                    differs = differs or layout_id != identity
                    refs = await self.layout_repo.get_dashboard_ids_for_layout(
                        identity, db
                    )
                    if set(refs) - {dashboard_id}:
                        raise AppException(
                            code=ErrorCode.VALIDATION_ERROR,
                            detail="Package layout ownership drift",
                        )
                if differs:
                    changes.append(
                        DashboardPackageChange(
                            entity=kind,
                            local_key=key,
                            action=PackageDiffAction.CREATE
                            if row is None
                            else PackageDiffAction.UPDATE,
                            runtime_id=identity,
                        )
                    )
        config = (
            await self._runtime_row(
                _PROCESSING_DIFF_COLUMNS,
                ProcessingConfig.dashboard_id == dashboard_id,
                db,
            )
            if old
            else None
        )
        if config is None or config.settings != _processing_projection(definition):
            changes.append(
                DashboardPackageChange(
                    entity=PackageEntityKind.PROCESSING,
                    local_key="processing",
                    action=PackageDiffAction.CREATE
                    if config is None
                    else PackageDiffAction.UPDATE,
                )
            )
        return changes, ids

    @staticmethod
    async def _runtime_row(columns: tuple[Any, ...], key: Any, db: AsyncSession) -> Any:
        """Column-only freshness read; relationship loading would pull retained aggregates."""
        return (await db.execute(select(*columns).where(key))).one_or_none()

    @staticmethod
    def _verify_owned(
        obj: Any, kind: PackageEntityKind, dashboard_id: UUID, key: str
    ) -> None:
        """Mapped UUID alone cannot authorize mutations of another owner's object."""
        valid = (
            obj.dashboard_id == dashboard_id
            if kind == PackageEntityKind.GRAPH
            else obj.name == owned_name(dashboard_id, key)
        )
        if not valid:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR, detail="Package ownership drift"
            )

    async def _preview(
        self,
        definition: DashboardPackageDefinition,
        dashboard: Any,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> tuple[DashboardPackagePreview, DashboardPackageRuntimeIds]:
        """Compute semantic and runtime changes without persistence."""
        old = package_binding(dashboard.config) if dashboard else None
        fingerprint, data_fingerprint = definition_fingerprints(definition)
        changes, ids = await self._runtime_diff(definition, dashboard_id, old, db)
        if old is None or old.fingerprint != fingerprint:
            changes.insert(
                0,
                DashboardPackageChange(
                    entity=PackageEntityKind.DASHBOARD,
                    local_key=definition.manifest.key,
                    runtime_id=dashboard_id,
                    action=PackageDiffAction.CREATE
                    if old is None
                    else PackageDiffAction.UPDATE,
                ),
            )
        incompatible = bool(old and old.data_contract_fingerprint != data_fingerprint)
        return DashboardPackagePreview(
            package_key=definition.manifest.key,
            dashboard_id=dashboard.id if dashboard else None,
            fingerprint=fingerprint,
            data_contract_fingerprint=data_fingerprint,
            changes=changes,
            requires_acknowledgement=incompatible,
            definition_revision=(old.definition_revision + bool(changes)) if old else 1,
        ), ids

    async def preview(
        self,
        package_key: str,
        request: DashboardPackagePreviewRequest,
        db: AsyncSession,
    ) -> DashboardPackagePreview:
        """Preview is read-only, including target authorization and runtime validation."""
        definition = self._load_definition(package_key)
        await self._resolve_installed_release(package_key, db)
        dashboard = await self._target(package_key, request.dashboard_id, db)
        preview, _ = await self._preview(
            definition, dashboard, request.dashboard_id or uuid4(), db
        )
        return preview

    async def apply(
        self,
        package_key: str,
        request: DashboardPackageApplyRequest,
        db: AsyncSession,
    ) -> DashboardPackageApplyResult:
        """Flush one atomic activation; no service or repository here commits."""
        definition = self._load_definition(package_key)
        if (
            request.dashboard_id is not None
            and "description" in request.model_fields_set
        ):
            # Explicitly supplied means "present in the payload", including null.
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="description can only be supplied when creating a new instance",
            )
        dashboard = await self._target(package_key, request.dashboard_id, db)
        dashboard_id = request.dashboard_id or uuid4()
        if dashboard is None:
            await self.guard.lock_dashboard(
                dashboard_id, db, authorize=False, load_relationships=False
            )
            await self.guard.authorize(db)
        preview, ids = await self._preview(definition, dashboard, dashboard_id, db)
        if (
            preview.requires_acknowledgement
            and not request.acknowledge_data_invalidation
        ):
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Data contract changed; acknowledge_data_invalidation is required",
            )
        # Chart ceiling, over GRAPH changes only, immediately after the preview:
        # the resulting count is compared with the ceiling, never the delta. On an
        # externally drifted dashboard the preview's ``creates - removes`` counts
        # only mapped runtime ids, so the delta would undercount and the ceiling
        # would be silently exceeded. The dashboard rebuild lock is already held
        # by ``_target`` (or the create branch above), so the count and preview
        # are stable. This position is before the create-dashboard branch, so a
        # refusal creates no dashboard row, access grant or binding. A refresh
        # with no GRAPH change has nothing to compare and is not refused.
        graph_creates = sum(
            1
            for change in preview.changes
            if change.entity == PackageEntityKind.GRAPH
            and change.action == PackageDiffAction.CREATE
        )
        graph_removes = sum(
            1
            for change in preview.changes
            if change.entity == PackageEntityKind.GRAPH
            and change.action == PackageDiffAction.REMOVE
        )
        if graph_creates or graph_removes:
            ceiling = get_config().data.max_graphs_per_dashboard
            current = await self.graph_repo.count_by_dashboard_id(dashboard_id, db)
            resulting = current + graph_creates - graph_removes
            if resulting > ceiling:
                raise AppException(
                    code=ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED,
                    detail=(
                        f"Applying this package would leave the dashboard with "
                        f"{resulting} charts, above the configured ceiling of "
                        f"{ceiling}. Remove charts through graph management first."
                    ),
                    details={
                        "current": current,
                        "creates": graph_creates,
                        "removes": graph_removes,
                        "resulting": resulting,
                        "ceiling": ceiling,
                    },
                )
        _release, release_id = await self._resolve_installed_release(package_key, db)
        old = package_binding(dashboard.config) if dashboard else None
        state = (
            package_data_state(dashboard.config)
            if dashboard
            else DashboardPackageDataState()
        )
        if (
            old
            and not preview.changes
            and dashboard is not None
            and dashboard.template_release_id == release_id
        ):
            return DashboardPackageApplyResult(
                dashboard_id=dashboard_id,
                changed=False,
                binding=old,
                data_state=state,
                preview=preview,
            )
        if preview.requires_acknowledgement:
            state = state.model_copy(
                update={
                    "reset_epoch": state.reset_epoch + 1,
                    "status": PackageDataStatus.REUPLOAD_REQUIRED,
                }
            )
        binding = DashboardPackageBinding(
            package_key=package_key,
            schema_version=definition.manifest.schema_version,
            version=definition.manifest.version,
            processor_key=definition.manifest.processor,
            processor_version=definition.manifest.processor_version,
            snapshot=definition,
            fingerprint=preview.fingerprint,
            data_contract_fingerprint=preview.data_contract_fingerprint,
            definition_revision=preview.definition_revision,
            runtime_ids=ids,
        )
        config = DashboardConfig(
            graph_types=list(
                dict.fromkeys(
                    item["type"] for item in _graph_projection(definition).values()
                )
            ),
            package_binding=binding,
            package_data_state=state,
            filters=[],
            title=definition.manifest.title,
        )
        if dashboard is None:
            created = await self.dashboard_repo.create(
                db,
                id=dashboard_id,
                template_release_id=release_id,
                name=request.name or definition.manifest.title,
                description=request.description,
                config=config.model_dump(mode="json"),
                created_by=self.guard.actor_user_id,
            )
            if created is None:
                raise AppException(
                    code=ErrorCode.INTERNAL_ERROR, detail="Dashboard creation failed"
                )
            dashboard = created
            # _target already ran authorize(), which refuses a missing actor with
            # PERMISSION_DENIED, so the owner identity is present here.
            actor_user_id = self.guard.actor_user_id
            assert actor_user_id is not None
            await self.access_repo.grant_access(
                db, actor_user_id, dashboard_id, DashboardPermission.ADMIN
            )
            await self._reconcile(definition, dashboard_id, ids, preview.changes, db)
            await self.dashboard_repo.update(
                dashboard_id,
                db,
                layout_id=ids.layouts["layout"],
            )
        else:
            await self._reconcile(definition, dashboard_id, ids, preview.changes, db)
            await self.dashboard_repo.update(
                dashboard_id,
                db,
                config=config.model_dump(mode="json"),
                layout_id=ids.layouts["layout"],
            )
            if dashboard.template_release_id != release_id:
                await self.dashboard_repo.update_template_release(
                    dashboard_id, release_id, db
                )
        return DashboardPackageApplyResult(
            dashboard_id=dashboard_id,
            changed=True,
            binding=binding,
            data_state=state,
            preview=preview,
        )

    async def _reconcile(
        self,
        definition: DashboardPackageDefinition,
        dashboard_id: UUID,
        ids: DashboardPackageRuntimeIds,
        changes: list[DashboardPackageChange],
        db: AsyncSession,
    ) -> None:
        """Resolve graph name swaps with temporary names; never recreate retained rows."""
        graph_fields = _graph_projection(definition)
        filter_fields = _filter_projection(definition, dashboard_id)
        # Vacate all renamed/removed graph names before assigning any final title.
        for change in changes:
            if (
                change.entity == PackageEntityKind.GRAPH
                and change.action != PackageDiffAction.CREATE
            ):
                graph_runtime_id = _graph_runtime_id(change)
                graph = await self.graph_repo.get(graph_runtime_id, db)
                if graph is not None and (
                    change.action == PackageDiffAction.REMOVE
                    or graph.name != graph_fields[change.local_key]["name"]
                ):
                    await self.graph_repo.update(
                        graph.id, db, name=f"__package_sync_{uuid4().hex}"
                    )
        for change in changes:
            if change.entity == PackageEntityKind.GRAPH:
                if change.action == PackageDiffAction.REMOVE:
                    await self.graph_repo.delete(ids.graphs.pop(change.local_key), db)
                else:
                    graph_runtime_id = _graph_runtime_id(change)
                    graph = await self.graph_repo.get(graph_runtime_id, db)
                    fields = graph_fields[change.local_key]
                    if graph is None:
                        await self.graph_repo.create(
                            db, id=graph_runtime_id, dashboard_id=dashboard_id, **fields
                        )
                    else:
                        await self.graph_repo.update(graph.id, db, **fields)
            elif change.entity == PackageEntityKind.FILTER:
                if change.action == PackageDiffAction.REMOVE:
                    identity = ids.filters.pop(change.local_key)
                    await self.bind_repo.unbind_filter(dashboard_id, identity, db)
                    if not await self.bind_repo.get_filter_dashboards(identity, db):
                        await self.filter_repo.delete(identity, db)
                else:
                    assert change.runtime_id is not None
                    obj = await self.filter_repo.get(change.runtime_id, db)
                    if obj is None:
                        await self.filter_repo.create(
                            db, id=change.runtime_id, **filter_fields[change.local_key]
                        )
                    else:
                        await self.filter_repo.update(
                            obj.id, db, **filter_fields[change.local_key]
                        )
                    await self.bind_repo.bind_filter(
                        dashboard_id, change.runtime_id, db
                    )
            elif change.entity == PackageEntityKind.LAYOUT:
                fields = {
                    "name": owned_name(dashboard_id, "layout"),
                    "definition": definition.layout.model_dump(mode="json"),
                }
                assert change.runtime_id is not None
                obj = await self.layout_repo.get(change.runtime_id, db)
                if obj is None:
                    await self.layout_repo.create(db, id=change.runtime_id, **fields)
                else:
                    await self.layout_repo.update(obj.id, db, **fields)
            elif change.entity == PackageEntityKind.PROCESSING:
                obj = await self.processing_repo.get(dashboard_id, db)
                if obj is None:
                    await self.processing_repo.create(
                        db,
                        dashboard_id=dashboard_id,
                        settings=_processing_projection(definition),
                    )
                else:
                    await self.processing_repo.update(
                        dashboard_id, db, settings=_processing_projection(definition)
                    )
