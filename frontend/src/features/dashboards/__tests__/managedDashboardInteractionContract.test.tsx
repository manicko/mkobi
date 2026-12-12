/**
 * The shared managed surface's interaction contract (task 377, plan 96 5.E).
 *
 * This suite drives the shared V2 host over one minimal package definition -
 * four platform controls and one chart - so it asserts the platform contract
 * rather than a shipped dashboard's chart inventory or filter names. Every
 * template renders through this host, so a rule protected here is protected for
 * every template; the transport is mocked at the managed query boundary (the
 * shared Axios instance the managed API sends through), so no live backend or
 * network is involved.
 *
 * The rules are asserted as order and causality, never as a wall-clock budget:
 * a draft edit reaches no chart request and no plot render, rapid edits across
 * several controls stay inside the draft, only the controls a published
 * `context_slots` declaration names are re-read, Apply follows established
 * evidence rather than a pending request, a superseded answer cannot overwrite
 * newer state or evidence, and an applied change re-plots once while the export
 * capture names the applied selection.
 *
 * The plot counter is the shared test-only counter the render-isolation suites
 * read (task 369): it reproduces `react-plotly.js`'s re-plot predicate at that
 * boundary, so a zero there means "no `Plotly.react` call", not "no render".
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { DashboardDetail } from '../../../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryRequest,
  DashboardPackageQueryResponse,
  OptionPage,
  QueryOptionControl,
} from '../../../shared/types/managedDashboard.types'
import type { OptionContextSlot } from '../../../shared/types/enums'
import { authIdentityQueryKey } from '../../../shared/auth/identity'
import { beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import type { ManagedExportCaptureInput, ManagedExportCaptureResult } from '../model/managedDashboardExport'
import type { ManagedExportCaptureTarget } from '../model/managedDashboardExportSnapshot'
import { captureManagedExportSnapshot } from '../model/managedDashboardExport'
import {
  buildManagedGeneration,
  MANAGED_AUDIENCE_REQUIRED_MESSAGE,
} from '../ui/managed/managedDashboardViewState'
import { ManagedDashboardView } from '../ui/managed/ManagedDashboardView'
import {
  readPlotRenderCount,
  readPlotRenderHistory,
  resetPlotRenderCount,
} from '../../../test/plotRenderCounter'

const DASHBOARD_ID = 'contract-dashboard'
const ACTOR_ID = 'contract-actor'
const CHART_ID = 'volume'

/** The values the suite selects; none is a shipped template's filter value. */
const AUDIENCE = 'Audience A'
const CATEGORY = 'Category A'
const ENTITY = 'Entity One'

/**
 * The declared candidates per control, shaped exactly like a server page.
 *
 * The mode control's labels are its stable wire values (`brand`, `advertiser`)
 * because a parameter control's identifier is the value the request carries.
 */
const CANDIDATES: Readonly<Record<string, readonly string[]>> = {
  audience: ['Audience A', 'Audience B'],
  category: ['Category A', 'Category B'],
  mode: ['brand', 'advertiser'],
  entities: ['Entity One', 'Entity Two'],
}

/**
 * The published dependency declaration the fixture's responses carry.
 *
 * These are the server's `context_slots` (task 374), restated so the suite
 * consumes the declaration the wire carries instead of the client fail-safe:
 * the entity candidates read the audience, categories, interval and dimension
 * mode, the audience and entities read the categories, and no control reads the
 * entity ids or the mode alone. Every dependency the suite asserts is therefore
 * a declared one.
 */
const DECLARED_CONTEXT_SLOTS: Readonly<Record<string, readonly OptionContextSlot[]>> = {
  audience: ['category_ids', 'date_interval'],
  category: ['audience', 'date_interval'],
  mode: [],
  entities: ['audience', 'category_ids', 'date_interval', 'dimension_mode'],
}

const { post, get, captureRecords } = vi.hoisted(() => ({
  post: vi.fn<(
    url: string,
    body: DashboardPackageQueryRequest,
    config: { signal?: AbortSignal; skipErrorToast?: boolean; skipAuthRefresh?: boolean; authSessionRevision?: number },
  ) => Promise<{ data: DashboardPackageQueryResponse }>>(),
  get: vi.fn<(url: string, config: { signal?: AbortSignal; skipErrorToast?: boolean; skipAuthRefresh?: boolean;
    authSessionRevision?: number }) => Promise<{ data: DashboardDetail }>>(),
  /** Every capture the export action projects, recorded at the command's port. */
  captureRecords: [] as Array<{
    input: ManagedExportCaptureInput
    target: ManagedExportCaptureTarget
    result: ManagedExportCaptureResult
  }>,
}))

vi.mock('../../../shared/api/axiosInstance', () => ({ default: { post, get } }))
vi.mock('../../../shared/auth/tokenStore', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../../shared/auth/tokenStore')>(), useAuthToken: () => 'test-token',
}))
// The shared plot counter (task 369) at the only boundary a plot can happen.
vi.mock('react-plotly.js', async () => (await import('../../../test/plotRenderCounter')).createPlotlyMockModule())
// Record the capture input the export action reads, while keeping 004's real
// projection and its typed result for the action's own pre-flight.
vi.mock('../model/managedDashboardExportSnapshot', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../model/managedDashboardExportSnapshot')>()
  return {
    ...actual,
    captureManagedExportSnapshot: (
      input: ManagedExportCaptureInput,
      target: ManagedExportCaptureTarget,
    ) => {
      const result = actual.captureManagedExportSnapshot(input, target)
      captureRecords.push({ input, target, result })
      return result
    },
  }
})

/** The minimal package definition: one chart, four platform controls. */
function contractDashboard(): DashboardDetail {
  return {
    id: DASHBOARD_ID,
    name: 'Contract Dashboard',
    description: null,
    config: {
      graph_types: [],
      package_binding: {
        package_key: 'contract-fixture',
        schema_version: 1,
        version: '1.0.0',
        processor_key: 'contract-fixture',
        processor_version: 1,
        fingerprint: 'contract-fingerprint',
        data_contract_fingerprint: 'contract-data-fingerprint',
        definition_revision: 4,
        runtime_ids: {},
        snapshot: {
          manifest: {
            key: 'contract-fixture',
            schema_version: 1,
            version: '1.0.0',
            title: 'Contract Fixture',
            processor: 'contract-fixture',
            processor_version: 1,
            required_capabilities: ['entity_scope_v2'],
            files: {
              processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout',
            },
          },
          processing: {
            delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
            fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
            eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [],
            unknown_prime_label: 'Unknown', ratings_are_supplied_sums: true,
            multiply_ratings_by_quantity: false, preserve_zero_duration: true,
          },
          metrics: {
            default: 'rating',
            duration_scale_seconds: 30,
            duration_families: [],
            measures: [{
              id: 'rating', label: 'Rating', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum',
            }],
          },
          charts: [{
            id: CHART_ID, code: 'volume', title: 'Volume', kind: 'stacked_bar',
            orientation: 'v', period: 'calendar_year', dimensions: ['year', 'group'],
            measure_ids: ['rating'], denominator: 'none', segment_labels: 'absolute',
          }],
          filters: [
            {
              id: 'audience', label: 'Audience', kind: 'select', binding: 'row', field: 'audience',
              scope: 'global', chart_ids: [], required: true, default_policy: 'require_choice',
            },
            {
              id: 'category', label: 'Category', kind: 'multiselect', binding: 'row', field: 'category',
              scope: 'global', chart_ids: [], default_policy: 'all',
            },
            {
              id: 'mode', label: 'Entity type', kind: 'select', binding: 'parameter',
              parameter: 'dimension_mode', scope: 'global', chart_ids: [], default: 'brand',
            },
            {
              id: 'entities', label: 'Entities', kind: 'multiselect', binding: 'parameter',
              parameter: 'entity_ids', scope: 'global', chart_ids: [], default_policy: 'all',
            },
          ],
          layout: {
            top_filter_ids: ['audience', 'category', 'mode', 'entities'],
            sections: [{ id: 'overview', chart_ids: [CHART_ID], filter_ids: [] }],
            stack_on_narrow_screens: true,
          },
        },
      },
      package_data_state: { published_revision: 2, reset_epoch: 0, status: 'compatible' },
    },
    permission: 'view',
    layout_id: null,
    layout: null,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  }
}

/** The selection each control currently holds, derived from the request. */
function selectedValues(request: DashboardPackageQueryRequest): Record<string, string[]> {
  const scope = request.entity_scope
  return {
    audience: request.audience ? [request.audience] : [],
    category: scope?.category_ids ?? [],
    mode: scope?.dimension_mode ? [scope.dimension_mode] : [],
    entities: scope?.entity_ids ?? [],
  }
}

/** One server-shaped option page over the declared candidate relation. */
function optionPage(
  window: QueryOptionControl,
  selected: Readonly<Record<string, string[]>>,
): OptionPage {
  const candidates = CANDIDATES[window.control_id] ?? []
  const selectedValues = selected[window.control_id] ?? []
  return {
    control_id: window.control_id,
    offset: window.offset,
    limit: window.limit,
    total_count: candidates.length,
    values: candidates
      .slice(window.offset, window.offset + window.limit)
      .map((value) => ({ value, label: value })),
    validity: {
      control_id: window.control_id,
      valid: selectedValues.filter((value) => candidates.includes(value)),
      invalid: selectedValues.filter((value) => !candidates.includes(value)),
    },
  }
}

/** One complete chart result for the single declared chart. */
function chartResult(request: DashboardPackageQueryRequest): ChartResult {
  return {
    chart_id: CHART_ID,
    status: 'complete',
    scope: {
      audience: request.audience ?? null,
      category: request.entity_scope?.category_ids?.[0] ?? null,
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
      prior_date_start: null,
      prior_date_end: null,
      prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:contract', value: 'Contract', label: 'Contract' }],
    rows: [{
      key: { year: 2026, group: 'brand:contract' },
      values: { value: { value: 42, reason: null } },
    }],
    comparisons: [],
    annotations: [],
    scatter_points: [],
    scatter_summaries: [],
    true_row_count: 1,
    returned_row_count: 1,
    unavailable_reason: null,
  }
}

/** The response to one request, echoing the selection and the declaration. */
function contractResponse(
  request: DashboardPackageQueryRequest,
  dashboard: DashboardDetail,
): DashboardPackageQueryResponse {
  const binding = dashboard.config.package_binding!
  const selected = selectedValues(request)
  return {
    generation: buildManagedGeneration(dashboard.id, binding, dashboard.config.package_data_state),
    ...(request.entity_scope ? { entity_scope: request.entity_scope } : {}),
    context: {
      measures: {
        selected: 'rating', selected_label: 'Rating', family: 'ordinary', standardized: false,
        catalog: [{ id: 'rating', label: 'Rating', family: 'ordinary', standardized: false }],
      },
      controls: binding.snapshot.filters.map((filter) => ({
        control_id: filter.id,
        label: filter.label,
        kind: filter.kind,
        scope: filter.scope,
        binding: filter.binding,
        default_policy: filter.default_policy ?? null,
        default: filter.default ?? null,
        multiple: filter.multiple ?? false,
        required: filter.required ?? false,
        context_slots: [...(DECLARED_CONTEXT_SLOTS[filter.id] ?? [])],
      })),
      business_timezone: 'Europe/Podgorica',
      reference_date: '2026-01-31',
    },
    charts: (request.chart_ids ?? []).map(() => chartResult(request)),
    options: (request.options ?? []).map((window) => optionPage(window, selected)),
    coverage: {
      coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31',
      observed_date_count: 3, observed_gaps: false,
    },
    total_returned_rows: (request.chart_ids ?? []).length,
    output_limit_reached: false,
  }
}

const clients: QueryClient[] = []
let sessionRevision = 0

function renderContract(dashboard: DashboardDetail = contractDashboard()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const authority = { actorId: ACTOR_ID, sessionRevision }
  client.setQueryData(authIdentityQueryKey(sessionRevision), { id: ACTOR_ID })
  clients.push(client)
  const result = render(
    <QueryClientProvider client={client}>
      <ManagedDashboardView dashboardId={DASHBOARD_ID} dashboard={dashboard} authority={authority} />
    </QueryClientProvider>,
  )
  return { ...result, client, authority, dashboard }
}

/** Open one control's own listbox and pick one value, then close the menu. */
async function pick(label: string, value: string): Promise<void> {
  const user = userEvent.setup()
  await user.click(await screen.findByRole('combobox', { name: label }))
  const listbox = await screen.findByRole('listbox', { name: label })
  await user.click(await within(listbox).findByRole('option', { name: value }))
  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
}

/** Click the panel's single Apply affordance once it is available. */
async function apply(): Promise<void> {
  const user = userEvent.setup()
  const button = screen.getByTestId('managed-apply')
  await waitFor(() => expect(button).toBeEnabled())
  await user.click(button)
}

/** Every chart-bearing request, in dispatch order. */
const chartReads = (from = 0): DashboardPackageQueryRequest[] => post.mock.calls.slice(from)
  .map(([, body]) => body).filter((body) => (body.chart_ids?.length ?? 0) > 0)

/** Every request that asks for option pages, in dispatch order. */
const optionReads = (from = 0): DashboardPackageQueryRequest[] => post.mock.calls.slice(from)
  .map(([, body]) => body).filter((body) => (body.options?.length ?? 0) > 0)

/** The control ids one option request asks for, in declared order. */
const requestedControls = (request: DashboardPackageQueryRequest): string[] =>
  (request.options ?? []).map((window) => window.control_id)

/** Render the surface, choose the required audience and promote it once. */
async function renderApplied(): Promise<DashboardDetail> {
  const dashboard = contractDashboard()
  post.mockImplementation((_url, request) => Promise.resolve({ data: contractResponse(request, dashboard) }))
  renderContract(dashboard)

  await screen.findByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)
  await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeDisabled())
  await pick('Audience', AUDIENCE)
  await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
  await apply()

  await screen.findByTestId(`managed-chart-card-${CHART_ID}`)
  await waitFor(() => expect(readPlotRenderCount()).toBeGreaterThan(0))
  await waitFor(() => expect(screen.queryByTestId('managed-charts-updating')).not.toBeInTheDocument())
  return dashboard
}

/** One option read the suite holds open, in the order it was dispatched. */
interface HeldRead {
  readonly request: DashboardPackageQueryRequest
  resolve: (value: { data: DashboardPackageQueryResponse }) => void
}

/** Hold every option read open; chart and empty-scope reads still settle. */
function holdOptionReads(dashboard: DashboardDetail): HeldRead[] {
  const held: HeldRead[] = []
  post.mockImplementation((_url, request) => {
    if ((request.options?.length ?? 0) === 0) {
      return Promise.resolve({ data: contractResponse(request, dashboard) })
    }
    return new Promise((resolve) => {
      held.push({ request, resolve })
    })
  })
  return held
}

/** The latest PDF capture the export action projected, if any. */
function latestPdfCapture() {
  return captureRecords.filter((record) => record.target.kind === 'pdf').at(-1) ?? null
}

/**
 * The frozen export metadata the recorded capture produces.
 *
 * A market-only PNG needs no structure year, so the real projection runs on the
 * very input the action read and names the selection an artifact would embed.
 */
function capturedMetadata(input: ManagedExportCaptureInput) {
  const projected = captureManagedExportSnapshot(input, { kind: 'png', chartId: CHART_ID })
  return projected.ok ? projected.snapshot.metadata : null
}

beforeEach(() => {
  sessionStorage.clear()
  localStorage.clear()
  resetPlotRenderCount()
  captureRecords.length = 0
  post.mockReset()
  get.mockReset()
  sessionRevision = beginAuthenticatedSession('test-token')
})

afterEach(() => {
  clients.splice(0).forEach((client) => client.clear())
})

/** Those cases drive the real host through several menus and settle. */
const INTERACTION_TIMEOUT_MS = 30_000

describe('managed dashboard interaction contract (task 377)', () => {
  it('a draft edit issues no chart read and produces no plot render while the applied inputs stand', async () => {
    await renderApplied()
    const chartBaseline = chartReads().length
    const optionBaseline = optionReads().length
    const renders = readPlotRenderCount()
    const plottedFigure = readPlotRenderHistory().at(-1)?.data

    await pick('Entities', ENTITY)
    // The edit issues exactly its own candidate page and nothing else.
    await waitFor(() => expect(optionReads()).toHaveLength(optionBaseline + 1))

    expect(chartReads().length).toBe(chartBaseline)
    expect(readPlotRenderCount()).toBe(renders)
    // No figure was reconstructed and handed to the plot boundary either.
    expect(readPlotRenderHistory().at(-1)?.data).toBe(plottedFigure)
  }, INTERACTION_TIMEOUT_MS)

  it('rapid edits across three controls never reach a chart read or a plot render between them', async () => {
    await renderApplied()
    const chartBaseline = chartReads().length
    const renders = readPlotRenderCount()

    await pick('Entities', ENTITY)
    expect(chartReads().length).toBe(chartBaseline)
    expect(readPlotRenderCount()).toBe(renders)

    await pick('Category', CATEGORY)
    expect(chartReads().length).toBe(chartBaseline)
    expect(readPlotRenderCount()).toBe(renders)

    // The mode edit also clears the draft's entity ids; the draft stays local.
    await pick('Entity type', 'advertiser')
    expect(chartReads().length).toBe(chartBaseline)
    expect(readPlotRenderCount()).toBe(renders)
  }, INTERACTION_TIMEOUT_MS)

  it('re-reads no declared dependent on an entity toggle and keeps Apply available', async () => {
    await renderApplied()
    const baseline = post.mock.calls.length

    await pick('Entities', ENTITY)
    await waitFor(() => expect(optionReads(baseline)).toHaveLength(1))

    const [read] = optionReads(baseline)
    // `entity_ids` is declared by no control, so the only read is the edited
    // control's own display page; no dependent is revalidated.
    expect(requestedControls(read)).toEqual(['entities'])
    expect(read.entity_scope?.entity_ids).toEqual([ENTITY])
    expect(chartReads(baseline)).toEqual([])
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()
  }, INTERACTION_TIMEOUT_MS)

  it('re-reads exactly the entity control on a dimension-mode edit', async () => {
    await renderApplied()
    const baseline = post.mock.calls.length

    await pick('Entity type', 'advertiser')
    await waitFor(() => expect(optionReads(baseline)).toHaveLength(1))

    const [read] = optionReads(baseline)
    expect(requestedControls(read)).toEqual(['entities'])
    expect(read.entity_scope).toMatchObject({ dimension_mode: 'advertiser', entity_ids: [] })
    expect(chartReads(baseline)).toEqual([])
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
  }, INTERACTION_TIMEOUT_MS)

  it('re-reads exactly the declared dependents of a category edit and blocks while they are unknown', async () => {
    const dashboard = await renderApplied()
    const baseline = post.mock.calls.length
    const held = holdOptionReads(dashboard)

    await pick('Category', CATEGORY)
    await waitFor(() => expect(held).toHaveLength(1))

    const [read] = held
    // Exactly the controls whose published declaration names `category_ids`.
    expect(requestedControls(read.request)).toEqual(['audience', 'entities'])
    expect(requestedControls(read.request)).not.toContain('category')
    expect(read.request.entity_scope?.category_ids).toEqual([CATEGORY])
    expect(chartReads(baseline)).toEqual([])

    // The affected audience selection is unknown, so Apply is blocked and says so.
    expect(screen.getByTestId('managed-apply-pending')).toBeInTheDocument()
    expect(screen.getByTestId('managed-apply')).toBeDisabled()

    await act(async () => {
      read.resolve({ data: contractResponse(read.request, dashboard) })
      await Promise.resolve()
    })
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()
  }, INTERACTION_TIMEOUT_MS)

  it('keeps Apply available while a pending request concerns no affected selection', async () => {
    const dashboard = await renderApplied()
    const held = holdOptionReads(dashboard)

    await pick('Entities', ENTITY)
    await waitFor(() => expect(held).toHaveLength(1))

    // The in-flight read only refreshes the edited control's own candidate list;
    // no selected value depends on it, so the gate stays open.
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
    expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument()

    await act(async () => {
      held[0].resolve({ data: contractResponse(held[0].request, dashboard) })
      await Promise.resolve()
    })
    await waitFor(() => expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument())
    expect(screen.getByTestId('managed-apply')).toBeEnabled()
  }, INTERACTION_TIMEOUT_MS)

  it('blocks Apply outright when an affected value is reported invalid', async () => {
    const dashboard = await renderApplied()
    const chartBaseline = chartReads().length
    const held = holdOptionReads(dashboard)

    await pick('Category', CATEGORY)
    await waitFor(() => expect(held).toHaveLength(1))
    const [read] = held

    const answer = contractResponse(read.request, dashboard)
    answer.options = answer.options.map((page) => page.control_id === 'audience'
      ? { ...page, validity: { control_id: 'audience', valid: [], invalid: [AUDIENCE] } }
      : page)

    await act(async () => {
      read.resolve({ data: answer })
      await Promise.resolve()
    })
    // The answer settled, so this is a known rejection, not a pending check.
    await waitFor(() => expect(screen.queryByTestId('managed-apply-pending')).not.toBeInTheDocument())
    expect(screen.getByTestId('managed-apply')).toBeDisabled()
    expect(chartReads().length).toBe(chartBaseline)
  }, INTERACTION_TIMEOUT_MS)

  it('never lets a superseded answer overwrite newer state or evidence', async () => {
    const dashboard = await renderApplied()
    const held = holdOptionReads(dashboard)
    const user = userEvent.setup()

    await pick('Category', CATEGORY)
    await waitFor(() => expect(held).toHaveLength(1))
    // A second edit supersedes the first before its answer arrives.
    await pick('Category', 'Category B')

    // The scope admits one read at a time, so the newer read waits behind the
    // stale one and answers the latest draft only after it is released.
    const stale = contractResponse(held[0].request, dashboard)
    stale.options = stale.options.map((page) => page.control_id === 'audience'
      ? {
        ...page,
        values: [{ value: 'Sentinel', label: 'Sentinel' }],
        validity: { control_id: 'audience', valid: ['Sentinel'], invalid: [AUDIENCE] },
      }
      : page)
    await act(async () => {
      held[0].resolve({ data: stale })
      await Promise.resolve()
    })

    await waitFor(() => expect(held).toHaveLength(2))
    // The stale answer established no evidence: the newer draft is still unknown.
    expect(screen.getByTestId('managed-apply')).toBeDisabled()
    expect(screen.queryByTestId('managed-apply-pending')).toBeInTheDocument()

    await act(async () => {
      held[1].resolve({ data: contractResponse(held[1].request, dashboard) })
      await Promise.resolve()
    })
    await waitFor(() => expect(screen.getByTestId('managed-apply')).toBeEnabled())

    // The superseded page never reached the audience control.
    await user.click(screen.getByRole('combobox', { name: 'Audience' }))
    const listbox = await screen.findByRole('listbox', { name: 'Audience' })
    expect(within(listbox).queryByRole('option', { name: 'Sentinel' })).not.toBeInTheDocument()
    await user.keyboard('{Escape}')
  }, INTERACTION_TIMEOUT_MS)

  it('re-plots each chart once on an applied change and captures the applied selection, not the draft', async () => {
    await renderApplied()
    const chartBaseline = chartReads().length
    const renders = readPlotRenderCount()
    const settledCapture = latestPdfCapture()
    expect(settledCapture).not.toBeNull()
    expect(capturedMetadata(settledCapture!.input)?.entity_ids).toEqual([])

    // A draft edit moves nothing the export may record.
    await pick('Entities', ENTITY)
    expect(chartReads().length).toBe(chartBaseline)
    expect(readPlotRenderCount()).toBe(renders)
    expect(latestPdfCapture()?.input).toBe(settledCapture!.input)
    expect(capturedMetadata(latestPdfCapture()!.input)?.entity_ids).toEqual([])

    // The applied change is the only promotion, and it re-plots the chart once.
    await apply()
    await waitFor(() => expect(chartReads().length).toBe(chartBaseline + 1))
    await waitFor(() => expect(readPlotRenderCount()).toBe(renders + 1))
    await waitFor(() => expect(latestPdfCapture()?.input).not.toBe(settledCapture!.input))

    const appliedCapture = latestPdfCapture()
    expect(appliedCapture).not.toBeNull()
    const metadata = capturedMetadata(appliedCapture!.input)
    expect(metadata?.audience_id).toBe(AUDIENCE)
    expect(metadata?.entity_ids).toEqual([ENTITY])
  }, INTERACTION_TIMEOUT_MS)
})
