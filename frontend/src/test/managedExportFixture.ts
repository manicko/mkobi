/**
 * One accepted V2 export snapshot for the managed export suites (tasks 005/008/011).
 *
 * The export command consumes a capture that 004 validates: a trusted binding,
 * the two scoped requests that produced the accepted responses, and a query
 * identity that matches the capture. Every test that drives a real command needs
 * exactly this state, so it is built once here instead of being copied per suite.
 *
 * The shape is unchanged from the fixture the command suite first used, so the
 * deadline suite is proving the same accepted snapshot, not a second variant:
 *   market:    G01 (stacked bar) + G02 (share bar)
 *   structure: G05 (profile stack) + G11 (scatter)
 */

import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
  PackageFilterDefinition,
} from '../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
  QueryDateInterval,
  QueryEntityScope,
} from '../shared/types/managedDashboard.types'
import { getAuthenticatedSessionAuthority } from '../shared/auth/tokenStore'
import type { DashboardDetailAuthority } from '../features/dashboards/api/dashboardApi'
import {
  buildManagedV2ChartRequest,
  type ManagedV2QueryRequest,
} from '../features/dashboards/api/managedDashboardApi'
import {
  normalizeManagedV2Context,
  type ManagedControlSelections,
} from '../features/dashboards/model/managedDashboardState'
import type { ManagedExportCaptureInput } from '../features/dashboards/model/managedDashboardExportSnapshot'

const audienceControl: PackageFilterDefinition = {
  id: 'audience', label: 'Аудитория', kind: 'select', binding: 'row', field: 'audience',
  scope: 'global', required: true, default_policy: 'require_choice', chart_ids: [],
}

const yearControl: PackageFilterDefinition = {
  id: 'profile-year', label: 'Год', kind: 'segmented', binding: 'row', field: 'year',
  scope: 'profile', required: true, default_policy: 'latest_year', chart_ids: [],
}

const modeControl: PackageFilterDefinition = {
  id: 'dimension_mode', label: 'Режим', kind: 'select', binding: 'parameter', parameter: 'dimension_mode',
  scope: 'global', default: 'brand', chart_ids: [],
}

function chart(
  partial: Partial<PackageChartDefinition> &
    Pick<PackageChartDefinition, 'id' | 'code' | 'title' | 'kind' | 'period' | 'denominator'>,
): PackageChartDefinition {
  return { orientation: 'v', dimensions: [], measure_ids: [], segment_labels: 'absolute', ...partial }
}

export const marketVolume = chart({ id: 'annual-brand-volume', code: 'G01', title: 'Динамика объемов', kind: 'stacked_bar', period: 'calendar_year', denominator: 'none' })
export const marketShare = chart({ id: 'annual-brand-share', code: 'G02', title: 'Динамика доли', kind: 'share_bar', period: 'calendar_year', denominator: 'eligible_year', segment_labels: 'percent' })
export const structureDuration = chart({ id: 'duration-mix', code: 'G05', title: 'Хронометражи', kind: 'stacked_bar', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds', orientation: 'h', segment_labels: 'percent', show_duration_average: true })
export const structureScatter = chart({ id: 'weekly-weight-scatter', code: 'G11', title: 'Недельные веса YTD vs YA', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })

function makeDefinition(): DashboardPackageDefinition {
  return {
    manifest: {
      key: 'theiss', schema_version: 1, version: '2.0.0', title: 'Theiss',
      processor: 'theiss_v2', processor_version: 2, required_capabilities: ['entity_scope_v2'],
      files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
    },
    processing: {
      delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
      fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
      eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
      ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
    },
    metrics: {
      default: 'RtgPerSum', duration_scale_seconds: 30, duration_families: [],
      measures: [{ id: 'RtgPerSum', label: 'Рейтинг', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
    },
    charts: [marketVolume, marketShare, structureDuration, structureScatter],
    filters: [audienceControl, yearControl, modeControl],
    layout: {
      top_filter_ids: ['audience'],
      sections: [
        { id: 'overview', chart_ids: [marketVolume.id, marketShare.id], filter_ids: [] },
        { id: 'structure', chart_ids: [structureDuration.id, structureScatter.id], filter_ids: ['profile-year'], heading: '02 · Структура размещения' },
      ],
      stack_on_narrow_screens: true,
    },
  }
}

export const binding: DashboardPackageBinding = {
  package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
  processor_version: 2, fingerprint: 'fp-abc', data_contract_fingerprint: 'contract-1',
  definition_revision: 7, runtime_ids: {}, snapshot: makeDefinition(),
}

export const authority: DashboardDetailAuthority = { actorId: 'actor-1', sessionRevision: 0 }
export const interval: QueryDateInterval = { start: '2026-01-01', end: '2026-01-31' }

export function selections(overrides: ManagedControlSelections = {}): ManagedControlSelections {
  return { audience: 'Adults 18+', 'profile-year': 2026, ...overrides }
}

export function requests(
  values: ManagedControlSelections = selections(),
): { market: ManagedV2QueryRequest; structure: ManagedV2QueryRequest } {
  const context = normalizeManagedV2Context(binding, values)
  const expectedGeneration = { published_revision: 3, reset_epoch: 2, definition_revision: 7, fingerprint: 'fp-abc' }
  const entityScope: QueryEntityScope = { ...context.entity_scope, category_ids: ['cat-1'], entity_ids: ['brand:A', 'brand:B'] }
  const common = { binding, selections: values, expectedGeneration, options: [] }
  const market = buildManagedV2ChartRequest({ ...common, scope: 'market' })
  const structure = buildManagedV2ChartRequest({ ...common, scope: 'structure' })
  const audience = typeof values.audience === 'string' ? values.audience : null
  return {
    market: { ...market, measure: 'RtgPerSum', audience, date_interval: interval, entity_scope: entityScope },
    structure: {
      ...structure,
      measure: 'RtgPerSum',
      audience,
      date_interval: interval,
      profile_year: typeof values['profile-year'] === 'number' ? values['profile-year'] : 2026,
      entity_scope: entityScope,
    },
  }
}

export function generation(
  overrides: Partial<DashboardPackageQueryResponse['generation']> = {},
): DashboardPackageQueryResponse['generation'] {
  return {
    dashboard_id: 'dash-1', package_key: 'theiss', schema_version: 1, version: '2.0.0',
    definition_revision: 7, data_contract_fingerprint: 'contract-1', fingerprint: 'fp-abc',
    published_revision: 3, reset_epoch: 2, ...overrides,
  }
}

export function chartResult(chartId: string, overrides: Partial<ChartResult> = {}, scopeYear: number | null = null): ChartResult {
  return {
    chart_id: chartId,
    status: 'complete',
    scope: {
      audience: 'Adults 18+', category: null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: scopeYear,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд A' }],
    rows: [{
      key: { year: 2026, group: 'brand:A' },
      // Both mark keys: the stacked/bar charts read `value`, the share bar reads `share`.
      values: { value: { value: 1379, reason: null }, share: { value: 0.42, reason: null } },
    }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
    ...overrides,
  }
}

function scatterResult(): ChartResult {
  return chartResult(structureScatter.id, {
    profile_scatter: {
      year: 2026,
      points: [
        { group: { kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд A' }, total_rating: 1300, observed_weeks: 5, aww: 260 },
      ],
      x_center: { value: 7.5, reason: null },
      y_center: { value: 1300, reason: null },
    },
  }, 2026)
}

export function response(
  requested: readonly string[],
  overrides: Partial<DashboardPackageQueryResponse> = {},
): DashboardPackageQueryResponse {
  return {
    generation: generation(),
    context: {
      measures: {
        selected: 'RtgPerSum', selected_label: 'Рейтинг', family: 'ordinary', standardized: false,
        catalog: [{ id: 'RtgPerSum', label: 'Рейтинг', family: 'ordinary', standardized: false }],
      },
      controls: [], business_timezone: 'Europe/Podgorica', reference_date: '2026-01-31',
    },
    charts: requested.map((id) => (id === structureScatter.id ? scatterResult() : chartResult(id, {}, id === structureDuration.id ? 2026 : null))),
    options: [],
    coverage: { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31', observed_date_count: 3, observed_gaps: false },
    total_returned_rows: requested.length,
    output_limit_reached: false,
    ...overrides,
  }
}

export function withScope(res: DashboardPackageQueryResponse, request: ManagedV2QueryRequest): DashboardPackageQueryResponse {
  return {
    ...res,
    entity_scope: {
      ...request.entity_scope,
      category_ids: [...request.entity_scope.category_ids],
      entity_ids: [...request.entity_scope.entity_ids],
    },
  }
}

/** The accepted capture both export commands receive, matching the live view's own. */
export function captureInput(overrides: Partial<ManagedExportCaptureInput> = {}): ManagedExportCaptureInput {
  const { market, structure } = requests()
  return {
    actorId: authority.actorId,
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    dashboardId: 'dash-1',
    binding,
    generation: generation(),
    market,
    structure,
    marketResponse: withScope(response(market.chart_ids ?? []), market),
    structureResponse: withScope(response(structure.chart_ids ?? []), structure),
    paletteId: 'D',
    options: { market: [], structure: [] },
    ...overrides,
  }
}

// ---------------------------------------------------------------------------
// A wide market-scoped dashboard: the live layout's eleven declared positions.
//
// The live Theiss dashboard renders eleven figures, ten of them drawable, and a
// whole-document export renders them sequentially. That shape is what makes the
// cumulative job ceiling reachable, so the deadline suite needs it: ten accepted
// market charts in declared order, no structure scope, so no chart needs a
// server-resolved structure year.
// ---------------------------------------------------------------------------

export const WIDE_DRAWABLE_CHARTS = 10
export const WIDE_PLACEHOLDER_CHARTS = 1

const wideCharts: PackageChartDefinition[] = Array.from(
  { length: WIDE_DRAWABLE_CHARTS },
  (_, index) => ({
    ...marketVolume,
    id: `wide-chart-${index + 1}`,
    code: `W${String(index + 1).padStart(2, '0')}`,
    title: `Wide chart ${index + 1}`,
  }),
)

const widePlaceholder: PackageChartDefinition = {
  ...marketVolume,
  id: 'wide-placeholder',
  code: 'W11',
  title: 'Wide placeholder',
  period: 'iso_week_previous_year',
}

/** The binding whose declared layout has eleven positions, ten of them drawable. */
export const wideBinding: DashboardPackageBinding = {
  ...binding,
  snapshot: {
    ...binding.snapshot,
    charts: [...wideCharts, widePlaceholder],
    layout: {
      ...binding.snapshot.layout,
      sections: [
        { id: 'overview', chart_ids: [wideCharts[0].id, wideCharts[1].id], filter_ids: [] },
        { id: 'wide', chart_ids: [...wideCharts.slice(2).map((chart) => chart.id), widePlaceholder.id], filter_ids: [] },
      ],
    },
  },
}

/**
 * A capture whose whole-dashboard document renders exactly
 * {@link WIDE_DRAWABLE_CHARTS} figures and keeps one declared placeholder.
 *
 * The placeholder's accepted result deliberately carries no rows, so 004 marks
 * it as a placeholder position rather than a drawable chart.
 */
export function wideCaptureInput(): ManagedExportCaptureInput {
  const common = {
    binding: wideBinding,
    selections: selections(),
    expectedGeneration: { published_revision: 3, reset_epoch: 2, definition_revision: 7, fingerprint: 'fp-abc' },
    options: [],
  }
  const marketRequest = buildManagedV2ChartRequest({ ...common, scope: 'market' })
  const structureRequest = buildManagedV2ChartRequest({ ...common, scope: 'structure' })
  const selectedAudience = selections().audience
  const audience = typeof selectedAudience === 'string' ? selectedAudience : null
  const entityScope: QueryEntityScope = {
    ...normalizeManagedV2Context(wideBinding, selections()).entity_scope,
    category_ids: ['cat-1'],
    entity_ids: ['brand:A', 'brand:B'],
  }
  // The market scope answers the ten drawable charts; the structure scope answers
  // the declared placeholder, so each response carries exactly what its own
  // request asked for.
  const drawableIds = wideCharts.map((chart) => chart.id)
  const market: ManagedV2QueryRequest = {
    ...marketRequest, chart_ids: drawableIds, measure: 'RtgPerSum', audience, date_interval: interval, entity_scope: entityScope,
  }
  const structure: ManagedV2QueryRequest = {
    ...structureRequest,
    chart_ids: [widePlaceholder.id],
    measure: 'RtgPerSum',
    audience,
    date_interval: interval,
    profile_year: 2026,
    entity_scope: entityScope,
  }
  // The placeholder is declared but has no rows: 004 keeps it as a placeholder
  // position, which the encoder draws as a labelled card rather than a chart.
  const undrawable = chartResult(widePlaceholder.id, {
    rows: [],
    groups: [],
    true_row_count: 0,
    returned_row_count: 0,
    status: 'complete',
    scope: { ...chartResult(widePlaceholder.id).scope, profile_year: 2026 },
  })
  const marketResponse = response(drawableIds, { charts: wideCharts.map((chart) => chartResult(chart.id)) })
  const structureResponse = response([widePlaceholder.id], { charts: [undrawable] })
  return {
    actorId: authority.actorId,
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    dashboardId: 'dash-1',
    binding: wideBinding,
    generation: generation(),
    market,
    structure,
    marketResponse: withScope(marketResponse, market),
    structureResponse: withScope(structureResponse, structure),
    paletteId: 'D',
    options: { market: [], structure: [] },
  }
}
