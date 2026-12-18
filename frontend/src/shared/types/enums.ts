/**
 * Shared enum definitions matching backend StrEnum values.
 * These constants ensure type safety and consistency between frontend and backend.
 * Using const objects instead of enums for erasableSyntaxOnly compatibility.
 */

export const UserRole = {
  ADMIN: 'admin',
  EDITOR: 'editor',
  VIEWER: 'viewer',
} as const

export type UserRole = (typeof UserRole)[keyof typeof UserRole]

export const DashboardPermission = {
  VIEW: 'view',
  EDIT: 'edit',
  ADMIN: 'admin',
} as const

export type DashboardPermission = (typeof DashboardPermission)[keyof typeof DashboardPermission]

export const GraphType = {
  BAR: 'bar',
  LINE: 'line',
  PIE: 'pie',
  TABLE: 'table',
  SCATTER: 'scatter',
} as const

export type GraphType = (typeof GraphType)[keyof typeof GraphType]

export const FilterType = {
  SELECT: 'select',
  MULTISELECT: 'multiselect',
  RANGE: 'range',
  DATE: 'date',
} as const

export type FilterType = (typeof FilterType)[keyof typeof FilterType]

export const RegistrationStatus = {
  PENDING: 'pending',
  APPROVED: 'approved',
  REJECTED: 'rejected',
} as const

export type RegistrationStatus = (typeof RegistrationStatus)[keyof typeof RegistrationStatus]

export const UploadMode = {
  OVERWRITE: 'overwrite',
  APPEND: 'append',
} as const

export type UploadMode = (typeof UploadMode)[keyof typeof UploadMode]

export const ProcessingStatus = {
    STARTED: 'started',
    UPLOADED: 'uploaded',
    QUEUED: 'queued',
    PROCESSING: 'processing',
    COMPLETED: 'completed',
    FAILED: 'failed',
} as const

export type ProcessingStatus = (typeof ProcessingStatus)[keyof typeof ProcessingStatus]

export const FileUploadStatus = {
  PENDING: 'pending',
  UPLOADING: 'uploading',
  SUCCESS: 'success',
  ERROR: 'error',
} as const

export type FileUploadStatus = (typeof FileUploadStatus)[keyof typeof FileUploadStatus]

/**
 * Bar chart display mode, mirroring the backend ``BarmodeEnum``
 * (``src/mkobi/models/enums.py``). Named verbatim after the backend class so the
 * cross-tier parity test keys on the class name with no rename table.
 */
export const BarmodeEnum = { GROUP: 'group', STACK: 'stack' } as const
export type BarmodeEnum = (typeof BarmodeEnum)[keyof typeof BarmodeEnum]

/**
 * Server-only `StrEnum` families deliberately not mirrored to the client:
 * either there is no client consumer, or the family is backend presentation
 * vocabulary with no client counterpart (D-08-3 for `ButtonVariant` and
 * `ComponentSize`). Recorded here so a missing mirror is an explicit decision,
 * not an undocumented absence.
 */
export const SERVER_ONLY_FAMILIES = [
  'IngestionDeliveryStatus',
  'LeaseAcquisitionResult',
  'ReconcilerLeaseState',
  'ReconcilerOperation',
  'ReconcilerHeartbeatState',
  'EnvironmentEnum',
  'MimeTypeEnum',
  'ButtonVariant',
  'ComponentSize',
  'OrientationEnum',
  'YoyModeEnum',
  'AggregationFunctionEnum',
  'FilterOperatorEnum',
  'CorsOriginsPlaceholder',
  'HealthStatus',
  'PackageScope',
  'PackageBindingKind',
  'PackageParser',
  'PackageMeasureFamily',
  'PackagePeriodPolicy',
  'PackageDenominator',
  'PackageDefaultPolicy',
  'PackageLabelMode',
  'PackageSummaryKind',
  // Processor-contract vocabulary read only by the backend registry and the
  // packaging validators; the client never selects a processor version.
  'PackageProcessorVersion',
  'PackageSemanticTag',
  // APPEND overlap and merge policy (tasks 327/329/490): backend storage,
  // detection and manifest-declaration vocabulary the client consumes only as
  // generated wire types.
  'PackageAppendPolicy',
  'OverlapLevel',
  'AggregateMergePolicy',
] as const

/**
 * Client-only families with no backend counterpart. Recorded so the
 * two-directional asymmetry between the tiers is explicit.
 */
export const CLIENT_ONLY_FAMILIES = ['FileUploadStatus'] as const

/**
 * Frontend ErrorCode enum matching backend StrEnum values.
 * All codes use UPPER_SNAKE_CASE convention for type safety.
 */
export const ErrorCode = {
  // General errors
  INTERNAL_ERROR: 'INTERNAL_ERROR',
  SERVICE_UNAVAILABLE: 'SERVICE_UNAVAILABLE',
  RATE_LIMIT_EXCEEDED: 'RATE_LIMIT_EXCEEDED',
  METHOD_NOT_ALLOWED: 'METHOD_NOT_ALLOWED',
  // Authentication errors
  AUTHENTICATION_FAILED: 'AUTHENTICATION_FAILED',
  TOKEN_REVOKED: 'TOKEN_REVOKED',
  INVALID_TOKEN: 'INVALID_TOKEN',
  // Authorization errors
  PERMISSION_DENIED: 'PERMISSION_DENIED',
  INSUFFICIENT_PERMISSIONS: 'INSUFFICIENT_PERMISSIONS',
  ACCESS_DENIED: 'ACCESS_DENIED',
  // Resource errors
  NOT_FOUND: 'NOT_FOUND',
  DASHBOARD_NOT_FOUND: 'DASHBOARD_NOT_FOUND',
  USER_NOT_FOUND: 'USER_NOT_FOUND',
  GRAPH_NOT_FOUND: 'GRAPH_NOT_FOUND',
  FILTER_NOT_FOUND: 'FILTER_NOT_FOUND',
  LAYOUT_NOT_FOUND: 'LAYOUT_NOT_FOUND',
  PROCESSING_CONFIG_NOT_FOUND: 'PROCESSING_CONFIG_NOT_FOUND',
  // Validation errors
  VALIDATION_ERROR: 'VALIDATION_ERROR',
  INVALID_EMAIL: 'INVALID_EMAIL',
  INVALID_PASSWORD: 'INVALID_PASSWORD',
  MISSING_REQUIRED_FIELD: 'MISSING_REQUIRED_FIELD',
  INVALID_FIELD_VALUE: 'INVALID_FIELD_VALUE',
  // File errors
  FILE_UPLOAD_ERROR: 'FILE_UPLOAD_ERROR',
  FILE_TOO_LARGE: 'FILE_TOO_LARGE',
  INVALID_FILE_TYPE: 'INVALID_FILE_TYPE',
  FILE_PROCESSING_ERROR: 'FILE_PROCESSING_ERROR',
  // A temporary, retryable capacity refusal; distinct from a too-large input.
  UPLOAD_STORAGE_UNAVAILABLE: 'UPLOAD_STORAGE_UNAVAILABLE',
  // A temporary, retryable queue-pressure refusal; distinct from a dependency
  // outage, which carries no finite retry promise.
  UPLOAD_QUEUE_UNAVAILABLE: 'UPLOAD_QUEUE_UNAVAILABLE',
  // Conflict errors
  EMAIL_ALREADY_EXISTS: 'EMAIL_ALREADY_EXISTS',
  FILTER_ALREADY_BOUND: 'FILTER_ALREADY_BOUND',
  DUPLICATE_RESOURCE: 'DUPLICATE_RESOURCE',
  // Processing errors
  PROCESSING_FAILED: 'PROCESSING_FAILED',
  PROCESSING_EMPTY_SELECTION: 'PROCESSING_EMPTY_SELECTION',
  PROCESSING_IN_PROGRESS: 'PROCESSING_IN_PROGRESS',
  INVALID_TRANSITION: 'INVALID_TRANSITION',
  DASHBOARD_PACKAGE_DATA_INCOMPATIBLE: 'DASHBOARD_PACKAGE_DATA_INCOMPATIBLE',
  DASHBOARD_PACKAGE_GENERATION_CONFLICT: 'DASHBOARD_PACKAGE_GENERATION_CONFLICT',
  DASHBOARD_PACKAGE_QUERY_REQUIRED: 'DASHBOARD_PACKAGE_QUERY_REQUIRED',
  DASHBOARD_CHART_LIMIT_EXCEEDED: 'DASHBOARD_CHART_LIMIT_EXCEEDED',
  DASHBOARD_CHART_LIMIT_DRIFT: 'DASHBOARD_CHART_LIMIT_DRIFT',
  // A declared filter dimension the stored rows cannot address yet; the remedy
  // is a rebuild, so the control is marked unavailable pending rebuild.
  DASHBOARD_FILTER_DIMENSION_UNAVAILABLE: 'DASHBOARD_FILTER_DIMENSION_UNAVAILABLE',
} as const

export type ErrorCode = (typeof ErrorCode)[keyof typeof ErrorCode]

export const PackageDataStatus = {
  EMPTY: 'empty',
  COMPATIBLE: 'compatible',
  REUPLOAD_REQUIRED: 'reupload_required',
} as const
export type PackageDataStatus = (typeof PackageDataStatus)[keyof typeof PackageDataStatus]

export const PackageDiffAction = {
  CREATE: 'create',
  UPDATE: 'update',
  REMOVE: 'remove',
} as const
export type PackageDiffAction = (typeof PackageDiffAction)[keyof typeof PackageDiffAction]

export const PackageEntityKind = {
  DASHBOARD: 'dashboard',
  GRAPH: 'graph',
  FILTER: 'filter',
  LAYOUT: 'layout',
  PROCESSING: 'processing',
} as const
export type PackageEntityKind = (typeof PackageEntityKind)[keyof typeof PackageEntityKind]

export const DashboardPackageCapability = {
  MEASURE_SELECTION: 'measure_selection',
  DISPLAY_BRAND_FOLDING: 'display_brand_folding',
  SCOPED_FILTERS: 'scoped_filters',
  DAILY_BASE_REDUCTION: 'daily_base_reduction',
  MIXED_BAR_LINE: 'mixed_bar_line',
  HORIZONTAL_STACKS: 'horizontal_stacks',
  ABSOLUTE_STACKS_PERCENT_LABELS: 'absolute_stacks_percent_labels',
  DURATION_ANNOTATIONS: 'duration_annotations',
  ISO_YTD_SCATTER: 'iso_ytd_scatter',
  DISPLAY_GROUP_SUMMARIES: 'display_group_summaries',
  PAIRED_LAYOUT: 'paired_layout',
  ENTITY_SCOPE_V2: 'entity_scope_v2',
} as const
export type DashboardPackageCapability = (typeof DashboardPackageCapability)[keyof typeof DashboardPackageCapability]

export const DashboardQueryDimensionMode = {
  BRAND: 'brand',
  ADVERTISER: 'advertiser',
} as const
export type DashboardQueryDimensionMode = (typeof DashboardQueryDimensionMode)[keyof typeof DashboardQueryDimensionMode]

/**
 * Managed-query display group identity, mirroring the backend
 * ``DashboardQueryGroupKind`` (``src/mkobi/models/enums.py``). A real selected
 * brand named ``OTHERS`` is ``BRAND`` with ``value`` ``OTHERS``; the pooled
 * unselected group is ``OTHERS`` with a null value.
 */
export const DashboardQueryGroupKind = {
  BRAND: 'brand',
  ADVERTISER: 'advertiser',
  OTHERS: 'others',
} as const
export type DashboardQueryGroupKind = (typeof DashboardQueryGroupKind)[keyof typeof DashboardQueryGroupKind]

export const DashboardQueryAnnotationKind = {
  DURATION_AVERAGE: 'duration_average',
  STACK_TOTAL: 'stack_total',
} as const
export type DashboardQueryAnnotationKind = (typeof DashboardQueryAnnotationKind)[keyof typeof DashboardQueryAnnotationKind]

export const DashboardQueryRowStatus = {
  COMPLETE: 'complete',
  EMPTY: 'empty',
  OUTPUT_LIMIT: 'output_limit',
  UNAVAILABLE: 'unavailable',
} as const
export type DashboardQueryRowStatus = (typeof DashboardQueryRowStatus)[keyof typeof DashboardQueryRowStatus]

/**
 * How far the response's coverage counters can be trusted, mirroring the
 * backend ``DashboardQueryCoverage``. ``UNCOMPUTED`` states that no coverage
 * calculation ran (an options-only read); its counters are meaningless and must
 * never be read as an observed zero.
 */
export const DashboardQueryCoverage = {
  OBSERVED_ONLY: 'observed_only',
  UNCOMPUTED: 'uncomputed',
} as const
export type DashboardQueryCoverage = (typeof DashboardQueryCoverage)[keyof typeof DashboardQueryCoverage]

/**
 * Why a nullable managed-query value is unavailable, mirroring the backend
 * ``DashboardQueryValueReason``. A known numerical zero is never one of these.
 */
export const DashboardQueryValueReason = {
  NO_DATA: 'no_data',
  NO_CURRENT_DATA: 'no_current_data',
  NO_PRIOR_DATA: 'no_prior_data',
  ZERO_DENOMINATOR: 'zero_denominator',
  NO_QUALIFYING_WEEKS: 'no_qualifying_weeks',
  NO_DEFINED_AWW: 'no_defined_aww',
  MISSING_ISO_WEEK: 'missing_iso_week',
  OUTPUT_LIMIT: 'output_limit',
} as const
export type DashboardQueryValueReason = (typeof DashboardQueryValueReason)[keyof typeof DashboardQueryValueReason]

/**
 * Control kind of a packaged filter, mirroring the backend ``PackageControlKind``
 * (``src/mkobi/models/enums.py``). Mirrored client-visible by the B05-GATE
 * consumed-enum decision so the managed control dispatch branches on a typed
 * value instead of hardcoded string literals (project Rule 10, StrEnum).
 */
export const PackageControlKind = {
  SELECT: 'select',
  MULTISELECT: 'multiselect',
  DATE_INTERVAL: 'date_interval',
  SEGMENTED: 'segmented',
  NUMBER: 'number',
} as const
export type PackageControlKind = (typeof PackageControlKind)[keyof typeof PackageControlKind]

/**
 * A request slot a control's own option context can read, mirroring the backend
 * ``OptionContextSlot`` (``src/mkobi/models/dashboard_query.py``).
 *
 * The server publishes each control's exact set as ``context_slots``; the client
 * only maps a slot to its value in the request context and never infers which
 * slots feed which control (task 374). An unknown slot must fall back to the
 * all-slots fail-safe, never to an optimistic subset.
 */
export const OptionContextSlot = {
  AUDIENCE: 'audience',
  CATEGORY: 'category',
  CATEGORY_IDS: 'category_ids',
  ADVERTISERS: 'advertisers',
  DISPLAY_BRANDS: 'display_brands',
  DATE_INTERVAL: 'date_interval',
  DIMENSION_MODE: 'dimension_mode',
  ENTITY_IDS: 'entity_ids',
  MEASURE: 'measure',
  PROFILE_YEAR: 'profile_year',
} as const
export type OptionContextSlot = (typeof OptionContextSlot)[keyof typeof OptionContextSlot]

/**
 * Declarative chart capability of a packaged chart, mirroring the backend
 * ``PackageChartKind`` (``src/mkobi/models/enums.py``). Mirrored client-visible
 * by THEISS-B05-C1 so the managed chart renderer dispatches on a typed value
 * (project Rule 10, StrEnum) and the switch is exhaustive over it.
 */
export const PackageChartKind = {
  STACKED_BAR: 'stacked_bar',
  SHARE_BAR: 'share_bar',
  GROUPED_BAR: 'grouped_bar',
  BAR_LINE: 'bar_line',
  SCATTER: 'scatter',
} as const
export type PackageChartKind = (typeof PackageChartKind)[keyof typeof PackageChartKind]

/**
 * Supported managed-ingestion input kinds, mirroring the backend
 * ``FileExtensionEnum`` (``src/mkobi/models/enums.py``). The value is the bare
 * extension without a leading dot, so a filename suffix is
 * ``'.' + FileExtensionEnum.CSV_GZ``.
 */
export const FileExtensionEnum = { CSV: 'csv', CSV_GZ: 'csv.gz' } as const
export type FileExtensionEnum = (typeof FileExtensionEnum)[keyof typeof FileExtensionEnum]

/**
 * Durable managed-ingestion batch lifecycle, mirroring the backend
 * ``IngestionBatchStatus`` (``src/mkobi/models/enums.py``). Mirrored
 * client-visible so the batch controller (015) and status surfaces branch on a
 * typed value instead of hardcoded string literals (project Rule 10, StrEnum).
 */
export const IngestionBatchStatus = {
  ADMITTING: 'admitting',
  QUEUED: 'queued',
  PREPARING: 'preparing',
  AWAITING_CONFIRMATION: 'awaiting_confirmation',
  PUBLISHING: 'publishing',
  COMPLETED: 'completed',
  FAILED: 'failed',
  CANCELLED: 'cancelled',
  EXPIRED: 'expired',
} as const
export type IngestionBatchStatus = (typeof IngestionBatchStatus)[keyof typeof IngestionBatchStatus]

/**
 * Per-member preparation state, mirroring the backend ``IngestionMemberStatus``
 * (``src/mkobi/models/enums.py``). Preparation is separate from committed
 * publication, so ``PREPARED`` does not mean the member's rows are visible.
 */
export const IngestionMemberStatus = {
  DECLARED: 'declared',
  UPLOADED: 'uploaded',
  PREPARING: 'preparing',
  PREPARED: 'prepared',
  COMPLETED: 'completed',
  FAILED: 'failed',
} as const
export type IngestionMemberStatus = (typeof IngestionMemberStatus)[keyof typeof IngestionMemberStatus]

/**
 * Independently retryable cleanup of batch-owned artifacts, mirroring the
 * backend ``IngestionCleanupStatus`` (``src/mkobi/models/enums.py``). A failed
 * cleanup does not undo an already committed publication.
 */
export const IngestionCleanupStatus = {
  PENDING: 'pending',
  RUNNING: 'running',
  COMPLETED: 'completed',
  FAILED: 'failed',
} as const
export type IngestionCleanupStatus = (typeof IngestionCleanupStatus)[keyof typeof IngestionCleanupStatus]
