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
import { MANAGED_SELECT_ALL_FAILED_MESSAGE } from '../ui/managed/ManagedDashboardFilters'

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
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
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

const brandCandidates = [
  ...Array.from({ length: 205 }, (_, index) => `brand-${String(index).padStart(3, '0')}`),
  '__select_all__', '__clear_all__',
]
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

function selectionResponse(request: DashboardPackageQueryRequest): DashboardPackageQueryResponse {
  const response = makeResponse(request)
  const selected = request.display_brands ?? []
  const candidates = brandCandidates.filter((value) => !selected.includes(value))
  const control = request.options?.find((option) => option.control_id === 'brands')
  const offset = control?.offset ?? 0
  const limit = control?.limit ?? 100
  return { ...response, options: [
    ...response.options,
    {
      control_id: 'brands', offset, limit, total_count: candidates.length,
      values: candidates.slice(offset, offset + limit).map((value) => ({ value, label: `Label ${value}` })),
      validity: { control_id: 'brands', valid: selected.filter((value) => ['saved', ...brandCandidates].includes(value)), invalid: [] },
    },
  ] }
}

function storedBrands(): string[] {
  const stored = JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey('managed-1'))!) as { selections: { brands: string[] } }
  return stored.selections.brands
}

async function toggleBrand(label: string) {
  const user = userEvent.setup()
  await user.click(await screen.findByRole('combobox', { name: 'Display brands' }))
  await user.click(await screen.findByRole('option', { name: label }))
  expect(screen.getByRole('listbox')).toContainElement(document.activeElement as HTMLElement)
  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
}

beforeEach(() => {
  sessionStorage.clear()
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
      const page = response.options.find((option) => option.control_id === 'brands')!
      const candidates = ['brand-000', 'brand-001'].filter((value) => !(request.display_brands ?? []).includes(value))
      page.values = candidates.map((value) => ({ value, label: `Label ${value}` }))
      page.total_count = candidates.length
      return Promise.resolve({ data: response })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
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
    await waitFor(() => expect(storedBrands()).toEqual(['saved', 'brand-000']))
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['brand-000', 'saved'])
    await screen.findByRole('option', { name: 'brand-000' })
    expect(screen.getByRole('listbox')).toContainElement(document.activeElement as HTMLElement)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(trigger).toHaveFocus()
    await expectChart()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('option', { name: 'brand-000' })).toHaveFocus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(storedBrands()).toEqual(['saved']))
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['saved'])
    await screen.findByRole('option', { name: 'Label brand-000' })
    expect(screen.getByRole('listbox')).toContainElement(document.activeElement as HTMLElement)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(trigger).toHaveFocus()
    await expectChart()
  }, 15_000)

  it('loads candidates beyond 200 without chart requests, then selects a late candidate and deselects an excluded valid value', async () => {
    const user = userEvent.setup()
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await expectChart()
    const chartReads = post.mock.calls.filter((call) => call[1].chart_ids === null).length
    await user.click(screen.getByRole('button', { name: 'Load more' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Load more' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: 'Load more' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument())
    expect(post.mock.calls.filter((call) => call[1].chart_ids === null)).toHaveLength(chartReads)
    expect(post.mock.calls.slice(-2).map((call) => call[1])).toEqual([
      expect.objectContaining({ chart_ids: [], options: [{ control_id: 'brands', offset: 100, limit: 100 }] }),
      expect.objectContaining({ chart_ids: [], options: [{ control_id: 'brands', offset: 200, limit: 100 }] }),
    ])
    await toggleBrand('Label brand-204')
    await expectChart()
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['brand-204', 'saved'])
    await toggleBrand('saved')
    await expectChart()
    expect(storedBrands()).toEqual(['brand-204'])
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['brand-204'])
  }, 15_000)

  it('commits the sorted complete union, repeats idempotently, permits individual deselection and clears exactly', async () => {
    const user = userEvent.setup()
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    const expected = ['saved', ...brandCandidates].sort()
    await waitFor(() => expect(storedBrands()).toEqual(expected))
    await expectChart()
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(expected)
    const enumerations = post.mock.calls.filter((call) => call[1].chart_ids?.length === 0 && call[1].options?.[0].limit === 200)
    expect(enumerations.map((call) => call[1].options![0].offset)).toEqual([0, 200])
    screen.getByRole('button', { name: 'Select all' }).focus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Select all' })).toBeEnabled())
    expect(storedBrands()).toEqual(expected)
    await toggleBrand('saved')
    await waitFor(() => expect(storedBrands()).toEqual(brandCandidates.slice().sort()))
    await expectChart()
    screen.getByRole('button', { name: 'Clear' }).focus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(storedBrands()).toEqual([]))
    await expectChart()
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual([])
  }, 15_000)

  it.each(['__select_all__', '__clear_all__'])('deliberately selects legal source value %s without invoking an action', async (value) => {
    const candidates = brandCandidates.slice()
    // Put legal source strings on the first page for deliberate menu selection.
    post.mockImplementation((_url, request) => {
      const response = selectionResponse(request)
      const page = response.options.find((option) => option.control_id === 'brands')!
      page.values = [{ value, label: value }, ...page.values.filter((option) => option.value !== value)]
      return Promise.resolve({ data: response })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await expectChart()
    await toggleBrand(value)
    await expectChart()
    expect(storedBrands()).toEqual(['saved', value])
    expect(post.mock.calls.at(-1)?.[1].display_brands).toEqual(['saved', value].sort())
    expect(post.mock.calls.some((call) => call[1].options?.[0].limit === 200)).toBe(false)
    expect(brandCandidates).toEqual(candidates)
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
    if (kind === 'select_all') await waitFor(() => expect(storedBrands()).toEqual(['saved', ...brandCandidates].sort()))
    else {
      await user.click(screen.getByRole('combobox', { name: 'Display brands' }))
      expect(screen.getByRole('option', { name: 'Label brand-199' })).toBeInTheDocument()
      await user.keyboard('{Escape}')
    }
  }, 15_000)

  it('aborts a deferred Select all on Clear and ignores its late success', async () => {
    const user = userEvent.setup()
    let resolve!: (value: { data: DashboardPackageQueryResponse }) => void
    let pendingRequest!: DashboardPackageQueryRequest
    let signal: AbortSignal | undefined
    post.mockImplementation((_url, request, config) => {
      if (request.options?.[0].limit === 200) {
        pendingRequest = request
        signal = config.signal
        return new Promise((done) => { resolve = done })
      }
      return Promise.resolve({ data: selectionResponse(request) })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    await waitFor(() => expect(signal).toBeDefined())
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    await expectChart()
    expect(signal?.aborted).toBe(true)
    act(() => { resolve({ data: selectionResponse(pendingRequest) }) })
    await waitFor(() => expect(storedBrands()).toEqual([]))
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it.each(['select_all', 'load_more'] as const)('cancels deferred %s when a filter replaces the context', async (kind) => {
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
    await expectChart()
    await user.click(screen.getByRole('button', { name: kind === 'select_all' ? 'Select all' : 'Load more' }))
    await waitFor(() => expect(signal).toBeDefined())
    await choose('Category', 'Retail')
    await expectChart()
    expect(signal?.aborted).toBe(true)
    act(() => { resolve({ data: selectionResponse(pendingRequest) }) })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Select all' })).toBeEnabled())
    expect(storedBrands()).toEqual(['saved'])
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('combobox', { name: 'Display brands' }))
    expect(screen.queryByRole('option', { name: 'Label brand-199' })).not.toBeInTheDocument()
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
      const response = selectionResponse(request)
      if (change === 'first_publication') response.generation.published_revision = null
      if (request.options?.[0].limit === 200) {
        pendingRequest = request
        signal = config.signal
        return new Promise((done) => { resolve = done })
      }
      return Promise.resolve({ data: response })
    })
    const view = renderView(dashboard)
    await choose('Audience', 'Adults 18+')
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
    act(() => { resolve({ data: selectionResponse(pendingRequest) }) })
    await waitFor(() => expect(storedBrands()).toEqual(['saved']))
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('does not let a superseded completion clear the newer operation busy state', async () => {
    const user = userEvent.setup()
    const pending: { request: DashboardPackageQueryRequest; signal?: AbortSignal; resolve: (value: { data: DashboardPackageQueryResponse }) => void }[] = []
    post.mockImplementation((_url, request, config) => {
      if (request.options?.[0].limit === 200 && request.options[0].offset === 0) {
        return new Promise((resolve) => { pending.push({ request, signal: config.signal, resolve }) })
      }
      return Promise.resolve({ data: selectionResponse(request) })
    })
    renderView(makeBrandsDashboard())
    await choose('Audience', 'Adults 18+')
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    await waitFor(() => expect(pending).toHaveLength(1))
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    await expectChart()
    await user.click(screen.getByRole('button', { name: 'Select all' }))
    await waitFor(() => expect(pending).toHaveLength(2))
    expect(pending[0].signal?.aborted).toBe(true)
    act(() => { pending[0].resolve({ data: selectionResponse(pending[0].request) }) })
    expect(screen.getByRole('button', { name: 'Select all' })).toBeDisabled()
    expect(pending[1].signal?.aborted).toBe(false)
    act(() => { pending[1].resolve({ data: selectionResponse(pending[1].request) }) })
    await waitFor(() => expect(storedBrands()).toEqual(brandCandidates.slice().sort()))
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
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toEqual({ ...discovery, measure: 'rating_30' }))
    expect(selector).toHaveTextContent('Standardized rating')
    expect(selector).toHaveFocus()
    await choose('Audience', 'Adults 18+')
    await expectChart()
    expect(post.mock.calls.at(-1)?.[0]).toBe('/dashboards/managed-1/package-query')
    expect(post.mock.calls.at(-1)?.[1]).toEqual({ ...discovery, measure: 'rating_30', audience: 'Adults 18+', chart_ids: null })
    expect(JSON.parse(sessionStorage.getItem(managedSelectionsStorageKey('managed-1'))!)).toMatchObject({ selections: { measure: 'rating_30' } })
  })

  it('tabs to named period slider endpoints and debounces a complete civil interval into the host payload', async () => {
    const user = userEvent.setup()
    const dashboard = makeDashboard()
    const snapshot = dashboard.config.package_binding!.snapshot
    snapshot.filters.push({ id: 'period', label: 'Period', kind: 'date_interval', binding: 'row', field: 'date', scope: 'global', chart_ids: [], default_policy: 'loaded_range', synchronized_slider: true })
    snapshot.layout.top_filter_ids.push('period')
    renderView(dashboard)
    await choose('Audience', 'Adults 18+')
    await expectChart()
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
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toEqual({
      ...before, date_interval: { start: '2026-01-02', end: '2026-01-30' },
    }))
    expect(start).toHaveAttribute('aria-valuetext', '2026-01-02')
    expect(end).toHaveAttribute('aria-valuetext', '2026-01-30')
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
    expect(await screen.findByText('Current ISO period: 2025-12-29 to 2026-01-18')).toBeVisible()
    expect(screen.getByText('Prior ISO period: 2024-12-30 to 2025-01-19')).toBeVisible()
    expect(screen.getByText('ISO scope: 2026 ISO W1–W3 (current partial week: no)')).toBeVisible()
    expect(screen.getByText('Reference: 2026-01-18 (Europe/Podgorica)')).toBeVisible()
    expect(screen.queryByText(/Profile year/)).not.toBeInTheDocument()
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ audience: 'Adults 18+', chart_ids: null })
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
    await user.click(await screen.findByText('Weekly comparison periods (1)'))
    expect(screen.getByRole('listitem')).toHaveTextContent('Full week: 2026-01-05 to 2026-01-11; Effective current: 2026-01-05 to 2026-01-06; Current partial week: yes; Prior full week: 2025-01-06 to 2025-01-12')
    expect(screen.getByRole('listitem')).toBeVisible()
  })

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
