/**
 * Managed dashboard query contracts, mirrored verbatim from the accepted B04
 * backend models in ``src/mkobi/models/dashboard_query.py``.
 *
 * These are the wire types for ``POST /dashboards/{dashboard_id}/package-query``:
 * one coherent generation carrying every requested chart and contextual option
 * page, all read inside a single Repeatable Read snapshot. The backend rejects
 * NaN/infinity (``Field(allow_inf_nan=False)``), so a finite number is typed as
 * ``Finite`` and a genuinely unavailable value is ``null`` paired with an
 * explicit {@link DashboardQueryValueReason}. A known numerical zero is always a
 * real ``0`` and never an unavailable reason.
 *
 * Closed mirror: only vocabulary the client actually consumes is declared here.
 * Server-only families that arrive already resolved remain un-mirrored by the
 * explicit gate decision (see ``THEISS-B05-GATE-decisions.md`` section 6).
 */

import type {
  DashboardQueryAnnotationKind,
  DashboardQueryCoverage,
  DashboardQueryDimensionMode,
  DashboardQueryGroupKind,
  DashboardQueryRowStatus,
  DashboardQueryValueReason,
  OptionContextSlot,
  PackageControlKind,
} from './enums'
import type {
  PackageBindingKind,
  PackageDefaultPolicy,
  PackageMeasureFamily,
  PackageScope,
} from './api.types'

/** A finite number: NaN and Infinity are rejected by the backend contract. */
export type Finite = number

/**
 * Managed-query request bounds.
 *
 * These re-export the generated projection from
 * ``shared/api/generated/constraints`` so no client module re-types a server
 * bound. The values are derived from the published OpenAPI schema by
 * ``frontend/scripts/generate-api-types.mjs``; changing a bound therefore flows
 * through regeneration instead of a hand edit here.
 */
export {
  MANAGED_MAX_SELECTION_VALUES as MAX_SELECTION_VALUES,
  MANAGED_MAX_VALUE_LENGTH as MAX_VALUE_LENGTH,
  MANAGED_OPTION_PAGE_LIMIT_DEFAULT as DEFAULT_OPTION_PAGE_LIMIT,
  MANAGED_OPTION_PAGE_LIMIT_MAX as MAX_OPTION_PAGE_LIMIT,
} from '../api/generated/constraints'

/**
 * The complete generation a client expects, compared all-or-none.
 *
 * A ``null`` ``published_revision`` means "no data has been published yet",
 * deliberately distinct from revision ``1`` (the first publication). The value
 * is complete or absent; a partial object is refused by the closed backend
 * model, so a stale client cannot accidentally match a half-filled request.
 */
export interface ExpectedGeneration {
  published_revision: number | null
  reset_epoch: number
  definition_revision: number
  fingerprint: string
}

/** Inclusive typed date interval; reversed or half-specified is refused. */
export interface QueryDateInterval {
  start: string
  end: string
}

/** One requested option page; the caller addresses a known control id. */
export interface QueryOptionControl {
  control_id: string
  offset: number
  limit: number
  search?: string | null
}

/** Market categories and display selection for an opted-in V2 definition. */
export interface QueryEntityScope {
  dimension_mode: DashboardQueryDimensionMode
  category_ids: string[]
  entity_ids: string[]
}

/**
 * One bounded request for charts and/or contextual option discovery.
 *
 * ``chart_ids`` omitted means "all charts"; an empty list means "no charts"
 * (an options-only discovery request). ``audience`` is required for any chart
 * query and may be omitted only for an options-only request. Every other field
 * is optional and resolves to the frozen resource default.
 */
export interface DashboardPackageQueryRequest {
  chart_ids?: string[] | null
  measure?: string | null
  audience?: string | null
  category?: string | null
  advertisers?: string[]
  date_interval?: QueryDateInterval | null
  display_brands?: string[]
  profile_year?: number | null
  all_profile_years?: boolean
  active_week_threshold?: Finite | null
  options?: QueryOptionControl[]
  expected_generation?: ExpectedGeneration | null
  entity_scope?: QueryEntityScope | null
}

/**
 * A nullable finite number paired with the reason it is unavailable.
 *
 * ``value`` is set only when a number could be calculated (including a real
 * known ``0``). When ``value`` is ``null``, ``reason`` names the condition; the
 * two are mutually exclusive by construction. TypeScript cannot express the
 * runtime XOR as a single closed type without ceremony, so the contract is
 * documented here and enforced by the backend validator.
 */
export interface TypedValue {
  value: Finite | null
  reason: DashboardQueryValueReason | null
}

/**
 * Collision-free display group identity.
 *
 * A real group is keyed by its dimension and exact name, including a literal
 * ``OTHERS`` label. The synthetic pool is keyed by ``others`` with a null value.
 */
export interface GroupIdentity {
  kind: DashboardQueryGroupKind
  value: string | null
  id: string
  label: string
}

/** The literal id of the single pooled unselected-brand group. */
export const POOLED_OTHERS_GROUP_ID = 'others'

/** Build the collision-free id the backend uses for a real selected brand. */
export function brandGroupId(exactName: string): string {
  return `brand:${exactName}`
}

/** One calculated output row: a dimension key plus typed numerical values. */
export interface TypedRow {
  key: Record<string, string | number | null>
  values: Record<string, TypedValue>
}

/** A prior-period comparison value attached to one displayed row. */
export interface ComparisonLine {
  key: Record<string, string | number | null>
  values: Record<string, TypedValue>
}

/** A bounded per-chart annotation (for example a duration average). */
export interface ChartAnnotation {
  key: string
  value: TypedValue
  kind: DashboardQueryAnnotationKind
  dimensions: Record<string, string | number | null>
}

/**
 * One displayed group's year-specific scatter endpoint.
 *
 * ``x`` (qualifying weeks) and ``y`` (average weekly weight) are nullable; an
 * undefined AWW has no numerical ``y`` at all, so no point is fabricated at
 * zero. ``active_weeks`` stays a known count even when AWW is undefined.
 */
export interface ScatterPoint {
  group: GroupIdentity
  iso_year: number
  x: TypedValue
  y: TypedValue
  active_weeks: TypedValue
}

/** One per-year arithmetic-mean summary over displayed groups. */
export interface ScatterSummary {
  iso_year: number
  mean_aww: TypedValue
  mean_active_weeks: TypedValue
}

export interface ProfileScatterPoint {
  group: GroupIdentity
  total_rating: number
  observed_weeks: number
  aww: number
}

export interface ProfileScatter {
  year: number
  points: ProfileScatterPoint[]
  x_center: TypedValue
  y_center: TypedValue
}

export interface ComparableYTDWindow {
  year: number
  start: string
  end: string
  observed_start: string
  observed_end: string
}

export interface ComparableYTD {
  cutoff: string
  windows: ComparableYTDWindow[]
}

/**
 * One chart measure's observation evidence.
 *
 * The unit is the **source fact**, exactly the unit the stored
 * ``__mkobi_coverage`` object uses: two source facts that land on the same chart
 * key count twice, never once. ``observed`` is the number of source facts in the
 * chart that carried a numeric value for this measure and is always a part of
 * ``MeasureCoverage.observed_facts``. ``available`` is true exactly when
 * ``observed`` is positive; a value that was not available is never a zero.
 */
export interface MeasureCoverageValue {
  /** Source facts that carried this measure. */
  observed: number
  available: boolean
}

/**
 * One chart's per-measure observation coverage (API ``metric_coverage``).
 *
 * This is not ``CoverageMetadata``: that reports the observed eligible date
 * range. All counts here are **source facts**, so "N of M facts observed" is
 * `measures[m].observed` of `observed_facts`.
 *
 * Three states, mutually exclusive:
 *
 * - **legacy** - the aggregate states no coverage, so this object is absent
 *   (never `null`); render the legacy payload unchanged.
 * - **covered** - `strict` is `true`: the chart's store carries the reserved
 *   coverage, so the counts are real.
 * - **unavailable** - a covered chart whose selected measure no fact observed:
 *   `unavailable_reason` is `NO_DATA` and the measure's `observed` is 0, while
 *   `observed_facts` still states the population that was read. Do NOT fall
 *   back to an older endpoint or legacy payload when the object is present with
 *   `NO_DATA`; render the "no data" state instead.
 *
 * - `observed_facts` - the chart's source-fact population (every fact in the
 *   chart's scope).
 * - `applicable_facts` - the part of it the chart's own dimension renders.
 * - `missing_dimension_facts` - the facts that dimension left out (e.g. a fact
 *   whose duration is blank), reported rather than read as zero.
 * - `measured_facts` - the source facts behind what the chart emitted. For the
 *   entity-dimension scatter this is the source-fact population behind the
 *   plotted points (0 when nothing is emitted); the drawable point count is the
 *   chart's own row count, kept separate.
 * - `ratio_observed_weeks` - only for scatter charts: the weeks that carried
 *   an observed rating (pair/rating denominators).
 */
export interface MeasureCoverage {
  /** Always `true` when the object is present; there is no other present state. */
  strict: true
  /** Source facts in the chart's scope: the denominator of "N of M facts". */
  observed_facts: number
  /** Source facts the chart's own dimension renders. */
  applicable_facts: number
  /**
   * Source facts behind what the chart emitted, in the same source-fact unit as
   * `observed_facts`. For the entity-dimension scatter this is the source-fact
   * population behind the plotted points (0 when nothing is emitted), never the
   * drawable point count.
   */
  measured_facts: number
  /** Source facts the chart's dimension could not place. */
  missing_dimension_facts: number
  /** Weeks that carried an observed rating, on scatter charts only. */
  ratio_observed_weeks: number | null
  /** Per selected measure, its source-fact observation count. */
  measures: Record<string, MeasureCoverageValue>
  /** `NO_DATA` when no fact observed the selected measure. */
  unavailable_reason: DashboardQueryValueReason | null
}

/**
 * One chart's inclusive observed date range under its own graph and full applied
 * row scope (API ``observed_range``).
 *
 * Deliberately separate from ``CoverageMetadata``: that query-level block is one
 * generation-wide, audience-only range on the first chart graph. Here
 * ``observed_start`` and ``observed_end`` are inclusive civil dates and are
 * ``null`` only when a computed chart observed no date at all; ``UNCOMPUTED``
 * carries no bounds, and a legacy payload omits the field entirely.
 */
export interface ChartObservedRange {
  coverage: DashboardQueryCoverage
  observed_start: string | null
  observed_end: string | null
}

/**
 * One chart's complete typed result within the generation.
 *
 * A complete chart carries ``rows``; an ``OUTPUT_LIMIT`` chart carries only
 * ``true_row_count`` and no rows, comparisons, annotations or summaries, so a
 * partial ratio or population mean can never be served.
 */
export interface ChartResult {
  chart_id: string
  status: DashboardQueryRowStatus
  scope: QueryScope
  groups: GroupIdentity[]
  rows: TypedRow[]
  comparisons: ComparisonLine[]
  annotations: ChartAnnotation[]
  scatter_points: ScatterPoint[]
  scatter_summaries: ScatterSummary[]
  true_row_count: number
  returned_row_count: number
  unavailable_reason: DashboardQueryValueReason | null
  /**
   * The effective per-chart limit applied when this result was refused
   * (``min(max_rows_per_graph, remaining_budget)``). It bounds grouped output
   * rows, not chart series, and is omitted (never a frontend literal) on every
   * result that was not refused.
   */
  output_limit?: number | null
  comparable_ytd?: ComparableYTD
  segment_order?: string[]
  profile_scatter?: ProfileScatter
  /**
   * Chart-level inclusive observed date bounds under this chart's own graph and
   * full applied row scope. Omitted (never ``null``) on a legacy payload.
   */
  observed_range?: ChartObservedRange
  /**
   * Per-measure observation evidence. Omitted (never ``null``) when the
   * aggregate predates stored coverage, so a legacy payload keeps its exact
   * shape. Read it with ``metric_coverage?.`` and fall back to the value alone.
   */
  metric_coverage?: MeasureCoverage
}

/**
 * One returned ISO bucket's full week, clipped current dates and prior baseline.
 */
export interface QueryWeekScope {
  iso_year: number
  iso_week: number
  week_start: string
  week_end: string
  effective_start: string
  effective_end: string
  current_partial_week: boolean
  prior_start: string | null
  prior_end: string | null
  prior_reason: DashboardQueryValueReason | null
}

export interface QueryScope {
  audience: string | null
  category: string | null
  advertisers: string[]
  date_start: string | null
  date_end: string | null
  profile_year: number | null
  iso_year: number | null
  iso_week_start: number | null
  iso_week_end: number | null
  current_partial_week: boolean
  active_week_threshold: number | null
  weekly_periods: QueryWeekScope[]
  prior_date_start: string | null
  prior_date_end: string | null
  prior_reason: DashboardQueryValueReason | null
}

/** Observed eligible-range evidence, never a source-completeness claim. */
export interface CoverageMetadata {
  coverage: DashboardQueryCoverage
  observed_start: string | null
  observed_end: string | null
  observed_date_count: number
  observed_gaps: boolean
}

/** One option candidate with its exact stable identity. */
export interface OptionValue {
  value: string
  label: string
}

/**
 * Validity of the currently selected values against the complete relation.
 *
 * ``valid``/``invalid`` describe the COMPLETE eligible option relation, not a
 * single returned page, so a correct selection is never dropped merely because
 * it is absent from page one.
 */
export interface SelectedValueValidity {
  control_id: string
  valid: string[]
  invalid: string[]
}

/** One control's bounded page plus its complete-relation totals. */
export interface OptionPage {
  control_id: string
  total_count: number
  offset: number
  limit: number
  values: OptionValue[]
  validity: SelectedValueValidity | null
}

/** A declared control's effective context and resolved default. */
export interface OptionControl {
  control_id: string
  label: string
  kind: PackageControlKind
  scope: PackageScope
  binding: PackageBindingKind
  default_policy: PackageDefaultPolicy | null
  default: string | number | string[] | null
  multiple: boolean
  required: boolean
  /**
   * The request slots this control's own option context reads, own slot
   * excluded (task 374). The backend derives it from the executed option read;
   * the client builds its invalidation set from it alone.
   */
  context_slots: OptionContextSlot[]
}

/** The one complete generation every result in a response belongs to. */
export interface DashboardQueryGeneration {
  dashboard_id: string
  package_key: string
  schema_version: number
  version: string
  definition_revision: number
  data_contract_fingerprint: string
  fingerprint: string
  published_revision: number | null
  reset_epoch: number
}

/** One allowlisted measure choice from the frozen resource. */
export interface MeasureOption {
  id: string
  label: string
  family: PackageMeasureFamily
  standardized: boolean
}

/** The frozen measure vocabulary and the resolved selection. */
export interface DashboardMeasures {
  selected: string
  selected_label: string
  family: PackageMeasureFamily
  standardized: boolean
  catalog: MeasureOption[]
}

/** Resource/measure/control defaults and context shared by all results. */
export interface QueryContext {
  measures: DashboardMeasures
  controls: OptionControl[]
  business_timezone: string
  reference_date: string
}

/** The complete managed query response: one generation, all results. */
export interface DashboardPackageQueryResponse {
  generation: DashboardQueryGeneration
  context: QueryContext
  charts: ChartResult[]
  options: OptionPage[]
  coverage: CoverageMetadata
  total_returned_rows: number
  output_limit_reached: boolean
  entity_scope?: QueryEntityScope
  /**
   * The sorted ascending available structure years carried by an
   * ``all_profile_years`` structure response. Absent from responses to ordinary
   * single-year requests.
   */
  profile_years?: number[] | null
}

/**
 * The data-action refusals a managed dashboard can state about its imported
 * data, in precedence order.
 *
 * This is deliberately not a wire type: it is the shared client contract
 * between the dashboard presentation (`managedDataActionsState.ts`, which owns
 * the user-facing sentences) and the managed upload dialog
 * (`ManagedBatchUploadModal.tsx`, which states why Start is unavailable). It
 * lives in `shared/` so `upload/` can name a reason without importing a
 * dashboard module, which keeps the feature boundary one-way
 * (dashboards → upload).
 */
export type DataActionReason =
  | 'authority_expired'
  | 'owner_unavailable'
  | 'data_state_unknown'
  | 'import_in_progress'
  | 'previous_import_unresolved'
  | 'preparing_for_confirmation'
