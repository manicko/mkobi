"""Data processing service.

Provides business logic for uploading, processing and tracking
data processing status for dashboards.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.config import get_config
from mkobi.core.logging_config import get_logger
from mkobi.core.permissions import DashboardPermissionError, check_dashboard_access
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.interfaces.repository_interfaces import (
    IAggregatedDataRepository,
    IDashboardFilterValuesRepository,
    IDashboardRepository,
    IGraphRepository,
    IProcessingLogRepository,
)
from mkobi.interfaces.service_interfaces import (
    GraphAggregatePage,
    IDataService,
    IProcessingConfigService,
)
from mkobi.models.dashboard import EffectiveFilterDefinition, FilterAvailability
from mkobi.models.data import (
    ProcessingResult,
    ProcessingResultData,
    ProcessingStatusResponse,
    UploadResponse,
)
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    FilterType,
    ProcessingStatus,
    UploadMode,
)
from mkobi.models.filters import FilterRead
from mkobi.services.effective_filters import (
    canonical_filter_field,
    filter_fields_readiness,
    resolve_effective_filters,
)
from mkobi.services.file_processing import process_upload_with_session
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    package_binding,
    read_dashboard_config,
)
from mkobi.utils.exceptions import AppException

logger = get_logger(__name__)


class _ServedRow(Protocol):
    """The two columns ``_served_row_keys`` reads off a stored aggregate row.

    The repository interface (``IAggregatedDataRepository``) declares its read
    methods as returning ``list[Any]`` -- it does not commit to the ORM entity
    -- so ``_served_row_keys`` cannot name ``AggregatedData`` without a blind
    cast. This structural protocol instead names exactly the two attributes the
    function touches: the writer's entity satisfies it, and a misspelt access
    such as ``record.mtric`` becomes a type error rather than a silent ``Any``.
    """

    metrics: dict[str, Any]
    dims: dict[str, Any]


def _served_row_keys(records: list[_ServedRow]) -> tuple[list[str], list[str]]:
    """Return the ``(metric_keys, dimension_keys)`` served on the rows.

    The keys are read directly off each record's ``metrics`` / ``dims`` columns
    -- the same columns the rows were merged from -- so every returned name is a
    key on a served row by construction. The union is taken in first-seen order
    over the whole page, never from ``records[0]`` alone: the route merges
    previews across the page, so a record whose keys were not first would
    otherwise drop them.
    """
    metric_keys: dict[str, None] = {}
    dimension_keys: dict[str, None] = {}
    for record in records:
        for key in record.metrics or {}:
            metric_keys.setdefault(key, None)
        for key in record.dims or {}:
            dimension_keys.setdefault(key, None)
    return list(metric_keys), list(dimension_keys)


#: The one remedy for a declared-but-unavailable dimension: the stored rows are
#: republished under the canonical field by re-running the existing entry point.
_FILTER_REBUILD_REMEDY = (
    "Re-run processing for this dashboard (overwrite mode) to republish the "
    "stored rows under the declared filter field, then retry the filtered read."
)


def _declared_filter_types(config: dict[str, Any] | None) -> dict[str, str]:
    """Return ``field -> declared type`` from a dashboard's stored config.

    Returns an empty mapping when the config is absent or carries no usable
    ``filters`` list, which makes the caller permissive. The value is read off a
    config the caller already holds, so admissibility costs no extra statement
    and never loads the dashboard entity.
    """
    if not isinstance(config, dict):
        return {}
    stored = config.get("filters")
    if not isinstance(stored, list) or not stored:
        return {}
    declared: dict[str, str] = {}
    for element in stored:
        if not isinstance(element, dict):
            continue
        field = element.get("field")
        declared_type = element.get("type")
        if isinstance(field, str) and isinstance(declared_type, str):
            declared[field] = declared_type
    return declared


class DataService(IDataService):
    """Data service class for processing data."""

    def __init__(
        self,
        agg_repo: IAggregatedDataRepository,
        log_repo: IProcessingLogRepository,
        graph_repo: IGraphRepository,
        config_service: IProcessingConfigService | None = None,
        dashboard_repo: IDashboardRepository | None = None,
        guard: ManagedDashboardGuard | None = None,
        filter_values_repo: IDashboardFilterValuesRepository | None = None,
    ) -> None:
        """Initialize service with injected repositories.

        Args:
            agg_repo: Aggregated data repository.
            log_repo: Processing log repository.
            graph_repo: Graph repository.
            config_service: Optional processing config service for fetching configs.
            dashboard_repo: Optional dashboard repository for existence checks.
            guard: Optional managed-dashboard guard.
            filter_values_repo: Repository owning the published-option existence
                probe (the readiness rule's first arm). A stateless default
                instance is built when omitted, so ``api/deps.py`` and direct
                constructions need no change.
        """
        self.guard = guard or ManagedDashboardGuard(dashboard_repo=dashboard_repo)
        self.agg_repo = agg_repo
        self.log_repo = log_repo
        self.graph_repo = graph_repo
        self.config_service = config_service
        self.dashboard_repo = dashboard_repo
        self.filter_values_repo = (
            filter_values_repo or DashboardFilterValuesRepository()
        )
        self._max_file_size = get_config().max_file_size

    async def process_upload(
        self,
        file_path: str | Path,
        dashboard_id: UUID,
        db: AsyncSession,
        user_id: UUID | None = None,
        filename: str | None = None,
        content_type: str | None = None,
        mode: UploadMode = UploadMode.OVERWRITE,
    ) -> UploadResponse:
        """Process uploaded file and save aggregates.

        Args:
            file_path: Path to the uploaded file (already streamed to disk).
            dashboard_id: Target dashboard ID.
            db: Async database session.
            user_id: Optional user ID for permission check.
            filename: Original filename.
            content_type: MIME type of uploaded file.
            mode: Upload mode (OVERWRITE clears old data, APPEND keeps it).

        Returns:
            UploadResponse with task information.
        """
        file_path_obj = Path(file_path) if isinstance(file_path, str) else file_path
        return await self._execute_upload(
            file_path_obj,
            dashboard_id,
            user_id,
            filename,
            content_type,
            mode,
            db,
        )

    async def _execute_upload(
        self,
        file_path: Path,
        dashboard_id: UUID,
        user_id: UUID | None,
        filename: str | None,
        content_type: str | None,
        mode: UploadMode,
        db: AsyncSession,
    ) -> UploadResponse:
        """Execute upload with permission check and file processing."""
        # Check dashboard existence before access verification
        if self.dashboard_repo is not None:
            dashboard = await self.dashboard_repo.get(dashboard_id, db)
            if dashboard is None:
                logger.warning(
                    "Dashboard not found for upload: dashboard_id=%s",
                    dashboard_id,
                )
                raise AppException(
                    code=ErrorCode.DASHBOARD_NOT_FOUND,
                    detail="Dashboard not found",
                )

        if user_id:
            has_access = await check_dashboard_access(
                user_id=user_id,
                dashboard_id=dashboard_id,
                required_permission=DashboardPermission.EDIT,
                db=db,
            )
            if not has_access:
                logger.warning(
                    "Processing denied: user_id=%s, dashboard_id=%s",
                    user_id,
                    dashboard_id,
                )
                raise DashboardPermissionError(
                    "No permission to process data for this dashboard"
                )
        else:
            # The accepted artefact is stored in the uploader's per-user temp
            # tree, so an ownerless upload has nowhere to land. This is the
            # invariant the wiring depends on; it is checked before any file is
            # written or any log row is created.
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="user_id is required to process an upload",
            )

        await self.guard.legacy_upload(dashboard_id, db)

        # Fetch processing config if config_service is available
        processing_config: dict[str, Any] | None = None
        if self.config_service is not None:
            config_response = (
                await self.config_service.get_processing_config_by_dashboard(
                    dashboard_id, db
                )
            )
            processing_config = (
                dict(config_response.settings) if config_response else None
            )
            if processing_config:
                logger.info(
                    "Processing config fetched for dashboard: dashboard_id=%s",
                    dashboard_id,
                )

        log_id = await process_upload_with_session(
            file_path=file_path,
            dashboard_id=dashboard_id,
            log_repo=self.log_repo,
            filename=filename,
            content_type=content_type,
            mode=mode,
            max_file_size=self._max_file_size,
            db=db,
            user_id=user_id,
            processing_config=processing_config,
        )

        return UploadResponse(
            task_id=log_id,
            filename=filename or "unknown",
            dashboard_id=dashboard_id,
            status=ProcessingStatus.QUEUED,
            message="File accepted, processing queued",
            uploaded_at=datetime.now(),
        )

    async def get_aggregated_data(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
        filters: dict[str, Any] | None = None,
    ) -> list[ProcessingResultData]:
        """Get aggregated data for graph.

        Args:
            dashboard_id: Dashboard identifier.
            graph_id: Graph identifier.
            db: Async database session.
            filters: Optional filters for JSONB field dims.

        Returns:
            List of aggregated data for graph.
        """
        return await self._get_aggregated_data_with_session(
            dashboard_id,
            graph_id,
            db,
            filters,
        )

    async def _get_aggregated_data_with_session(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
        filters: dict[str, Any] | None = None,
    ) -> list[ProcessingResultData]:
        """Get aggregated data for a graph within a dashboard.

        Args:
            dashboard_id: Dashboard identifier.
            graph_id: Graph identifier.
            db: Async database session.
            filters: Optional filters for JSONB field dims (key-value pairs).

        Returns:
            List of aggregated data records.
        """
        await self.guard.readable(dashboard_id, db)
        records = await self.agg_repo.get_by_graph_id(
            graph_id,
            db,
            dashboard_id=dashboard_id,
            filters=filters,
        )
        # Build only what the endpoint keeps. The route reads ``preview`` and
        # discards ``columns`` and ``rows``, so the two list allocations that
        # built ``columns`` are dropped here rather than materialised per row
        # only to be thrown away.
        return [
            ProcessingResultData(
                dashboard_id=record.dashboard_id,
                preview=[{**record.dims, **record.metrics}],
            )
            for record in records
        ]

    async def get_bounded_aggregated_data(
        self,
        dashboard_id: UUID,
        graph_id: UUID,
        db: AsyncSession,
        max_rows: int,
        filters: dict[str, Any] | None = None,
        *,
        config_already_validated: bool = False,
    ) -> tuple[list[ProcessingResultData], int, list[str], list[str]]:
        """Get at most ``max_rows`` aggregate rows plus the true total.

        The rows are bounded by ``max_rows`` (order preserved), while the total
        is a separate ``COUNT(*)`` that reflects every stored row -- never the
        length of the bounded page. Both queries share one predicate set, so the
        count cannot disagree with the rows.

        ``config_already_validated`` is **route-only**: the HTTP route already
        reads the dashboard config once through ``validate_filter_values``
        (which applies ``assert_readable_configuration``), so the all-graphs
        read passes ``True`` to avoid re-issuing the same scalar read per chart.
        The default is the guarded path: every other caller still refuses an
        incompatible dashboard before touching the repository, which is what the
        managed-package boundary tests pin.

        Args:
            dashboard_id: Dashboard identifier.
            graph_id: Graph identifier.
            db: Async database session.
            max_rows: Hard ceiling on returned rows.
            filters: Optional filters for JSONB field dims.
            config_already_validated: Route-only bypass of the readability read.

        Returns:
            tuple[list[ProcessingResultData], int, list[str], list[str]]: the
            bounded records, the true untruncated row count, the served metric
            keys, and the served dimension keys -- in that order.
        """
        if not config_already_validated:
            await self.guard.readable(dashboard_id, db)
        records = await self.agg_repo.get_by_graph_id_limited(
            graph_id,
            db,
            max_rows,
            dashboard_id=dashboard_id,
            filters=filters,
        )
        total_rows = await self.agg_repo.count_by_graph_id(
            graph_id,
            db,
            dashboard_id=dashboard_id,
            filters=filters,
        )
        results = [
            ProcessingResultData(
                dashboard_id=record.dashboard_id,
                preview=[{**record.dims, **record.metrics}],
            )
            for record in records
        ]
        metric_keys, dimension_keys = _served_row_keys(records)
        return results, total_rows, metric_keys, dimension_keys

    async def get_dashboard_aggregated_page(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        *,
        per_graph_rows: int,
        max_rows_total: int,
        filters: dict[str, Any] | None = None,
        graph_id: UUID | None = None,
        config_already_validated: bool = False,
    ) -> dict[UUID, GraphAggregatePage]:
        """Read every chart's bounded page in one aggregate statement.

        Delegates the single CTE statement to
        :meth:`~mkobi.db.repositories.aggregated_data_repo.AggregatedDataRepository.get_dashboard_page`
        and groups its flat rowset in Python: one :class:`GraphAggregatePage`
        per chart the statement returned, in ``Graph.id`` order, each carrying
        the true filtered total (even at a zero allocation) and the rows the
        allocation kept. The served ``metrics``/``dimensions`` keep first-seen
        order over the served page.

        ``config_already_validated`` is **route-only**, as on
        :meth:`get_bounded_aggregated_data`; the default is the guarded path.

        Args:
            dashboard_id: Dashboard identifier.
            db: Async database session.
            per_graph_rows: Per-chart row cap.
            max_rows_total: Shared row budget across the returned page.
            filters: Optional filters for JSONB field dims.
            graph_id: Optional single chart to read.
            config_already_validated: Route-only bypass of the readability read.

        Returns:
            dict[UUID, GraphAggregatePage]: Pages keyed by chart id.
        """
        if not config_already_validated:
            await self.guard.readable(dashboard_id, db)
        rows = await self.agg_repo.get_dashboard_page(
            dashboard_id,
            db,
            per_graph_rows=per_graph_rows,
            max_rows_total=max_rows_total,
            filters=filters,
            graph_id=graph_id,
        )
        totals: dict[UUID, int] = {}
        kept_rows: dict[UUID, list[Any]] = {}
        for row in rows:
            totals[row.graph_id] = int(row.total)
            if row.id is not None:
                kept_rows.setdefault(row.graph_id, []).append(row)

        pages: dict[UUID, GraphAggregatePage] = {}
        for page_graph_id, total_rows in totals.items():
            served = kept_rows.get(page_graph_id, [])
            metric_keys, dimension_keys = _served_row_keys(served)
            pages[page_graph_id] = GraphAggregatePage(
                total_rows=total_rows,
                data=[
                    {**(record.dims or {}), **(record.metrics or {})}
                    for record in served
                ],
                metrics=metric_keys,
                dimensions=dimension_keys,
            )
        return pages

    async def count_dashboard_aggregated_data(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        *,
        config_already_validated: bool = False,
    ) -> int:
        """Return the dashboard-wide true, untruncated aggregate row count.

        The top-level total is the dashboard's **unfiltered** stored row count on
        every response shape; ``config_already_validated`` is the same route-only
        bypass described on :meth:`get_bounded_aggregated_data`.
        """
        if not config_already_validated:
            await self.guard.readable(dashboard_id, db)
        return await self.agg_repo.count_by_dashboard_id(dashboard_id, db)

    async def dashboard_config(
        self, dashboard_id: UUID, db: AsyncSession
    ) -> dict[str, Any] | None:
        """Read the dashboard's stored config through the one shared projection.

        The read and the compatibility rule belong to
        :func:`~mkobi.services.managed_dashboard_guard.read_dashboard_config`,
        the same unit ``ManagedDashboardGuard.readable`` uses, so the two legacy
        call paths cannot drift: neither can become an entity load while the
        other stays a single-column select, and a reupload-required dashboard is
        still refused before any graph or row is read. A missing dashboard and a
        stored ``NULL`` config both return ``None``.

        Authorization and locking are deliberately absent here and in the shared
        unit: this method runs after the route has answered authentication, and
        the guard's own access checks stay on their existing paths.
        """
        return await read_dashboard_config(dashboard_id, db)

    @staticmethod
    def refuse_managed_legacy_read(config: dict[str, Any] | None) -> None:
        """Refuse the legacy flat projection for a package-bound dashboard.

        The legacy body is a flat scalar projection of retained rows and has no
        field for a managed chart result or its coverage, so a package-bound
        dashboard must be read through the server-calculated package query. The
        caller has already answered authentication, filter admissibility and any
        supplied-graph ownership, so this is a disposition, not an existence
        oracle; nothing is read from the database here.
        """
        if package_binding(config) is None:
            return
        raise AppException(
            code=ErrorCode.DASHBOARD_PACKAGE_QUERY_REQUIRED,
            detail=(
                "This dashboard is package-bound, so the legacy aggregate "
                "projection cannot serve it. Read it with "
                "POST /api/v1/dashboards/{dashboard_id}/package-query"
            ),
            details={
                "use": {
                    "method": "POST",
                    "path": "/api/v1/dashboards/{dashboard_id}/package-query",
                    "contract": "docs/02-dashboards/dashboards-managed-query-api.md",
                }
            },
        )

    async def validate_filter_values(
        self,
        dashboard_id: UUID,
        filters: dict[str, Any] | None,
        db: AsyncSession,
    ) -> dict[str, Any] | None:
        """Canonicalise submitted filter keys, then refuse an unusable value.

        This is the **admissibility** rule, as distinct from the transport
        *shape* rule enforced by ``AggregatedFiltersRequest``. Per submitted key:

        0. the key is canonicalised first (D4): an exact declared field is used
           as-is, else a bound filter's ``name`` that maps to exactly one field
           is rewritten to that field, else the key passes through unchanged.
           The bound-filter read is issued **only** when a key is unresolved
           after the exact match, so an unfiltered or fully declared request
           pays nothing. Keys are never passed through the value renderer.
        1. dashboard unreadable, or its stored ``config["filters"]`` absent /
           empty / not a list -> **permissive**.
        2. key not declared among the stored filter elements' ``field`` ->
           **permissive** (fixtures create dashboards with no ``filters`` key).
        3. declared type is ``FilterType.RANGE`` -> refuse **by name**, whatever
           the value's shape (a scalar on a range-declared filter is meaningless
           too; one rule, not two).
        4. declared type is not ``FilterType.MULTISELECT`` and the value is a
           ``list`` -> refuse **by name**.
        5. a submitted field that publishes a control but whose stored rows
           cannot address it yet -> refuse with
           ``DASHBOARD_FILTER_DIMENSION_UNAVAILABLE`` (409). The readiness rule
           is the same one the detail read publishes, so the control the UI
           marks and the answer a direct API client receives cannot disagree.
           This step is skipped entirely for a package-bound dashboard (the
           route's package refusal owns that answer) and only a field with a
           published definition is checked, so an unknown key stays permissive.
           Every checked field is probed in one grouped vocabulary statement.
        6. otherwise -> permit.

        The canonical key is written back into ``filters`` so the repository
        predicate reads the same field the rows were published under, which is
        what makes an unambiguous bound-name key keep working.

        The 422 refusal raises ``AppException`` with the existing
        ``ErrorCode.VALIDATION_ERROR`` (already RFC 9457) and ``details`` naming
        the filter, its declared type and the reason -- so a client gets a
        machine-readable pair without parsing prose. The 409 refusal names the
        dashboard, field, declared type, ``state`` and the remedy, and carries
        no row count or configured limit.

        An unfiltered request returns before any readiness work: the all-graphs
        read then behaves exactly as it did before readiness existed.

        Returns the dashboard's stored config read once by
        :meth:`dashboard_config`, so the caller can apply the same value to its
        own decision (the legacy route's package-binding refusal) without a
        second statement and without loading the dashboard entity.

        Known bound: a dashboard declaring **no** ``filters`` at all that
        receives ``["0", "100"]`` is permitted and matched as a membership test.
        That wire form is indistinguishable from a legitimate two-value
        multiselect, and an undeclared filter carries no type to discriminate
        with. It is unreachable from any input the application produces; it is
        not covered for a non-browser client, and is recorded as a bound rather
        than a closed hole.
        """
        config = await self.dashboard_config(dashboard_id, db)
        declared = _declared_filter_types(config)
        if not filters:
            return config

        bound_filters: list[FilterRead] = []
        if any(key not in declared for key in filters):
            # The bound read is conditional (D4): only an unresolved submitted
            # key needs the binding set, because the resolver's canonical field
            # is what an old bound-name key must be rewritten to.
            bound_filters = (
                await DashboardFilterRepository().get_bound_filter_definitions(
                    dashboard_id, db
                )
            )
        stored = config.get("filters") if isinstance(config, dict) else None
        definitions = resolve_effective_filters(
            stored if isinstance(stored, list) else None, bound_filters
        ).definitions
        effective_fields = [definition.field for definition in definitions]

        canonical_filters: dict[str, Any] = {}
        submitted_keys: dict[str, str] = {}
        for key, value in filters.items():
            field = canonical_filter_field(key, effective_fields, bound_filters)
            declared_type = declared.get(field)
            if declared_type is not None:
                if declared_type == FilterType.RANGE.value:
                    self._refuse_filter_value(
                        field,
                        declared_type,
                        "the 'range' filter type has been removed and no range "
                        "definition exists",
                    )
                if declared_type != FilterType.MULTISELECT.value and isinstance(
                    value, list
                ):
                    self._refuse_filter_value(
                        field,
                        declared_type,
                        "a list value is only valid for a filter declared "
                        "'multiselect'",
                    )
            # Keep the first value seen for a canonical field, so submitting an
            # old bound name and its field together never overwrites one with the
            # other.
            canonical_filters.setdefault(field, value)
            submitted_keys.setdefault(field, key)

        await self._refuse_unavailable_dimension(
            dashboard_id, config, definitions, submitted_keys, bound_filters, db
        )

        if canonical_filters != filters:
            filters.clear()
            filters.update(canonical_filters)
        return config

    async def _refuse_unavailable_dimension(
        self,
        dashboard_id: UUID,
        config: dict[str, Any] | None,
        definitions: Sequence[EffectiveFilterDefinition],
        submitted_keys: Mapping[str, str],
        bound_filters: Sequence[FilterRead],
        db: AsyncSession,
    ) -> None:
        """Refuse a submitted field whose stored rows cannot address it yet.

        Step 5 of :meth:`validate_filter_values`. The readiness rule is the one
        owned by ``services.effective_filters``: the published option vocabulary
        is probed once for the whole request (one grouped statement, however many
        fields are submitted), and each field it is silent about pays one
        aggregate presence statement. That keeps a filtered read's cost flat in
        the number of submitted fields instead of one seek per field, while the
        verdicts stay byte-identical to the detail read's publication.

        A package-bound dashboard is skipped entirely: its answer is the route's
        package refusal, and this check runs before it, so it must not pre-empt
        that answer. Only a submitted field that publishes a definition is
        checked, which keeps the permissive arm for an unknown key and leaves an
        unevaluable declaration to its own refusal -- and when no submitted field
        publishes a definition, no probe statement is issued at all.
        """
        if package_binding(config) is not None:
            return
        by_field = {definition.field: definition for definition in definitions}
        checked = [field for field in submitted_keys if field in by_field]
        verdicts = await filter_fields_readiness(
            checked,
            dashboard_id=dashboard_id,
            bound_filters=bound_filters,
            vocabulary=self.filter_values_repo,
            presence=self.agg_repo,
            db=db,
        )
        for field in checked:
            verdict = verdicts[field]
            if verdict.availability is not FilterAvailability.UNAVAILABLE:
                continue
            definition = by_field[field]
            submitted_key = submitted_keys[field]
            state = verdict.reason.value if verdict.reason is not None else ""
            details: dict[str, Any] = {
                "dashboard_id": str(dashboard_id),
                "field": field,
                "declared_type": definition.type.value,
                "state": state,
                "remedy": _FILTER_REBUILD_REMEDY,
            }
            if submitted_key != field:
                details["submitted_key"] = submitted_key
            raise AppException(
                code=ErrorCode.DASHBOARD_FILTER_DIMENSION_UNAVAILABLE,
                detail=(
                    f"Filter '{field}' is declared but its stored dimension "
                    f"cannot be evaluated yet ({state}). The unfiltered chart "
                    "remains readable. "
                    f"{_FILTER_REBUILD_REMEDY}"
                ),
                details=details,
            )

    @staticmethod
    def _refuse_filter_value(key: str, declared_type: str, reason: str) -> None:
        """Raise the RFC 7807 refusal for one unevaluable filter value."""
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail=(
                f"Filter '{key}' cannot be applied: {reason}. "
                f"Declared filter type is '{declared_type}', which has no "
                "supported evaluation in aggregated-data filters."
            ),
            details={
                "filter": key,
                "declared_type": declared_type,
                "reason": reason,
            },
        )

    async def get_available_metrics(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> list[str]:
        """Get available metrics for dashboard."""
        return await self._get_available_metrics_with_session(dashboard_id, db)

    async def _get_available_metrics_with_session(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> list[str]:
        """Collect metric names from all graphs in a dashboard."""
        await self.guard.readable(dashboard_id, db)
        graphs = await self.graph_repo.get_by_dashboard_id(dashboard_id, db)
        metrics: set[str] = set()
        for graph in graphs:
            if graph.metrics:
                metrics.update(graph.metrics)
        return list(metrics)

    async def get_available_dimensions(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> list[str]:
        """Get available dimensions for dashboard."""
        return await self._get_available_dimensions_with_session(dashboard_id, db)

    async def _get_available_dimensions_with_session(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> list[str]:
        """Collect dimension names from all graphs in a dashboard."""
        await self.guard.readable(dashboard_id, db)
        graphs = await self.graph_repo.get_by_dashboard_id(dashboard_id, db)
        dimensions: set[str] = set()
        for graph in graphs:
            if graph.dimensions:
                dimensions.update(graph.dimensions)
        return list(dimensions)

    async def get_processing_status(
        self,
        task_id: UUID,
        user_id: UUID,
        db: AsyncSession,
    ) -> ProcessingStatusResponse:
        """Get processing status."""
        log = await self.log_repo.get_by_id(task_id, db)
        if log is None:
            raise ValueError(f"Processing task {task_id} not found")
        if log.dashboard_id is None:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing log has no associated dashboard",
            )
        if user_id:
            has_access = await check_dashboard_access(
                user_id=user_id,
                dashboard_id=log.dashboard_id,
                required_permission=DashboardPermission.VIEW,
                db=db,
            )
            if not has_access:
                raise DashboardPermissionError("No permission to view this dashboard")
        return ProcessingStatusResponse(
            task_id=task_id,
            # Display-only: under D-06-A = (b) no durable filename exists, so this
            # best-effort text is derived from the log message and must never be
            # used to open or locate an artefact (see ProcessingStatusResponse).
            filename=log.message or "unknown",
            dashboard_id=log.dashboard_id,
            status=log.status,
            # QUEUED (and the legacy UPLOADED) map to progress 0 — awaiting
            # processing. Only PROCESSING is mid-flight and COMPLETED is done.
            progress=50
            if log.status == ProcessingStatus.PROCESSING
            else 100
            if log.status == ProcessingStatus.COMPLETED
            else 0,
            message=log.message,
            started_at=log.started_at,
            finished_at=log.finished_at,
            error_code=log.error_code,
            detail=log.detail,
        )

    async def get_processing_result(
        self,
        task_id: UUID,
        user_id: UUID,
        db: AsyncSession,
    ) -> ProcessingResult:
        """Get processing result."""
        log = await self.log_repo.get_by_id(task_id, db)
        if log is None:
            raise ValueError(f"Processing task {task_id} not found")
        if log.dashboard_id is None:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing log has no associated dashboard",
            )
        if user_id:
            has_access = await check_dashboard_access(
                user_id=user_id,
                dashboard_id=log.dashboard_id,
                required_permission=DashboardPermission.VIEW,
                db=db,
            )
            if not has_access:
                raise DashboardPermissionError("No permission to view this dashboard")
        if log.status != ProcessingStatus.COMPLETED:
            return ProcessingResult(
                success=False,
                task_id=task_id,
                dashboard_id=log.dashboard_id,
                rows_processed=0,
                message=f"Processing not complete. Status: {log.status}",
            )
        # The authoritative "rows processed" figure is the dashboard-wide true
        # stored aggregate count -- the same quantity StorageManager.save_aggregates
        # returns for the run and the figure the completion message reports
        # (DP-106). It is recovered from the stored aggregates rather than a
        # processing_logs column, so no schema change is needed. The previous
        # ``len(get_by_graph_id(graphs[0].id))`` read counted one arbitrary chart
        # from an unordered query (see DP-108) and disagreed with the other two
        # surfaces for the same run.
        rows_processed = await self.count_dashboard_aggregated_data(
            log.dashboard_id, db
        )
        return ProcessingResult(
            success=True,
            task_id=task_id,
            dashboard_id=log.dashboard_id,
            rows_processed=rows_processed,
            message="Processing completed successfully",
        )
