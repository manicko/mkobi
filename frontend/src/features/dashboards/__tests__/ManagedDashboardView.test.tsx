import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { StrictMode } from 'react'
import { readFileSync } from 'node:fs'
import { act, configure, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { focusManager, onlineManager, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Data } from 'plotly.js'
import type { DashboardDetail, DashboardPackageDefinition, PackageChartDefinition } from '../../../shared/types/api.types'
import type { ChartResult, DashboardPackageQueryRequest, DashboardPackageQueryResponse, OptionControl, OptionPage } from '../../../shared/types/managedDashboard.types'
import { ErrorCode, type OptionContextSlot } from '../../../shared/types/enums'
import { authIdentityQueryKey } from '../../../shared/auth/identity'
import { revokeLocalAuthenticatedSession } from '../../../shared/auth/actions'
import { clearAuthenticatedSessionStorage } from '../../../shared/auth/sessionStorage'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import { dashboardDetailCacheWrite, dashboardDetailQueryKey, readDashboardDetail } from '../api/dashboardApi'
import { MANAGED_QUERY_KEY_PREFIX } from '../api/managedDashboardApi'
import { CHART_PALETTE_STORAGE_KEY } from '../ui/charts/managedChartPalette'
import presentationCopy from '../ui/managed/theissV2Presentation.json'
import presentationFixture from './theissV2Layout.fixture.json'

// Exercise the real host, query client, state, MUI controls and chart conversion;
// intercept only the HTTP boundary and Plotly canvas.
// The mocked Plotly boundary receives an untyped trace list, so `markerColors`
// narrows the marker shape instead of returning an `any` from the mock.
const { post, get, markerColors } = vi.hoisted(() => ({
  post: vi.fn<(
    url: string,
    body: DashboardPackageQueryRequest,
    config: { signal?: AbortSignal; skipErrorToast?: boolean; skipAuthRefresh?: boolean; authSessionRevision?: number },
  ) => Promise<{ data: DashboardPackageQueryResponse }>>(),
  get: vi.fn<(url: string, config: { signal?: AbortSignal; skipErrorToast?: boolean; skipAuthRefresh?: boolean;
    authSessionRevision?: number }) => Promise<{ data: DashboardDetail }>>(),
  markerColors: (data: readonly unknown[]): string => JSON.stringify(data.map((trace) => {
    const marker = (trace as { marker?: { color?: unknown } }).marker
    return marker?.color ?? null
  })),
}))
/**
 * How many times a chart body handed a NEW figure to the Plotly boundary.
 *
 * The boundary is the only place a plot can happen, and `react-plotly.js`
 * re-plots on a new `data`/`layout` identity, so this counts exactly the plots
 * the wrapper would forward (task 369's card-level corroboration of the
 * predicate-faithful counter in `PlotlyChart.test.tsx`). A re-render that hands
 * over the same figure counts nothing.
 */
const plotRenders = vi.hoisted(() => ({ count: 0 }))
vi.mock('../../../shared/api/axiosInstance', () => ({ default: { post, get } }))
vi.mock('../../../shared/auth/tokenStore', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../../shared/auth/tokenStore')>(), useAuthToken: () => 'test-token',
}))
vi.mock('../ui/charts/PlotlyChart', async () => {
  const { useRef } = await import('react')
  return {
    PlotlyChart: ({ data, layout }: { data: Data[]; layout?: Record<string, unknown> }) => {
      const previous = useRef<{ data: unknown; layout: unknown } | null>(null)
      if (previous.current === null || previous.current.data !== data || previous.current.layout !== layout) {
        plotRenders.count += 1
      }
      previous.current = { data, layout }
      return (
        <div
          data-testid="plotly-values"
          data-marker-colors={markerColors(data)}
          data-trace-names={JSON.stringify(data.map((trace) => trace.name ?? null))}
          data-layout={JSON.stringify(layout ?? null)}
        >
          {JSON.stringify(data.map((trace) => 'y' in trace ? trace.y : []))}
        </div>
      )
    },
  }
})

import { ManagedDashboardView } from '../ui/managed/ManagedDashboardView'
import { managedPostPaintScheduler } from '../ui/managed/usePostPaintYearReveal'
import {
  MANAGED_V2_SAVED_CONTROL_VERSION,
  managedSelectionsStorageKey,
  managedV2SelectionsStorageKey,
} from '../model/managedDashboardState'
import {
  buildExpectedGeneration,
  buildManagedGeneration,
  MANAGED_APPLY_FAILED_MESSAGE,
  MANAGED_AUDIENCE_REQUIRED_MESSAGE,
  MANAGED_DATA_INCOMPATIBLE_MESSAGE,
  MANAGED_EMPTY_DATA_MESSAGE,
  MANAGED_GENERATION_CONFLICT_MESSAGE,
  MANAGED_ACCESS_DENIED_MESSAGE,
  MANAGED_INVALID_AUDIENCE_MESSAGE,
  MANAGED_LOADING_MESSAGE,
  MANAGED_NO_PUBLISHED_DATA_MESSAGE,
  MANAGED_OPTIONS_FAILED_MESSAGE,
  MANAGED_QUERY_FAILED_MESSAGE,
  MANAGED_SESSION_RECOVERY_MESSAGE,
  MANAGED_VALIDITY_PENDING_MESSAGE,
  UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE,
  managedApplyOutcomeNotice,
  type ManagedHeaderActions,
} from '../ui/managed/managedDashboardViewState'
import { MANAGED_SELECT_ALL_FAILED_MESSAGE } from '../ui/managed/ManagedDashboardFilters'
import { writeDataActionRecord } from '../ui/managed/managedDataActionsState'

const chart: PackageChartDefinition = {
  id: 'annual', code: 'annual-volume', title: 'Annual volume', kind: 'stacked_bar',
  orientation: 'v', period: 'calendar_year', dimensions: ['year', 'group'],
  measure_ids: ['rating'], denominator: 'none', segment_labels: 'absolute',
}

function makeDashboard(): DashboardDetail {
  return {
    id: 'managed-1', name: 'Managed Dashboard', description: 'A managed dashboard',
    config: {
      graph_types: [],
      package_binding: {
        package_key: 'fixture', schema_version: 1, version: '1.0.0', processor_key: 'fixture',
        processor_version: 1, fingerprint: 'fp-abc', data_contract_fingerprint: 'contract-1',
        definition_revision: 7, runtime_ids: {},
        snapshot: {
          manifest: {
            key: 'fixture', schema_version: 1, version: '1.0.0', title: 'Fixture',
            processor: 'fixture', processor_version: 1, required_capabilities: [],
            files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
          },
          processing: {
            delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
            fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
            eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
            ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
          },
          metrics: {
            default: 'rating', duration_scale_seconds: 30, duration_families: [],
            measures: [{ id: 'rating', label: 'Rating', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
          },
          charts: [chart],
          filters: [
            { id: 'audience', label: 'Audience', kind: 'select', binding: 'row', field: 'audience', scope: 'global', chart_ids: [], required: true, default_policy: 'require_choice' },
            { id: 'category', label: 'Category', kind: 'select', binding: 'row', field: 'category', scope: 'chart', chart_ids: ['annual'], default_policy: 'all' },
          ],
          layout: { top_filter_ids: ['audience'], sections: [{ id: 'overview', chart_ids: ['annual'], filter_ids: ['category'] }], stack_on_narrow_screens: true },
        },
      },
      package_data_state: { published_revision: 3, reset_epoch: 2, status: 'compatible' },
    },
    permission: 'view', layout_id: null, layout: null,
    created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
  }
}

const V1_OPTION_CANDIDATES: Readonly<Record<string, readonly string[]>> = {
  audience: ['Adults 18+', 'Adults 25+'],
  category: ['Retail', 'Empty', 'Broken'],
  measure: ['rating', 'rating_30'],
  rating: ['rating', 'rating_30'],
}

const V1_OPTION_CONTROLS: readonly OptionControl[] = [
  {
    control_id: 'audience', label: 'Audience', kind: 'select', scope: 'global', binding: 'row',
    default_policy: 'require_choice', default: null, multiple: false, required: true,
    context_slots: ['category', 'advertisers', 'date_interval'],
  },
  {
    control_id: 'category', label: 'Category', kind: 'select', scope: 'global', binding: 'row',
    default_policy: 'all', default: null, multiple: false, required: false,
    context_slots: ['audience', 'advertisers', 'date_interval'],
  },
  {
    control_id: 'brands', label: 'Display brands', kind: 'multiselect', scope: 'chart', binding: 'display_group',
    default_policy: null, default: ['saved'], multiple: true, required: false,
    context_slots: ['audience', 'category', 'advertisers', 'date_interval'],
  },
  {
    control_id: 'period', label: 'Period', kind: 'date_interval', scope: 'global', binding: 'row',
    default_policy: 'loaded_range', default: null, multiple: false, required: false,
    context_slots: ['audience', 'category', 'advertisers'],
  },
  {
    control_id: 'measure', label: 'Rating type', kind: 'select', scope: 'global', binding: 'measure',
    default_policy: null, default: 'rating', multiple: false, required: false,
    context_slots: [],
  },
  {
    control_id: 'rating', label: 'Rating type', kind: 'select', scope: 'global', binding: 'measure',
    default_policy: null, default: 'rating', multiple: false, required: false,
    context_slots: [],
  },
  {
    control_id: 'profile', label: 'Profile year', kind: 'segmented', scope: 'profile', binding: 'row',
    default_policy: 'latest_year', default: null, multiple: false, required: false,
    context_slots: ['audience', 'category', 'advertisers', 'date_interval'],
  },
]

function selectedFixtureValues(request: DashboardPackageQueryRequest): Record<string, string[]> {
  return {
    audience: request.audience ? [request.audience] : [],
    category: request.category ? [request.category] : [],
    measure: request.measure ? [request.measure] : [],
    rating: request.measure ? [request.measure] : [],
    brands: [...(request.display_brands ?? [])],
  }
}

function makeResponse(request: DashboardPackageQueryRequest = {}): DashboardPackageQueryResponse {
  const result: ChartResult = {
    chart_id: 'annual', status: 'complete',
    scope: {
      audience: request.audience ?? null, category: request.category ?? null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: null,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:Acme', value: 'Acme', label: 'Acme' }],
    rows: [{ key: { year: 2026, group: 'brand:Acme' }, values: { value: { value: 1379, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
  const selected = selectedFixtureValues(request)
  const options: OptionPage[] = (request.options ?? []).flatMap((window) => {
    if (window.control_id === 'brands') return []
    const pool = V1_OPTION_CANDIDATES[window.control_id]
    const own = selected[window.control_id] ?? []
    const offset = window.offset ?? 0
    const limit = window.limit ?? 100
    if (!pool) {
      return [{
        control_id: window.control_id,
        total_count: 0,
        offset,
        limit,
        values: [],
        validity: { control_id: window.control_id, valid: own, invalid: [] },
      }]
    }
    return [{
      control_id: window.control_id,
      total_count: pool.length,
      offset,
      limit,
      values: pool.slice(offset, offset + limit).map((value) => ({ value, label: value })),
      validity: {
        control_id: window.control_id,
        valid: own.filter((value) => pool.includes(value)),
        invalid: own.filter((value) => !pool.includes(value)),
      },
    }]
  })
  return {
    generation: {
      dashboard_id: 'managed-1', package_key: 'fixture', schema_version: 1, version: '1.0.0',
      definition_revision: 7, data_contract_fingerprint: 'contract-1', fingerprint: 'fp-abc',
      published_revision: 3, reset_epoch: 2,
    },
    context: {
      measures: {
        selected: 'rating', selected_label: 'Rating', family: 'ordinary', standardized: false,
        catalog: [{ id: 'rating', label: 'Rating', family: 'ordinary', standardized: false }],
      },
      controls: [...V1_OPTION_CONTROLS],
      business_timezone: 'Europe/Podgorica', reference_date: '2026-01-31',
    },
    charts: request.audience && request.chart_ids?.length !== 0 ? [result] : [],
    options,
    coverage: { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31', observed_date_count: 3, observed_gaps: true },
    total_returned_rows: request.audience ? 1 : 0, output_limit_reached: false,
  }
}

function makeV2Dashboard(): DashboardDetail {
  const dashboard = makeDashboard()
  const snapshot = dashboard.config.package_binding!.snapshot
  snapshot.manifest.required_capabilities = ['entity_scope_v2']
  const [audience, category] = snapshot.filters
  snapshot.filters = [audience, { ...category, kind: 'multiselect', scope: 'global', chart_ids: [] },
    { id: 'mode', label: 'Entity type', kind: 'select', binding: 'parameter', parameter: 'dimension_mode',
      scope: 'global', chart_ids: [], default: 'brand' },
    { id: 'entities', label: 'Entities', kind: 'multiselect', binding: 'parameter', parameter: 'entity_ids',
      scope: 'global', chart_ids: [], default_policy: 'all' },
    { id: 'profile', label: 'Profile year', kind: 'segmented', binding: 'row', field: 'year',
      scope: 'profile', chart_ids: ['channels'] },
  ]
  snapshot.charts = [{ ...chart }, { ...chart, id: 'channels', code: 'channels', title: 'Channel mix', kind: 'share_bar',
    period: 'profile_year', dimensions: ['group', 'channel'], denominator: 'display_group', segment_field: 'channel' }]
  snapshot.layout.top_filter_ids = ['audience', 'category', 'mode', 'entities']
  snapshot.layout.sections = [{ id: 'market', chart_ids: ['annual'], filter_ids: [] },
    { id: 'structure', chart_ids: ['channels'], filter_ids: ['profile'] }]
  return dashboard
}

const v2Candidates: Record<string, string[]> = {
  audience: ['Adults 18+', 'Adults 25+'], category: ['Retail', 'Unverified'], mode: ['brand', 'advertiser'],
  entities: ['Named', 'Other named', ...Array.from({ length: 100 }, (_, i) => `Competitor ${i}`)], profile: ['2026', '2025'],
}

/**
 * The fixture's published `context_slots` (the shipped derivation, task 374).
 *
 * The server derives these from the executed option read; the fixture restates
 * the shipped outcome so frontend tests exercise the declaration the wire
 * carries instead of the fail-safe.
 */
const V2_CONTEXT_SLOT_DECLARATIONS: Record<string, readonly OptionContextSlot[]> = {
  audience: ['category_ids', 'date_interval'],
  category: ['audience', 'date_interval'],
  mode: [],
  entities: ['audience', 'category_ids', 'date_interval', 'dimension_mode'],
  profile: ['audience', 'category_ids', 'date_interval'],
}

/** The response `context.controls` the fixture publishes, declaration included. */
function v2OptionControls(dashboard: DashboardDetail): OptionControl[] {
  return dashboard.config.package_binding!.snapshot.filters.map((filter) => ({
    control_id: filter.id,
    label: filter.label,
    kind: filter.kind,
    scope: filter.scope,
    binding: filter.binding,
    default_policy: filter.default_policy ?? null,
    default: filter.default ?? null,
    multiple: filter.multiple ?? false,
    required: filter.required ?? false,
    context_slots: [...(V2_CONTEXT_SLOT_DECLARATIONS[filter.id] ?? [])],
  }))
}

const V2_AVAILABLE_YEARS = [2025, 2026] as const

function makeV2Response(
  request: DashboardPackageQueryRequest,
  dashboard: DashboardDetail,
  availableYears: readonly number[] = V2_AVAILABLE_YEARS,
): DashboardPackageQueryResponse {
  const response = makeResponse({ ...request, chart_ids: ['annual'] })
  const binding = dashboard.config.package_binding!
  const { entity_scope: scope, profile_year: year } = request
  const selected: Record<string, string[]> = {
    audience: request.audience ? [request.audience] : [], category: scope?.category_ids ?? [],
    entities: scope?.entity_ids ?? [], profile: year ? [String(year)] : [],
  }
  const structureResult = (id: string, resolvedYear: number) => {
    const original = response.charts[0]
    // Model the server's structure-year intersection
    // (`_resolve_v2_structure_scope`): the year window clipped by the applied
    // date interval, so "year applied" is distinguishable from "interval
    // intersected". An omitted year resolves to the fixture's latest year.
    const yearStart = `${String(resolvedYear).padStart(4, '0')}-01-01`
    const yearEnd = `${String(resolvedYear).padStart(4, '0')}-12-31`
    const interval = request.date_interval ?? null
    const start = interval && interval.start > yearStart ? interval.start : yearStart
    const end = interval && interval.end < yearEnd ? interval.end : yearEnd
    const intersects = start <= end
    return {
      ...original, chart_id: id,
      scope: {
        ...original.scope, profile_year: resolvedYear,
        date_start: intersects ? start : null, date_end: intersects ? end : null,
      },
      segment_order: ['First'],
      rows: [{
        key: { group: 'brand:Acme', segment: 'First' },
        values: { share: { value: resolvedYear === 2025 ? 0.25 : 0.5, reason: null } },
      }],
    }
  }
  const emptyStructureResult = (id: string) => ({
    ...response.charts[0], chart_id: id,
    status: 'empty' as const,
    scope: { ...response.charts[0].scope, profile_year: null, date_start: null, date_end: null },
    groups: [], rows: [], true_row_count: 0, returned_row_count: 0,
  })
  const charts = (request.chart_ids ?? []).flatMap((id) => {
    if (id === 'annual') return [response.charts[0]]
    if (request.all_profile_years === true) {
      if (availableYears.length === 0) return [emptyStructureResult(id)]
      return availableYears.map((resolvedYear) => structureResult(id, resolvedYear))
    }
    return [structureResult(id, year ?? 2026)]
  })
  return {
    ...response, entity_scope: scope ?? undefined,
    context: { ...response.context, controls: v2OptionControls(dashboard) },
    generation: buildManagedGeneration(dashboard.id, binding, dashboard.config.package_data_state),
    charts,
    ...(request.all_profile_years === true ? { profile_years: [...availableYears] } : {}),
    total_returned_rows: charts.reduce((sum, chart) => sum + chart.returned_row_count, 0),
    options: (request.options ?? []).map(({ control_id, offset, limit, search }) => {
      const candidates = v2Candidates[control_id] ?? []
      const eligible = candidates.filter((value) => search == null || value.includes(search))
      const values = eligible.slice(offset, offset + limit).map((value) => ({ value, label: value }))
      return { control_id, offset, limit, total_count: eligible.length, values,
        validity: { control_id, valid: (selected[control_id] ?? []).filter((id) => candidates.includes(id)),
          invalid: (selected[control_id] ?? []).filter((id) => !candidates.includes(id)) } }
    }),
  }
}

function hold<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: Error) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function apiError(status: number, code: ErrorCode) {
  return Object.assign(new Error('Fixture failure'), {
    response: { status, data: { type: 'about:blank', title: 'Query failed', status, code, detail: 'Fixture failure' } },
  })
}

const clients: QueryClient[] = []
/** The live ResizeObserver registrations a stubbed observer holds, so a test can emit a measured size. */
const observers: Array<{ readonly callback: ResizeObserverCallback; readonly targets: Element[] }> = []
function renderView(dashboard = makeDashboard(), headerActions?: ManagedHeaderActions) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const authority = { actorId: 'actor-1', sessionRevision: getAuthenticatedSessionAuthority().revision }
  client.setQueryData(authIdentityQueryKey(authority.sessionRevision), { id: authority.actorId })
  clients.push(client)
  const view = (detail: DashboardDetail, metadataError?: Error) => (
    <QueryClientProvider client={client}>
      <ManagedDashboardView dashboardId={detail.id} dashboard={detail} headerActions={headerActions} authority={authority}
        metadataError={metadataError} />
    </QueryClientProvider>
  )
  const result = render(view(dashboard))
  return { ...result, client, authority,
    rerenderDashboard: (detail: DashboardDetail, metadataError?: Error) => result.rerender(view(detail, metadataError)) }
}

/**
 * Open ``label``'s menu and return that control's own listbox.
 *
 * MUI names each popup list with the label of the ``Select`` that owns it, so
 * the menu is addressed by name instead of "any listbox on the page". A menu
 * that is still closing from a neighbouring control therefore cannot satisfy an
 * option query meant for this one.
 */
async function openListbox(label: string): Promise<HTMLElement> {
  const user = userEvent.setup()
  const trigger = await screen.findByRole('combobox', { name: label })
  await user.click(trigger)
  return screen.findByRole('listbox', { name: label })
}

async function choose(label: string, value: string) {
  const user = userEvent.setup()
  const listbox = await openListbox(label)
  await user.click(await within(listbox).findByRole('option', { name: value }))
}

/**
 * Click the single Apply affordance the V2 filter panel offers.
 *
 * Only an Apply moves the draft into the applied selection, so this is the one
 * trigger that may dispatch a chart read.
 */
async function applyFilters() {
  const user = userEvent.setup()
  const button = screen.getByTestId('managed-apply')
  await waitFor(() => expect(button).toBeEnabled())
  await user.click(button)
}

/** Wait until the option store for the current draft context has been accepted. */
async function expectOptionStoreSettled() {
  await waitFor(() => expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument())
}

async function expectChart() {
  expect(await screen.findByText('Ready')).toBeInTheDocument()
  expect(screen.getByTestId('plotly-values')).toHaveTextContent('[[1379]]')
}

/** Wait for established draft validity, Apply and the resulting chart. */
async function applyForChart() {
  await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
  await applyFilters()
  await expectChart()
}

/** Apply and wait for the chart card state without assuming its returned rows. */
async function applyToReady() {
  await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
  await applyFilters()
  expect(await screen.findByText('Ready')).toBeInTheDocument()
}

const brandCandidates = [
  ...Array.from({ length: 205 }, (_, index) => `brand-${String(index).padStart(3, '0')}`),
  '__select_all__', '__clear_all__',
]

/**
 * A short inventory that still exercises select-all union and the reserved
 * names, used wherever the case does not depend on paging past 100.
 */
const smallBrandCandidates = ['brand-000', 'brand-001', '__select_all__', '__clear_all__']

/**
 * The heaviest interaction cases drive userEvent over a 200-option MUI menu, a
 * full chart page, or four staged menus before one two-scope Apply, so their
 * cost is CPU contention, not assertion work. Measured standalone on this host:
 * 7.0-10.0 s for the menu cases and 4.10 s for the Apply case, which is why a
 * per-case number below the shared budget would only encode one host's speed.
 * The same menu cases measured in the full 73-file gate (15 forked workers):
 * 26 553 / 30 062 / 30 614 ms, and 55 120 ms in a gate run that shared the host
 * with a concurrent coverage audit. The full 11-chart resource-order render
 * below is also CPU-bound and measured ~5 s standalone but over the default
 * budget in that gate. Every CPU-bound interaction case therefore shares this
 * budget, which is the observed maximum plus 50% headroom, so a hang on a real
 * defect still fails; only a contended-but-correct run survives.
 */
const CONTENDED_INTERACTION_TIMEOUT_MS = 80_000

/**
 * This file's own default budget, applied to every case that does not carry a
 * larger one.
 *
 * The 112 cases pass in ~104 s in isolation (~0.93 s per case) but run ~214 s
 * in the four-worker gate, where an interaction case ("pages entities and
 * searches through the open surface ...") has exceeded the 5 s default while
 * passing isolated. 30 s is ~16x the isolated per-case average and 6x the
 * default, and stays far below `CONTENDED_INTERACTION_TIMEOUT_MS`, which the
 * heaviest cases keep for themselves; a hang on a real defect still fails. This
 * is a per-file budget only: `vite.config.ts` keeps no global `testTimeout`.
 */
const FILE_TEST_TIMEOUT_MS = 30_000

/**
 * Async query budget for this heavy rendered suite under the four-worker
 * coverage gate: the 1 s Testing Library default timed out waiting for the
 * rendered chart in a V2 restore case that passes isolated (~2.8 s). 5 s is a
 * bounded per-file budget and does not replace the wider per-case testTimeout.
 */
configure({ asyncUtilTimeout: 5_000 })
vi.setConfig({ testTimeout: FILE_TEST_TIMEOUT_MS })

function makeBrandsDashboard(): DashboardDetail {
  const dashboard = makeDashboard()
  const snapshot = dashboard.config.package_binding!.snapshot
  snapshot.filters.push({
    id: 'brands', label: 'Display brands', kind: 'multiselect', binding: 'display_group',
    scope: 'chart', chart_ids: ['annual'], default: ['saved'], select_all_and_clear: true,
  })
  snapshot.layout.sections[0].filter_ids.push('brands')
  return dashboard
}

/**
 * Option pages over an explicit inventory, shaped exactly like the server page.
 *
 * Paging cases pass the full inventory; cases that only prove selection,
 * reserved names or cancellation pass the short one, so they never render a
 * 200-item list and never need to poll a large menu under load.
 */
function pagedSelectionResponse(
  inventory: readonly string[],
  request: DashboardPackageQueryRequest,
): DashboardPackageQueryResponse {
  const response = makeResponse(request)
  const control = request.options?.find((option) => option.control_id === 'brands')
  if (!control) return response
  const selected = request.display_brands ?? []
  const candidates = inventory.filter((value) => !selected.includes(value))
  const offset = control.offset ?? 0
  const limit = control.limit ?? 100
  return { ...response, options: [
    ...response.options,
    {
      control_id: 'brands', offset, limit, total_count: candidates.length,
      values: candidates.slice(offset, offset + limit).map((value) => ({ value, label: `Label ${value}` })),
      validity: { control_id: 'brands', valid: selected.filter((value) => ['saved', ...inventory].includes(value)), invalid: [] },
    },
  ] }
}

/** The full-inventory page, for the default mock of the paging suite. */
function selectionResponse(request: DashboardPackageQueryRequest): DashboardPackageQueryResponse {
  return pagedSelectionResponse(brandCandidates, request)
}

function storedBrands(): string[] {
  const stored = JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey('managed-1'))!) as { selections: { brands: string[] } }
  return stored.selections.brands
}

async function toggleBrand(label: string) {
  const user = userEvent.setup()
  const listbox = await openListbox('Display brands')
  await user.click(await within(listbox).findByRole('option', { name: label }))
  expect(listbox).toContainElement(document.activeElement as HTMLElement)
  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
}

beforeEach(() => {
  sessionStorage.clear()
  beginAuthenticatedSession('test-token')
  plotRenders.count = 0
  post.mockReset()
  get.mockReset()
  post.mockImplementation((_url, request) => Promise.resolve({ data: makeResponse(request) }))
})

describe('ManagedDashboardView paged candidate and action integration', () => {
  beforeEach(() => {
    post.mockImplementation((_url, request) => Promise.resolve({ data: selectionResponse(request) }))
  })

  it('uses Arrow and Enter to select and deselect through a refreshed relation, then restores focus on Escape', async () => {
    const user = userEvent.setup()
    post.mockImplementation((_url, request) => {
      const response = selectionResponse(request)
      const page = response.options.find((option) => option.control_id === 'brands')
      if (page) {
        const candidates = ['brand-000', 'brand-001'].filter((value) => !(request.display_brands ?? []).includes(value))
        page.values = candidates.map((value) => ({ value, label: `Label ${value}` }))
        page.total_count = candidates.length
      }
      return Promise.resolve({ data: response })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    await user.tab()
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveFocus()
    await user.tab()
    const trigger = screen.getByRole('combobox', { name: 'Display brands' })
    expect(trigger).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('option', { name: 'saved' })).toHaveFocus()
    await user.keyboard('{Home}')
    expect(screen.getByRole('option', { name: 'Label brand-000' })).toHaveFocus()
    await user.keyboard('{Enter}')
    // The edit stays in the draft: no storage write and no chart request yet.
    expect(storedBrands()).toEqual(['saved'])
    expect(screen.getByRole('listbox')).toContainElement(document.activeElement as HTMLElement)
    await screen.findByRole('option', { name: 'Label brand-000' })
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(trigger).toHaveFocus()
    await applyFilters()
    await waitFor(() => expect(storedBrands()).toEqual(['saved', 'brand-000']))
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['brand-000', 'saved'])
    await expectChart()
    trigger.focus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('option', { name: 'Label brand-000' })).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(storedBrands()).toEqual(['saved', 'brand-000'])
    await screen.findByRole('option', { name: 'Label brand-000' })
    expect(screen.getByRole('listbox')).toContainElement(document.activeElement as HTMLElement)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(trigger).toHaveFocus()
    await applyFilters()
    await waitFor(() => expect(storedBrands()).toEqual(['saved']))
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['saved'])
    await expectChart()
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('loads candidates beyond 200 without chart requests, then selects a late candidate and deselects an excluded valid value', async () => {
    const user = userEvent.setup()
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    const chartReads = () => post.mock.calls.filter((call) => call[1].chart_ids === null).length
    const initialChartReads = chartReads()
    /** The paging reads actually issued, in order, as their option controls. */
    const pagingReads = () =>
      post.mock.calls
        .map((call) => call[1])
        .filter((request) => request.chart_ids?.length === 0 && request.options?.[0]?.control_id === 'brands')
        .map((request) => request.options![0])
    await user.click(screen.getByRole('button', { name: 'Load more' }))
    // Page 100 has settled when its own read is recorded with that offset; an
    // enabled button alone does not prove it, since it is enabled before the
    // request goes out.
    await waitFor(() => expect(pagingReads()).toContainEqual({ control_id: 'brands', offset: 100, limit: 100 }))
    await user.click(screen.getByRole('button', { name: 'Load more' }))
    await waitFor(() => expect(pagingReads()).toContainEqual({ control_id: 'brands', offset: 200, limit: 100 }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument())
    // Both retained pages and nothing else: offsets are asserted by shape, not
    // by their position among all requests.
    expect(pagingReads()).toEqual([
      { control_id: 'brands', offset: 100, limit: 100 },
      { control_id: 'brands', offset: 200, limit: 100 },
    ])
    expect(chartReads()).toBe(initialChartReads)
    await toggleBrand('Label brand-204')
    // The draft edit persists nothing and schedules no chart read.
    expect(storedBrands()).toEqual(['saved'])
    expect(chartReads()).toBe(initialChartReads)
    await applyFilters()
    await expectChart()
    // The applied union is persisted, and the paging requests are unaffected
    // by the selection change.
    await waitFor(() => expect(storedBrands()).toContain('brand-204'))
    expect(storedBrands()).toContain('saved')
    expect(pagingReads()).toEqual([
      { control_id: 'brands', offset: 100, limit: 100 },
      { control_id: 'brands', offset: 200, limit: 100 },
    ])
    await toggleBrand('saved')
    expect(chartReads()).toBe(initialChartReads + 1)
    await applyFilters()
    await expectChart()
    // The off-page saved value is removed; the late candidate is the only
    // remaining selection.
    await waitFor(() => expect(storedBrands()).toEqual(['brand-204']))
    // The budget covers contention under a full parallel gate, not a slow assertion.
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('commits the sorted complete union, repeats idempotently, permits individual deselection and clears exactly', async () => {
    const user = userEvent.setup()
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    const expected = ['saved', ...brandCandidates].sort()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Select all' })).toBeEnabled())
    // Select all stages the union in the draft; Apply persists and requests it.
    expect(storedBrands()).toEqual(['saved'])
    await applyFilters()
    await waitFor(() => expect(storedBrands()).toEqual(expected))
    await expectChart()
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(expected)
    const enumerations = post.mock.calls.filter((call) => call[1].chart_ids?.length === 0 && call[1].options?.[0]?.limit === 200)
    expect(enumerations.map((call) => call[1].options![0].offset)).toEqual([0, 200])
    screen.getByRole('button', { name: 'Select all' }).focus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Select all' })).toBeEnabled())
    expect(storedBrands()).toEqual(expected)
    await toggleBrand('saved')
    expect(storedBrands()).toEqual(expected)
    await applyFilters()
    await waitFor(() => expect(storedBrands()).toEqual(brandCandidates.slice().sort()))
    await expectChart()
    screen.getByRole('button', { name: 'Clear' }).focus()
    await user.keyboard('{Enter}')
    expect(storedBrands()).toEqual(brandCandidates.slice().sort())
    await applyFilters()
    await waitFor(() => expect(storedBrands()).toEqual([]))
    await expectChart()
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual([])
    // The budget covers contention under a full parallel gate, not a slow assertion.
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it.each(['__select_all__', '__clear_all__'])('deliberately selects legal source value %s without invoking an action', async (value) => {
    // The reserved-looking names are legal source values; the union and paging
    // paths are covered by the select-all and beyond-200 cases, so this one runs
    // over a short inventory and never renders a large menu.
    const inventory = smallBrandCandidates.slice()
    post.mockImplementation((_url, request) => {
      const response = pagedSelectionResponse(inventory, request)
      const page = response.options.find((option) => option.control_id === 'brands')
      if (page) page.values = [{ value, label: value }, ...page.values.filter((option) => option.value !== value)]
      return Promise.resolve({ data: response })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    await toggleBrand(value)
    expect(storedBrands()).toEqual(['saved'])
    await applyFilters()
    await expectChart()
    expect(storedBrands()).toEqual(['saved', value])
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['saved', value].sort())
    expect(post.mock.calls.some((call) => call[1].options?.[0]?.limit === 200)).toBe(false)
    expect(inventory).toEqual(smallBrandCandidates.slice())
  })

  it.each(['select_all', 'load_more'] as const)('keeps a %s error attached after busy ends and retries successfully', async (kind) => {
    const user = userEvent.setup()
    let fail = true
    post.mockImplementation((_url, request) => {
      const option = request.options?.[0]
      if (request.chart_ids?.length === 0 && option?.control_id === 'brands' && fail) {
        return Promise.reject(new Error('Options temporarily unavailable'))
      }
      return Promise.resolve({ data: selectionResponse(request) })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    const label = kind === 'select_all' ? 'Select all' : 'Load more'
    await user.click(screen.getByRole('button', { name: label }))
    const retry = await screen.findByRole('button', { name: 'Retry' })
    expect(retry).toBeEnabled()
    expect(screen.getByRole('alert')).toHaveTextContent(kind === 'select_all' ? MANAGED_SELECT_ALL_FAILED_MESSAGE : 'Could not load more options')
    expect(screen.getByRole('button', { name: label })).toBeEnabled()
    fail = false
    await user.click(retry)
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument())
    if (kind === 'select_all') {
      await waitFor(() => expect(screen.getByRole('button', { name: label })).toBeEnabled())
      await applyFilters()
      await waitFor(() => expect(storedBrands()).toEqual(['saved', ...brandCandidates].sort()))
    } else {
      const listbox = await openListbox('Display brands')
      expect(within(listbox).getByRole('option', { name: 'Label brand-199' })).toBeInTheDocument()
      await user.keyboard('{Escape}')
    }
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('aborts a deferred Select all on Clear and ignores its late success', async () => {
    const user = userEvent.setup()
    let resolve!: (value: { data: DashboardPackageQueryResponse }) => void
    let pendingRequest!: DashboardPackageQueryRequest
    let signal: AbortSignal | undefined
    post.mockImplementation((_url, request, config) => {
      if (request.options?.[0]?.limit === 200) {
        pendingRequest = request
        signal = config.signal
        return new Promise((done) => { resolve = done })
      }
      return Promise.resolve({ data: pagedSelectionResponse(smallBrandCandidates, request) })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    await waitFor(() => expect(signal).toBeDefined())
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(signal?.aborted).toBe(true)
    act(() => { resolve({ data: pagedSelectionResponse(smallBrandCandidates, pendingRequest) }) })
    await act(async () => { await Promise.resolve() })
    // The draft is cleared but nothing is persisted until Apply.
    expect(storedBrands()).toEqual(['saved'])
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    await applyFilters()
    await waitFor(() => expect(storedBrands()).toEqual([]))
  })

  it.each(['select_all', 'load_more'] as const)('cancels deferred %s when a filter replaces the context', { timeout: CONTENDED_INTERACTION_TIMEOUT_MS }, async (kind) => {
    const user = userEvent.setup()
    let resolve!: (value: { data: DashboardPackageQueryResponse }) => void
    let pendingRequest!: DashboardPackageQueryRequest
    let signal: AbortSignal | undefined
    post.mockImplementation((_url, request, config) => {
      const option = request.options?.[0]
      if (option?.control_id === 'brands' && (option.limit === 200 || option.offset === 100)) {
        pendingRequest = request
        signal = config.signal
        return new Promise((done) => { resolve = done })
      }
      return Promise.resolve({ data: selectionResponse(request) })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    await user.click(screen.getByRole('button', { name: kind === 'select_all' ? 'Select all' : 'Load more' }))
    await waitFor(() => expect(signal).toBeDefined())
    await choose('Category', 'Retail')
    expect(signal?.aborted).toBe(true)
    act(() => { resolve({ data: selectionResponse(pendingRequest) }) })
    await act(async () => { await Promise.resolve() })
    expect(storedBrands()).toEqual(['saved'])
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ category: 'Retail', chart_ids: null })
    await user.click(await screen.findByRole('combobox', { name: 'Display brands' }))
    const listbox = await screen.findByRole('listbox', { name: 'Display brands' })
    expect(within(listbox).queryByRole('option', { name: 'Label brand-199' })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')
  })

  it.each(['reset', 'publication', 'first_publication', 'navigation', 'unmount'] as const)('discards deferred Select all on %s', async (change) => {
    const user = userEvent.setup()
    let resolve!: (value: { data: DashboardPackageQueryResponse }) => void
    let pendingRequest!: DashboardPackageQueryRequest
    let signal: AbortSignal | undefined
    const dashboard = makeBrandsDashboard()
    if (change === 'first_publication') dashboard.config.package_data_state!.published_revision = null
    post.mockImplementation((_url, request, config) => {
      const response = pagedSelectionResponse(smallBrandCandidates, request)
      if (change === 'first_publication') response.generation.published_revision = null
      if (request.options?.[0]?.limit === 200) {
        pendingRequest = request
        signal = config.signal
        return new Promise((done) => { resolve = done })
      }
      return Promise.resolve({ data: response })
    })
    const view = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    await waitFor(() => expect(signal).toBeDefined())
    if (change === 'unmount') view.unmount()
    else {
      const next = makeBrandsDashboard()
      if (change === 'navigation') next.id = 'managed-2'
      else if (change === 'reset') next.config.package_data_state!.reset_epoch = 3
      else next.config.package_data_state!.published_revision = change === 'first_publication' ? 1 : 4
      view.rerenderDashboard(next)
    }
    expect(signal?.aborted).toBe(true)
    act(() => { resolve({ data: pagedSelectionResponse(smallBrandCandidates, pendingRequest) }) })
    await act(async () => { await Promise.resolve() })
    if (change === 'reset') {
      expect(sessionStorage.getItem(managedSelectionsStorageKey('managed-1'))).toBeNull()
    } else {
      await waitFor(() => expect(storedBrands()).toEqual(['saved']))
    }
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('does not let a superseded completion clear the newer operation busy state', async () => {
    const user = userEvent.setup()
    const pending: { request: DashboardPackageQueryRequest; signal?: AbortSignal; resolve: (value: { data: DashboardPackageQueryResponse }) => void }[] = []
    post.mockImplementation((_url, request, config) => {
      if (request.options?.[0]?.limit === 200 && request.options[0].offset === 0) {
        return new Promise((resolve) => { pending.push({ request, signal: config.signal, resolve }) })
      }
      return Promise.resolve({ data: pagedSelectionResponse(smallBrandCandidates, request) })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    await waitFor(() => expect(pending).toHaveLength(1))
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    await waitFor(() => expect(pending).toHaveLength(2))
    expect(pending[0].signal?.aborted).toBe(true)
    act(() => { pending[0].resolve({ data: pagedSelectionResponse(smallBrandCandidates, pending[0].request) }) })
    expect(screen.getByRole('button', { name: 'Select all' })).toBeDisabled()
    expect(pending[1].signal?.aborted).toBe(false)
    act(() => { pending[1].resolve({ data: pagedSelectionResponse(smallBrandCandidates, pending[1].request) }) })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Select all' })).toBeEnabled())
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await waitFor(() => expect(storedBrands()).toEqual(smallBrandCandidates.slice().sort()))
  })

  it('refuses an oversized complete candidate relation without committing a truncated selection', async () => {
    const user = userEvent.setup()
    const many = Array.from({ length: 10_001 }, (_, index) => `candidate-${index}`)
    post.mockImplementation((_url, request) => {
      const response = selectionResponse(request)
      const option = request.options?.[0]
      if (option?.control_id === 'brands' && option.limit === 200) {
        response.options = [{ control_id: 'brands', offset: option.offset, limit: 200, total_count: many.length,
          values: many.slice(option.offset, option.offset + 200).map((value) => ({ value, label: value })),
          validity: { control_id: 'brands', valid: ['saved'], invalid: [] } }]
      }
      return Promise.resolve({ data: response })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await expectChart()
    const chartReads = post.mock.calls.filter((call) => call[1].chart_ids === null).length
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    expect(await screen.findByText(MANAGED_SELECT_ALL_FAILED_MESSAGE)).toBeInTheDocument()
    expect(storedBrands()).toEqual(['saved'])
    expect(post.mock.calls.filter((call) => call[1].chart_ids === null)).toHaveLength(chartReads)
  })
})
afterEach(() => { clients.splice(0).forEach((client) => client.clear()) })

describe('ManagedDashboardView audience and recovery integration', () => {
  it('selects a named Rating type with natural keyboard focus and sends the stable measure ID', async () => {
    const user = userEvent.setup()
    const dashboard = makeDashboard()
    const snapshot = dashboard.config.package_binding!.snapshot
    snapshot.metrics.measures.push({ id: 'rating_30', label: 'Standardized rating', field: 'rating', family: 'ordinary', standardized: true, reduction: 'sum' })
    snapshot.charts[0] = { ...chart, measure_ids: [...chart.measure_ids, 'rating_30'] }
    snapshot.filters.unshift({ id: 'measure', label: 'Rating type', kind: 'select', binding: 'measure', scope: 'global', chart_ids: [], default: 'rating' })
    snapshot.layout.top_filter_ids.unshift('measure')
    post.mockImplementation((_url, request) => {
      const response = makeResponse(request)
      response.context.measures = {
        selected: request.measure ?? 'rating', selected_label: request.measure === 'rating_30' ? 'Standardized rating' : 'Rating',
        family: 'ordinary', standardized: request.measure === 'rating_30',
        catalog: [{ id: 'rating', label: 'Rating', family: 'ordinary', standardized: false },
          { id: 'rating_30', label: 'Standardized rating', family: 'ordinary', standardized: true }],
      }
      return Promise.resolve({ data: response })
    })
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    const discovery = post.mock.calls[0][1]
    await user.tab()
    const selector = screen.getByRole('combobox', { name: 'Rating type' })
    expect(selector).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('option', { name: 'Rating' })).toHaveFocus()
    await user.keyboard('{ArrowDown}{Enter}')
    // The measure edit stays local: no request and no chart read before Apply.
    expect(post.mock.calls.at(-1)?.[1]).toEqual(discovery)
    expect(selector).toHaveTextContent('Standardized rating')
    expect(selector).toHaveFocus()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const chartRequests = post.mock.calls.map((call) => call[1])
      .filter((request) => request.chart_ids === null)
    expect(chartRequests.at(-1)).toEqual({
      ...discovery, chart_ids: null, measure: 'rating_30', audience: 'Adults 18+', options: [],
    })
    expect(post.mock.calls.at(-1)?.[0]).toBe('/dashboards/managed-1/package-query')

  })

  it('tabs to named period slider endpoints and debounces a complete civil interval into the host payload', async () => {
    const user = userEvent.setup()
    const dashboard = makeDashboard()
    const snapshot = dashboard.config.package_binding!.snapshot
    snapshot.filters.push({ id: 'period', label: 'Period', kind: 'date_interval', binding: 'row', field: 'date', scope: 'global', chart_ids: [], default_policy: 'loaded_range', synchronized_slider: true })
    snapshot.layout.top_filter_ids.push('period')
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const before = post.mock.calls.at(-1)![1]
    const start = screen.getByRole('slider', { name: 'Period start' })
    const end = screen.getByRole('slider', { name: 'Period end' })
    expect(start).toHaveAttribute('aria-valuetext', '2026-01-01')
    expect(end).toHaveAttribute('aria-valuetext', '2026-01-31')
    for (let tabs = 0; tabs < 12 && document.activeElement !== start; tabs += 1) {
      await user.tab()
    }
    expect(start).toHaveFocus()
    await user.keyboard('{ArrowRight}')
    await user.tab()
    expect(end).toHaveFocus()
    await user.keyboard('{ArrowLeft}')
    // The debounced commit reaches the draft and refreshes option evidence;
    // only Apply dispatches the chart read.
    await waitFor(() => expect(post.mock.calls.some(([, request]) =>
      request.chart_ids?.length === 0 &&
      request.date_interval?.start === '2026-01-02' &&
      request.date_interval?.end === '2026-01-30')).toBe(true))
    expect(start).toHaveAttribute('aria-valuetext', '2026-01-02')
    expect(end).toHaveAttribute('aria-valuetext', '2026-01-30')
    expect(JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey('managed-1')) ?? '{}')).not.toMatchObject({
      selections: { period: { start: '2026-01-02', end: '2026-01-30' } },
    })
    await applyForChart()
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toEqual({
      ...before, date_interval: { start: '2026-01-02', end: '2026-01-30' },
    }))
    expect(JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey('managed-1'))!)).toMatchObject({
      selections: { period: { start: '2026-01-02', end: '2026-01-30' } },
    })
  })

  it('presents the returned ISO current and prior windows and business clock through the real host', async () => {
    const dashboard = makeDashboard()
    dashboard.config.package_binding!.snapshot.charts[0] = { ...chart, kind: 'scatter', period: 'current_iso_ytd' }
    post.mockImplementation((_url, request) => {
      const response = makeResponse(request)
      for (const returned of response.charts) {
        returned.scope = { ...returned.scope, iso_year: 2026, iso_week_start: 1, iso_week_end: 3,
          date_start: '2025-12-29', date_end: '2026-01-18', profile_year: null, current_partial_week: false,
          prior_date_start: '2024-12-30', prior_date_end: '2025-01-19', prior_reason: null, weekly_periods: [] }
        returned.rows = []
        returned.scatter_points = [{ group: returned.groups[0], iso_year: 2026,
          x: { value: 2, reason: null }, y: { value: 8, reason: null }, active_weeks: { value: 2, reason: null } }]
      }
      response.context.reference_date = '2026-01-18'
      return Promise.resolve({ data: response })
    })
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyToReady()
    expect(await screen.findByText('Current ISO period: 2025-12-29 to 2026-01-18')).toBeVisible()
    expect(screen.getByText('Prior ISO period: 2024-12-30 to 2025-01-19')).toBeVisible()
    expect(screen.getByText('ISO scope: 2026 ISO W1–W3 (current partial week: no)')).toBeVisible()
    expect(screen.getByText('Reference: 2026-01-18 (Europe/Podgorica)')).toBeVisible()
    expect(screen.queryByText(/Profile year/)).not.toBeInTheDocument()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({
      audience: 'Adults 18+', chart_ids: null, options: [],
    })
  })

  it('presents supplied weekly clipping and full prior week dates through an expandable host card', async () => {
    const user = userEvent.setup()
    const dashboard = makeDashboard()
    dashboard.config.package_binding!.snapshot.charts[0] = { ...chart, kind: 'bar_line', period: 'iso_week_previous_year' }
    post.mockImplementation((_url, request) => {
      const response = makeResponse(request)
      for (const returned of response.charts) {
        returned.rows = [{ key: { iso_year: 2026, iso_week: 2, group: 'brand:Acme' }, values: { value: { value: 10, reason: null } } }]
        returned.scope.date_start = '2026-01-05'
        returned.scope.date_end = '2026-01-06'
        returned.scope.current_partial_week = true
        returned.scope.weekly_periods = [{ iso_year: 2026, iso_week: 2, week_start: '2026-01-05', week_end: '2026-01-11', effective_start: '2026-01-05', effective_end: '2026-01-06', current_partial_week: true, prior_start: '2025-01-06', prior_end: '2025-01-12', prior_reason: null }]
      }
      return Promise.resolve({ data: response })
    })
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyToReady()
    await user.click(await screen.findByText('Weekly comparison periods (1)'))
    expect(screen.getByRole('listitem')).toHaveTextContent('Full week: 2026-01-05 to 2026-01-11; Effective current: 2026-01-05 to 2026-01-06; Current partial week: yes; Prior full week: 2025-01-06 to 2025-01-12')
    expect(screen.getByRole('listitem')).toBeVisible()
  })

  it('discovers options with clean storage, then explicitly requests and displays the chosen audience', async () => {
    renderView()
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    const discovery = post.mock.calls[0][1]
    expect(post).toHaveBeenCalledTimes(1)
    expect(discovery).toEqual({
      chart_ids: [], measure: 'rating', audience: null, category: null,
      advertisers: [], display_brands: [], date_interval: null, profile_year: null,
      active_week_threshold: null,
      options: [{ control_id: 'audience', offset: 0, limit: 100 }, { control_id: 'category', offset: 0, limit: 100 }],
      expected_generation: { published_revision: 3, reset_epoch: 2, definition_revision: 7, fingerprint: 'fp-abc' },
    })
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    expect(post.mock.calls[1][1]).toMatchObject({
      chart_ids: [], audience: 'Adults 18+', measure: 'rating',
    })
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    await applyFilters()
    await expectChart()
    expect(post.mock.calls.at(-1)?.[0]).toBe('/dashboards/managed-1/package-query')
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({
      audience: 'Adults 18+', measure: 'rating', chart_ids: null, options: [],
    })
    expect(screen.getByText('Audience: Adults 18+')).toBeInTheDocument()
    expect(JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey('managed-1'))!)).toMatchObject({ selections: { audience: 'Adults 18+' } })
  })

  it('clears the audience back to options-only guidance with a usable selector', async () => {
    renderView()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const chartReads = post.mock.calls.filter((call) => call[1].chart_ids === null).length
    await choose('Audience', 'All')
    await waitFor(() => expect(screen.getByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument())
    expect(screen.getByTestId('managed-apply')).toBeDisabled()
    expect(screen.getByTestId('managed-chart-card-annual')).toBeInTheDocument()
    expect(post.mock.calls.filter((call) => call[1].chart_ids === null)).toHaveLength(chartReads)
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ audience: null, chart_ids: [] })
    await choose('Audience', 'Adults 25+')
    await applyForChart()
    expect(screen.getByText('Audience: Adults 25+')).toBeInTheDocument()
  })

  it('preserves mounted controls through loading and displays only the new audience result', async () => {
    let resolve!: (value: { data: DashboardPackageQueryResponse }) => void
    const pending = new Promise<{ data: DashboardPackageQueryResponse }>((done) => { resolve = done })
    post.mockImplementation(async (_url, request) =>
      request.audience === 'Adults 25+' && request.chart_ids === null ? pending : { data: makeResponse(request) })
    renderView()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const audience = screen.getByRole('combobox', { name: 'Audience' })
    const category = screen.getByRole('combobox', { name: 'Category' })
    await choose('Audience', 'Adults 25+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    expect(screen.getByText(MANAGED_LOADING_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toBe(audience)
    expect(screen.getByRole('combobox', { name: 'Category' })).toBe(category)
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    act(() => { resolve({ data: makeResponse({ audience: 'Adults 25+', chart_ids: null }) }) })
    await expectChart()
    expect(screen.getByText('Audience: Adults 25+')).toBeInTheDocument()
    expect(screen.queryByText('Audience: Adults 18+')).not.toBeInTheDocument()
  })

  it('recovers from an empty result by changing the section filter', async () => {
    post.mockImplementation((_url, request) => Promise.resolve({ data: { ...makeResponse(request), ...(request.category === 'Empty' && request.chart_ids === null ? { charts: [] } : {}) } }))
    renderView()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const category = screen.getByRole('combobox', { name: 'Category' })
    await choose('Category', 'Empty')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    expect(await screen.findByText(MANAGED_EMPTY_DATA_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Category' })).toBe(category)
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    await choose('Category', 'Retail')
    await applyForChart()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({
      category: 'Retail', audience: 'Adults 18+', chart_ids: null, options: [],
    })
  })

  it.each([422, 503, 500])('retains usable accepted controls after a %i failure and recovers by changing a filter', async (status) => {
    post.mockImplementation((_url, request) => {
      if (request.category === 'Broken' && request.chart_ids === null) {
        return Promise.reject(apiError(status, ErrorCode.VALIDATION_ERROR))
      }
      return Promise.resolve({ data: makeResponse(request) })
    })
    renderView()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const category = screen.getByRole('combobox', { name: 'Category' })
    await choose('Category', 'Broken')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Category' })).toBe(category)
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    await choose('Category', 'Retail')
    await applyForChart()
    expect(screen.queryByText(MANAGED_QUERY_FAILED_MESSAGE)).not.toBeInTheDocument()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({
      category: 'Retail', chart_ids: null, options: [],
    })
  })

  it.each([
    [403, ErrorCode.PERMISSION_DENIED, MANAGED_ACCESS_DENIED_MESSAGE],
    [409, ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE, MANAGED_DATA_INCOMPATIBLE_MESSAGE],
    [409, ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT, MANAGED_GENERATION_CONFLICT_MESSAGE],
  ] as const)('withholds accepted controls and charts for terminal %i / %s', async (status, code, message) => {
    get.mockRejectedValue(new Error('No refreshed binding'))
    post.mockImplementation((_url, request) => {
      if (request.category === 'Broken') return Promise.reject(apiError(status, code))
      return Promise.resolve({ data: makeResponse(request) })
    })
    renderView()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    await choose('Category', 'Broken')
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    expect(screen.queryByText(MANAGED_QUERY_FAILED_MESSAGE)).not.toBeInTheDocument()
  })

  it('does not invent correction options when the first discovery request fails', async () => {
    post.mockRejectedValue(apiError(503, ErrorCode.INTERNAL_ERROR))
    renderView()
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })

  it.each([
    { published_revision: null }, { reset_epoch: 3 }, { definition_revision: 8 },
    { fingerprint: 'other' }, { data_contract_fingerprint: 'other' }, { dashboard_id: 'other' },
    { package_key: 'other' }, { version: '2.0.0' }, { schema_version: 2 },
  ])('rejects response metadata from a conflicting generation %j', async (generation) => {
    post.mockImplementation((_url, request) => {
      const response = makeResponse(request)
      return Promise.resolve({ data: { ...response, generation: { ...response.generation, ...generation } } })
    })
    renderView()
    expect(await screen.findByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })

  it.each([{ published_revision: 4, reset_epoch: 2 }, { published_revision: 3, reset_epoch: 3 }])('discards retained controls and cached charts after a same-fingerprint generation change %j', async (state) => {
    const view = renderView()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const dashboard = makeDashboard()
    dashboard.config.package_data_state = { ...state, status: 'compatible' }
    view.rerenderDashboard(dashboard)
    expect(await screen.findByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
  })

  it('does not carry accepted option metadata into another dashboard after navigation', async () => {
    const view = renderView()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    post.mockRejectedValue(apiError(503, ErrorCode.INTERNAL_ERROR))
    view.rerenderDashboard({ ...makeDashboard(), id: 'managed-2' })
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
  })

  it('renders a blank binding fingerprint as unsupported without requesting discovery', () => {
    const dashboard = makeDashboard()
    dashboard.config.package_binding!.fingerprint = '   '
    renderView(dashboard)
    expect(screen.getByText(UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE)).toBeInTheDocument()
    expect(post).not.toHaveBeenCalled()
  })

  it('exposes real query status to the header seam while preserving its action', async () => {
    renderView(makeDashboard(), (context) => (
      <button data-fingerprint={context.query.generation?.fingerprint} data-status={context.dataStatus}>
        {`${context.dashboard.name}: ${context.query.status}`}
      </button>
    ))
    expect(await screen.findByRole('button', { name: 'Managed Dashboard: empty' })).toBeInTheDocument()
    await choose('Audience', 'Adults 18+')
    await applyForChart()
    const action = screen.getByRole('button', { name: 'Managed Dashboard: ready' })
    expect(action).toHaveAttribute('data-fingerprint', 'fp-abc')
    expect(action).toHaveAttribute('data-status', 'compatible')
  })

  it('preserves a static header action during audience discovery', async () => {
    renderView(makeDashboard(), <button>Reset data</button>)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reset data' })).toBeInTheDocument()
  })

  it('refreshes dashboard detail and retries a conflict through the real API boundary', async () => {
    const refreshed = makeDashboard()
    refreshed.config.package_binding = { ...refreshed.config.package_binding!, fingerprint: 'fp-next', definition_revision: 9 }
    refreshed.config.package_data_state = { published_revision: 5, reset_epoch: 1, status: 'compatible' }
    get.mockResolvedValue({ data: refreshed })
    post.mockImplementation((_url, request) => {
      const response = makeResponse(request)
      return Promise.resolve({ data: {
        ...response,
        generation: { ...response.generation, fingerprint: 'fp-next', definition_revision: 9, published_revision: 5, reset_epoch: 1 },
      } })
    })
    post.mockRejectedValueOnce(apiError(409, ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT))
    const view = renderView()
    expect(await screen.findByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).toBeInTheDocument()
    expect(get.mock.calls[0]?.[0]).toBe('/dashboards/managed-1')
    const { signal, ...refresh } = get.mock.calls[0][1]
    expect(signal).toBeInstanceOf(AbortSignal)
    expect(refresh).toEqual({
      skipErrorToast: true, authSessionRevision: view.authority.sessionRevision, errorScope: 'dashboards',
    })
    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[1][1].expected_generation).toEqual({ published_revision: 5, reset_epoch: 1, definition_revision: 9, fingerprint: 'fp-next' })
    view.rerenderDashboard(refreshed)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toBeInTheDocument()
  })

  it.each(['missing', 'blank'] as const)('retains the conflict state when the refreshed binding is %s', async (state) => {
    const refreshed = makeDashboard()
    if (state === 'missing') refreshed.config.package_binding = null
    else refreshed.config.package_binding!.fingerprint = ' '
    get.mockResolvedValue({ data: refreshed })
    post.mockRejectedValue(apiError(409, ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT))
    renderView()
    expect(await screen.findByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).toBeInTheDocument()
    expect(post).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })

  it('keeps an absent publication distinct from the first publication in expected generation', () => {
    expect(buildExpectedGeneration(makeDashboard().config.package_binding!, null)).toEqual({ published_revision: null, reset_epoch: 0, definition_revision: 7, fingerprint: 'fp-abc' })
  })
})

describe('ManagedDashboardView V2 request and authority integration', () => {
  it('recolors the existing figures and persists the palette without another analytic request', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    localStorage.setItem(CHART_PALETTE_STORAGE_KEY, 'invalid palette')
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    const plot = within(await screen.findByTestId('managed-chart-card-annual')).getByTestId('plotly-values')
    await screen.findByTestId('managed-chart-card-channels')
    const requestCount = post.mock.calls.length
    const colorBefore = plot.getAttribute('data-marker-colors')
    expect(colorBefore).not.toBeNull()
    expect(screen.getByRole('combobox', { name: 'Chart palette' })).toHaveTextContent('D — Spectrum Clear')

    await choose('Chart palette', 'E — Spectrum Deep')

    expect(localStorage.getItem(CHART_PALETTE_STORAGE_KEY)).toBe('E')
    expect(plot).toHaveTextContent('[[1379]]')
    expect(plot.getAttribute('data-marker-colors')).not.toBe(colorBefore)
    expect(within(screen.getByTestId('managed-chart-card-annual')).getByTestId('plotly-values')).toBe(plot)
    expect(post).toHaveBeenCalledTimes(requestCount)
    localStorage.removeItem(CHART_PALETTE_STORAGE_KEY)
  })

  it('renders the marked resource order and labels while keeping the action seam through a failure', async () => {
    const dashboard = makeV2Dashboard()
    const binding = dashboard.config.package_binding!
    binding.package_key = 'theiss'
    binding.snapshot.manifest.key = 'theiss'
    const { headings, labels, titles } = presentationFixture
    const chartKinds: Array<Partial<PackageChartDefinition>> = [
      {},
      { kind: 'share_bar', denominator: 'eligible_year' },
      { kind: 'grouped_bar', period: 'comparable_ytd' },
      { kind: 'bar_line', period: 'iso_week_previous_year', previous_year_total_line: true },
      { kind: 'stacked_bar', period: 'profile_year', orientation: 'h', segment_field: 'duration_seconds', denominator: 'display_group', show_duration_average: true },
      ...['ad_type', 'distribution', 'prime_status', 'position', 'channel'].map((segment_field): Partial<PackageChartDefinition> => ({
        kind: 'share_bar', period: 'profile_year', orientation: segment_field === 'channel' ? 'v' : 'h', segment_field, denominator: 'display_group',
      })),
      { kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' },
    ]
    const chartId = (number: number) => `chart-${number}`
    binding.snapshot.charts = titles.map((title, index) => ({
      ...chart, ...chartKinds[index], id: chartId(index + 1), code: `G${String(index + 1).padStart(2, '0')}`, title,
    }))
    const controlLabels: Record<string, string> = labels
    binding.snapshot.filters = binding.snapshot.filters.map((filter) => ({
      ...filter,
      label: controlLabels[filter.id] ?? filter.label,
      ...(filter.id === 'category' ? { default: ['bank', 'telecom'] } : {}),
    }))
    binding.snapshot.filters.push(
      { id: 'period', label: labels.period, kind: 'date_interval', binding: 'row', field: 'date', scope: 'global', chart_ids: [] },
      { id: 'rating', label: labels.rating, kind: 'select', binding: 'measure', scope: 'global', chart_ids: [] },
    )
    binding.snapshot.layout = {
      top_filter_ids: ['mode', 'category', 'period', 'audience', 'rating', 'entities'],
      stack_on_narrow_screens: true,
      sections: [[1, 2], [3], [4], [5, 6], [7, 8], [9], [10], [11]].map((numbers, index) => ({
        id: `row-${index + 1}`, chart_ids: numbers.map(chartId), filter_ids: index === 3 ? ['profile'] : [],
        heading: index === 0 ? headings[0] : index === 3 ? headings[1] : undefined,
      })),
    }
    const categories = [
      { value: 'bank', label: 'Bank networks and affiliated institutions' },
      { value: 'telecom', label: 'Telecommunication networks and regional operators' },
    ]
    post.mockImplementation((_url, request) => {
      const data = makeV2Response(request, dashboard)
      data.context.measures.selected_label = 'TVR'
      data.context.measures.catalog = binding.snapshot.metrics.measures
      data.charts = data.charts.map((result) => ({
        ...result,
        status: 'empty', rows: [], groups: [], true_row_count: 0, returned_row_count: 0,
      }))
      data.total_returned_rows = 0
      data.options = data.options.map((page) => {
        const values = page.control_id === 'category' ? categories
          : page.control_id === 'rating' ? [{ value: 'rating', label: 'TVR' }] : page.values
        return {
          ...page, values, total_count: values.length,
          validity: page.control_id === 'category'
            ? { control_id: page.control_id, valid: request.entity_scope?.category_ids ?? [], invalid: [] } : page.validity,
        }
      })
      return Promise.resolve({ data })
    })

    const hostAction = <button>Dashboard action</button>
    const { rerenderDashboard } = renderView(dashboard, hostAction)
    const action = screen.getByRole('button', { name: 'Dashboard action' })
    await choose(labels.audience, 'Adults 18+')
    await applyFilters()
    await screen.findByRole('heading', { level: 3, name: titles.at(-1) })
    expect(screen.queryByText(dashboard.name)).not.toBeInTheDocument()
    expect(screen.queryByText(dashboard.description!)).not.toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)).toEqual(headings)
    expect(screen.getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent)).toEqual(titles)
    const structure = within(screen.getByRole('region', { name: headings[1] }))
    const year = structure.getByRole('group', { name: labels.profile })
    expect(within(year).getByRole('button', { name: '2026' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getAllByRole('group', { name: labels.profile })).toHaveLength(1)
    const categoryText = categories.map((item) => item.label).join(', ')
    const brandSummary = `${presentationCopy.modes.brand.all} · ${categoryText} · TVR · Adults 18+`
    expect(screen.getByText(brandSummary)).toHaveAttribute('title', brandSummary)
    // The compact closed entity field keeps its mode label and the empty hint,
    // instead of exposing an All action row beneath the field.
    expect(screen.getByRole('combobox', { name: presentationCopy.modes.brand.singular }))
      .toHaveTextContent(presentationCopy.modes.brand.all)

    await choose(labels.mode, presentationCopy.modes.advertiser.singular)
    await applyFilters()
    expect(await screen.findByRole('combobox', { name: presentationCopy.modes.advertiser.singular })).toBeInTheDocument()
    const advertiserSummary = `${presentationCopy.modes.advertiser.all} · ${categoryText} · TVR · Adults 18+`
    expect(await screen.findByText(advertiserSummary)).toBeVisible()
    expect(screen.getByRole('combobox', { name: presentationCopy.modes.advertiser.singular }))
      .toHaveTextContent(presentationCopy.modes.advertiser.all)
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1].entity_scope?.dimension_mode).toBe('advertiser'))
    await userEvent.click(screen.getByRole('combobox', { name: labels.category }))
    const categorySurface = await screen.findByRole('listbox', { name: labels.category })
    await userEvent.click(within(categorySurface).getByRole('button', { name: presentationCopy.allCategories }))
    await applyFilters()
    const allCategoriesSummary = `${presentationCopy.modes.advertiser.all} · ${presentationCopy.allCategories} · TVR · Adults 18+`
    expect(await screen.findByText(allCategoriesSummary)).toBeVisible()
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1].entity_scope?.category_ids).toEqual([]))
    rerenderDashboard(dashboard, apiError(403, ErrorCode.PERMISSION_DENIED))
    // The host action is still mounted exactly once (no duplicate and no
    // orphaned copy), and the refused analytical summary is gone. Node identity
    // is not asserted because the V2 boundary remounts the whole view subtree.
    expect(screen.getAllByRole('button', { name: 'Dashboard action' })).toHaveLength(1)
    expect(action.isConnected).toBe(false)
    expect(screen.queryByText(allCategoriesSummary)).not.toBeInTheDocument()
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('keeps the action row above the gray filter panel and follows with the analytical content', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard, <button>Dashboard action</button>)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    expect(await screen.findByRole('heading', { level: 3, name: 'Channel mix' })).toBeInTheDocument()

    const audienceField = screen.getByRole('combobox', { name: 'Audience' })
    const panel = audienceField.closest('.MuiPaper-root') as HTMLElement
    const summary = screen.getByText(/·/).closest('p') as HTMLElement
    // The filter panel precedes the analytical summary and chart cards.
    expect(panel.compareDocumentPosition(summary) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(panel.compareDocumentPosition(screen.getByTestId('managed-chart-slot-annual')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // The ancillary actions are a sibling region above the gray panel, never a
    // part of it.
    const actionsPanel = screen.getByTestId('managed-actions-panel')
    expect(panel).not.toContainElement(actionsPanel)
    expect(actionsPanel.compareDocumentPosition(panel) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(actionsPanel).toContainElement(screen.getByRole('button', { name: 'Dashboard action' }))
    expect(actionsPanel).toContainElement(screen.getByTestId('managed-dashboard-pdf-action'))
    expect(screen.getAllByRole('button', { name: 'Dashboard action' })).toHaveLength(1)
    // The compact row is not the chart grid: no analytical control shares it.
    expect(panel).toContainElement(audienceField)
    expect(panel).toContainElement(screen.getByTestId('managed-apply'))
    expect(panel).not.toContainElement(screen.getByTestId('managed-chart-slot-annual'))
    // The row is a full-width flex row with two distinct children: the ancillary
    // actions container first, the palette last. The row itself must not be
    // pushed to the trailing edge, which would flatten the distribution.
    const actions = screen.getByRole('button', { name: 'Dashboard action' }).parentElement as HTMLElement
    const palette = screen.getByRole('combobox', { name: /palette/i }).closest('.MuiFormControl-root') as HTMLElement
    const row = actions.parentElement!
    expect(row).toBe(actionsPanel)
    expect(row.firstElementChild).toBe(actions)
    expect(row.lastElementChild).toContainElement(palette)
    expect(row.children).toHaveLength(2)
    // The row precedes the first top filter (audience is `top_filter_ids[0]`),
    // and the filter fields precede Apply.
    expect(row.compareDocumentPosition(audienceField) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(audienceField.compareDocumentPosition(screen.getByTestId('managed-apply')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(row).toHaveStyle({ display: 'flex', justifyContent: 'space-between' })
    // Reference outer padding is the responsive 16/24 px token, not a 24 px
    // frame at every width.
    const shell = panel.parentElement as HTMLElement
    expect(row.parentElement).toBe(shell)
    expect(shell.className).toContain('MuiStack-root')
    expect(shell).not.toHaveStyle({ padding: '24px' })
  })

  it('renders the complete managed action panel as a sibling above the filters, never inside them', async () => {
    const dashboard = makeV2Dashboard()
    // An editor owns the mutation controls, so the panel carries every action.
    dashboard.permission = 'edit'
    // A recorded outcome proves the upload transcript keeps its place in the row.
    writeDataActionRecord(sessionStorage, 'actor-1', dashboard.id,
      { outcome: { kind: 'reset_refused', message: 'The reset failed.' }, at: Date.now() })
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard, <button>Dashboard action</button>)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    expect(await screen.findByRole('heading', { level: 3, name: 'Channel mix' })).toBeInTheDocument()

    const audienceField = screen.getByRole('combobox', { name: 'Audience' })
    const panel = audienceField.closest('.MuiPaper-root') as HTMLElement
    const actionsPanel = screen.getByTestId('managed-actions-panel')
    // The action panel is the first region of the view's root stack and the
    // filter paper is its next sibling: the page spacing tokens separate them.
    const shell = panel.parentElement as HTMLElement
    expect(actionsPanel.parentElement).toBe(shell)
    expect(shell.firstElementChild).toBe(actionsPanel)
    expect(actionsPanel.compareDocumentPosition(panel) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // The gray section never contains the action panel; it owns the fields, Apply
    // and Discard alone.
    expect(panel).not.toContainElement(actionsPanel)
    expect(actionsPanel).not.toContainElement(audienceField)
    expect(panel).toContainElement(screen.getByTestId('managed-apply'))
    expect(within(panel).getByRole('button', { name: 'Discard' })).toBeInTheDocument()
    // Action order inside the panel: upload, reset, the upload outcome, the PDF
    // export and the palette selector last.
    const ordered = [
      within(actionsPanel).getByRole('button', { name: 'Upload data' }),
      within(actionsPanel).getByRole('button', { name: 'Reset data' }),
      within(actionsPanel).getByTestId('managed-data-action-transcript'),
      within(actionsPanel).getByTestId('managed-dashboard-pdf-action'),
      within(actionsPanel).getByRole('combobox', { name: /palette/i }),
    ]
    for (let index = 1; index < ordered.length; index += 1) {
      expect(ordered[index - 1].compareDocumentPosition(ordered[index]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    }
  })

  it('uses the 12-16 px padding at 1366 and 20-24 px at 1920 from the responsive policy', () => {
    // The shell policy maps the original criterion onto MUI breakpoints: 12 px
    // below 1200, 16 px from lg (1200, so 1366), 24 px from xl (1536, so 1920).
    const policy = { xs: 1.5, lg: 2, xl: 3 }
    const px = (spacing: number) => spacing * 8
    expect(px(policy.xs)).toBe(12)
    // 1366 is above `lg` (1200) and below `xl` (1536).
    expect(px(policy.lg)).toBeGreaterThanOrEqual(12)
    expect(px(policy.lg)).toBeLessThanOrEqual(16)
    // 1920 is above `xl`.
    expect(px(policy.xl)).toBeGreaterThanOrEqual(20)
    expect(px(policy.xl)).toBeLessThanOrEqual(24)
    // And the shipped shell really carries that policy, not the rejected 24 px
    // at 1366 (`{ xs: 2, md: 3 }`).
    const view = readFileSync('src/features/dashboards/ui/managed/ManagedDashboardView.tsx', 'utf8')
    expect(view).toContain('xs: 1.5, lg: 2, xl: 3')
    expect(view).not.toContain('xs: 2, md: 3')
  })
  it('mounts the dashboard PDF action beside the B06 header action without a request', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard, <button>Dashboard action</button>)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    expect(await screen.findByRole('heading', { level: 3, name: 'Channel mix' })).toBeInTheDocument()
    const calls = post.mock.calls.length
    // The coherent default is exportable, so the header offers the button; merely
    // mounting it must not issue any request.
    expect(screen.getByRole('button', { name: 'Dashboard action' })).toBeInTheDocument()
    expect(screen.getByTestId('managed-dashboard-pdf-action')).toBeInTheDocument()
    expect(screen.queryByTestId('managed-dashboard-pdf-message')).not.toBeInTheDocument()
    expect(post.mock.calls.length).toBe(calls)
  })

  it('discovers options only, applies the audience as the first all-years chart read and switches year without a request', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const legacy = JSON.stringify({ selections: { audience: 'Adults 25+' } })
    sessionStorage.setItem(managedSelectionsStorageKey(dashboard.id), legacy)
    const { authority } = renderView(dashboard)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    const chartBodies = () => post.mock.calls.map(([, body]) => body)
      .filter((body) => (body.chart_ids?.length ?? 0) > 0)
    // Zero chart-bearing requests before the audience is applied; the first
    // request is the options-only discovery for every declared control.
    expect(chartBodies()).toEqual([])
    expect(post.mock.calls.map(([, request]) => [request.chart_ids, request.audience, request.options?.map((option) => option.control_id)]))
      .toEqual([[[], null, ['audience', 'category', 'mode', 'entities', 'profile']]])

    await choose('Audience', 'Adults 18+')
    // A choice is a draft edit: it may refresh option pages, never a chart read.
    expect(chartBodies()).toEqual([])
    await applyFilters()
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    const initialYear = await screen.findByRole('button', { name: '2026' })
    expect(initialYear).toHaveAttribute('aria-pressed', 'true')
    const market = screen.getByText('Annual volume')
    // Apply is the one trigger of a chart-bearing read: exactly the two scopes.
    expect(chartBodies().map((body) => body.chart_ids)).toEqual([['annual'], ['channels']])
    const [marketBody, structureBody] = chartBodies()
    expect(marketBody).not.toHaveProperty('profile_year')
    expect(marketBody).not.toHaveProperty('all_profile_years')
    expect(structureBody).not.toHaveProperty('profile_year')
    expect(structureBody).toMatchObject({ chart_ids: ['channels'], all_profile_years: true })
    expect(structureBody).not.toHaveProperty('profile_years')
    expect(marketBody.options).toEqual([])
    expect(structureBody.options).toEqual([])
    for (const [, body, { signal, ...options }] of post.mock.calls) {
      expect(body.entity_scope).toEqual({ dimension_mode: 'brand', category_ids: [], entity_ids: [] })
      expect(signal).toBeInstanceOf(AbortSignal)
      expect(options).toEqual({ skipErrorToast: true, authSessionRevision: authority.sessionRevision,
        timeout: 45_000, transitional: { clarifyTimeoutError: true } })
    }
    const marketReads = () => chartBodies().filter((body) => body.chart_ids?.includes('annual')).length
    const structureReads = () => chartBodies().filter((body) => body.chart_ids?.includes('channels')).length
    expect(marketReads()).toBe(1)
    expect(structureReads()).toBe(1)

    const structureRenders = plotRenders.count
    await userEvent.click(await screen.findByRole('button', { name: '2025' }))
    // A year commit selects the cached year from the loaded all-years payload:
    // zero new HTTP reads, no market read and no Apply click. The structure
    // presentation swaps only after the paint boundary.
    await waitFor(() => expect(plotRenders.count).toBe(structureRenders + 1))
    expect(structureReads()).toBe(1)
    expect(marketReads()).toBe(1)
    expect(chartBodies()).toHaveLength(2)
    for (const body of chartBodies()) expect(body).not.toHaveProperty('profile_year')
    expect(chartBodies().at(-1)!.entity_scope!.category_ids).toEqual([])
    expect(screen.getByText('Annual volume')).toBe(market)
    // A legacy fingerprint-only record proves no scope, so it is never read or rewritten.
    expect(sessionStorage.getItem(managedSelectionsStorageKey(dashboard.id))).toBe(legacy)
    // The year commit itself persists the applied selection (no Apply follows).
    expect(JSON.parse(sessionStorage.getItem(managedV2SelectionsStorageKey(authority.actorId, dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 18+', profile: 2025 } })
  })

  it('restores a V2 record committed for the same actor, definition and epoch', async () => {
    const dashboard = makeV2Dashboard()
    // The committed record supplies the required audience on a reload.
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 25+'
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const first = renderView(dashboard)
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    const chartReads = () => post.mock.calls.map(([, body]) => body)
      .filter((body) => (body.chart_ids?.length ?? 0) > 0)
    const readsBeforeYear = chartReads().length
    await userEvent.click(await screen.findByRole('button', { name: '2025' }))
    expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true')
    // The year commit selects from the loaded all-years payload: no chart read.
    expect(chartReads()).toHaveLength(readsBeforeYear)
    expect(JSON.parse(sessionStorage.getItem(managedV2SelectionsStorageKey(first.authority.actorId, dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 25+', profile: 2025 } })
    first.unmount()

    const reloaded = makeV2Dashboard()
    post.mockClear()
    renderView(reloaded)
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true'))
    const structure = chartReads().find((body) => body.chart_ids?.includes('channels'))
    expect(structure).toMatchObject({ chart_ids: ['channels'], audience: 'Adults 25+', all_profile_years: true })
    expect(structure).not.toHaveProperty('profile_year')
    expect(chartReads().some((body) => body.profile_year != null)).toBe(false)
    expect(screen.queryByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).not.toBeInTheDocument()
  })

  it('restores the selected year from the committed record on reload', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const first = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await userEvent.click(await screen.findByRole('button', { name: '2025' }))
    expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true')
    first.unmount()

    post.mockClear()
    renderView(dashboard)
    await waitFor(() => expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true'))
    await screen.findByTestId('managed-chart-card-channels')
    const structure = post.mock.calls.map(([, body]) => body)
      .find((body) => body.chart_ids?.includes('channels'))
    expect(structure).toMatchObject({ chart_ids: ['channels'], all_profile_years: true })
    expect(structure).not.toHaveProperty('profile_year')
  })

  it('restores this actor dashboard selections after a reload without a fingerprint legacy record', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const first = renderView(dashboard)
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    await userEvent.click(await screen.findByRole('button', { name: '2025' }))
    expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true')
    expect(JSON.parse(sessionStorage.getItem(managedV2SelectionsStorageKey(first.authority.actorId, dashboard.id))!))
      .toMatchObject({ actorId: first.authority.actorId, dashboardId: dashboard.id, fingerprint: 'fp-abc', resetEpoch: 2 })

    first.unmount()
    post.mockClear()
    renderView(dashboard)
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    // The restore is options-first: the saved record is only a draft until its
    // audience is authoritatively valid, so the first read carries no charts.
    const bodies = post.mock.calls.map(([, request]) => request)
    expect(bodies[0]).toMatchObject({ audience: 'Adults 25+', chart_ids: [] })
    expect(bodies.filter((request) => (request.chart_ids?.length ?? 0) > 0)[0])
      .toMatchObject({ audience: 'Adults 25+', chart_ids: ['annual'] })
    const structure = bodies.find((request) => request.chart_ids?.includes('channels'))
    expect(structure).toMatchObject({ chart_ids: ['channels'], audience: 'Adults 25+', all_profile_years: true })
    expect(structure).not.toHaveProperty('profile_year')
    await waitFor(() => expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true'))
    expect(screen.queryByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).not.toBeInTheDocument()
  })

  it('keeps the committed selections when the same generation is published again', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const view = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await userEvent.click(await screen.findByRole('button', { name: '2025' }))
    expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true')
    expect(JSON.parse(sessionStorage.getItem(managedV2SelectionsStorageKey(view.authority.actorId, dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 18+', profile: 2025 } })

    view.rerenderDashboard({ ...dashboard, config: { ...dashboard.config, package_data_state: { ...dashboard.config.package_data_state! } } })
    expect(screen.getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true')
    const structure = post.mock.calls.map(([, body]) => body)
      .find((body) => body.chart_ids?.includes('channels'))
    expect(structure).toMatchObject({ chart_ids: ['channels'], audience: 'Adults 18+', all_profile_years: true })
    expect(structure).not.toHaveProperty('profile_year')
    expect(post.mock.calls.every(([, body]) => body.profile_year == null)).toBe(true)
    expect(JSON.parse(sessionStorage.getItem(managedV2SelectionsStorageKey(view.authority.actorId, dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 18+', profile: 2025 } })
  })

  it('restores nothing after a same-fingerprint reset epoch change', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const first = renderView(dashboard)
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ audience: 'Adults 25+' }))
    first.unmount()
    const key = managedV2SelectionsStorageKey(first.authority.actorId, dashboard.id)
    expect(sessionStorage.getItem(key)).not.toBeNull()

    const reset = makeV2Dashboard()
    reset.config.package_data_state = { published_revision: 4, reset_epoch: 3, status: 'compatible' }
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, reset) }))
    post.mockClear()
    renderView(reset)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    expect(post.mock.calls[0][1]).toMatchObject({ chart_ids: [], audience: null })
    // The previous epoch's record is never applied to the new data.
    expect(JSON.parse(sessionStorage.getItem(key) ?? '{}')).toMatchObject({ resetEpoch: 2, selections: {} })
  })

  it('restores nothing from an external clear of the session namespace', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const first = renderView(dashboard)
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ audience: 'Adults 25+' }))
    first.unmount()

    clearAuthenticatedSessionStorage()
    post.mockClear()
    renderView(dashboard)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    expect(post.mock.calls[0][1]).toMatchObject({ chart_ids: [], audience: null })
    expect(sessionStorage.getItem(managedV2SelectionsStorageKey(first.authority.actorId, dashboard.id))).toBeNull()
  })

  it('writes nothing once the session has logged out', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const first = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ audience: 'Adults 18+' }))
    const key = managedV2SelectionsStorageKey(first.authority.actorId, dashboard.id)
    expect(sessionStorage.getItem(key)).not.toBeNull()

    revokeLocalAuthenticatedSession()
    expect(sessionStorage.getItem(key)).toBeNull()
    await act(async () => { await Promise.resolve() })
    expect(sessionStorage.getItem(key)).toBeNull()
    expect(sessionStorage.getItem(managedSelectionsStorageKey(dashboard.id))).toBeNull()
  })

  it('pages entities and searches through the open surface without leaking chart reads', async () => {
    const dashboard = makeV2Dashboard()
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation((_url, request) => request.options?.some((option) => option.search)
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const surface = await screen.findByRole('listbox', { name: 'Entities' })
    // Search, paging and the clear affordance are all inside the open surface;
    // none of them is a page-level field or button.
    expect(screen.getAllByRole('textbox', { name: 'Entities search' })).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Load more' })!.closest('[role="listbox"]')).toBe(surface)
    const lastEntityRead = () => post.mock.calls.at(-1)![1].options!.find((option) => option.control_id === 'entities')!
    await user.click(within(surface).getByRole('button', { name: 'Load more' }))
    await waitFor(() => expect(lastEntityRead()).toMatchObject({ offset: 100, limit: 100 }))
    await user.type(within(surface).getByRole('textbox', { name: 'Entities search' }), '%')
    expect(lastEntityRead()).toMatchObject({ offset: 0, limit: 100, search: '%' })
    const unsettled = post.mock.calls.at(-1)!
    // The held reply settles the open surface; its search field survives it.
    await act(async () => { held.resolve({ data: makeV2Response(unsettled[1], dashboard) }); await held.promise })
    expect(screen.getByRole('textbox', { name: 'Entities search' })).toBeInTheDocument()
  })

  it('never dispatches a restored invalid value and applies the corrected ids on an explicit Apply', async () => {
    const dashboard = makeV2Dashboard()
    const filters = dashboard.config.package_binding!.snapshot.filters
    filters[1].default = ['Retail', 'Unverified']
    filters[3].default = ['Named']
    filters[4].default = 2025
    post.mockImplementation((_url, request) => {
      const data = makeV2Response(request, dashboard)
      const categories = request.entity_scope?.category_ids ?? []
      const entities = request.entity_scope?.entity_ids ?? []
      // Every snapshot consistently reports the same refused values, so the
      // prune cascade is deterministic: category, then entity and year together.
      const refused: Record<string, string[]> = {
        category: categories.filter((value) => value === 'Unverified'),
        entities: entities.filter((value) => value === 'Named'),
        profile: request.profile_year === 2025 ? ['2025'] : [],
      }
      for (const page of data.options) {
        const invalid = refused[page.control_id] ?? []
        if (!page.validity || invalid.length === 0) continue
        page.validity.valid = page.validity.valid.filter((id) => !invalid.includes(id))
        page.validity.invalid = invalid
      }
      return Promise.resolve({ data })
    })
    renderView(dashboard)
    const chartBodies = () => post.mock.calls.map(([, body]) => body)
      .filter((body) => (body.chart_ids?.length ?? 0) > 0)
    // The invalid values are pruned through their own declared option contexts:
    // the mount read reports them, the context it moves re-reads its dependents,
    // and the gate settles once no affected selection is unknown.
    await expectOptionStoreSettled()
    expect(chartBodies()).toEqual([])
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()

    await choose('Audience', 'Adults 18+')
    expect(chartBodies()).toEqual([])
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))
    // Both scoped requests carry the corrected ids; no refused value survives.
    for (const request of chartBodies()) {
      expect(request.entity_scope).toEqual({ dimension_mode: 'brand', category_ids: ['Retail'], entity_ids: [] })
      expect(request).not.toHaveProperty('profile_year')
    }
  })

  it('reserves detail through exact cancellations, reads changed IDs once and stops on a rebound conflict', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const next = makeV2Dashboard()
    const nextBinding = next.config.package_binding!
    nextBinding.fingerprint = 'fp-rebound'
    nextBinding.definition_revision = 8
    nextBinding.snapshot.filters[0].default = 'Adults 25+'
    for (const filter of nextBinding.snapshot.filters) {
      filter.id = `new-${filter.id}`
      filter.chart_ids = filter.chart_ids.map((id) => `new-${id}`)
    }
    for (const chart of nextBinding.snapshot.charts) chart.id = `new-${chart.id}`
    const nextLayout = nextBinding.snapshot.layout
    nextLayout.top_filter_ids = nextLayout.top_filter_ids.map((id) => `new-${id}`)
    for (const section of nextLayout.sections) {
      section.chart_ids = section.chart_ids.map((id) => `new-${id}`)
      section.filter_ids = section.filter_ids.map((id) => `new-${id}`)
    }
    next.config.package_data_state!.published_revision = 4
    const market = hold<{ data: DashboardPackageQueryResponse }>()
    const structure = hold<{ data: DashboardPackageQueryResponse }>()
    const rebound = hold<{ data: DashboardPackageQueryResponse }>()
    const oldDetail = hold<{ data: DashboardDetail }>()
    const cancel = hold<void>()
    const conflict = apiError(409, ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT)
    const chartBodies = () => post.mock.calls.map(([, body]) => body)
      .filter((body) => (body.chart_ids?.length ?? 0) > 0)
    post.mockImplementation((_url, request) => {
      // Options-only discovery always answers; the chart scopes are held so the
      // fence has in-flight chart work to cancel.
      const target = request.expected_generation?.published_revision === 4 ? next : dashboard
      if ((request.chart_ids?.length ?? 0) === 0) return Promise.resolve({ data: makeV2Response(request, target) })
      return request.chart_ids?.includes('new-annual') ? rebound.promise
        : request.chart_ids?.includes('annual') ? market.promise : structure.promise
    })
    get.mockReturnValueOnce(oldDetail.promise).mockResolvedValueOnce({ data: next })
    const { client, authority } = renderView(dashboard, <button>Header action</button>)
    const detailKey = dashboardDetailQueryKey(dashboard.id, authority)
    client.setQueryData(detailKey, dashboard)
    const normalRead = () => client.fetchQuery({ queryKey: detailKey, staleTime: 0, retry: 1,
      structuralSharing: dashboardDetailCacheWrite(client, dashboard.id, authority),
      queryFn: ({ signal }) => readDashboardDetail(client, dashboard.id, authority, signal) })
    const alreadyRunning = normalRead()
    const routineSignal = get.mock.calls[0][1].signal
    const cancelQueries = client.cancelQueries.bind(client)
    const cancelled = vi.spyOn(client, 'cancelQueries').mockImplementation(async (filters) => {
      await cancelQueries(filters)
      if (filters?.queryKey?.[0] === MANAGED_QUERY_KEY_PREFIX) await cancel.promise
    })
    // The option store for the saved default, then the first chart-bearing read.
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    const previousSignals = post.mock.calls.filter(([, body]) => (body.chart_ids?.length ?? 0) > 0)
      .map(([, , config]) => config.signal)
    await act(async () => { market.reject(conflict); await Promise.allSettled([market.promise]) })
    expect(previousSignals.every((signal) => signal?.aborted)).toBe(true)
    expect(chartBodies()).toHaveLength(1)
    expect(routineSignal?.aborted).toBe(true)
    await expect(alreadyRunning).resolves.toEqual(dashboard)
    await expect(normalRead()).resolves.toEqual(dashboard)
    expect(get).toHaveBeenCalledTimes(1)
    // Exercise the actual cache write after queryFn: raw data has already left the normal read boundary.
    const raw = { ...dashboard, name: 'Resolved just before reservation' }
    expect(client.setQueryData(detailKey, raw)).toBe(dashboard)
    expect(client.getQueryData(detailKey)).toBe(dashboard)
    expect(screen.getByRole('button', { name: 'Header action' })).toBeInTheDocument()
    await act(async () => { cancel.resolve(); await cancel.promise })
    // Same-scope reads are admitted one at a time: only the first changed-ID
    // replacement read has been dispatched while it is outstanding.
    await waitFor(() => expect(chartBodies().some((body) => body.chart_ids?.includes('new-annual'))).toBe(true))
    expect(get).toHaveBeenCalledTimes(2)
    const [url, { signal, ...refresh }] = get.mock.calls[1]
    expect(url).toBe('/dashboards/managed-1')
    expect(signal).toBeInstanceOf(AbortSignal)
    expect(refresh).toEqual({
      skipErrorToast: true, authSessionRevision: authority.sessionRevision, skipAuthRefresh: true,
      errorScope: 'dashboards',
    })
    // Exactly the baseline's three exact-key cancellations of the detail query:
    // the recovery barrier, the validated-fetch pre-cancel, and the extra cancel
    // that stops a retryer created while the barrier settled. Restoring the exact
    // count keeps the invariant discriminating instead of merely ≥2.
    expect(cancelled.mock.calls.filter(([filters]) => filters?.exact &&
      JSON.stringify(filters.queryKey) === JSON.stringify(detailKey))).toHaveLength(3)
    const request = { measure: 'rating', audience: 'Adults 25+', date_interval: null,
      entity_scope: { dimension_mode: 'brand', category_ids: [], entity_ids: [] },
      expected_generation: { published_revision: 4, reset_epoch: 2, definition_revision: 8, fingerprint: 'fp-rebound' } }
    // Chart bodies never carry an option block again; the option store owns them.
    expect(chartBodies().filter((body) => body.chart_ids?.includes('new-annual')))
      .toEqual([{ ...request, chart_ids: ['new-annual'], options: [] }])
    await act(async () => {
      oldDetail.resolve({ data: { ...dashboard, name: 'Stale routine detail' } })
      await oldDetail.promise
    })
    expect(client.getQueryData(detailKey)).toEqual(next)
    await act(async () => { rebound.reject(conflict); await Promise.allSettled([rebound.promise]) })
    expect(await screen.findByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).toBeInTheDocument()
    // The queued structure replacement read of this generation never reaches
    // HTTP: the conflict fences the generation before its slot opens.
    expect(post.mock.calls.filter(([, body]) => body.chart_ids?.some((id) => id.endsWith('channels'))))
      .toHaveLength(0)
    const readCount = post.mock.calls.length
    act(() => { focusManager.setFocused(false); onlineManager.setOnline(false) })
    act(() => { focusManager.setFocused(true); onlineManager.setOnline(true) })
    expect(post).toHaveBeenCalledTimes(readCount)
    expect(get).toHaveBeenCalledTimes(2)
    expect(screen.queryByText('Annual volume')).not.toBeInTheDocument()
    focusManager.setFocused(undefined)
  })

  it('keeps the header and previous detail cache when the recovery reply is incompatible', async () => {
    const dashboard = makeV2Dashboard()
    const wrong = makeV2Dashboard()
    wrong.name = 'Wrong dashboard metadata'
    wrong.config.package_binding!.fingerprint = 'different'
    wrong.config.package_data_state!.published_contract_fingerprint = 'wrong-contract'
    get.mockResolvedValue({ data: wrong })
    post.mockRejectedValue(apiError(409, ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT))
    const { client, authority } = renderView(dashboard, <button>Header action</button>)
    const key = dashboardDetailQueryKey(dashboard.id, authority)
    client.setQueryData(key, dashboard)
    expect(await screen.findByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).toBeInTheDocument()
    expect(get).toHaveBeenCalledTimes(1)
    expect(client.getQueryData(key)).toEqual(dashboard)
    expect(screen.getByRole('button', { name: 'Header action' })).toBeInTheDocument()
    expect(screen.queryByText(wrong.name)).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })

  it('cancels in-flight chart work for transient detail errors and resumes under the same metadata generation', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    let marketRequest: DashboardPackageQueryRequest | undefined
    let marketSignal: AbortSignal | undefined
    post.mockImplementation((_url, request, config) => {
      if (request.chart_ids?.includes('annual')) {
        marketRequest = request
        marketSignal = config.signal
        return held.promise
      }
      return Promise.resolve({ data: makeV2Response(request, dashboard) })
    })
    const view = renderView(dashboard, <button>Header action</button>)
    // The option store settles first, then the accepted default audience opens
    // the chart scopes; the held market read owns the scope, so only one read is
    // in flight.
    await waitFor(() => expect(marketRequest).toBeDefined())
    expect(marketRequest?.chart_ids).toEqual(['annual'])
    view.rerenderDashboard(dashboard, apiError(503, ErrorCode.INTERNAL_ERROR))
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Header action' })).toBeInTheDocument()
    expect(marketSignal?.aborted).toBe(true)
    expect(screen.queryByText('Channel mix')).not.toBeInTheDocument()
    await act(async () => { held.resolve({ data: makeV2Response(marketRequest!, dashboard) }); await held.promise })
    expect(screen.queryByText('Annual volume')).not.toBeInTheDocument()
    view.rerenderDashboard(dashboard)
    expect(await screen.findByText('Annual volume')).toBeInTheDocument()
    expect(post.mock.calls.filter(([, body]) => body.chart_ids?.includes('annual'))).toHaveLength(2)
    expect(get).not.toHaveBeenCalled()
  })

  it.each([503, 403])('retains market only on a transient structure error (%i)', async (status) => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation((_url, request) => request.chart_ids?.includes('channels')
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard, <button>Header action</button>)
    const market = await screen.findByText('Annual volume')
    const error = status === 403 ? apiError(status, ErrorCode.PERMISSION_DENIED) : apiError(status, ErrorCode.INTERNAL_ERROR)
    await act(async () => { held.reject(error); await Promise.allSettled([held.promise]) })
    expect(await screen.findByText(status === 403 ? MANAGED_ACCESS_DENIED_MESSAGE : MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Header action' })).toBeInTheDocument()
    expect(screen.queryByText('Annual volume')).toBe(status === 403 ? null : market)
    expect(get).not.toHaveBeenCalled()
  })
})

describe('ManagedDashboardView paired geometry from the renderer content width (task 160g)', () => {
  beforeEach(() => {
    observers.length = 0
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: { readonly callback: ResizeObserverCallback; readonly targets: Element[] }
      constructor(callback: ResizeObserverCallback) {
        this.entry = { callback, targets: [] }
        observers.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets.splice(0, this.entry.targets.length, ...this.entry.targets.filter((item) => item !== target)) }
      disconnect() { this.entry.targets.length = 0 }
    })
  })

  afterEach(() => { vi.unstubAllGlobals() })

  /**
   * Report one content-host width, as the renderer's own ResizeObserver would.
   *
   * The width is delivered ONLY to the hosts of the named charts' plot boxes, so a
   * measurement reaches the chart it belongs to and nothing else - which is exactly
   * what a shared callback ref could never guarantee. Each observer owns the target
   * it was given, so the mapping is the same one the renderer registers.
   */
  function report(chartIds: readonly string[], width: number) {
    act(() => {
      for (const entry of observers) {
        const widths = entry.targets.map((target) => {
          const host = target.closest(`[data-testid^="managed-chart-plot-"]`)
          const id = host?.getAttribute('data-testid')?.replace('managed-chart-plot-', '') ?? ''
          return { target, contentRect: { width: chartIds.includes(id) ? width : 0, height: 460 } }
        })
        entry.callback(widths as unknown as ResizeObserverEntry[], {} as ResizeObserver)
      }
    })
  }

  const layoutOf = (cardId: string) => JSON.parse(
    within(screen.getByTestId(`managed-chart-card-${cardId}`)).getByTestId('plotly-values').dataset.layout ?? 'null',
  ) as { margin?: { t?: number; l?: number; r?: number }; yaxis?: { ticktext?: string[] } }

  const bands = () => ({
    duration: layoutOf('chart-1').margin ?? {},
    share: layoutOf('chart-2').margin ?? {},
  })

  let unmountView: (() => void) | null = null

  async function renderStructurePair(options: { perYearRows?: boolean } = {}) {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const binding = dashboard.config.package_binding!
    const kinds: Array<Partial<PackageChartDefinition>> = [
      { kind: 'stacked_bar', period: 'profile_year', orientation: 'h', segment_field: 'duration_seconds', denominator: 'display_group', show_duration_average: true },
      { kind: 'share_bar', period: 'profile_year', orientation: 'h', segment_field: 'ad_type', denominator: 'display_group' },
    ]
    // A paired section, then a FINAL single-column scatter: the shape whose
    // last-rendered grid used to become every pair's width.
    binding.snapshot.charts = [
      ...kinds.map((kind, index) => ({ ...chart, ...kind, id: `chart-${index + 1}`, code: `G0${5 + index}`, title: `Structure ${index + 1}` })),
      { ...chart, id: 'weekly-weight', code: 'G11', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks', title: 'Weekly weight' },
    ]
    binding.snapshot.layout = {
      top_filter_ids: ['audience'],
      stack_on_narrow_screens: true,
      sections: [
        { id: 'structure', chart_ids: ['chart-1', 'chart-2'], filter_ids: ['profile'] },
        { id: 'weekly-weight', chart_ids: ['weekly-weight'], filter_ids: [] },
      ],
    }
    post.mockImplementation((_url, request) => {
      const data = makeV2Response(request, dashboard)
      const groups = [
        { kind: 'brand' as const, id: 'brand:long-a', value: 'long-a', label: 'Синтетический длинный бренд один с наименованием' },
        { kind: 'brand' as const, id: 'brand:long-b', value: 'long-b', label: 'Синтетический длинный бренд два с наименованием' },
      ]
      data.charts = data.charts.map((chartResult) => {
        const year = chartResult.scope.profile_year
        const durationSegment = options.perYearRows && year === 2025 ? '10' : options.perYearRows ? '20' : '10'
        const adSegment = options.perYearRows && year === 2025 ? 'A' : options.perYearRows ? 'B' : 'A'
        const segment = chartResult.chart_id === 'chart-1' ? durationSegment : adSegment
        return {
          ...chartResult,
          ...(chartResult.chart_id === 'weekly-weight' ? {} : { groups }),
          ...(chartResult.chart_id === 'weekly-weight' ? {} : { segment_order: [segment] }),
          rows: chartResult.chart_id === 'weekly-weight'
            ? chartResult.rows
            : groups.map((group) => ({
              key: { group: group.id, segment },
              values: { value: { value: 100, reason: null }, share: { value: 1, reason: null } },
            })),
          ...(chartResult.chart_id === 'chart-1'
            ? {
              annotations: groups.map((group) => ({
                key: group.id, kind: 'duration_average', dimensions: { group: group.id },
                value: { value: 20, reason: null },
              })),
            }
            : {}),
          // The wide single-column scatter must really draw: it is the section whose
          // grid used to become every pair's width.
          ...(chartResult.chart_id === 'weekly-weight'
            ? {
              profile_scatter: {
                year: year ?? 2026, x_center: { value: 7.5, reason: null }, y_center: { value: 100, reason: null },
                points: groups.map((group, index) => ({
                  group, observed_weeks: 1 + index, total_rating: 100 + index * 30, aww: 20 + index,
                })),
              },
            }
            : {}),
        }
      })
      return Promise.resolve({ data })
    })
    const view = renderView(dashboard)
    unmountView = () => view.unmount()
    await waitFor(() => expect(within(screen.getByTestId('managed-chart-card-chart-2')).getByTestId('plotly-values')).toBeInTheDocument())
    await waitFor(() => expect(within(screen.getByTestId('managed-chart-card-weekly-weight')).getByTestId('plotly-values')).toBeInTheDocument())
    return binding
  }

  it('resolves the pair from its own members, not from the final wide scatter', async () => {
    await renderStructurePair()
    // SSR/first paint: nothing measured yet, the declared default applies.
    expect(observers.length).toBeGreaterThanOrEqual(3)
    // The paired members share the real 1366 content width; the final scatter is
    // much wider. Handing that wide width to the pair is the defect this pins.
    report(['chart-1', 'chart-2'], 627)
    report(['weekly-weight'], 1334)
    const at1366 = bands()
    // Both members reserve ONE shared top band, whatever their own widths are.
    expect(at1366.duration.t).toBe(at1366.share.t)
    expect(at1366.duration.l).toBe(at1366.share.l)
    // The G05 member keeps its Av rail band; the share member keeps the narrow one.
    expect(at1366.duration.r).toBe(96)
    expect(at1366.share.r).toBe(20)
    // Every group name survives the wrap.
    expect(layoutOf('chart-2').yaxis?.ticktext).toHaveLength(2)

    // Narrow both members: the shared gutter shrinks because the section measures
    // 320 now, and the frames follow their own members only.
    report(['chart-1', 'chart-2'], 320)
    const narrowed = bands()
    expect((narrowed.share.l ?? 0)).toBeLessThan(at1366.share.l ?? 0)
    expect(narrowed.duration.l).toBe(narrowed.share.l)
    expect(narrowed.duration.t).toBe(narrowed.share.t)

    // Returning to 1366 restores the earlier geometry exactly: no stale width and
    // no accumulated state (resize return).
    report(['chart-1', 'chart-2'], 1366)
    report(['chart-1', 'chart-2'], 627)
    expect(bands()).toEqual(at1366)
    // The final wide scatter is single-member, so it is never a pair and receives
    // no shared frame: its own geometry is the unpaired one, whatever it measured.
    const scatterLayout = JSON.parse(within(screen.getByTestId('managed-chart-card-weekly-weight'))
      .getByTestId('plotly-values').dataset.layout ?? 'null') as { margin?: { t?: number } }
    expect(scatterLayout.margin?.t).not.toBe(at1366.duration.t)
  }, 30_000)

  it('builds paired figure segments from the presented structure year projection', async () => {
    await renderStructurePair({ perYearRows: true })
    const traceNames = (cardId: string) => JSON.parse(
      within(screen.getByTestId(`managed-chart-card-${cardId}`)).getByTestId('plotly-values')
        .dataset.traceNames ?? '[]',
    ) as string[]
    expect(traceNames('chart-1')).toEqual(['20 s'])
    expect(traceNames('chart-2')).toEqual(['B'])

    const user = userEvent.setup()
    const yearControl = screen.getByRole('group', { name: 'Profile year' })
    await user.click(within(yearControl).getByRole('button', { name: '2025' }))
    await waitFor(() => expect(traceNames('chart-1')).toEqual(['10 s']))
    expect(traceNames('chart-2')).toEqual(['A'])
  }, 30_000)

  it('stops reporting once the measured width no longer changes', async () => {
    const binding = await renderStructurePair()
    expect(binding.snapshot.layout.sections).toHaveLength(2)
    report(['chart-1', 'chart-2'], 627)
    const settled = bands()
    // An unchanged measurement is deduplicated by the renderer itself: the same
    // rounded width never re-enters the view, so the layout does not churn.
    const before = observers.map((entry) => entry.targets.length)
    report(['chart-1', 'chart-2'], 627)
    report(['chart-1', 'chart-2'], 626.6)
    expect(bands()).toEqual(settled)
    expect(observers.map((entry) => entry.targets.length)).toEqual(before)
  }, 30_000)

  it('drops every observer on unmount and never reports a zero width', async () => {
    await renderStructurePair()
    report(['chart-1', 'chart-2'], 627)
    const settled = bands()
    // A collapsing host reports zero: it must never become a width.
    report(['chart-1', 'chart-2'], 0)
    expect(bands()).toEqual(settled)
    unmountView?.()
    expect(observers.every((entry) => entry.targets.length === 0)).toBe(true)
  }, 30_000)

  it('re-plots each paired member exactly once when its measured width changes', async () => {
    await renderStructurePair()
    report(['chart-1', 'chart-2'], 627)
    await waitFor(() => expect(bands().duration.l).toBeGreaterThan(0))
    const settled = plotRenders.count

    // One new measurement for the pair: both members re-derive their frame and
    // each re-plots once - a measured width is a legitimate chart input (369).
    report(['chart-1', 'chart-2'], 320)
    await waitFor(() => expect(plotRenders.count).toBeGreaterThan(settled))
    expect(plotRenders.count).toBe(settled + 2)

    // An unchanged measurement re-plots nothing.
    const reflowed = plotRenders.count
    report(['chart-1', 'chart-2'], 320)
    expect(plotRenders.count).toBe(reflowed)
  }, 30_000)
})

/**
 * Task 156 recheck: the compact category/entity control must show the friendly
 * label of an accepted selection even after a server search removes that option
 * from the current page. The label comes from the view's own accepted-option
 * retention across the controller/view boundary — no manual `selectedLabels`.
 */
const retainedCategoryLabels: Record<string, string> = {
  'category-a': 'Friendly category A',
  'category-b': 'Friendly category B',
}

/** Category candidates the search narrows, keyed by their friendly labels. */
const retainedCategoryCandidates = ['Friendly category A', 'Friendly category B']

/** The value id a friendly category label stands for. */
function categoryIdOf(label: string): string {
  return Object.entries(retainedCategoryLabels).find(([, friendly]) => friendly === label)?.[0] ?? label
}

/**
 * A V2 response whose category page honours the server search and labels the
 * selected ids from the retained map, the way an accepted option page does.
 */
function retainedCategoryResponse(
  dashboard: DashboardDetail,
  request: DashboardPackageQueryRequest,
): DashboardPackageQueryResponse {
  const response = makeV2Response(request, dashboard)
  const selected = request.entity_scope?.category_ids ?? []
  const search = request.options?.find((option) => option.control_id === 'category')?.search ?? null
  const eligible = retainedCategoryCandidates.filter((label) => search == null || label.includes(search))
  for (const page of response.options) {
    if (page.control_id !== 'category') continue
    page.values = eligible.map((label) => ({ value: categoryIdOf(label), label }))
    page.total_count = eligible.length
    page.validity = { control_id: 'category', valid: [...selected], invalid: [] }
  }
  return response
}

describe('ManagedDashboardView compact selection labels (task 156 recheck)', () => {
  /** The dashboard whose accepted category page answers every mock call. */
  let currentDashboard: DashboardDetail

  /**
   * The category is a data-backed (row option) control, so a selected value with
   * no page label keeps its own text by source contract. This mirrors the export
   * snapshot's label rule, which the compact control shares.
   */
  function categoryDashboard(initial: string[] = []): DashboardDetail {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters = dashboard.config.package_binding!.snapshot.filters
      .map((filter) => filter.id === 'category'
        ? { ...filter, binding: 'row', field: 'category', default_policy: 'all', default: initial }
        : filter)
    return dashboard
  }

  async function renderCategory(dashboard: DashboardDetail) {
    const view = renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()
    return view
  }

  /** Type `text` into the open category search and wait for the accepted reply. */
  async function searchCategory(text: string) {
    const user = userEvent.setup()
    if (!screen.queryByRole('listbox', { name: 'Category' })) {
      await user.click(screen.getByRole('combobox', { name: 'Category' }))
    }
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    const field = within(listbox).getByRole('textbox', { name: 'Category search' })
    await user.clear(field)
    await user.type(field, text)
    // `user.type` sends one keystroke at a time, so the accepted request carries
    // an intermediate prefix; the settled search is the typed text itself.
    await waitFor(() => expect(post.mock.calls.at(-1)![1].options
      ?.find((option) => option.control_id === 'category')?.search).toContain(text))
    await act(async () => { await Promise.resolve() })
    return listbox
  }

  beforeEach(() => {
    post.mockImplementation((_url, request) => Promise.resolve({ data: retainedCategoryResponse(currentDashboard, request) }))
  })

  it('keeps the accepted friendly label after a search removes the selected option from the page', async () => {
    const user = userEvent.setup()
    currentDashboard = categoryDashboard()
    await renderCategory(currentDashboard)
    // Select "Friendly category A" through the real closed control.
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const first = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(first).getByRole('option', { name: 'Friendly category A' }))
    await waitFor(() => expect(post.mock.calls.at(-1)![1].entity_scope?.category_ids).toEqual(['category-a']))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Friendly category A')

    // Search for B, which drops A from the current page entirely.
    const searched = await searchCategory('B')
    // The page no longer offers A, but the panel re-merges the still-selected
    // value by its accepted friendly label — never its raw id.
    const retained = within(searched).getByRole('option', { name: 'Friendly category A' })
    expect(retained).toHaveAttribute('aria-selected', 'true')
    expect(retained.textContent).not.toContain('category-a')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())

    // The closed control still shows A by its friendly label, never its raw id.
    const closed = screen.getByRole('combobox', { name: 'Category' })
    expect(closed).toHaveTextContent('Friendly category A')
    expect(closed.textContent).not.toContain('category-a')
  })

  it('keeps one shrunk label and one value line in the real empty and selected states', async () => {
    const user = userEvent.setup()
    currentDashboard = categoryDashboard()
    await renderCategory(currentDashboard)
    const empty = screen.getByRole('combobox', { name: 'Category' })
    const emptyLabel = document.querySelector(String.raw`label#managed-multiselect-category`)
    expect(emptyLabel).not.toBeNull()
    expect(emptyLabel!.className).toContain('MuiInputLabel-shrink')
    // The empty state keeps its unselected hint, never a raw id.
    expect(empty).toHaveTextContent('All')
    expect(empty).not.toHaveTextContent('category-a')

    await user.click(empty)
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(listbox).getByRole('option', { name: 'Friendly category A' }))
    await waitFor(() => expect(post.mock.calls.at(-1)![1].entity_scope?.category_ids).toEqual(['category-a']))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    const selectedLabel = document.querySelector(String.raw`label#managed-multiselect-category`)
    expect(selectedLabel!.className).toContain('MuiInputLabel-shrink')
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Friendly category A')
  })

  it('closes on Escape from the category search and returns focus to the field', async () => {
    const user = userEvent.setup()
    currentDashboard = categoryDashboard()
    await renderCategory(currentDashboard)
    const field = screen.getByRole('combobox', { name: 'Category' })
    const listbox = await searchCategory('B')
    const search = within(listbox).getByRole('textbox', { name: 'Category search' })
    search.focus()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    expect(document.activeElement).toBe(field)
  })

  it('retains labels for off-page selections without ever showing a raw id', async () => {
    const user = userEvent.setup()
    currentDashboard = categoryDashboard(['category-a'])
    await renderCategory(currentDashboard)
    const closed = screen.getByRole('combobox', { name: 'Category' })
    // A restored selection the accepted page labels still shows its friendly label.
    expect(closed).toHaveTextContent('Friendly category A')
    expect(closed.textContent).not.toContain('category-a')

    // A search that excludes A keeps the friendly label from the accepted page.
    await searchCategory('B')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    const afterSearch = screen.getByRole('combobox', { name: 'Category' })
    expect(afterSearch).toHaveTextContent('Friendly category A')
    expect(afterSearch.textContent).not.toContain('category-a')

    // A search that matches nothing leaves no label to resolve and no raw id to leak.
    await searchCategory('Z')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    const unresolved = screen.getByRole('combobox', { name: 'Category' })
    expect(unresolved.textContent).not.toContain('category-a')
    expect(unresolved).toHaveTextContent('Friendly category A')
  })

  it('shows the row value itself when it is eligible but no page labels it, and never promotes a parameter id', async () => {
    // Task 156 (revision 7dd97ca0): a row option control's eligible value is its
    // own label, exactly as the export resolves it; a parameter control's id is
    // never promoted, even when `validity.valid` names it.
    const dashboard = categoryDashboard(['category-a'])
    const binding = dashboard.config.package_binding!
    binding.snapshot.filters = binding.snapshot.filters.map((filter) => (
      filter.id === 'entities' ? { ...filter, binding: 'parameter', field: null, parameter: 'entity_ids' } : filter
    ))
    post.mockImplementation((_url, request) => {
      const response = retainedCategoryResponse(dashboard, request)
      for (const page of response.options) {
        // The category page carries only B, but the accepted relation still
        // proves A eligible; the entity page proves an opaque parameter id.
        if (page.control_id === 'category') page.values = [{ value: 'category-b', label: 'Friendly category B' }]
        if (page.control_id === 'entities') {
          page.values = []
          page.validity = { control_id: 'entities', valid: ['opaque-entity'], invalid: [] }
        }
      }
      return Promise.resolve({ data: response })
    })
    currentDashboard = dashboard
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()
    const category = screen.getByRole('combobox', { name: 'Category' })
    expect(category).not.toHaveTextContent('Unresolved selection')
    expect(category).toHaveTextContent('category-a')
    // The opaque parameter id never becomes a label, whichever slot it renders in.
    const entities = screen.getByRole('combobox', { name: 'Entity type' })
    expect(entities.textContent).not.toContain('opaque-entity')
    expect(entities).not.toHaveTextContent('Unresolved selection')
  })

  it('keeps the analytical query count unchanged while labels resolve across a search', async () => {
    const user = userEvent.setup()
    currentDashboard = categoryDashboard()
    await renderCategory(currentDashboard)
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(listbox).getByRole('option', { name: 'Friendly category A' }))
    await waitFor(() => expect(post.mock.calls.at(-1)![1].entity_scope?.category_ids).toEqual(['category-a']))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    // One chart request pair per committed selection change, no extra reads for
    // the label resolution itself.
    // Analytical (chart/scope) reads are the ones carrying a `scope`; option
    // searches do not. Count them before and after a search that drops the
    // selected option from the page.
    const analyticalReads = () => post.mock.calls.filter(([, request]) => 'scope' in request).length
    const beforeSearch = analyticalReads()

    await searchCategory('B')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Friendly category A')
    // Resolving the label across the search issues no additional analytical read.
    expect(analyticalReads()).toBe(beforeSearch)
    // The committed selection itself is untouched by presentation.
    expect(post.mock.calls.at(-1)![1].entity_scope?.category_ids).toEqual(['category-a'])
  })
})

/**
 * Task 183: a selection change replaces the query key in the same commit, so
 * until the replacement read is accepted the accepted pages are gone. The view
 * must capture the newly selected value's page-supplied label *before* that key
 * change instead of relying on a later accepted response. These cases drive the
 * real host, controller and query client; no `selectedLabels` prop is injected.
 */
describe('ManagedDashboardView retained selection labels across a chart read failure (task 183)', () => {
  /** Answer every request from `dashboard`'s accepted generation. */
  function acceptAll(dashboard: DashboardDetail) {
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
  }

  /** Every recorded chart request body for one audience value. */
  function scopedBodies(audience: string): DashboardPackageQueryRequest[] {
    return post.mock.calls.map(([, request]) => request)
      .filter((request) => request.audience === audience && (request.chart_ids?.length ?? 0) > 0)
  }

  /** Wait for the accepted market chart. A V2 card hides the V1 "Ready" chip. */
  async function expectV2Chart() {
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    expect(screen.getAllByTestId('plotly-values').length).toBeGreaterThan(0)
  }

  it('keeps the retained charts and names their applied selection when the replacement read fails', async () => {
    const dashboard = makeV2Dashboard()
    // The chart scopes fail; the option store for the same draft still answers,
    // so the label is the only thing under test here.
    post.mockImplementation((_url, request) => request.audience === 'Adults 25+' && (request.chart_ids?.length ?? 0) > 0
      ? Promise.reject(apiError(503, ErrorCode.INTERNAL_ERROR))
      : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await expectV2Chart()

    await choose('Audience', 'Adults 25+')
    await applyFilters()
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()

    // The Select text is the discriminating proof: the accepted page that named
    // "Adults 25+" was replaced by the new draft context, so without the
    // pre-change capture MUI finds no matching MenuItem and renders it blank.
    // The caption is also discriminating now: it names the retained applied
    // selection (Adults 18+), never the draft whose read failed.
    expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Adults 25+')
    expect(screen.getByText(/All categories · Rating · Adults 18\+/)).toBeInTheDocument()
    // Retention invariant: the accepted charts stay until their replacement is
    // accepted, so a failed Apply never empties the dashboard.
    expect(screen.getAllByTestId('plotly-values')).toHaveLength(2)
    // The failure is attributable to this Apply and offers its own recovery.
    expect(screen.getByText(MANAGED_APPLY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()

    // Both scoped reads carry the exact selected value.
    const bodies = scopedBodies('Adults 25+')
    expect(bodies.some((request) => request.chart_ids?.includes('annual'))).toBe(true)
    expect(bodies.some((request) => request.chart_ids?.includes('channels'))).toBe(true)
  })

  it('keeps the retained charts while the replacement read is in flight and names the pending selection', async () => {
    const dashboard = makeV2Dashboard()
    const heldMarket = hold<{ data: DashboardPackageQueryResponse }>()
    const heldStructure = hold<{ data: DashboardPackageQueryResponse }>()
    let marketRequest: DashboardPackageQueryRequest | undefined
    let structureRequest: DashboardPackageQueryRequest | undefined
    post.mockImplementation((_url, request) => {
      if (request.audience === 'Adults 25+' && (request.chart_ids?.length ?? 0) > 0) {
        if (request.chart_ids?.includes('annual')) {
          marketRequest = request
          return heldMarket.promise
        }
        structureRequest = request
        return heldStructure.promise
      }
      return Promise.resolve({ data: makeV2Response(request, dashboard) })
    })
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await expectV2Chart()

    await choose('Audience', 'Adults 25+')
    await applyFilters()
    expect(await screen.findByText(MANAGED_LOADING_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Adults 25+')
    // The retained charts stay, and the caption names their own applied
    // selection while the indicator names the selection being produced.
    expect(screen.getAllByTestId('plotly-values')).toHaveLength(2)
    expect(screen.getByText(/All categories · Rating · Adults 18\+/)).toBeInTheDocument()
    expect(screen.getByTestId('managed-charts-updating')).toHaveTextContent('Adults 25+')
    // A chart fetch is not a validity check: the Apply row must not claim one.
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()

    // Same-scope reads are admitted one at a time, so the structure read is
    // dispatched only after the held market read has settled.
    await act(async () => {
      heldMarket.resolve({ data: makeV2Response(marketRequest!, dashboard) })
      await heldMarket.promise
    })
    await waitFor(() => expect(structureRequest).toBeDefined())
    await act(async () => {
      heldStructure.resolve({ data: makeV2Response(structureRequest!, dashboard) })
      await heldStructure.promise
    })
    await expectV2Chart()
    expect(screen.getByText(/All categories · Rating · Adults 25\+/)).toBeInTheDocument()
    expect(screen.queryByTestId('managed-charts-updating')).not.toBeInTheDocument()
  })

  it('recovers a failed two-scope Apply through one Retry action', async () => {
    const dashboard = makeV2Dashboard()
    let failing = true
    post.mockImplementation((_url, request) => failing && request.audience === 'Adults 25+' && (request.chart_ids?.length ?? 0) > 0
      ? Promise.reject(apiError(503, ErrorCode.INTERNAL_ERROR))
      : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await expectV2Chart()
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Adults 25+')
    expect(screen.getAllByTestId('plotly-values')).toHaveLength(2)
    const failed = scopedBodies('Adults 25+').map((request) => request.chart_ids)
    expect(failed).toEqual([['annual'], ['channels']])

    // One retry re-runs exactly the scope set that failed (both scopes here)
    // and the accepted replacement ends the retained window.
    failing = false
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(scopedBodies('Adults 25+')).toHaveLength(4))
    await expectV2Chart()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Adults 25+')
    expect(screen.getByText(/All categories · Rating · Adults 25\+/)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_QUERY_FAILED_MESSAGE)).not.toBeInTheDocument()
    expect(scopedBodies('Adults 25+').map((request) => request.chart_ids)).toEqual([
      ['annual'], ['channels'], ['annual'], ['channels'],
    ])
  })

  it('leaves an unknown value unresolved and never promotes an opaque parameter id', async () => {
    const dashboard = makeV2Dashboard()
    const authority = getAuthenticatedSessionAuthority()
    sessionStorage.setItem(managedV2SelectionsStorageKey('actor-1', dashboard.id), JSON.stringify({
      version: MANAGED_V2_SAVED_CONTROL_VERSION,
      actorId: 'actor-1',
      sessionRevision: authority.revision,
      dashboardId: dashboard.id,
      fingerprint: 'fp-abc',
      resetEpoch: 2,
      selections: { audience: 'Adults 18+', category: ['missing-category'], entities: ['opaque-entity'] },
    }))
    post.mockImplementation((_url, request) => {
      const response = makeV2Response(request, dashboard)
      for (const page of response.options) {
        // The accepted pages name neither value and report nothing about them,
        // so no accepted label (and no row-option proof) exists for either.
        if (page.control_id === 'category' || page.control_id === 'entities') {
          page.values = []
          page.validity = { control_id: page.control_id, valid: [], invalid: [] }
        }
      }
      return Promise.resolve({ data: response })
    })
    renderView(dashboard)
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()

    const category = screen.getByRole('combobox', { name: 'Category' })
    expect(category).toHaveTextContent('Unresolved selection')
    expect(category.textContent).not.toContain('missing-category')
    const entities = screen.getByRole('combobox', { name: 'Entities' })
    expect(entities).toHaveTextContent('Unresolved selection')
    expect(entities.textContent).not.toContain('opaque-entity')
  })

  it('keeps the captured label across a re-render with no authority, dashboard or generation change', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => request.audience === 'Adults 25+' && (request.chart_ids?.length ?? 0) > 0
      ? Promise.reject(apiError(503, ErrorCode.INTERNAL_ERROR))
      : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const view = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await expectV2Chart()
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()

    // Unconditional: no authority, dashboard or generation transition happens
    // here, so the labelScope string is unchanged. The label survives the
    // retention effect's own prune pass without any scope transition.
    view.rerenderDashboard(makeV2Dashboard())
    expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Adults 25+')
    expect(screen.getByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
  })

  it('cannot leak a retained label into another dashboard scope', async () => {
    const first = makeV2Dashboard()
    acceptAll(first)
    const view = renderView(first)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await expectV2Chart()
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    await waitFor(() => expect(scopedBodies('Adults 25+').map((request) => request.chart_ids))
      .toEqual(expect.arrayContaining([['annual'], ['channels']])))

    // The second dashboard restores the same audience value but its accepted
    // pages name neither the value nor any eligible row value, so only a leaked
    // label could render it.
    const second = { ...makeV2Dashboard(), id: 'managed-2' }
    sessionStorage.setItem(managedV2SelectionsStorageKey('actor-1', second.id), JSON.stringify({
      version: MANAGED_V2_SAVED_CONTROL_VERSION,
      actorId: 'actor-1',
      sessionRevision: view.authority.sessionRevision,
      dashboardId: second.id,
      fingerprint: 'fp-abc',
      resetEpoch: 2,
      selections: { audience: 'Adults 25+' },
    }))
    post.mockImplementation((_url, request) => {
      const response = makeV2Response(request, second)
      for (const page of response.options) {
        if (page.control_id === 'audience') {
          page.values = []
          page.validity = null
        }
      }
      return Promise.resolve({ data: response })
    })
    view.rerenderDashboard(second)
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ audience: 'Adults 25+' }))

    // The previous dashboard's retained map is scoped, so the value stays
    // unresolved here instead of borrowing the old scope's label.
    expect(screen.getByRole('combobox', { name: 'Audience' })).not.toHaveTextContent('Adults 25+')
  })
})

/**
 * Task 182: the shared managed-read boundary admits one read per actor, session
 * revision and dashboard, so market, structure and option reads of one
 * dashboard cannot compete for the same server budget. These cases drive the
 * real composed host across that boundary; the HTTP seam and Plotly stay mocked
 * exactly as in the rest of this file.
 */
describe('ManagedDashboardView managed read admission (task 182)', () => {
  /** One label per managed read the host issues. */
  function readLabel(request: DashboardPackageQueryRequest): string {
    if (request.chart_ids?.includes('annual')) return 'market'
    if (request.chart_ids?.includes('channels')) return 'structure'
    if (request.chart_ids?.length) return 'chart'
    // A paged or searched control read, or any options-only read with an audience.
    if (request.options?.some((option) => option.search != null || option.offset > 0)) return 'options'
    return request.audience ? 'options' : 'discovery'
  }

  /**
   * Install a POST mock that records dispatch/settlement order and the peak
   * number of concurrently outstanding managed reads.
   */
  function trackPosts(respond: (
    request: DashboardPackageQueryRequest, url: string, config: { signal?: AbortSignal },
  ) => Promise<{ data: DashboardPackageQueryResponse }>) {
    const state = { active: 0, peak: 0, events: [] as string[], dispatched: [] as DashboardPackageQueryRequest[] }
    post.mockImplementation((url, request, config) => {
      const label = readLabel(request)
      state.dispatched.push(request)
      state.active += 1
      state.peak = Math.max(state.peak, state.active)
      state.events.push(`dispatch:${label}`)
      return respond(request, url, config).finally(() => {
        state.active -= 1
        state.events.push(`settle:${label}`)
      })
    })
    return state
  }

  /** A deferred reply that also settles when the caller's signal aborts, like the real transport. */
  function abortable(
    held: { readonly promise: Promise<{ data: DashboardPackageQueryResponse }> },
    config: { signal?: AbortSignal },
  ): Promise<{ data: DashboardPackageQueryResponse }> {
    return new Promise((resolve, reject) => {
      config.signal?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'CanceledError' })))
      void held.promise.then(resolve, reject)
    })
  }

  it('keeps market, structure and option reads of one scope to a single active managed POST', async () => {
    const dashboard = makeV2Dashboard()
    const heldPage = hold<{ data: DashboardPackageQueryResponse }>()
    const heldMarket = hold<{ data: DashboardPackageQueryResponse }>()
    const state = trackPosts((request, _url, config) => {
      if (request.options?.some((option) => option.search != null)) return abortable(heldPage, config)
      if (readLabel(request) === 'market') return abortable(heldMarket, config)
      return Promise.resolve({ data: makeV2Response(request, dashboard) })
    })

    // Discovery is accepted first, so the option surface can issue its own read.
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    const user = userEvent.setup()
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const surface = await screen.findByRole('listbox', { name: 'Entities' })
    await user.type(within(surface).getByRole('textbox', { name: 'Entities search' }), '%')
    await waitFor(() => expect(state.dispatched.filter((request) => request.options?.some((option) => option.search != null))).toHaveLength(1))
    // Close the surface so the page-level controls are addressable again; the
    // page read itself stays outstanding.
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Entities' })).not.toBeInTheDocument())

    // The option read owns the scope; the choice only edits the draft. Applying
    // it aborts the in-flight search, whose settlement admits the market read.
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(state.dispatched.some((request) => readLabel(request) === 'market')).toBe(true))
    const marketBody = state.dispatched.find((request) => readLabel(request) === 'market')!
    expect(marketBody.audience).toBe('Adults 18+')
    // The structure read is admitted only after the market read settles.
    expect(state.dispatched.filter((request) => readLabel(request) === 'structure')).toHaveLength(0)
    expect(state.peak).toBe(1)

    await act(async () => { heldMarket.resolve({ data: makeV2Response(marketBody, dashboard) }); await heldMarket.promise })
    await waitFor(() => expect(state.dispatched.filter((request) => readLabel(request) === 'structure')).toHaveLength(1))

    // Peak concurrency across option, market and structure reads is one, and each
    // read settles before the next one is dispatched.
    expect(state.peak).toBe(1)
    expect(state.active).toBe(0)
    expect(state.events.filter((event) => /:(market|structure)$/.test(event))).toEqual([
      'dispatch:market', 'settle:market', 'dispatch:structure', 'settle:structure',
    ])

    // Both chart groups complete from their own unchanged bodies and generation.
    const structureBody = state.dispatched.find((request) => readLabel(request) === 'structure')!
    expect(marketBody).toMatchObject({
      chart_ids: ['annual'], audience: 'Adults 18+',
      entity_scope: { dimension_mode: 'brand', category_ids: [], entity_ids: [] },
    })
    expect(structureBody).toMatchObject({
      chart_ids: ['channels'], audience: 'Adults 18+',
      entity_scope: { dimension_mode: 'brand', category_ids: [], entity_ids: [] },
    })
    expect(structureBody.expected_generation).toEqual(marketBody.expected_generation)
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    expect(await screen.findByTestId('managed-chart-card-channels')).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_QUERY_FAILED_MESSAGE)).not.toBeInTheDocument()
    expect(screen.queryByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).not.toBeInTheDocument()
  })

  it('never blocks a read of another dashboard scope', async () => {
    const first = makeV2Dashboard()
    first.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const second = { ...makeV2Dashboard(), id: 'managed-2' }
    second.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const heldFirst = hold<{ data: DashboardPackageQueryResponse }>()
    const state = trackPosts((request, url) => {
      if (url.includes('/dashboards/managed-1/') && readLabel(request) === 'market') return heldFirst.promise
      return Promise.resolve({ data: makeV2Response(request, url.includes('/dashboards/managed-2/') ? second : first) })
    })

    renderView(first)
    await waitFor(() => expect(state.dispatched.filter((request) => readLabel(request) === 'market')).toHaveLength(1))
    // The held read owns the managed-1 scope only; managed-2 is independent.
    renderView(second)
    await waitFor(() => expect(state.dispatched.filter((request) => readLabel(request) === 'market')).toHaveLength(2))
    expect(state.peak).toBe(2)

    await act(async () => {
      heldFirst.resolve({ data: makeV2Response(state.dispatched[0], first) })
      await heldFirst.promise
    })
    await waitFor(() => expect(state.active).toBe(0))
  })

  it('releases a scope whose held read settles after unmount, so the next read is admitted', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    let aborted = 0
    post.mockImplementation((_url, request, config) => {
      if (readLabel(request) !== 'market') return Promise.resolve({ data: makeV2Response(request, dashboard) })
      return new Promise((resolve, reject) => {
        config.signal?.addEventListener('abort', () => {
          aborted += 1
          reject(Object.assign(new Error('aborted'), { name: 'CanceledError' }))
        })
        void held.promise.then(resolve, reject)
      })
    })

    const first = renderView(dashboard)
    await waitFor(() => expect(post.mock.calls.some(([, request]) => readLabel(request) === 'market')).toBe(true))
    first.unmount()
    // An abort alone does not release the lease: the settled transport rejection does.
    await waitFor(() => expect(aborted).toBe(1))

    // No permanent dispose flag exists, so a fresh mount of the same scope is
    // admitted instead of waiting forever behind the cancelled read.
    const replacement = makeV2Dashboard()
    replacement.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, replacement) }))
    post.mockClear()
    renderView(replacement)
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    expect(await screen.findByTestId('managed-chart-card-channels')).toBeInTheDocument()
  })

  /**
   * The queued half of cancellation: a read that has not started its POST yet is
   * removed from the admission queue when its own signal aborts, so it never
   * reaches HTTP and never disturbs the read that holds the lease.
   */
  it('never dispatches a queued option search that becomes obsolete, and admits the current one', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const heldStructure = hold<{ data: DashboardPackageQueryResponse }>()
    let structureSignal: AbortSignal | undefined
    let structureBody: DashboardPackageQueryRequest | undefined
    const isSearch = (request: DashboardPackageQueryRequest) =>
      request.options?.some((option) => option.search != null) ?? false
    const state = trackPosts((request, _url, config) => {
      if (readLabel(request) === 'structure' &&
          request.entity_scope?.category_ids?.includes('Retail')) {
        structureSignal = config.signal
        structureBody = request
        return heldStructure.promise
      }
      return Promise.resolve({ data: makeV2Response(request, dashboard) })
    })
    const flushMicrotasks = async () => {
      for (let index = 0; index < 8; index += 1) await Promise.resolve()
    }
    const user = userEvent.setup()
    renderView(dashboard)
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    expect(await screen.findByTestId('managed-chart-card-channels')).toBeInTheDocument()
    const marketReadsBefore = state.dispatched.filter((request) => readLabel(request) === 'market').length

    // Applying a main-filter change re-reads both scopes; the structure read is
    // held and owns the lease while the market group settles.
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const categorySurface = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(categorySurface).getByRole('option', { name: 'Retail' }))
    await user.keyboard('{Escape}')
    await applyFilters()
    await waitFor(() => expect(structureBody).toBeDefined())
    expect(state.dispatched.filter((request) => readLabel(request) === 'market')).toHaveLength(marketReadsBefore + 1)
    expect(state.active).toBe(1)

    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const surface = await screen.findByRole('listbox', { name: 'Entities' })
    const search = within(surface).getByRole('textbox', { name: 'Entities search' })
    search.focus()
    await user.keyboard('z')
    await act(async () => { await flushMicrotasks() })
    // The search is admitted behind the held structure read: queued, not sent.
    expect(state.dispatched.filter(isSearch)).toHaveLength(0)
    expect(state.active).toBe(1)

    // A newer keystroke replaces the queued search, aborting it while it waits.
    await user.keyboard('z')
    await act(async () => { await flushMicrotasks() })
    expect(state.dispatched.filter(isSearch)).toHaveLength(0)
    expect(state.active).toBe(1)
    // The active structure read and its lease are undisturbed by that abort.
    expect(structureSignal?.aborted).toBe(false)

    await act(async () => {
      heldStructure.resolve({ data: makeV2Response(structureBody!, dashboard) })
      await heldStructure.promise
    })

    // The obsolete search never reached HTTP; the current one dispatched after
    // the lease was released and completed normally.
    await waitFor(() => expect(state.dispatched.filter(isSearch)).toHaveLength(1))
    expect(state.dispatched.find(isSearch)!.options)
      .toEqual([{ control_id: 'entities', offset: 0, limit: 100, search: 'zz' }])
    expect(state.dispatched.some((request) =>
      request.options?.some((option) => option.search === 'z'))).toBe(false)
    await waitFor(() => expect(state.active).toBe(0))
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    // Exactly one structure read for the applied selection and exactly one
    // admitted search: nothing else was re-read by the obsolete keystroke.
    expect(state.dispatched.filter((request) => readLabel(request) === 'structure')).toHaveLength(2)
    expect(state.dispatched.filter((request) => readLabel(request) === 'market')).toHaveLength(marketReadsBefore + 1)
    const chartRequests = state.dispatched.filter((request) => (request.chart_ids?.length ?? 0) > 0)
    expect(chartRequests.every((request) => request.profile_year == null)).toBe(true)
    expect(structureBody).toMatchObject({ chart_ids: ['channels'], all_profile_years: true })
    expect(structureBody!.entity_scope?.category_ids).toEqual(['Retail'])
    expect(screen.queryByText(MANAGED_QUERY_FAILED_MESSAGE)).not.toBeInTheDocument()
  })
})

/**
 * Task 182 AC-4: React Strict Mode runs mount effects twice and disposes the
 * first instance. The managed host owns no dispose flag of its own, so the reads
 * the discarded mount started must settle and leave the admission scope free
 * rather than wedging every later read of the same actor, revision and
 * dashboard.
 */
describe('ManagedDashboardView Strict Mode remount (task 182 AC-4)', () => {
  /** Render the real host under StrictMode with its own client and authority. */
  function renderStrict(dashboard: DashboardDetail) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const authority = { actorId: 'actor-1', sessionRevision: getAuthenticatedSessionAuthority().revision }
    client.setQueryData(authIdentityQueryKey(authority.sessionRevision), { id: authority.actorId })
    clients.push(client)
    const result = render(
      <StrictMode>
        <QueryClientProvider client={client}>
          <ManagedDashboardView dashboardId={dashboard.id} dashboard={dashboard} authority={authority} />
        </QueryClientProvider>
      </StrictMode>,
    )
    return { ...result, authority }
  }

  it('admits a later same-scope read after the discarded mount settled and cleaned up', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderStrict(dashboard)

    // Both mounts run before this settles: the accepted charts prove the first
    // mount's reads finished and its effect cleanup already ran.
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    expect(await screen.findByTestId('managed-chart-card-channels')).toBeInTheDocument()
    const settled = post.mock.calls.length
    expect(settled).toBeGreaterThan(0)

    // A later same-scope read still dispatches and completes: nothing latched a
    // disposed state into the scope or the host.
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    await waitFor(() => expect(post.mock.calls.length).toBeGreaterThan(settled))
    const later = post.mock.calls.slice(settled).map(([, request]) => request)
    expect(later.some((request) => request.audience === 'Adults 25+')).toBe(true)
    await waitFor(() => expect(within(screen.getByTestId('managed-chart-card-annual'))
      .getByTestId('plotly-values')).toBeInTheDocument())
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
/**
 * Task 215 AC1/AC3: the draft is what the controls edit and the applied
 * selection is the only input to a chart request or to storage. Zero
 * chart-bearing requests stand between draft edits; each chart request is
 * attributable to exactly one Apply or one accepted restore.
 */
describe('ManagedDashboardView staged filters and options-first restore', () => {
  /** A saved record for this dashboard, as an accepted Apply would have written it. */
  function seedSaved(dashboard: DashboardDetail, selections: Record<string, unknown>) {
    sessionStorage.setItem(managedV2SelectionsStorageKey('actor-1', dashboard.id), JSON.stringify({
      version: MANAGED_V2_SAVED_CONTROL_VERSION,
      actorId: 'actor-1',
      sessionRevision: getAuthenticatedSessionAuthority().revision,
      dashboardId: dashboard.id,
      fingerprint: 'fp-abc',
      resetEpoch: 2,
      selections,
    }))
  }

  /** Every chart-bearing request body, in dispatch order. */
  function chartBodies() {
    return post.mock.calls.map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) > 0)
  }

  /** Every options-only request body, in dispatch order. */
  function optionBodies() {
    return post.mock.calls.map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) === 0)
  }

  it('sends both selected category ids and the selected entity id in every scoped body on Apply', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await expectOptionStoreSettled()

    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const category = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(category).getByRole('option', { name: 'Retail' }))
    await user.click(within(category).getByRole('option', { name: 'Unverified' }))
    await user.keyboard('{Escape}')
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const entities = await screen.findByRole('listbox', { name: 'Entities' })
    await user.click(within(entities).getByRole('option', { name: 'Named' }))
    await user.keyboard('{Escape}')
    await choose('Audience', 'Adults 18+')
    // Four draft edits, zero chart-bearing requests: only option pages refreshed.
    // The zero-dispatch guarantee is asserted on a route that can actually
    // dispatch (an audience is chosen), so it fails on the pre-Apply code.
    expect(chartBodies()).toEqual([])
    expect(optionBodies().length).toBeGreaterThan(1)
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))

    expect(chartBodies().map((body) => body.chart_ids)).toEqual([['annual'], ['channels']])
    for (const body of chartBodies()) {
      expect(body.entity_scope).toEqual({
        dimension_mode: 'brand', category_ids: ['Retail', 'Unverified'], entity_ids: ['Named'],
      })
      expect(body.audience).toBe('Adults 18+')
      expect(body.options).toEqual([])
    }
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('switches the presented year from the loaded all-years payload with zero requests', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))
    const marketReads = () => chartBodies().filter((body) => body.chart_ids?.includes('annual')).length
    const structureReads = () => chartBodies().filter((body) => body.chart_ids?.includes('channels')).length
    const annualCard = screen.getByTestId('managed-chart-card-annual')
    const annualPlot = within(annualCard).getByTestId('plotly-values')
    const marketBefore = annualPlot.textContent
    const structureRenders = plotRenders.count

    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: '2025' }))
    // The chart presentation swaps after the paint boundary, without any request.
    await waitFor(() => expect(plotRenders.count).toBe(structureRenders + 1))
    expect(structureReads()).toBe(1)
    expect(marketReads()).toBe(1)
    expect(chartBodies()).toHaveLength(2)
    for (const body of chartBodies()) expect(body).not.toHaveProperty('profile_year')
    // Market charts keep their exact figure and DOM node untouched.
    expect(within(annualCard).getByTestId('plotly-values')).toBe(annualPlot)
    expect(annualPlot.textContent).toBe(marketBefore)
    // The year is no longer a discardable draft diff; only main edits are.
    expect(screen.getByRole('button', { name: 'Discard' })).toBeDisabled()
    // A main-filter Apply still needs the current option snapshot (unchanged rule).
    await expectOptionStoreSettled()
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
  })

  /**
   * A year switch with a dirty draft main scope issues no request at all and
   * still projects the loaded all-years payload accepted for the applied scope.
   */
  it('switches the presented year with a dirty draft main edit and leaves the draft untouched', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))
    const marketReads = () => chartBodies().filter((body) => body.chart_ids?.includes('annual')).length
    const structureReads = () => chartBodies().filter((body) => body.chart_ids?.includes('channels')).length
    const structureRenders = plotRenders.count

    // Edit Category = Retail in the draft only, then click a year.
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const category = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(category).getByRole('option', { name: 'Retail' }))
    await user.keyboard('{Escape}')

    await user.click(await screen.findByRole('button', { name: '2025' }))
    await waitFor(() => expect(plotRenders.count).toBe(structureRenders + 1))
    // Zero reads, and the loaded payload was accepted for the applied scope.
    expect(structureReads()).toBe(1)
    expect(marketReads()).toBe(1)
    expect(chartBodies()).toHaveLength(2)
    expect(chartBodies().every((body) => body.profile_year == null)).toBe(true)
    expect(chartBodies().every((body) => (body.entity_scope?.category_ids ?? []).length === 0)).toBe(true)
    // The dirty main edit stays pending and discardable.
    expect(screen.getByRole('button', { name: 'Discard' })).toBeEnabled()
  })

  /**
   * One Apply carries a global category in both scopes' all-years bodies and
   * the local year switch then selects from that loaded payload.
   */
  it('carries a global category and the retained year in one Apply', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await expectOptionStoreSettled()

    await choose('Audience', 'Adults 18+')
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const category = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(category).getByRole('option', { name: 'Retail' }))
    await user.keyboard('{Escape}')
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))

    // The year commits immediately from the loaded all-years payload.
    const structureRenders = plotRenders.count
    await user.click(await screen.findByRole('button', { name: '2025' }))
    await waitFor(() => expect(plotRenders.count).toBe(structureRenders + 1))

    const market = chartBodies().filter((body) => body.chart_ids?.includes('annual'))
    const structure = chartBodies().filter((body) => body.chart_ids?.includes('channels'))
    expect(chartBodies()).toHaveLength(2)
    // The market scope never carries a year flag; the structure scope asks for all years.
    expect(market[0]).not.toHaveProperty('profile_year')
    expect(market[0]).not.toHaveProperty('all_profile_years')
    expect(market[0].entity_scope?.category_ids).toEqual(['Retail'])
    expect(structure[0]).not.toHaveProperty('profile_year')
    expect(structure[0]).toMatchObject({ all_profile_years: true })
    expect(structure[0].entity_scope?.category_ids).toEqual(['Retail'])
    expect(JSON.parse(sessionStorage.getItem(managedV2SelectionsStorageKey('actor-1', dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 18+', category: ['Retail'], profile: 2025 } })
  })

  it('treats a null year deselect as no explicit year and presents the latest available year', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))
    const yearControl = screen.getByRole('group', { name: 'Profile year' })
    const year2025 = within(yearControl).getByRole('button', { name: '2025' })
    const year2026 = within(yearControl).getByRole('button', { name: '2026' })
    expect(year2026).toHaveAttribute('aria-pressed', 'true')

    const renders = plotRenders.count
    await user.click(year2025)
    await waitFor(() => expect(plotRenders.count).toBe(renders + 1))
    expect(year2025).toHaveAttribute('aria-pressed', 'true')
    const channelCard = screen.getByTestId('managed-chart-card-channels')
    expect(within(channelCard).getByTestId('plotly-values').textContent).toContain('25')

    const callbacks: Array<() => void> = []
    const scheduleSpy = vi.spyOn(managedPostPaintScheduler, 'scheduleAfterPaint').mockImplementation((callback) => {
      callbacks.push(callback)
      return () => {
        const index = callbacks.indexOf(callback)
        if (index >= 0) callbacks.splice(index, 1)
      }
    })
    try {
      const renders2025 = plotRenders.count
      await user.click(year2025)
      await waitFor(() => expect(callbacks).toHaveLength(1))
      // The null-deselect commit immediately paints the resolved latest year
      // while the chart presentation remains on the previously presented year.
      expect(year2026).toHaveAttribute('aria-pressed', 'true')
      expect(year2025).toHaveAttribute('aria-pressed', 'false')
      expect(plotRenders.count).toBe(renders2025)
      expect(within(channelCard).getByTestId('plotly-values').textContent).toContain('25')

      await act(async () => { callbacks.shift()!(); await Promise.resolve() })
      await waitFor(() => expect(plotRenders.count).toBe(renders2025 + 1))
      expect(year2026).toHaveAttribute('aria-pressed', 'true')
      expect(within(channelCard).getByTestId('plotly-values').textContent).toContain('50')
    } finally {
      scheduleSpy.mockRestore()
    }
    expect(chartBodies()).toHaveLength(2)
    expect(chartBodies().every((body) => body.profile_year == null)).toBe(true)
    expect(JSON.parse(sessionStorage.getItem(managedV2SelectionsStorageKey('actor-1', dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 18+', profile: null } })
  })

  it('presents no year and one unbounded empty structure result when no years are available', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({
      data: makeV2Response(request, dashboard, []),
    }))
    renderView(dashboard)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    const card = await screen.findByTestId('managed-chart-card-channels')
    expect(card).toHaveAttribute('data-chart-state', 'empty')
    expect(chartBodies()).toHaveLength(2)
    expect(chartBodies().find((body) => body.chart_ids?.includes('channels')))
      .toMatchObject({ chart_ids: ['channels'], all_profile_years: true })
    expect(chartBodies().every((body) => body.profile_year == null)).toBe(true)
    const yearControl = screen.getByRole('group', { name: 'Profile year' })
    expect(within(yearControl).getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'false')
    expect(within(yearControl).getByRole('button', { name: '2026' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('performs no request and writes no storage record for an unchanged Apply', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))
    const calls = post.mock.calls.length
    const key = managedV2SelectionsStorageKey('actor-1', dashboard.id)
    const record = sessionStorage.getItem(key)
    expect(record).not.toBeNull()

    await applyFilters()
    expect(post.mock.calls.length).toBe(calls)
    expect(sessionStorage.getItem(key)).toBe(record)
  })

  it('loads charts only after the options-only restore read has been accepted', async () => {
    const dashboard = makeV2Dashboard()
    seedSaved(dashboard, { audience: 'Adults 18+' })
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation((_url, request) => (request.chart_ids?.length ?? 0) === 0
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    const [optionUrl, optionBody] = post.mock.calls[0]
    // The first request is the option store for the draft, carrying no charts.
    expect(optionUrl).toBe('/dashboards/managed-1/package-query')
    expect(optionBody.chart_ids).toEqual([])
    expect(optionBody.audience).toBe('Adults 18+')
    expect(chartBodies()).toEqual([])
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    expect(screen.getByText(MANAGED_VALIDITY_PENDING_MESSAGE)).toBeInTheDocument()

    await act(async () => {
      held.resolve({ data: makeV2Response(optionBody, dashboard) })
      await held.promise
    })
    expect(await screen.findByTestId('managed-chart-card-annual')).toBeInTheDocument()
    // The chart reads follow the accepted option read, and only then.
    expect(post.mock.calls.findIndex(([, body]) => body.chart_ids?.includes('annual'))).toBeGreaterThan(0)
    expect(chartBodies().map((body) => body.chart_ids)).toEqual([['annual'], ['channels']])
  })

  it('requires an explicit choice when the saved audience is invalid', async () => {
    const dashboard = makeV2Dashboard()
    seedSaved(dashboard, { audience: 'W 99+' })
    post.mockImplementation((_url, request) => {
      const data = makeV2Response(request, dashboard)
      for (const page of data.options) {
        if (page.control_id === 'audience') page.validity = { control_id: 'audience', valid: [], invalid: ['W 99+'] }
      }
      return Promise.resolve({ data })
    })
    renderView(dashboard)
    expect(await screen.findByText(MANAGED_INVALID_AUDIENCE_MESSAGE)).toBeInTheDocument()
    await expectOptionStoreSettled()
    // No chart read is spent on an audience the data does not have.
    expect(chartBodies()).toEqual([])
    const audience = screen.getByRole('combobox', { name: 'Audience' })
    expect(audience).not.toHaveTextContent('W 99+')
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
  })

  it('requires an explicit choice when no audience was saved', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    await expectOptionStoreSettled()
    expect(chartBodies()).toEqual([])
    expect(post.mock.calls.every(([, body]) => body.audience === null)).toBe(true)
  })

  it('requires an explicit choice even when exactly one audience exists', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => {
      const data = makeV2Response(request, dashboard)
      for (const page of data.options) {
        if (page.control_id !== 'audience') continue
        page.values = [{ value: 'Adults 18+', label: 'Adults 18+' }]
        page.total_count = 1
        page.validity = { control_id: 'audience', valid: request.audience ? [request.audience] : [], invalid: [] }
      }
      return Promise.resolve({ data })
    })
    renderView(dashboard)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    await expectOptionStoreSettled()
    // A single candidate is never auto-selected, and no chart read is issued.
    expect(screen.getByRole('combobox', { name: 'Audience' })).not.toHaveTextContent('Adults 18+')
    expect(chartBodies()).toEqual([])

    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))
  })

  it('never substitutes a default audience and offers no non-data All entry', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await expectOptionStoreSettled()
    const key = managedV2SelectionsStorageKey('actor-1', dashboard.id)
    expect(sessionStorage.getItem(key)).toBeNull()

    await user.click(screen.getByRole('combobox', { name: 'Audience' }))
    const listbox = await screen.findByRole('listbox', { name: 'Audience' })
    // The fixture declares require_choice, so there is no empty "All" entry that
    // could render as the current audience.
    expect(within(listbox).queryByRole('option', { name: 'All' })).not.toBeInTheDocument()
    expect(within(listbox).getAllByRole('option').map((option) => option.textContent))
      .toEqual(['Adults 18+', 'Adults 25+'])
    await user.keyboard('{Escape}')

    expect(post.mock.calls.every(([, body]) => body.audience !== 'all 18+' && body.audience !== 'All')).toBe(true)
    expect(sessionStorage.getItem(key)).toBeNull()
  })

  it('distinguishes no published data from every other pre-chart state', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_data_state = { published_revision: null, reset_epoch: 0, status: 'compatible' }
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    expect(await screen.findByText(MANAGED_NO_PUBLISHED_DATA_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).not.toBeInTheDocument()
    expect(chartBodies()).toEqual([])
  })

  it('distinguishes a pending validity check from a missing selection', async () => {
    const dashboard = makeV2Dashboard()
    seedSaved(dashboard, { audience: 'Adults 18+' })
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation((_url, request) => (request.chart_ids?.length ?? 0) === 0
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    // The draft already carries the saved audience, so this is a validity check,
    // never the missing-selection prompt and never an options failure.
    expect(await screen.findByText(MANAGED_VALIDITY_PENDING_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).not.toBeInTheDocument()
    expect(screen.queryByText(MANAGED_OPTIONS_FAILED_MESSAGE)).not.toBeInTheDocument()
    expect(chartBodies()).toEqual([])
  })

  it('distinguishes an options request failure from no published data', async () => {
    const dashboard = makeV2Dashboard()
    post.mockRejectedValue(apiError(503, ErrorCode.INTERNAL_ERROR))
    renderView(dashboard)
    expect(await screen.findByText(MANAGED_OPTIONS_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_NO_PUBLISHED_DATA_MESSAGE)).not.toBeInTheDocument()
    expect(chartBodies()).toEqual([])
  })
})

describe('ManagedDashboardView retained result safety and recovery affordances', () => {
  /** Every chart-bearing request body, in dispatch order. */
  function chartBodies() {
    return post.mock.calls.map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) > 0)
  }

  it('retries only the structure scope after a structure read fails', async () => {
    const dashboard = makeV2Dashboard()
    let failStructure = false
    post.mockImplementation((_url, request) => failStructure &&
      request.chart_ids?.includes('channels')
      ? Promise.reject(apiError(503, ErrorCode.INTERNAL_ERROR))
      : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(screen.getAllByTestId('plotly-values')).toHaveLength(2))
    const marketReads = () => chartBodies().filter((body) => body.chart_ids?.includes('annual')).length
    const structureReads = () => chartBodies().filter((body) => body.chart_ids?.includes('channels')).length
    expect(marketReads()).toBe(1)

    failStructure = true
    await choose('Audience', 'Adults 25+')
    await applyFilters()
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    // The structure replacement failed, so its previous accepted result stays.
    expect(screen.getAllByTestId('plotly-values')).toHaveLength(2)
    expect(screen.getByText(/All categories · Rating · Adults 18\+/)).toBeInTheDocument()
    expect(marketReads()).toBe(2)
    expect(structureReads()).toBe(2)

    failStructure = false
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(structureReads()).toBe(3))
    // The failed scope set was the structure scope only: market was never retried.
    expect(marketReads()).toBe(2)
    expect(chartBodies().some((body) => body.profile_year != null)).toBe(false)
    expect(chartBodies().filter((body) => body.chart_ids?.includes('channels'))
      .every((body) => body.all_profile_years === true)).toBe(true)
    expect(screen.queryByText(MANAGED_QUERY_FAILED_MESSAGE)).not.toBeInTheDocument()
  })

  it('never promotes a superseded response that settles after a newer Apply', async () => {
    const dashboard = makeV2Dashboard()
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    let heldRequest: DashboardPackageQueryRequest | undefined
    post.mockImplementation((_url, request) => request.audience === 'Adults 25+' && request.chart_ids?.includes('annual')
      ? (heldRequest = request, held.promise)
      : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(screen.getAllByTestId('plotly-values')).toHaveLength(2))

    await choose('Audience', 'Adults 25+')
    await applyFilters()
    await waitFor(() => expect(heldRequest).toBeDefined())
    // Apply the previous selection again before the stale read settles.
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Adults 18+'))

    await act(async () => {
      held.resolve({ data: makeV2Response(heldRequest!, dashboard) })
      await held.promise
    })
    // The superseded response is refused at its cache boundary: it cannot
    // replace the accepted charts or the caption.
    expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Adults 18+')
    expect(screen.queryByText(/All categories · Rating · Adults 25\+/)).not.toBeInTheDocument()
    expect(screen.getAllByText(/All categories · Rating · Adults 18\+/).length).toBeGreaterThan(0)
    // The superseded scope never issued its structure read.
    expect(chartBodies().filter((body) => body.audience === 'Adults 25+')).toHaveLength(1)
  })

  it('does not resurrect a retained result after a replacement publication', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const view = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(screen.getAllByTestId('plotly-values')).toHaveLength(2))
    // Both accepted responses of the visible charts are exportable.
    expect(screen.getByTestId('managed-dashboard-pdf-action')).toBeInTheDocument()

    const next = makeV2Dashboard()
    next.config.package_binding!.fingerprint = 'fp-next'
    next.config.package_binding!.definition_revision = 8
    next.config.package_data_state!.published_revision = 4
    const heldMarket = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation((_url, request) => (request.chart_ids?.length ?? 0) === 0
      ? Promise.resolve({ data: makeV2Response(request, next) })
      : heldMarket.promise)
    view.rerenderDashboard(next)

    // A retained result from the previous generation is never shown or
    // exportable while the replacement generation loads.
    await waitFor(() => expect(screen.queryByText('Annual volume')).not.toBeInTheDocument())
    expect(screen.queryByTestId('managed-dashboard-pdf-action')).not.toBeInTheDocument()
  })

  it('withholds retained charts once the session authority is gone', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const view = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(screen.getAllByTestId('plotly-values')).toHaveLength(2))

    revokeLocalAuthenticatedSession()
    act(() => { view.rerenderDashboard(makeV2Dashboard()) })
    expect(await screen.findByText(MANAGED_ACCESS_DENIED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText('Annual volume')).not.toBeInTheDocument()
    expect(screen.queryByTestId('plotly-values')).not.toBeInTheDocument()
  })

  it('recovers from an options failure through one retry action', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementationOnce(() => Promise.reject(apiError(503, ErrorCode.INTERNAL_ERROR)))
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    expect(await screen.findByText(MANAGED_OPTIONS_FAILED_MESSAGE)).toBeInTheDocument()
    const calls = post.mock.calls.length

    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(post.mock.calls.length).toBeGreaterThan(calls))
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_OPTIONS_FAILED_MESSAGE)).not.toBeInTheDocument()
  })

  it('offers session recovery, not access denial, when a scoped read returns 401', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    let failStructure = true
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation((_url, request) => failStructure && request.chart_ids?.includes('channels')
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    expect(await screen.findByText('Annual volume')).toBeInTheDocument()
    const structureReads = () => chartBodies().filter((body) => body.chart_ids?.includes('channels')).length
    expect(structureReads()).toBe(1)

    await act(async () => { held.reject(apiError(401, ErrorCode.AUTHENTICATION_FAILED)); await Promise.allSettled([held.promise]) })

    // A 401 is a credential/session fault, never an authorization decision: the
    // distinct recovery copy replaces the access-denied copy, and the accepted
    // market result plus the filters stay in place because nothing is fenced.
    expect(await screen.findByText(MANAGED_SESSION_RECOVERY_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_ACCESS_DENIED_MESSAGE)).not.toBeInTheDocument()
    expect(screen.getByText('Annual volume')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toBeInTheDocument()

    failStructure = false
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(structureReads()).toBe(2))
    // Retry re-issues exactly the failed structure scope, not the market read.
    expect(chartBodies().filter((body) => body.chart_ids?.includes('annual'))).toHaveLength(1)
    await waitFor(() => expect(screen.queryByText(MANAGED_SESSION_RECOVERY_MESSAGE)).not.toBeInTheDocument())
    expect(screen.getAllByTestId('plotly-values')).toHaveLength(2)
  })

  it('keeps a genuine 403 a hard denial with no recovery action', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation((_url, request) => request.chart_ids?.includes('channels')
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    expect(await screen.findByText('Annual volume')).toBeInTheDocument()

    await act(async () => { held.reject(apiError(403, ErrorCode.PERMISSION_DENIED)); await Promise.allSettled([held.promise]) })

    expect(await screen.findByText(MANAGED_ACCESS_DENIED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_SESSION_RECOVERY_MESSAGE)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    expect(screen.queryByText('Annual volume')).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })

  it('recovers a 401 on the option-store read a category draft edit dispatches', async () => {
    const dashboard = makeV2Dashboard()
    dashboard.config.package_binding!.snapshot.filters[0].default = 'Adults 18+'
    let failOptions = false
    post.mockImplementation((_url, request) => failOptions && (request.chart_ids?.length ?? 0) === 0
      ? Promise.reject(apiError(401, ErrorCode.AUTHENTICATION_FAILED))
      : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    expect(await screen.findByText('Annual volume')).toBeInTheDocument()
    await expectOptionStoreSettled()
    const optionReads = () => post.mock.calls
      .filter(([, request]) => (request.chart_ids?.length ?? 0) === 0).length
    const initialReads = optionReads()

    // A category draft edit dispatches the option-store read (`chart_ids: []`)
    // before any Apply; a 401 on it is the same credential fault as a chart read.
    failOptions = true
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(listbox).getByRole('option', { name: 'Retail' }))

    expect(await screen.findByTestId('managed-options-error')).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_ACCESS_DENIED_MESSAGE)).not.toBeInTheDocument()
    expect(screen.queryByText(MANAGED_SESSION_RECOVERY_MESSAGE)).not.toBeInTheDocument()
    expect(screen.getByText('Annual volume')).toBeInTheDocument()
    expect(optionReads()).toBe(initialReads + 1)

    // The open panel marks the rest of the page aria-hidden, so close it before
    // addressing the recovery action.
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    failOptions = false
    await user.click(within(screen.getByTestId('managed-options-error')).getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(optionReads()).toBe(initialReads + 2))
    await waitFor(() => expect(screen.queryByTestId('managed-options-error')).not.toBeInTheDocument())
    expect(screen.queryByText(MANAGED_ACCESS_DENIED_MESSAGE)).not.toBeInTheDocument()
  })

  it('surfaces every refused Apply outcome and stays quiet on acceptance', () => {
    expect(managedApplyOutcomeNotice('applied')).toBeNull()
    expect(managedApplyOutcomeNotice('unchanged')).toBeNull()
    expect(managedApplyOutcomeNotice('pending_validity')).not.toBeNull()
    expect(managedApplyOutcomeNotice('missing_selection')).toBe(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    expect(managedApplyOutcomeNotice('invalid_selection')).toBe(MANAGED_INVALID_AUDIENCE_MESSAGE)
  })
})

/**
 * U7: the category/entity panel is a checkbox list that stays open while the
 * reader checks values. The backend keeps excluding a control's own selected
 * values from its option page (`exclude_own_selection_from_options`); the panel
 * merges the draft selection's retained labels back in, so a selected value stays
 * listed, checked and individually deselectable. These cases drive the real host
 * with an option page that mimics that exclusion.
 */
describe('ManagedDashboardView option panel stays open with deselectable selections (U7)', () => {
  /** A response whose data-derived pages exclude the request's own selection. */
  function exclusiveResponse(
    dashboard: DashboardDetail,
    request: DashboardPackageQueryRequest,
  ): DashboardPackageQueryResponse {
    const response = makeV2Response(request, dashboard)
    const selected: Record<string, string[]> = {
      audience: request.audience ? [request.audience] : [],
      category: request.entity_scope?.category_ids ?? [],
      entities: request.entity_scope?.entity_ids ?? [],
      profile: request.profile_year ? [String(request.profile_year)] : [],
    }
    for (const page of response.options) {
      const chosen = selected[page.control_id] ?? []
      page.values = page.values.filter((value) => !chosen.includes(value.value))
    }
    return response
  }

  const chartCalls = () => post.mock.calls.filter(([, request]) => (request.chart_ids?.length ?? 0) > 0)

  it('keeps the panel open across checks and unchecks a selected id from the next Apply body', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: exclusiveResponse(dashboard, request) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await screen.findByTestId('managed-chart-card-annual')
    await screen.findByTestId('managed-chart-card-channels')
    await expectOptionStoreSettled()
    const settledChartCalls = chartCalls().length

    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    let listbox = await screen.findByRole('listbox', { name: 'Category' })
    expect(within(listbox).getByRole('option', { name: 'Retail' })).toBeInTheDocument()

    // First check: the panel stays open and the checked row stays listed.
    await user.click(within(listbox).getByRole('option', { name: 'Retail' }))
    await expectOptionStoreSettled()
    listbox = screen.getByRole('listbox', { name: 'Category' })
    expect(listbox).toBeInTheDocument()
    expect(within(listbox).getByRole('option', { name: 'Retail' })).toHaveAttribute('aria-selected', 'true')

    // Second check: still open. The replacement page excludes both selected ids,
    // so both rows can only come from the merged draft selection.
    await user.click(within(listbox).getByRole('option', { name: 'Unverified' }))
    await expectOptionStoreSettled()
    listbox = screen.getByRole('listbox', { name: 'Category' })
    expect(within(listbox).getByRole('option', { name: 'Retail' })).toHaveAttribute('aria-selected', 'true')
    expect(within(listbox).getByRole('option', { name: 'Unverified' })).toHaveAttribute('aria-selected', 'true')

    // Unchecking removes exactly one id; the other keeps its checked row.
    await user.click(within(listbox).getByRole('option', { name: 'Retail' }))
    await expectOptionStoreSettled()
    listbox = screen.getByRole('listbox', { name: 'Category' })
    expect(within(listbox).getByRole('option', { name: 'Retail' })).toHaveAttribute('aria-selected', 'false')
    expect(within(listbox).getByRole('option', { name: 'Unverified' })).toHaveAttribute('aria-selected', 'true')
    // Every check and uncheck was a draft edit: no chart-bearing request.
    expect(chartCalls().length).toBe(settledChartCalls)

    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    await applyFilters()
    await waitFor(() => expect(chartCalls().some(([, request]) =>
      request.entity_scope?.category_ids?.join(',') === 'Unverified')).toBe(true))
    expect(chartCalls().at(-1)![1].entity_scope?.category_ids).toEqual(['Unverified'])
  })

  it('keeps a toggled mid-list row and the whole searched list in place while its refresh is pending', async () => {
    const dashboard = makeV2Dashboard()
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    const isReissue = (request: DashboardPackageQueryRequest) =>
      request.options?.some((option) => option.control_id === 'entities' && option.search === 'Competitor') === true &&
      (request.entity_scope?.entity_ids ?? []).includes('Competitor 5')
    let holdReissue = false
    post.mockImplementation((_url, request) => {
      if (holdReissue && isReissue(request)) {
        holdReissue = false
        return held.promise
      }
      return Promise.resolve({ data: exclusiveResponse(dashboard, request) })
    })
    const user = userEvent.setup()
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await screen.findByTestId('managed-chart-card-annual')
    await screen.findByTestId('managed-chart-card-channels')
    await expectOptionStoreSettled()
    const settledChartCalls = chartCalls().length

    // A server search narrows an open list; the value checked below sits in the
    // middle of it, so a move to the end would be visible.
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const surface = await screen.findByRole('listbox', { name: 'Entities' })
    // One change event issues the same term exactly once; typing it keystroke by
    // keystroke would fetch and re-render the full option page ten times.
    const searchInput = within(surface).getByRole('textbox', { name: 'Entities search' })
    fireEvent.change(searchInput, { target: { value: 'Competitor' } })
    await waitFor(() => expect(post.mock.calls.some(([, request]) =>
      request.options?.some((option) => option.control_id === 'entities' && option.search === 'Competitor'))).toBe(true))
    const order = () => within(screen.getByRole('listbox', { name: 'Entities' }))
      .queryAllByRole('option')
      .filter((option) => within(option).queryByRole('checkbox') !== null)
      .map((option) => option.textContent ?? '')
    await waitFor(() => expect(order()).toHaveLength(100))
    const rendered = order()
    expect(rendered.indexOf('Competitor 5')).toBe(5)

    // The check changes the option context and reissues the same term. While that
    // replacement is held, the list the reader already sees must not be cleared
    // or rebuilt, and the search text and menu stay.
    holdReissue = true
    await user.click(within(surface).getByRole('option', { name: 'Competitor 5' }))
    await waitFor(() => expect(post.mock.calls.some(([, request]) => isReissue(request))).toBe(true))
    const pending = screen.getByRole('listbox', { name: 'Entities' })
    expect(within(pending).getByRole('textbox', { name: 'Entities search' })).toHaveValue('Competitor')
    expect(order()).toEqual(rendered)
    expect(within(pending).getByRole('option', { name: 'Competitor 5' })).toHaveAttribute('aria-selected', 'true')

    // The replacement page omits the checked value (the API excludes a control's
    // own selection); the row re-enters at exactly its index and the surviving
    // rows keep their relative order.
    const [heldRequest] = post.mock.calls.filter(([, request]) => isReissue(request)).map(([, request]) => request)
    await act(async () => {
      held.resolve({ data: exclusiveResponse(dashboard, heldRequest) })
      await held.promise
    })
    await waitFor(() => expect(within(screen.getByRole('listbox', { name: 'Entities' }))
      .getByRole('option', { name: 'Competitor 5' })).toHaveAttribute('aria-selected', 'true'))
    const settled = order()
    expect(settled).toEqual(rendered)
    expect(settled.indexOf('Competitor 5')).toBe(5)

    // Draft toggles never dispatch a chart read.
    expect(chartCalls().length).toBe(settledChartCalls)
  }, 60_000)

  it('keeps the typed search text when a check changes the option context', async () => {
    const dashboard = makeV2Dashboard()
    const staleSearch = hold<{ data: DashboardPackageQueryResponse }>()
    let holdNextSearch = false
    post.mockImplementation((_url, request) => {
      const option = request.options?.find((candidate) => candidate.search != null)
      if (!option) return Promise.resolve({ data: exclusiveResponse(dashboard, request) })
      if (holdNextSearch) {
        holdNextSearch = false
        return staleSearch.promise
      }
      return Promise.resolve({ data: exclusiveResponse(dashboard, request) })
    })
    const user = userEvent.setup()
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()

    const entitySearch = (term: string, entityIds: string[] = []) => post.mock.calls.find(([, request]) =>
      request.options?.some((option) => option.control_id === 'entities' && option.search === term) &&
      (request.entity_scope?.entity_ids ?? []).join(',') === entityIds.join(','))
    const searchInput = () => screen.getByRole('textbox', { name: 'Entities search' })
    const offeredEntities = () => within(screen.getByRole('listbox', { name: 'Entities' }))
      .queryAllByRole('option').map((option) => option.textContent ?? '')
    // The surface also renders its own control rows (search, clear-all); only the
    // data-derived values are the option page under test.
    const offeredValues = () => offeredEntities().filter((label) => v2Candidates.entities.includes(label))

    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const surface = await screen.findByRole('listbox', { name: 'Entities' })
    await user.type(within(surface).getByRole('textbox', { name: 'Entities search' }), 'am')
    await waitFor(() => expect(entitySearch('am')).toBeDefined())

    // A check changes the draft option context; the typed text must survive it
    // and must be requested again in the new context.
    await user.click(within(surface).getByRole('option', { name: 'Named' }))
    await waitFor(() => expect(entitySearch('am', ['Named'])).toBeDefined())
    const stillOpen = screen.getByRole('listbox', { name: 'Entities' })
    expect(within(stillOpen).getByRole('textbox', { name: 'Entities search' })).toHaveValue('am')
    // The checked value is listed and checked from the merged draft selection.
    expect(within(stillOpen).getByRole('option', { name: 'Named' })).toHaveAttribute('aria-selected', 'true')
    // Every offered value matches the still-visible term; the unfiltered
    // replacement page is never presented as if it matched.
    await waitFor(() => expect(offeredValues()).toContain('Other named'))
    expect(offeredValues().every((label) => label.includes('am'))).toBe(true)
    expect(offeredValues()).not.toContain('Competitor 0')

    // The retained selection stays individually removable after the context change.
    await user.click(within(stillOpen).getByRole('option', { name: 'Named' }))
    await waitFor(() => expect(within(screen.getByRole('listbox', { name: 'Entities' }))
      .getByRole('option', { name: 'Named' })).toHaveAttribute('aria-selected', 'false'))

    // A term that outlives its page turn: start a search, then change the option
    // context from another control while the term page is still in flight.
    await user.clear(searchInput())
    await user.type(searchInput(), 't')
    await waitFor(() => expect(entitySearch('t')).toBeDefined())
    holdNextSearch = true
    await user.clear(searchInput())
    await user.type(searchInput(), 't')
    await waitFor(() => expect(post.mock.calls.filter(([, request]) =>
      request.options?.some((option) => option.control_id === 'entities' &&
        option.search === 't'))).toHaveLength(2))
    await user.keyboard('{Escape}')
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const categories = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(categories).getByRole('option', { name: 'Retail' }))
    await user.keyboard('{Escape}')
    const heldRequest = post.mock.calls.filter(([, request]) =>
      request.options?.some((option) => option.control_id === 'entities' &&
        option.search === 't'))[1][1]
    // The held page belongs to the context before the check and is unfiltered.
    // Arriving late it must not replace the matching page.
    await act(async () => {
      staleSearch.resolve({ data: exclusiveResponse(dashboard, {
        ...heldRequest, options: [{ control_id: 'entities', offset: 0, limit: 100 }],
      }) })
      await staleSearch.promise
    })
    await waitFor(() => expect(post.mock.calls.some(([, request]) =>
      request.options?.some((option) => option.control_id === 'entities' && option.search === 't') &&
      (request.entity_scope?.category_ids ?? []).join(',') === 'Retail')).toBe(true))
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const reopened = await screen.findByRole('listbox', { name: 'Entities' })
    expect(within(reopened).getByRole('textbox', { name: 'Entities search' })).toHaveValue('t')
    // The stale unfiltered page is refused: the list still matches the term.
    await waitFor(() => expect(offeredValues()).not.toContain('Named'))
    expect(offeredValues().every((label) => label.includes('t'))).toBe(true)

    // The same retained term drives the next page.
    await user.click(await screen.findByRole('button', { name: 'Load more' }))
    await waitFor(() => expect(post.mock.calls.some(([, request]) =>
      request.options?.some((option) => option.control_id === 'entities' &&
        option.search === 't' && option.offset === 100 && option.limit === 100))).toBe(true))
    // A term and a page turn are options-only reads: no chart-bearing request.
    expect(chartCalls()).toHaveLength(0)
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('keeps the search text and a visible pending state while an option search is in flight', async () => {
    const dashboard = makeV2Dashboard()
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    const isSearch = (request: DashboardPackageQueryRequest) =>
      request.options?.some((option) => option.search != null) ?? false
    post.mockImplementation((_url, request) => isSearch(request)
      ? held.promise
      : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const user = userEvent.setup()
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()

    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const surface = await screen.findByRole('listbox', { name: 'Entities' })
    await user.type(within(surface).getByRole('textbox', { name: 'Entities search' }), 'N')
    await waitFor(() => expect(post.mock.calls.some(([, request]) =>
      request.options?.some((option) => option.search === 'N'))).toBe(true))

    // The reader's text stays in the open surface and the pending state is shown.
    expect(within(surface).getByRole('textbox', { name: 'Entities search' })).toHaveValue('N')
    expect(within(surface).getByText('Loading options…')).toBeInTheDocument()
    // A search is an options-only read: no chart-bearing request leaves the host.
    expect(chartCalls()).toHaveLength(0)

    const request = post.mock.calls.find(([, body]) => isSearch(body))![1]
    await act(async () => { held.resolve({ data: makeV2Response(request, dashboard) }); await held.promise })
    await waitFor(() => expect(screen.queryByText('Loading options…')).not.toBeInTheDocument())
    expect(screen.getByRole('listbox', { name: 'Entities' })).toBeInTheDocument()
  })
})

/**
 * Task 369: a draft edit must reach no chart body and no chart read.
 *
 * The view re-renders on a draft edit (its own state changed), but every chart
 * card is memoised on stable inputs, so the chart bodies are neither re-rendered
 * nor re-plotted, and no chart-bearing request leaves the host. Apply and a
 * palette change remain legitimate inputs and re-plot each chart exactly once.
 */
describe('ManagedDashboardView chart identity under a draft edit (task 369)', () => {
  /** Every chart-bearing request body, in dispatch order. */
  function chartBodies(): DashboardPackageQueryRequest[] {
    return post.mock.calls.map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) > 0)
  }

  /** The two chart bodies the fixture dashboard draws, once an Apply accepted. */
  async function renderApplied() {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(2))
    await waitFor(() => expect(screen.getAllByTestId('plotly-values')).toHaveLength(2))
    return dashboard
  }

  /** Toggle one entity through the control's own checkbox list. */
  async function toggleEntity(name: string) {
    const user = userEvent.setup()
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const entities = await screen.findByRole('listbox', { name: 'Entities' })
    await user.click(within(entities).getByRole('option', { name }))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
  }

  it('a draft entity toggle re-renders no chart body and issues no chart read', async () => {
    await renderApplied()
    const reads = chartBodies().length
    const renders = plotRenders.count

    await toggleEntity('Named')
    // The edit re-issues only its own option page; the panel settles again.
    await expectOptionStoreSettled()

    expect(chartBodies()).toHaveLength(reads)
    expect(plotRenders.count).toBe(renders)
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('a burst of three draft edits still reaches no chart body and no chart read', async () => {
    await renderApplied()
    const reads = chartBodies().length
    const renders = plotRenders.count

    await toggleEntity('Named')
    await toggleEntity('Other named')
    await toggleEntity('Competitor 0')
    await expectOptionStoreSettled()

    expect(chartBodies()).toHaveLength(reads)
    expect(plotRenders.count).toBe(renders)
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('Apply after the draft edit re-plots each chart exactly once', async () => {
    await renderApplied()
    await toggleEntity('Named')
    await expectOptionStoreSettled()
    const renders = plotRenders.count

    await applyFilters()
    await waitFor(() => expect(chartBodies()).toHaveLength(4))
    // One plot update per chart for the applied scope, and no second pass.
    await waitFor(() => expect(plotRenders.count).toBe(renders + 2))
    expect(plotRenders.count).toBe(renders + 2)
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('a palette change re-plots each chart exactly once', async () => {
    await renderApplied()
    const renders = plotRenders.count

    await choose('Chart palette', 'A — Calm Blue')

    await waitFor(() => expect(plotRenders.count).toBe(renders + 2))
    expect(plotRenders.count).toBe(renders + 2)
    // The palette is a presentation preference, not a stored selection.
    localStorage.removeItem(CHART_PALETTE_STORAGE_KEY)
  }, CONTENDED_INTERACTION_TIMEOUT_MS)
})

/**
 * Task 373: one record per control is the validity authority.
 *
 * A draft edit re-reads exactly the controls whose own option context moved, the
 * scoped answer is authority for its own control only, an unrelated searched
 * control keeps its page and is not re-issued, and a superseded answer writes
 * neither evidence nor a displayed page.
 */
describe('ManagedDashboardView per-control option authority (task 373)', () => {
  /** Apply the audience and wait for both charts, so later reads start from a settled panel. */
  async function renderApplied(): Promise<DashboardDetail> {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await screen.findByTestId('managed-chart-card-annual')
    await screen.findByTestId('managed-chart-card-channels')
    await waitFor(() => expect(screen.getAllByTestId('plotly-values')).toHaveLength(2))
    await expectOptionStoreSettled()
    return dashboard
  }

  /** Toggle one entity through its own multiselect surface. */
  async function toggleEntity(name: string) {
    const user = userEvent.setup()
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const listbox = await screen.findByRole('listbox', { name: 'Entities' })
    await user.click(within(listbox).getByRole('option', { name }))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
  }

  const chartBodies = (from = 0) => post.mock.calls.slice(from)
    .map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) > 0)
  const optionBodies = (from = 0) => post.mock.calls.slice(from)
    .map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) === 0)

  it('reads exactly the edited control when its own values change, and no chart', async () => {
    await renderApplied()
    const baseline = post.mock.calls.length

    await toggleEntity('Named')
    await expectOptionStoreSettled()

    const options = optionBodies(baseline)
    expect(options).toHaveLength(1)
    // The one scoped request asks for the edited control only, at its first
    // window, with no search term: no seven-control store read.
    expect(options[0].options).toEqual([{ control_id: 'entities', offset: 0, limit: 100 }])
    expect(options[0].entity_scope?.entity_ids).toEqual(['Named'])
    expect(options[0].audience).toBe('Adults 18+')
    expect(chartBodies(baseline)).toEqual([])

    // The panel is usable again and Apply still promotes the exact draft.
    const apply = screen.getByTestId('managed-apply')
    await waitFor(() => expect(apply).toBeEnabled())
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()
  })

  it('does not re-issue a searched control whose own page context did not move', async () => {
    await renderApplied()
    const chartBaseline = chartBodies().length
    const user = userEvent.setup()

    // A second control carries a retained term and an accepted searched page.
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const category = await screen.findByRole('listbox', { name: 'Category' })
    await user.type(within(category).getByRole('textbox', { name: 'Category search' }), 'Ret')
    const categoryReads = () => post.mock.calls.filter(([, body]) => body.options
      ?.some((option) => option.control_id === 'category' && option.search === 'Ret')).length
    await waitFor(() => expect(categoryReads()).toBe(1))
    const labels = () => within(screen.getByRole('listbox', { name: 'Category' }))
      .queryAllByRole('option').map((option) => option.textContent ?? '')
    const before = labels()
    expect(before).toContain('Retail')
    await user.keyboard('{Escape}')

    // Editing another control's own values leaves this page and its request be.
    await toggleEntity('Named')
    await expectOptionStoreSettled()
    expect(categoryReads()).toBe(1)

    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    await screen.findByRole('listbox', { name: 'Category' })
    expect(labels()).toEqual(before)
    expect(chartBodies().length).toBe(chartBaseline)
  })

  it('refuses a late scoped answer for a superseded draft and changes no displayed page', async () => {
    const dashboard = makeV2Dashboard()
    const heldAudience = hold<{ data: DashboardPackageQueryResponse }>()
    const heldToggle = hold<{ data: DashboardPackageQueryResponse }>()
    const heldRequests: DashboardPackageQueryRequest[] = []
    let holdReads = false
    post.mockImplementation((_url, request) => {
      if (!holdReads || (request.chart_ids?.length ?? 0) > 0) {
        return Promise.resolve({ data: makeV2Response(request, dashboard) })
      }
      heldRequests.push(request)
      return heldRequests.length === 1 ? heldAudience.promise : heldToggle.promise
    })
    const user = userEvent.setup()
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()

    holdReads = true
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(heldRequests).toHaveLength(1))

    // The mount's accepted entity page is what stays displayed.
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const surface = await screen.findByRole('listbox', { name: 'Entities' })
    const labels = () => within(screen.getByRole('listbox', { name: 'Entities' }))
      .queryAllByRole('option').map((option) => option.textContent ?? '')
    expect(labels()).toContain('Named')
    await user.click(within(surface).getByRole('option', { name: 'Named' }))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())

    // The scope admits one read at a time, so the toggle's scoped read waits
    // behind the first. The first answer belongs to the draft before the toggle:
    // arriving late, it establishes no evidence and replaces no page.
    const stale = makeV2Response(heldRequests[0], dashboard)
    await act(async () => {
      heldAudience.resolve({ data: {
        ...stale,
        options: stale.options.map((page) => page.control_id === 'entities'
          ? { ...page, values: [{ value: 'Sentinel', label: 'Sentinel' }, ...page.values] } : page),
      } })
      await heldAudience.promise
    })
    await waitFor(() => expect(heldRequests).toHaveLength(2))
    expect(screen.getByTestId('managed-apply-pending')).toBeInTheDocument()
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    await screen.findByRole('listbox', { name: 'Entities' })
    expect(labels()).not.toContain('Sentinel')
    await user.keyboard('{Escape}')

    // Only the current draft's answer establishes the records behind the gate.
    await act(async () => {
      heldToggle.resolve({ data: makeV2Response(heldRequests[1], dashboard) })
      await heldToggle.promise
    })
    await expectOptionStoreSettled()
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()
  })
})

/**
 * Task 374: the backend publishes the request slots each control's own option
 * context reads, and the client builds its invalidation set from that declaration
 * alone. An edit revalidates exactly the declared dependents; Apply is blocked
 * only while an affected selected value's validity is unknown, or when a known
 * invalid value would be dispatched. The declaration is mandatory: absent, the
 * client falls back to every control (slow but correct).
 */
describe('ManagedDashboardView declared filter dependencies (task 374)', () => {
  /** Apply the audience and wait for both charts, so later reads start settled. */
  async function renderApplied(): Promise<DashboardDetail> {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeV2Response(request, dashboard) }))
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await screen.findByTestId('managed-chart-card-annual')
    await screen.findByTestId('managed-chart-card-channels')
    await waitFor(() => expect(screen.getAllByTestId('plotly-values')).toHaveLength(2))
    await expectOptionStoreSettled()
    return dashboard
  }

  async function toggleEntity(name: string) {
    const user = userEvent.setup()
    await user.click(screen.getByRole('combobox', { name: 'Entities' }))
    const listbox = await screen.findByRole('listbox', { name: 'Entities' })
    await user.click(within(listbox).getByRole('option', { name }))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
  }

  async function chooseCategory(name: string) {
    const user = userEvent.setup()
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    await user.click(within(listbox).getByRole('option', { name }))
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
  }

  const optionBodies = (from = 0) => post.mock.calls.slice(from)
    .map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) === 0)
  const chartBodies = (from = 0) => post.mock.calls.slice(from)
    .map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) > 0)

  it('revalidates no declared dependent on a brand toggle and keeps Apply available', async () => {
    await renderApplied()
    const baseline = post.mock.calls.length

    await toggleEntity('Named')
    await expectOptionStoreSettled()

    const reads = optionBodies(baseline)
    // The edit moves no declared context, so no dependent is revalidated; the
    // multiselect's own candidate page is the one scoped read.
    expect(reads).toHaveLength(1)
    expect(reads[0].options).toEqual([{ control_id: 'entities', offset: 0, limit: 100 }])
    expect(reads[0].entity_scope?.entity_ids).toEqual(['Named'])
    expect(chartBodies(baseline)).toEqual([])
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()

    // Charts are built from the applied selection: the edit alone reads no chart,
    // and the promotion sends the new ids exactly once.
    await applyFilters()
    await waitFor(() => expect(chartBodies(baseline)).toHaveLength(2))
    for (const body of chartBodies(baseline)) {
      expect(body.entity_scope?.entity_ids).toEqual(['Named'])
    }
  })

  it('revalidates exactly the declared dependents of a category toggle and blocks while unknown', async () => {
    const dashboard = await renderApplied()
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    let holdReads = false
    post.mockImplementation((_url, request) => (holdReads && (request.chart_ids?.length ?? 0) === 0)
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const baseline = post.mock.calls.length
    holdReads = true

    await chooseCategory('Retail')
    await waitFor(() => expect(optionBodies(baseline)).toHaveLength(1))
    const [read] = optionBodies(baseline)
    // Exactly the controls whose published declaration names the edited slot.
    expect(read.options?.map((option) => option.control_id)).toEqual(['audience', 'entities', 'profile'])
    expect(read.options?.some((option) => option.control_id === 'category')).toBe(false)
    expect(read.entity_scope?.category_ids).toEqual(['Retail'])
    expect(chartBodies(baseline)).toEqual([])

    // The affected selected value (the audience) is unknown, so Apply is blocked;
    // nothing else is pending.
    expect(screen.getByTestId('managed-apply-pending')).toBeInTheDocument()
    expect(screen.getByTestId('managed-apply')).toBeDisabled()

    await act(async () => {
      held.resolve({ data: makeV2Response(read, dashboard) })
      await held.promise
    })
    await expectOptionStoreSettled()
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
  })

  it('revalidates exactly the entity control on a dimension-mode edit', async () => {
    await renderApplied()
    const baseline = post.mock.calls.length

    await choose('Entity type', 'advertiser')
    await expectOptionStoreSettled()

    const reads = optionBodies(baseline)
    expect(reads).toHaveLength(1)
    expect(reads[0].options?.map((option) => option.control_id)).toEqual(['entities'])
    expect(reads[0].entity_scope).toMatchObject({ dimension_mode: 'advertiser', entity_ids: [] })
    expect(chartBodies(baseline)).toEqual([])
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
  })

  it('treats every control as affected when the wire omits the declaration', async () => {
    const dashboard = makeV2Dashboard()
    post.mockImplementation((_url, request) => {
      const data = makeV2Response(request, dashboard)
      return Promise.resolve({ data: { ...data, context: { ...data.context, controls: [] } } })
    })
    renderView(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await expectOptionStoreSettled()
    await choose('Audience', 'Adults 18+')
    await applyFilters()
    await screen.findByTestId('managed-chart-card-annual')
    await screen.findByTestId('managed-chart-card-channels')
    await expectOptionStoreSettled()
    const baseline = post.mock.calls.length

    await toggleEntity('Named')
    await expectOptionStoreSettled()

    // Without a declaration every control depends on every slot: the fail-safe
    // re-reads the whole set (slow but correct) instead of trusting a subset.
    const reads = optionBodies(baseline)
    expect(reads).toHaveLength(1)
    expect(reads[0].options?.map((option) => option.control_id))
      .toEqual(['audience', 'category', 'mode', 'entities', 'profile'])
    expect(reads[0].entity_scope?.entity_ids).toEqual(['Named'])
    expect(chartBodies(baseline)).toEqual([])
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
  })

  it('blocks Apply when an affected value is reported invalid', async () => {
    const dashboard = await renderApplied()
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    let holdReads = false
    post.mockImplementation((_url, request) => (holdReads && (request.chart_ids?.length ?? 0) === 0)
      ? held.promise : Promise.resolve({ data: makeV2Response(request, dashboard) }))
    const baseline = post.mock.calls.length
    holdReads = true
    await chooseCategory('Retail')
    await waitFor(() => expect(optionBodies(baseline)).toHaveLength(1))
    const [read] = optionBodies(baseline)
    const stale = makeV2Response(read, dashboard)
    stale.options = stale.options.map((page) => page.control_id === 'audience'
      ? { ...page, validity: { control_id: 'audience', valid: [], invalid: [read.audience!] } }
      : page)

    await act(async () => {
      held.resolve({ data: stale })
      await held.promise
    })
    // A known-invalid affected value blocks the button outright; it is not a
    // pending check (the answer already arrived).
    await waitFor(() => expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument())
    expect(screen.getByTestId('managed-apply')).toBeDisabled()
    expect(chartBodies(baseline)).toEqual([])
  })
})

/** The shipped Demo release snapshot (task 489), mirrored from its resources. */
function makeDemoDashboard(): DashboardDetail {
  const processing = {
    delimiter: ',',
    encoding: 'utf-8',
    decimal_separator: '.',
    date_format: '%Y-%m-%d',
    fields: [
      { source: 'Date', field: 'date', parser: 'date', required: true },
      { source: 'Audience', field: 'audience', parser: 'text', required: true },
      { source: 'Brand', field: 'brand', parser: 'text', required: true },
      { source: 'Views', field: 'views', parser: 'decimal', required: true },
      { source: 'Reactions', field: 'reactions', parser: 'decimal', required: true },
    ],
    derived_fields: [],
    base_grain: ['date', 'audience', 'brand'],
    eligibility_field: null,
    eligibility_value: null,
    channel_suffix: null,
    unknown_prime_values: null,
    unknown_prime_label: null,
    ratings_are_supplied_sums: null,
    multiply_ratings_by_quantity: null,
    preserve_zero_duration: null,
  } as unknown as DashboardPackageDefinition['processing']
  return {
    id: 'demo-dashboard',
    name: 'Demo',
    description: null,
    config: {
      graph_types: [],
      package_binding: {
        package_key: 'demo',
        schema_version: 1,
        version: '1.0.0',
        processor_key: 'demo_v1',
        processor_version: 2,
        fingerprint: 'demo-fp',
        data_contract_fingerprint: 'demo-contract-fp',
        definition_revision: 1,
        runtime_ids: {},
        snapshot: {
          manifest: {
            key: 'demo',
            schema_version: 1,
            version: '1.0.0',
            title: 'Demo',
            processor: 'demo_v1',
            processor_version: 2,
            required_capabilities: ['measure_selection'],
            files: {
              processing: 'processing.json',
              metrics: 'metrics.json',
              charts: 'charts.json',
              filters: 'filters.json',
              layout: 'layout.json',
            },
          },
          processing,
          metrics: {
            default: 'views',
            duration_scale_seconds: null,
            duration_families: [],
            measures: [
              { id: 'views', label: 'Views', field: 'views', family: 'ordinary', standardized: false, reduction: 'sum' },
              { id: 'reactions', label: 'Reactions', field: 'reactions', family: 'ordinary', standardized: false, reduction: 'sum' },
            ],
          } as unknown as DashboardPackageDefinition['metrics'],
          charts: [
            {
              id: 'views-by-brand', code: 'G01', title: 'Views by brand', kind: 'grouped_bar',
              orientation: 'v', period: 'calendar_year', dimensions: ['date', 'audience', 'brand'],
              measure_ids: ['views', 'reactions'], denominator: 'none', segment_labels: 'absolute',
            },
            {
              id: 'views-share', code: 'G02', title: 'Views share', kind: 'share_bar',
              orientation: 'v', period: 'calendar_year', dimensions: ['date', 'audience', 'brand'],
              measure_ids: ['views', 'reactions'], denominator: 'eligible_year', segment_labels: 'percent',
            },
          ],
          filters: [
            {
              id: 'audience', label: 'Audience', kind: 'select', binding: 'row', field: 'audience',
              scope: 'global', required: true, default_policy: 'require_choice',
              chart_ids: ['views-by-brand', 'views-share'],
            },
          ],
          layout: {
            top_filter_ids: ['audience'],
            sections: [{ id: 'main', chart_ids: ['views-by-brand', 'views-share'], filter_ids: [] }],
            stack_on_narrow_screens: true,
          },
        },
      },
      package_data_state: { published_revision: 1, reset_epoch: 1, status: 'compatible' },
    },
    permission: 'view',
    layout_id: null,
    layout: null,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  }
}

const DEMO_AUDIENCES: readonly string[] = ['Adults 18+', 'Adults 25+']
const DEMO_CONTEXT_SLOTS = ['category', 'advertisers', 'date_interval'] as const

/** One Demo package response, echoing the request and its V1 option declarations. */
function makeDemoResponse(
  request: DashboardPackageQueryRequest,
  dashboard: DashboardDetail,
): DashboardPackageQueryResponse {
  const binding = dashboard.config.package_binding!
  const selectedAudience = request.audience ? [request.audience] : []
  const options: OptionPage[] = (request.options ?? []).map((window) => {
    const candidates = window.control_id === 'audience' ? [...DEMO_AUDIENCES] : []
    const offset = window.offset ?? 0
    const limit = window.limit ?? 100
    return {
      control_id: window.control_id,
      total_count: candidates.length,
      offset,
      limit,
      values: candidates
        .filter((value) => !selectedAudience.includes(value))
        .slice(offset, offset + limit)
        .map((value) => ({ value, label: value })),
      validity: {
        control_id: window.control_id,
        valid: window.control_id === 'audience'
          ? selectedAudience.filter((value) => candidates.includes(value))
          : [],
        invalid: window.control_id === 'audience'
          ? selectedAudience.filter((value) => !candidates.includes(value))
          : [],
      },
    }
  })
  const definitions = request.chart_ids == null
    ? binding.snapshot.charts
    : binding.snapshot.charts.filter((definition) => request.chart_ids!.includes(definition.id))
  const charts: ChartResult[] = definitions.map((definition) => ({
    chart_id: definition.id,
    status: 'complete',
    scope: {
      audience: request.audience ?? null,
      category: null,
      advertisers: [],
      date_start: '2026-01-01',
      date_end: '2026-01-31',
      profile_year: null,
      iso_year: null,
      iso_week_start: null,
      iso_week_end: null,
      current_partial_week: false,
      active_week_threshold: null,
      weekly_periods: [],
      prior_date_start: '2025-01-01',
      prior_date_end: '2025-01-31',
      prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:Acme', value: 'Acme', label: 'Acme' }],
    rows: [{
      key: { year: 2026, group: 'brand:Acme' },
      values: { value: { value: 1379, reason: null } },
    }],
    comparisons: [],
    annotations: [],
    scatter_points: [],
    scatter_summaries: [],
    true_row_count: 1,
    returned_row_count: 1,
    unavailable_reason: null,
  }))
  const measureId = request.measure ?? binding.snapshot.metrics.default
  const measures = binding.snapshot.metrics.measures
  const selectedMeasure = measures.find((measure) => measure.id === measureId) ?? measures[0]
  return {
    generation: buildManagedGeneration(dashboard.id, binding, dashboard.config.package_data_state),
    context: {
      measures: {
        selected: selectedMeasure.id,
        selected_label: selectedMeasure.label,
        family: selectedMeasure.family,
        standardized: selectedMeasure.standardized,
        catalog: measures.map((measure) => ({
          id: measure.id, label: measure.label,
          family: measure.family, standardized: measure.standardized,
        })),
      },
      controls: [{
        control_id: 'audience',
        label: 'Audience',
        kind: 'select',
        scope: 'global',
        binding: 'row',
        default_policy: 'require_choice',
        default: null,
        multiple: false,
        required: true,
        context_slots: [...DEMO_CONTEXT_SLOTS],
      }],
      business_timezone: 'Europe/Podgorica',
      reference_date: '2026-01-31',
    },
    charts,
    options,
    coverage: {
      coverage: 'observed_only',
      observed_start: '2026-01-01',
      observed_end: '2026-01-31',
      observed_date_count: 3,
      observed_gaps: false,
    },
    total_returned_rows: charts.reduce((sum, chart) => sum + chart.returned_row_count, 0),
    output_limit_reached: false,
  }
}

/**
 * Task 502: the actual Demo binding is non-entity (measure_selection only) and
 * routes through the repaired shared draft/applied host. Draft edits stay
 * local, Apply follows established per-control evidence, and stale/reset work
 * is fenced exactly as the entity-scope host already does.
 */
describe('ManagedDashboardView non-entity Demo binding (task 502)', () => {
  const chartReads = (from = 0): DashboardPackageQueryRequest[] => post.mock.calls.slice(from)
    .map(([, request]) => request)
    .filter((request) => request.chart_ids === null || (request.chart_ids?.length ?? 0) > 0)
  const optionReads = (from = 0): DashboardPackageQueryRequest[] => post.mock.calls.slice(from)
    .map(([, request]) => request)
    .filter((request) => request.chart_ids?.length === 0)

  function renderDemo(dashboard = makeDemoDashboard()) {
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeDemoResponse(request, dashboard) }))
    return renderView(dashboard)
  }

  it('negative control: a Demo draft edit issues no chart read, reconstructs no figure and draws no plot before Apply', async () => {
    const dashboard = makeDemoDashboard()
    const binding = dashboard.config.package_binding!
    expect(binding.snapshot.manifest.required_capabilities).toEqual(['measure_selection'])
    expect(binding.snapshot.manifest.required_capabilities).not.toContain('entity_scope_v2')
    renderDemo(dashboard)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    const initialReads = optionReads()
    expect(initialReads).toHaveLength(1)
    expect(initialReads[0]).toMatchObject({
      chart_ids: [],
      measure: 'views',
      audience: null,
      options: [{ control_id: 'audience', offset: 0, limit: 100 }],
    })
    expect(initialReads[0]).not.toHaveProperty('entity_scope')
    expect(screen.getByTestId('managed-apply')).toBeDisabled()

    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    expect(optionReads()).toHaveLength(2)
    expect(optionReads()[1]).toMatchObject({
      chart_ids: [],
      audience: 'Adults 18+',
      measure: 'views',
      options: [{ control_id: 'audience', offset: 0, limit: 100 }],
    })
    expect(chartReads()).toEqual([])
    expect(plotRenders.count).toBe(0)
    expect(screen.queryByTestId('managed-chart-card-views-by-brand')).not.toBeInTheDocument()
    // A draft edit never writes the saved record.
    expect(sessionStorage.getItem(managedSelectionsStorageKey(dashboard.id))).toBeNull()

    await applyFilters()
    const brandCard = await screen.findByTestId('managed-chart-card-views-by-brand')
    await screen.findByTestId('managed-chart-card-views-share')
    await waitFor(() => expect(plotRenders.count).toBe(2))
    const applied = chartReads()
    expect(applied).toHaveLength(1)
    expect(applied[0]).toMatchObject({
      chart_ids: null,
      measure: 'views',
      audience: 'Adults 18+',
      category: null,
      advertisers: [],
      display_brands: [],
      options: [],
    })
    expect(applied[0]).not.toHaveProperty('entity_scope')
    const plot = within(brandCard).getByTestId('plotly-values')
    expect(plot).toHaveTextContent('[[1379]]')
    expect(JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey(dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 18+' } })

    const rendersAfterApply = plotRenders.count
    await choose('Audience', 'Adults 25+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    expect(chartReads()).toHaveLength(1)
    expect(plotRenders.count).toBe(rendersAfterApply)
    expect(within(brandCard).getByTestId('plotly-values')).toBe(plot)
    expect(JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey(dashboard.id))!))
      .toMatchObject({ selections: { audience: 'Adults 18+' } })

    await applyFilters()
    await waitFor(() => expect(chartReads()).toHaveLength(2))
    expect(chartReads()[1]).toMatchObject({
      chart_ids: null,
      audience: 'Adults 25+',
      options: [],
    })
    await waitFor(() => expect(plotRenders.count).toBe(rendersAfterApply + 2))
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('fences a superseded Demo option answer and issues one applied-only chart read', async () => {
    const dashboard = makeDemoDashboard()
    renderDemo(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    const held: Array<{
      readonly request: DashboardPackageQueryRequest
      resolve: (value: { data: DashboardPackageQueryResponse }) => void
    }> = []
    post.mockImplementation((_url, request) => {
      if (request.chart_ids?.length === 0 && (request.options?.length ?? 0) > 0) {
        return new Promise((resolve) => { held.push({ request, resolve }) })
      }
      return Promise.resolve({ data: makeDemoResponse(request, dashboard) })
    })

    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(held).toHaveLength(1))
    await choose('Audience', 'Adults 25+')
    await waitFor(() => expect(held).toHaveLength(2))
    const stale = makeDemoResponse(held[0].request, dashboard)
    stale.options = stale.options.map((page) => ({
      ...page,
      values: [{ value: 'Sentinel', label: 'Sentinel' }, ...page.values],
    }))
    await act(async () => {
      held[0].resolve({ data: stale })
      await Promise.resolve()
    })
    expect(screen.getByTestId('managed-apply')).toBeDisabled()
    expect(screen.getByTestId('managed-apply-pending')).toBeInTheDocument()
    expect(chartReads()).toEqual([])
    expect(plotRenders.count).toBe(0)
    const user = userEvent.setup()
    await user.click(screen.getByRole('combobox', { name: 'Audience' }))
    const listbox = await screen.findByRole('listbox', { name: 'Audience' })
    expect(within(listbox).queryByRole('option', { name: 'Sentinel' })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')

    await act(async () => {
      held[1].resolve({ data: makeDemoResponse(held[1].request, dashboard) })
      await Promise.resolve()
    })
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()
    await applyFilters()
    await waitFor(() => expect(chartReads()).toHaveLength(1))
    expect(chartReads()[0]).toMatchObject({
      chart_ids: null,
      audience: 'Adults 25+',
      options: [],
    })
    await screen.findByTestId('managed-chart-card-views-by-brand')
    await applyFilters()
    expect(chartReads()).toHaveLength(1)
  }, CONTENDED_INTERACTION_TIMEOUT_MS)

  it('fences in-flight Demo chart work across a reset epoch and does not restore the old selection', async () => {
    const dashboard = makeDemoDashboard()
    const view = renderDemo(dashboard)
    await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
    await choose('Audience', 'Adults 18+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await screen.findByTestId('managed-chart-card-views-by-brand')
    await waitFor(() => expect(plotRenders.count).toBe(2))
    expect(sessionStorage.getItem(managedSelectionsStorageKey(dashboard.id))).not.toBeNull()

    const held = hold<{ data: DashboardPackageQueryResponse }>()
    let holdCharts = false
    post.mockImplementation((_url, request) => {
      if (holdCharts && (request.chart_ids === null || (request.chart_ids?.length ?? 0) > 0)) {
        return held.promise
      }
      return Promise.resolve({ data: makeDemoResponse(request, dashboard) })
    })
    await choose('Audience', 'Adults 25+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    holdCharts = true
    await applyFilters()
    await waitFor(() => expect(chartReads()).toHaveLength(2))
    const staleRequest = post.mock.calls.at(-1)![1]

    const reset = makeDemoDashboard()
    reset.config.package_data_state = { ...reset.config.package_data_state!, reset_epoch: 2 }
    post.mockImplementation((_url, request) => Promise.resolve({ data: makeDemoResponse(request, reset) }))
    view.rerenderDashboard(reset)
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    await screen.findByRole('combobox', { name: 'Audience' })
    expect(screen.queryByTestId('managed-chart-card-views-by-brand')).not.toBeInTheDocument()
    expect(sessionStorage.getItem(managedSelectionsStorageKey(dashboard.id))).toBeNull()

    await act(async () => {
      held.resolve({ data: makeDemoResponse(staleRequest, dashboard) })
      await Promise.resolve()
    })
    expect(screen.queryByTestId('managed-chart-card-views-by-brand')).not.toBeInTheDocument()
    expect(chartReads()).toHaveLength(2)

    await choose('Audience', 'Adults 25+')
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    await applyFilters()
    await waitFor(() => expect(chartReads()).toHaveLength(3))
    expect(chartReads()[2].expected_generation).toMatchObject({ reset_epoch: 2 })
    await screen.findByTestId('managed-chart-card-views-by-brand')
    await screen.findByTestId('managed-chart-card-views-share')
    await waitFor(() => expect(plotRenders.count).toBe(4))
  }, CONTENDED_INTERACTION_TIMEOUT_MS)
})
