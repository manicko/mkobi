import type { PackageDataStatus, PackageDiffAction, PackageEntityKind } from './enums'
import type { UserRole, DashboardPermission, GraphType, FilterType, ProcessingStatus, RegistrationStatus, BarmodeEnum } from './enums'
import type { Data } from 'plotly.js'
import { ErrorCode } from './enums'
import type { components } from '../api/generated/api'

// Re-export ErrorCode type for external use
export type { ErrorCode }

/**
 * SuccessResponse interface for endpoints returning a simple success message.
 */
export interface SuccessResponse {
  message: string
}

/**
 * ApiError interface matching backend RFC 7807 Problem Details format.
 * All fields are required per the specification.
 */
export interface ApiError {
  type: string
  title: string
  status: number
  detail: string
  code: ErrorCode
  details?: Record<string, unknown>
}

/**
 * Legacy FastAPI validation error format structure.
 */
export interface ValidationFieldError {
  loc: string[]
  msg: string
  type: string
  input?: string
}

// Layout type matching backend LayoutRead model (moved from adminApi.ts)
export interface LayoutRead {
  id: string
  name: string
  definition: Record<string, unknown>
  created_at: string
  updated_at: string
}

/**
 * The signed-in user, derived verbatim from the generated ``UserRead`` wire
 * component. The wire contract is the single authority: no hand mirror is
 * allowed here, because the generated-drift check only compares the generated
 * modules to the committed document and cannot see a re-typed copy. The
 * required ``is_active`` flag and the optional ``updated_at`` /
 * ``force_password_change`` members come straight from the schema.
 *
 * A UI-only projection must be a distinct, named mapping with its own test —
 * never a second shape under this wire name.
 */
export type UserProfile = components['schemas']['UserRead']

export interface DashboardSummary {
  id: string
  name: string
  description: string | null
  permission: DashboardPermission
  created_at: string
}

export interface LoginRequest {
  email: string
  password: string
}

/** Access token pair, derived verbatim from the generated ``Token`` component. */
export type Token = components['schemas']['Token']

/**
 * Sign-in response, derived verbatim from the generated ``TokenWithUser``
 * component so the embedded user is always the wire ``UserRead``.
 */
export type AuthResponse = components['schemas']['TokenWithUser']

export interface Dashboard {
  id: string
  name: string
  description: string | null
  config: DashboardConfig
}

export interface Filter {
  id: string
  name: string
  type: FilterType
  options?: Record<string, unknown>
}

/** Upload acknowledgement, derived verbatim from the generated ``UploadResponse`` component. */
export type UploadResponse = components['schemas']['UploadResponse']

export interface DashboardConfig {
  package_binding?: DashboardPackageBinding | null
  package_data_state?: DashboardPackageDataState | null
  graph_types: GraphType[]
  filters?: DashboardFilterConfig[]
  aggregations?: DashboardAggregationConfig[]
  charts?: DashboardChartConfig[]
  title?: string
  description?: string
}

export interface DashboardFilterConfig {
  field: string
  type: string
  multi?: boolean
  source?: string
  options?: Array<{ label: string; value: string }>
  default?: string | string[] | number
}

export interface DashboardAggregationConfig {
  type: string
  field: string
}

export interface DashboardChartConfig {
  type: GraphType
  x?: string
  y?: string
  title?: string
  config?: Record<string, unknown>
}

/**
 * The effective-filter projection, derived verbatim from the generated
 * ``EffectiveFilters`` component.
 *
 * The wire contract is the single authority for the canonical ``field``, the
 * normalized ``options``/``default`` and the conflict vocabulary. A hand mirror
 * is forbidden here for the same reason as every other wire DTO: the
 * generated-drift check only compares the generated modules to the committed
 * document and cannot see a re-typed copy.
 */
export type DashboardEffectiveFilters = components['schemas']['EffectiveFilters']

/** One published filter control, derived from the generated definition component. */
export type DashboardEffectiveFilterDefinition =
  components['schemas']['EffectiveFilterDefinition']

/**
 * One normalized static option. ``label`` is display text only; ``value`` is the
 * selection key the aggregate request carries.
 */
export type DashboardEffectiveFilterOption = components['schemas']['EffectiveFilterOption']

/** One field an operator must reconcile, derived from the generated conflict component. */
export type DashboardEffectiveFilterConflict =
  components['schemas']['EffectiveFilterConflict']

/** The closed conflict vocabulary, derived from the generated enum. */
export type DashboardEffectiveFilterConflictReason =
  components['schemas']['EffectiveFilterConflictReason']

/** Which input produced a definition, derived from the generated enum. */
export type DashboardEffectiveFilterOrigin = components['schemas']['EffectiveFilterOrigin']

/** The closed evaluable filter-type vocabulary, derived from the generated enum. */
export type EvaluableFilterType = components['schemas']['EvaluableFilterType']

/**
 * The published readiness verdict for one filter definition, derived from the
 * generated enum.
 *
 * ``ready`` is a usable dimension, ``unavailable`` is a declared dimension the
 * stored rows do not carry (the aggregate boundary refuses a selection with the
 * named conflict) and ``no_data`` is an ordinary zero-row dashboard. Only
 * ``unavailable`` disables the control and removes it from the request payload;
 * ``no_data`` keeps today's empty-chart answer.
 */
export type FilterAvailability = components['schemas']['FilterAvailability']

/** The reason a definition is unavailable, derived from the generated enum. */
export type FilterUnavailableReason = components['schemas']['FilterUnavailableReason']

/** One selection value the aggregate request can carry for a single control. */
export type FilterSelectionValue = string | number | boolean

/**
 * An applied selection: one scalar, or the string list a multiselect sends.
 *
 * This is the client twin of the server's wire union
 * ``FilterValue = str | int | float | bool | list[str]``; the list branch is
 * text-only because the aggregate payload's array branch is ``list[str]``.
 */
export type FilterValue = FilterSelectionValue | string[]

/** Applied selections keyed by each control's canonical ``field``. */
export type FilterState = Record<string, FilterValue>

/**
 * One renderable filter control, mapped 1:1 from an
 * ``EffectiveFilterDefinition``.
 *
 * ``field`` is the canonical selection key: it is the local state key, the
 * aggregate request key and the dynamic-option query key, because the server
 * made it the one key the stored dimension, the option vocabulary and the read
 * predicate share. ``name`` is display text only. ``options`` and ``default``
 * are the server's normalized answers and are never re-normalized here — the
 * server already collapsed scalar and labeled entries into one model and
 * deduped it.
 *
 * ``availability`` and ``unavailableReason`` are the served readiness verdict.
 * Only ``unavailable`` disables the control and keeps its key out of the
 * aggregate request; the chart stays readable because the key is absent, not
 * because an error was swallowed.
 */
export interface FilterDetail {
  field: string
  name: string
  type: EvaluableFilterType
  multi: boolean
  source: string | null
  options: DashboardEffectiveFilterOption[]
  default: FilterSelectionValue[] | null
  origins: DashboardEffectiveFilterOrigin[]
  filterId: string | null
  availability: FilterAvailability
  unavailableReason: FilterUnavailableReason | null
}

export interface FilterValuesResponse {
  filter_name: string
  values: string[]
  /** The true, untruncated distinct-value count supplied by the server. */
  total_values: number
}

export interface RegistrationRequest {
  email: string
}

export interface RegistrationResponse {
  message: string
  id: string
}

export interface DashboardDetail {
  id: string
  name: string
  description: string | null
  config: DashboardConfig
  permission: DashboardPermission
  layout_id: string | null
  layout: LayoutRead | null
  /**
   * The additive effective-filter projection published on the detail read.
   *
   * ``null`` (or absent) means "no standalone control set": the projection is
   * not applicable to a package-bound dashboard and is not computed for the
   * admin list. It is never a signal to rebuild a control set from
   * ``config.filters``, which is the stored declaration, not the validated
   * projection.
   */
  effective_filters?: DashboardEffectiveFilters | null
  created_at: string
  updated_at: string
}

export interface AggregatedDataRequest {
  dashboard_id: string
  graph_id?: string
  filters?: string
}

export interface AggregatedDataResponse {
  graphs: GraphDataWithConfig[]
  /** The dashboard-wide true, untruncated row count (server-supplied). */
  total_rows: number
  /** True when any graph's rows were bounded by the server caps. */
  truncated: boolean
}

export interface AxisConfig {
  title?: string
  label?: string
  range?: number[]
  type?: string
}

export interface ChartLayoutConfig {
  title?: string
  xaxis?: AxisConfig
  yaxis?: AxisConfig
  showlegend?: boolean
  height?: number
  width?: number
  template?: string
}

export interface GraphDataWithConfig {
  graph_id: string
  type: GraphType
  name: string
  data: Data[]
  /**
   * The number of rows the server actually placed in `data`. The lower bound
   * of the "Showing N of M" status line renders from this field. It is supplied
   * by the server so the number describes what the server sent even if the
   * client later transforms `data`.
   */
  returned_rows: number
  /**
   * The graph's true, untruncated row count, supplied by the server. The
   * "Showing N of M" status line renders from this field — never from a
   * client-side count of `data`, which would be an invented signal.
   */
  total_rows: number
  /** True exactly when `data` holds fewer rows than `total_rows`. */
  rows_truncated: boolean
  /**
   * The post-alias metric (measure) keys the server actually placed on the
   * served rows — each name is a key on a served row by construction. This is
   * NOT `config.metrics`: that is the operator's pre-alias input, which may
   * name a column the server never emitted.
   */
  metrics?: string[]
  /**
   * The post-alias dimension keys the server actually placed on the served
   * rows — each name is a key on a served row by construction. This is NOT
   * `config.x`: that is the operator's pre-alias input, which may name a
   * column the server never emitted.
   */
  dimensions?: string[]
  layout?: ChartLayoutConfig
  /**
   * The graph's stored `config`, served unchanged. This declaration
   * narrows the server's object to the members the renderer actually reads; the
   * wire can carry every declared config key, including the reserved ones, so a
   * member absent here is not a claim that the server omits it.
   *
   * `x`, `color` and `metrics` here are the operator's PRE-ALIAS
   * input, and they resolve only when they appear among the served `dimensions` /
   * `metrics` lists. `orientation` and `barmode` are read directly.
   *
   * `y` is the documented legacy single-measure fallback
   * (``GraphConfigDict.y``): it is consulted only on a graph without served
   * measure metadata, after the configured metrics observed on the rows and
   * before the literal `y` column.
   */
  config?: {
    x?: string
    color?: string
    metrics?: string[]
    y?: string | null
    orientation?: string
    barmode?: BarmodeEnum
  }
}

// Upload types
// UploadMode is now imported from './enums'

/**
 * Processing status, derived verbatim from the generated
 * ``ProcessingStatusResponse`` component: the finite ``status`` vocabulary is
 * the generated enum, ``progress`` / ``started_at`` / ``finished_at`` /
 * ``message`` are optional, and the timestamps may be null.
 */
export type ProcessingStatusResponse = components['schemas']['ProcessingStatusResponse']

export interface ProcessingResult {
  success: boolean
  task_id: string
  dashboard_id: string
  rows_processed: number
  message: string
}

// Admin types
export interface AdminUser {
  id: string
  email: string
  role: UserRole
  created_at: string
  force_password_change: boolean
}

export interface UpdateUserRoleRequest {
  role: UserRole
}

export interface CreateUserRequest {
  email: string
  password: string
  role: UserRole
}

export interface RegistrationRequestItem {
  id: string
  email: string
  status: RegistrationStatus
  requested_by_ip?: string
  reviewed_by?: string
  reviewed_at?: string
  created_at: string
}

export interface DashboardAdmin {
  id: string
  name: string
  description: string | null
  created_at: string
  updated_at: string
}

export interface CreateDashboardRequest {
  name: string
  description?: string
  layout?: string
}

export interface UpdateDashboardRequest {
  name?: string
  description?: string
  layout_id?: string | null
  config?: DashboardConfig
}

export interface DashboardAccess {
  user_id: string
  dashboard_id: string
  permission: DashboardPermission
}

export interface GrantAccessRequest {
  dashboard_id: string
  user_id: string
  permission: DashboardPermission
}

export interface ChangePasswordRequest {
  current_password: string
  new_password: string
  confirm_password: string
}

export interface ProcessingLog {
  id: string
  dashboard_id: string | null
  dashboard_name?: string | null
  status: ProcessingStatus
  message?: string
  started_at: string | null
  finished_at: string | null
  // Error code for RFC 7807 compliant error reporting when processing fails
  error_code?: ErrorCode | null
}

export interface LogFilters {
  dashboard_id?: string
  status_filter?: ProcessingStatus
  date_from?: string
  date_to?: string
}

// Activated package contracts mirror the validated server snapshot.
export type AggregationFunctionEnum = 'sum' | 'mean' | 'count' | 'min' | 'max' | 'median' | 'std' | 'var' | 'first' | 'last'

export interface DashboardPackageBinding {
  package_key: string
  schema_version: number
  version: string
  processor_key: string
  processor_version: number
  snapshot: DashboardPackageDefinition
  fingerprint: string
  data_contract_fingerprint: string
  definition_revision: number
  runtime_ids: DashboardPackageRuntimeIds
}

export interface DashboardPackageChange {
  entity: PackageEntityKind
  local_key: string
  action: PackageDiffAction
  runtime_id?: string | null
  preserves_identity?: boolean
  data_impact?: boolean
}

export interface DashboardPackageDataState {
  published_revision?: number | null
  reset_epoch?: number
  published_contract_fingerprint?: string | null
  status?: PackageDataStatus
}

export interface DashboardPackageDefinition {
  manifest: DashboardPackageManifest
  processing: PackageProcessingDefinition
  metrics: PackageMetricsDefinition
  charts: Array<PackageChartDefinition>
  filters: Array<PackageFilterDefinition>
  layout: PackageLayoutDefinition
}

export interface DashboardPackageManifest {
  key: string
  schema_version: number
  version: string
  title: string
  processor: string
  processor_version: number
  required_capabilities: Array<string>
  files: PackageResourceFiles
}

export interface DashboardPackagePreview {
  package_key: string
  dashboard_id: string | null
  fingerprint: string
  data_contract_fingerprint: string
  changes: Array<DashboardPackageChange>
  requires_acknowledgement: boolean
  definition_revision: number
}

export interface DashboardPackageRuntimeIds {
  graphs?: Record<string, string>
  filters?: Record<string, string>
  layouts?: Record<string, string>
}
export type OrientationEnum = 'v' | 'h'
export type PackageBindingKind = 'row' | 'measure' | 'display_group' | 'parameter'

export interface PackageChartDefinition {
  id: string
  code: string
  title: string
  kind: PackageChartKind
  orientation: OrientationEnum
  period: PackagePeriodPolicy
  dimensions: Array<string>
  measure_ids: Array<string>
  segment_field?: string | null
  denominator: PackageDenominator
  segment_labels: PackageLabelMode
  show_totals?: boolean
  show_duration_average?: boolean
  previous_year_total_line?: boolean
  prior_to_current_arrows?: boolean
  missing_comparison?: string
  scatter?: PackageScatterDefinition | null
}
export type PackageChartKind = 'stacked_bar' | 'share_bar' | 'grouped_bar' | 'bar_line' | 'scatter'
export type PackageControlKind = 'select' | 'multiselect' | 'date_interval' | 'segmented' | 'number'
export type PackageDefaultPolicy = 'all' | 'loaded_range' | 'require_choice' | 'latest_year'
export type PackageDenominator = 'none' | 'eligible_year' | 'display_group' | 'qualifying_weeks' | 'observed_weeks'

export interface PackageDurationFamily {
  family: PackageMeasureFamily
  raw_measure: string
  standard_measure: string
}

export interface PackageFilterDefinition {
  id: string
  label: string
  kind: PackageControlKind
  binding: PackageBindingKind
  field?: string | null
  parameter?: string | null
  scope: PackageScope
  chart_ids: Array<string>
  required?: boolean
  multiple?: boolean
  default?: string | number | Array<string> | null
  default_policy?: PackageDefaultPolicy | null
  minimum?: number | null
  options_from_data?: boolean
  exclude_own_selection_from_options?: boolean
  empty_means_all?: boolean
  unselected_label?: string | null
  select_all_and_clear?: boolean
  synchronized_slider?: boolean
}
export type PackageLabelMode = 'absolute' | 'percent'

export interface PackageLayoutDefinition {
  top_filter_ids: Array<string>
  sections: Array<PackageLayoutSection>
  stack_on_narrow_screens: boolean
}

export interface PackageLayoutSection {
  id: string
  chart_ids: Array<string>
  filter_ids: Array<string>
  heading?: string | null
}

export interface PackageMeasureDefinition {
  id: string
  label: string
  field: string
  family: PackageMeasureFamily
  standardized: boolean
  reduction: AggregationFunctionEnum
}
export type PackageMeasureFamily = 'ordinary' | 'sales'

export interface PackageMetricsDefinition {
  default: string
  measures: Array<PackageMeasureDefinition>
  duration_scale_seconds: number
  duration_families: Array<PackageDurationFamily>
}
export type PackageParser = 'text' | 'date' | 'decimal' | 'eligibility'
export type PackagePeriodPolicy =
  | 'calendar_year'
  | 'comparable_ytd'
  | 'iso_week_previous_year'
  | 'profile_year'
  | 'current_iso_ytd'

export interface PackageProcessingDefinition {
  delimiter: string
  encoding: string
  decimal_separator: string
  date_format: string
  fields: Array<PackageSourceField>
  derived_fields: Array<string>
  base_grain: Array<string>
  eligibility_field: string
  eligibility_value: string
  channel_suffix: string
  unknown_prime_values: Array<string>
  unknown_prime_label: string
  ratings_are_supplied_sums: boolean
  multiply_ratings_by_quantity: boolean
  preserve_zero_duration: boolean
}

export interface PackageResourceFiles {
  processing: string
  metrics: string
  charts: string
  filters: string
  layout: string
}

export interface PackageScatterDefinition {
  threshold_filter: string
  threshold_comparison: string
  numerator: string
  pool_before_threshold: boolean
  zero_qualifying_weeks: string
  summaries: Array<PackageSummaryKind>
  summary_population: string
  others_counted_once: boolean
  exclude_undefined_aww: boolean
  include_zero_week_counts: boolean
  focal_highlight: boolean
  business_timezone: string
  include_current_partial_week: boolean
  current_rows_through_reference_date: boolean
  previous_year_through_matching_iso_week: boolean
  missing_period: string
}
export type PackageScope = 'global' | 'profile' | 'chart'

export interface PackageSourceField {
  source: string
  field: string
  parser: PackageParser
  required?: boolean
}
export type PackageSummaryKind = 'mean_aww' | 'mean_active_weeks'

export interface DashboardPackageApplyResult {
  dashboard_id: string
  changed: boolean
  binding: DashboardPackageBinding
  data_state: DashboardPackageDataState
  preview: DashboardPackagePreview
}

export interface DashboardPackagePreviewRequest {
  dashboard_id?: string | null
}

export interface DashboardPackageApplyRequest {
  dashboard_id?: string | null
  name?: string | null
  acknowledge_data_invalidation?: boolean
}
