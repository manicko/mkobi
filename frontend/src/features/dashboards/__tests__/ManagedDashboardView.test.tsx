import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Data } from 'plotly.js'
import type { DashboardDetail, PackageChartDefinition } from '../../../shared/types/api.types'
import type { ChartResult, DashboardPackageQueryRequest, DashboardPackageQueryResponse } from '../../../shared/types/managedDashboard.types'
import { ErrorCode } from '../../../shared/types/enums'

// Exercise the real host, query client, state, MUI controls and chart conversion;
// intercept only the HTTP boundary and Plotly canvas.
const { post, get } = vi.hoisted(() => ({
  post: vi.fn<(
    url: string,
    body: DashboardPackageQueryRequest,
    config: { signal?: AbortSignal; skipErrorToast?: boolean },
  ) => Promise<{ data: DashboardPackageQueryResponse }>>(),
  get: vi.fn(),
}))
vi.mock('../../../shared/api/axiosInstance', () => ({ default: { post, get } }))
vi.mock('../../../shared/auth/tokenStore', () => ({ useAuthToken: () => 'test-token' }))
vi.mock('../ui/charts/PlotlyChart', () => ({
  PlotlyChart: ({ data }: { data: Data[] }) => (
    <div data-testid="plotly-values">{JSON.stringify(data.map((trace) => 'y' in trace ? trace.y : []))}</div>
  ),
}))

import { ManagedDashboardView } from '../ui/managed/ManagedDashboardView'
import { managedSelectionsStorageKey } from '../model/managedDashboardState'
import {
  buildExpectedGeneration,
  MANAGED_AUDIENCE_REQUIRED_MESSAGE,
  MANAGED_DATA_INCOMPATIBLE_MESSAGE,
  MANAGED_EMPTY_DATA_MESSAGE,
  MANAGED_GENERATION_CONFLICT_MESSAGE,
  MANAGED_ACCESS_DENIED_MESSAGE,
  MANAGED_LOADING_MESSAGE,
  MANAGED_QUERY_FAILED_MESSAGE,
  UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE,
  type ManagedHeaderActions,
} from '../ui/managed/managedDashboardViewState'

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

function makeResponse(request: DashboardPackageQueryRequest = {}): DashboardPackageQueryResponse {
  const result: ChartResult = {
    chart_id: 'annual', status: 'complete',
    scope: {
      audience: request.audience ?? null, category: request.category ?? null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: null,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
    },
    groups: [{ kind: 'brand', id: 'brand:Acme', value: 'Acme', label: 'Acme' }],
    rows: [{ key: { year: 2026, group: 'brand:Acme' }, values: { value: { value: 1379, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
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
      controls: [], business_timezone: 'Europe/Podgorica', reference_date: '2026-01-31',
    },
    charts: request.audience && request.chart_ids?.length !== 0 ? [result] : [],
    options: [
      { control_id: 'audience', total_count: 2, offset: 0, limit: 100, validity: null,
        values: [{ value: 'Adults 18+', label: 'Adults 18+' }, { value: 'Adults 25+', label: 'Adults 25+' }] },
      { control_id: 'category', total_count: 3, offset: 0, limit: 100, validity: null,
        values: [{ value: 'Retail', label: 'Retail' }, { value: 'Empty', label: 'Empty' }, { value: 'Broken', label: 'Broken' }] },
    ],
    coverage: { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31', observed_date_count: 3, observed_gaps: true },
    total_returned_rows: request.audience ? 1 : 0, output_limit_reached: false,
  }
}

function apiError(status: number, code: ErrorCode) {
  return Object.assign(new Error('Fixture failure'), {
    response: { status, data: { type: 'about:blank', title: 'Query failed', status, code, detail: 'Fixture failure' } },
  })
}

const clients: QueryClient[] = []
function renderView(dashboard = makeDashboard(), headerActions?: ManagedHeaderActions) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  clients.push(client)
  const view = (detail: DashboardDetail) => (
    <QueryClientProvider client={client}>
      <ManagedDashboardView dashboardId={detail.id} dashboard={detail} headerActions={headerActions} />
    </QueryClientProvider>
  )
  const result = render(view(dashboard))
  return { ...result, rerenderDashboard: (detail: DashboardDetail) => result.rerender(view(detail)) }
}

async function choose(label: string, value: string) {
  const user = userEvent.setup()
  await user.click(await screen.findByRole('combobox', { name: label }))
  await user.click(await screen.findByRole('option', { name: value }))
}

async function expectChart() {
  expect(await screen.findByText('Ready')).toBeInTheDocument()
  expect(screen.getByTestId('plotly-values')).toHaveTextContent('[[1379]]')
}

beforeEach(() => {
  sessionStorage.clear()
  post.mockReset()
  get.mockReset()
  post.mockImplementation((_url, request) => Promise.resolve({ data: makeResponse(request) }))
})
afterEach(() => { clients.splice(0).forEach((client) => client.clear()) })

describe('ManagedDashboardView audience and recovery integration', () => {
  it('discovers options with clean storage, then explicitly requests and displays the chosen audience', async () => {
    renderView()
    expect(await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    expect(post).toHaveBeenCalledTimes(1)
    expect(post.mock.calls[0][1]).toEqual({
      chart_ids: [], measure: 'rating', audience: null, category: null,
      advertisers: [], display_brands: [], date_interval: null, profile_year: null,
      active_week_threshold: null,
      options: [{ control_id: 'audience', offset: 0, limit: 100 }, { control_id: 'category', offset: 0, limit: 100 }],
      expected_generation: { published_revision: 3, reset_epoch: 2, definition_revision: 7, fingerprint: 'fp-abc' },
    })
    await choose('Audience', 'Adults 18+')
    await expectChart()
    expect(post.mock.calls[1][0]).toBe('/dashboards/managed-1/package-query')
    expect(post.mock.calls[1][1]).toEqual({ ...post.mock.calls[0][1], chart_ids: null, audience: 'Adults 18+' })
    expect(screen.getByText('Audience: Adults 18+')).toBeInTheDocument()
    expect(JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey('managed-1'))!)).toMatchObject({ selections: { audience: 'Adults 18+' } })
  })

  it('clears the audience back to options-only guidance with a usable selector', async () => {
    renderView()
    await choose('Audience', 'Adults 18+')
    await expectChart()
    await choose('Audience', 'All')
    await waitFor(() => expect(screen.getByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument())
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ audience: null, chart_ids: [] })
    await choose('Audience', 'Adults 25+')
    await expectChart()
    expect(screen.getByText('Audience: Adults 25+')).toBeInTheDocument()
  })

  it('preserves mounted controls through loading and displays only the new audience result', async () => {
    let resolve!: (value: { data: DashboardPackageQueryResponse }) => void
    const pending = new Promise<{ data: DashboardPackageQueryResponse }>((done) => { resolve = done })
    post.mockImplementation(async (_url, request) => request.audience === 'Adults 25+' ? pending : { data: makeResponse(request) })
    renderView()
    await choose('Audience', 'Adults 18+')
    await expectChart()
    const audience = screen.getByRole('combobox', { name: 'Audience' })
    const category = screen.getByRole('combobox', { name: 'Category' })
    await choose('Audience', 'Adults 25+')
    expect(screen.getByText(MANAGED_LOADING_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Audience' })).toBe(audience)
    expect(screen.getByRole('combobox', { name: 'Category' })).toBe(category)
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    act(() => { resolve({ data: makeResponse({ audience: 'Adults 25+' }) }) })
    await expectChart()
    expect(screen.getByText('Audience: Adults 25+')).toBeInTheDocument()
    expect(screen.queryByText('Audience: Adults 18+')).not.toBeInTheDocument()
  })

  it('recovers from an empty result by changing the section filter', async () => {
    post.mockImplementation((_url, request) => Promise.resolve({ data: { ...makeResponse(request), ...(request.category === 'Empty' ? { charts: [] } : {}) } }))
    renderView()
    await choose('Audience', 'Adults 18+')
    await expectChart()
    const category = screen.getByRole('combobox', { name: 'Category' })
    await choose('Category', 'Empty')
    expect(await screen.findByText(MANAGED_EMPTY_DATA_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Category' })).toBe(category)
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    await choose('Category', 'Retail')
    await expectChart()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ category: 'Retail', audience: 'Adults 18+', chart_ids: null })
  })

  it.each([422, 503, 500])('retains usable accepted controls after a %i failure and recovers by changing a filter', async (status) => {
    post.mockImplementation((_url, request) => {
      if (request.category === 'Broken') return Promise.reject(apiError(status, ErrorCode.VALIDATION_ERROR))
      return Promise.resolve({ data: makeResponse(request) })
    })
    renderView()
    await choose('Audience', 'Adults 18+')
    await expectChart()
    const category = screen.getByRole('combobox', { name: 'Category' })
    await choose('Category', 'Broken')
    expect(await screen.findByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Category' })).toBe(category)
    expect(screen.queryByTestId('managed-chart-card-annual')).not.toBeInTheDocument()
    await choose('Category', 'Retail')
    await expectChart()
    expect(screen.queryByText(MANAGED_QUERY_FAILED_MESSAGE)).not.toBeInTheDocument()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ category: 'Retail' })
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
    await expectChart()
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
    await expectChart()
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
    await expectChart()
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
    await expectChart()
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
    expect(get).toHaveBeenCalledWith('/dashboards/managed-1', { skipErrorToast: true })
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
