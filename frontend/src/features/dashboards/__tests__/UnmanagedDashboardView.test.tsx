import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Suspense } from 'react'

// The unmanaged view is reached through a binding-less dashboard; it renders the
// real ChartRenderer and the real TableChart so that local paging and the
// server's truncation status are asserted together. Only the Plotly renderers
// and the network-bound hooks are doubled.
vi.mock('react-router-dom', () => ({
  useParams: () => ({ id: 'test-dashboard-id' }),
  useLocation: () => ({ state: {} }),
}))

/**
 * How many times the Plotly boundary was handed a figure.
 *
 * `ChartRenderer` is memoised on its graph object, so this counts a real plot
 * render: the draft-edit case asserts it does not move, and the Apply case
 * asserts it moves once for the new payload (task 376).
 */
const { plotRenders } = vi.hoisted(() => ({ plotRenders: { count: 0 } }))

vi.mock('../ui/charts/PlotlyChart', () => ({
  PlotlyChart: () => {
    plotRenders.count += 1
    return <div data-testid="plotly-chart">Chart</div>
  },
}))

vi.mock('../ui/charts/LineChart', () => ({
  LineChart: () => <div data-testid="line-chart">Line Chart</div>,
}))

vi.mock('../../upload/ui/UploadModal', () => ({
  UploadModal: () => null,
}))

interface TableGraph {
  graph_id: string
  type: string
  name: string
  data: Array<Record<string, unknown>>
  returned_rows: number
  total_rows: number
  rows_truncated: boolean
  dimensions?: string[]
  metrics?: string[]
}

interface AggregatedFixture {
  graphs: TableGraph[]
  total_rows: number
  truncated: boolean
}

// A truncated, server-bounded table: 250 rows returned, 5000 total. Paging is
// local, so this count and the page position must move independently.
const TRUNCATED_TABLE: AggregatedFixture = {
  graphs: [
    {
      graph_id: 'graph-table',
      type: 'table',
      name: 'Big Table',
      data: Array.from({ length: 250 }, (_, index) => ({
        category: `C${index + 1}`,
        value: index + 1,
      })),
      returned_rows: 250,
      total_rows: 5000,
      rows_truncated: true,
      dimensions: ['category', 'value'],
    },
  ],
  total_rows: 5000,
  truncated: true,
}

let mockAggregatedData: AggregatedFixture = TRUNCATED_TABLE

/** The dashboard detail the mocked `useDashboard` serves, per test. */
let mockDashboard: Record<string, unknown> = {
  id: 'test-dashboard-id',
  name: 'Test Dashboard',
  description: null,
  config: {},
  permission: 'view',
}

/** Every distinct aggregate request the host asked for, in order. */
let mockAggregateRequests: Array<Record<string, unknown>> = []

/** The option vocabulary a data-backed control renders. */
let mockFilterOptionValues: string[] = []

// React Query dedupes a request by its filter key. The mocked hook models that:
// it records one request per distinct key and hands back one stable payload per
// key, so a re-render alone never looks like a request or a new plot.
let mockAggregateKey: string | null = null
let mockAggregatePayload: AggregatedFixture | null = null

vi.mock('../api/dashboardApi', () => ({
  useDashboard: () => ({
    data: mockDashboard,
    isLoading: false,
    error: null,
  }),
  useAggregatedData: (
    _dashboardId: string,
    filters: Record<string, unknown>,
    _graphId?: string,
    enabled = true,
  ) => {
    if (enabled) {
      const key = JSON.stringify(filters)
      if (key !== mockAggregateKey) {
        mockAggregateKey = key
        mockAggregatePayload = {
          ...mockAggregatedData,
          graphs: mockAggregatedData.graphs.map((graph) => ({ ...graph })),
        }
        mockAggregateRequests.push(filters)
      }
    }
    return {
      data: mockAggregatePayload ?? mockAggregatedData,
      isLoading: false,
      error: null,
      dataUpdatedAt: 0,
    }
  },
  useFilterValues: () => ({
    data: { values: mockFilterOptionValues, total_values: mockFilterOptionValues.length },
  }),
  useInvalidateDashboard: () => ({
    invalidateAggregatedData: vi.fn(),
    invalidateFilterValues: vi.fn(),
  }),
}))

import { UnmanagedDashboardView } from '../ui/UnmanagedDashboardView'

const createWrapper = () => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>
      <Suspense fallback={null}>{children}</Suspense>
    </QueryClientProvider>
  )
}

const DEFAULT_DASHBOARD = {
  id: 'test-dashboard-id',
  name: 'Test Dashboard',
  description: null,
  config: {},
  permission: 'view',
}

beforeEach(() => {
  mockDashboard = DEFAULT_DASHBOARD
  mockAggregatedData = TRUNCATED_TABLE
  mockAggregateRequests = []
  mockFilterOptionValues = []
  mockAggregateKey = null
  mockAggregatePayload = null
  plotRenders.count = 0
  sessionStorage.clear()
})

describe('UnmanagedDashboardView table paging', () => {
  beforeEach(() => {
    mockAggregatedData = TRUNCATED_TABLE
  })

  it('keeps the server truncation status while the local page moves', async () => {
    const user = userEvent.setup()
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <UnmanagedDashboardView />
      </Wrapper>,
    )

    await waitFor(() => expect(screen.getByText('Big Table')).toBeInTheDocument())
    // Returned-versus-total is the server's, shown once at chart scope.
    expect(screen.getByText('Showing 250 of 5000')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Page 1 of 3')

    await user.click(screen.getByRole('button', { name: 'Next page' }))

    // The page position moved; the truncation status did not.
    expect(screen.getByRole('status')).toHaveTextContent('Page 2 of 3')
    expect(screen.getByText('Showing 250 of 5000')).toBeInTheDocument()
  })
})

describe('UnmanagedDashboardView — the ordinary truncation boundary (DP-11-B)', () => {
  /**
   * One bounded table graph whose server counters are stated independently of
   * the rows it carries, exactly as the API reports them.
   */
  function boundaryGraph(overrides: Partial<TableGraph>): TableGraph {
    return {
      graph_id: 'graph-boundary',
      type: 'table',
      name: 'Boundary Table',
      data: [{ category: 'C1', value: 1 }],
      returned_rows: 1,
      total_rows: 1,
      rows_truncated: false,
      dimensions: ['category', 'value'],
      ...overrides,
    }
  }

  function boundaryFixture(graph: TableGraph): AggregatedFixture {
    return { graphs: [graph], total_rows: graph.total_rows, truncated: graph.rows_truncated }
  }

  const rows = (count: number) =>
    Array.from({ length: count }, (_, index) => ({ category: `C${index + 1}`, value: index + 1 }))

  it('states the exact server pair at the confirmed limit', async () => {
    // The 10× ordinary shape: a 2,000-row page of a 3,260-row relation. Both
    // numbers are the server's, never the client array's, and the statement is
    // the DP-11-B wording.
    mockAggregatedData = boundaryFixture(
      boundaryGraph({
        name: 'Truncated Boundary',
        data: rows(2000),
        returned_rows: 2000,
        total_rows: 3260,
        rows_truncated: true,
      }),
    )
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <UnmanagedDashboardView />
      </Wrapper>,
    )

    await waitFor(() => expect(screen.getByText('Truncated Boundary')).toBeInTheDocument())
    expect(screen.getByText('Showing 2000 of 3260')).toBeInTheDocument()
  })

  it('states nothing when every matching row is on the response', async () => {
    // Inside capacity the server reports returned == total with
    // `rows_truncated: false`; paging is still local and the truncation
    // statement must not appear at all.
    mockAggregatedData = boundaryFixture(
      boundaryGraph({
        name: 'Complete Boundary',
        data: rows(250),
        returned_rows: 250,
        total_rows: 250,
        rows_truncated: false,
      }),
    )
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <UnmanagedDashboardView />
      </Wrapper>,
    )

    await waitFor(() => expect(screen.getByText('Complete Boundary')).toBeInTheDocument())
    expect(screen.queryByText(/Showing \d+ of \d+/)).not.toBeInTheDocument()
    // Paging is unaffected by the absence of a server truncation statement.
    expect(screen.getByRole('status')).toHaveTextContent('Page 1 of 3')
  })
})

/**
 * Task 376 / C14: the legacy (unmanaged) filter panel stages edits like every
 * other surface. A local edit changes only the panel's draft; Apply is the one
 * commit, Discard drops the draft, and the retired 300 ms auto-commit no longer
 * exists. The regression test proves it by advancing past that delay.
 */
describe('UnmanagedDashboardView filter staging (task 376 C14)', () => {
  /** A dashboard with one data-backed select and one continuous date control. */
  const STAGED_DASHBOARD = {
    id: 'test-dashboard-id',
    name: 'Staged Dashboard',
    description: null,
    config: { charts: [{ id: 'staged-chart' }] },
    effective_filters: {
      definitions: [
        {
          field: 'region', name: 'Region', type: 'select', multi: false,
          source: 'data', filter_id: 'f-region', origins: ['config'], options: [],
          default: ['North'], availability: 'ready',
        },
        {
          field: 'as_of', name: 'As of', type: 'date', multi: false,
          source: 'static', filter_id: 'f-date', origins: ['config'], options: [],
          default: null, availability: 'ready',
        },
      ],
      conflicts: [],
    },
    permission: 'edit',
  }

  const BAR_FIXTURE: AggregatedFixture = {
    graphs: [{
      graph_id: 'graph-staged', type: 'bar', name: 'Staged Chart',
      data: [{ x: ['North'], y: [100] }],
      returned_rows: 1, total_rows: 1, rows_truncated: false,
    }],
    total_rows: 1,
    truncated: false,
  }

  async function renderStaged() {
    mockDashboard = STAGED_DASHBOARD
    mockFilterOptionValues = ['North', 'South']
    mockAggregatedData = BAR_FIXTURE
    const user = userEvent.setup()
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <UnmanagedDashboardView />
      </Wrapper>,
    )
    await screen.findByText('Staged Chart')
    await waitFor(() => expect(mockAggregateRequests).toHaveLength(1))
    return user
  }

  /**
   * Wait well past the retired 300 ms auto-commit window.
   *
   * The delay is real rather than simulated: a timer the removed debounce would
   * have scheduled is a real-time timer, so fake timers installed after the
   * edit could never fire it and the regression would pass unnoticed. Real time
   * is what makes the assertion a regression guard.
   */
  async function waitPastAutoCommitWindow() {
    await act(async () => {
      await new Promise((resolve) => {
        setTimeout(resolve, 400)
      })
    })
  }

  async function editBothControls(user: ReturnType<typeof userEvent.setup>) {
    await user.click(screen.getByRole('combobox', { name: 'Region' }))
    await user.click(await screen.findByRole('option', { name: 'South' }))
    fireEvent.change(screen.getByLabelText('As of'), {
      target: { value: '2026-05-01' },
    })
  }

  it('keeps an edit local until Apply, which commits it exactly once', async () => {
    const user = await renderStaged()
    // The seeded default was the first request, before any interaction.
    expect(mockAggregateRequests[0]).toEqual({ region: 'North' })
    const renders = plotRenders.count

    await editBothControls(user)
    await waitPastAutoCommitWindow()

    // Past the retired delay: no request, no plot render, nothing stored.
    expect(mockAggregateRequests).toHaveLength(1)
    expect(plotRenders.count).toBe(renders)
    expect(sessionStorage.getItem('dashboard-filters-test-dashboard-id')).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(mockAggregateRequests).toHaveLength(2))
    expect(mockAggregateRequests[1]).toEqual({
      region: 'South',
      as_of: '2026-05-01',
    })
    // One new payload is one plot render.
    await waitFor(() => expect(plotRenders.count).toBe(renders + 1))
    // Apply is the commit that persists the draft.
    expect(JSON.parse(sessionStorage.getItem('dashboard-filters-test-dashboard-id') ?? 'null'))
      .toEqual({
        v: 2,
        cleared: false,
        values: { region: 'South', as_of: '2026-05-01' },
      })
  })

  it('drops the draft on Discard without a request or a plot render', async () => {
    const user = await renderStaged()
    const renders = plotRenders.count

    await editBothControls(user)
    await waitPastAutoCommitWindow()
    expect(mockAggregateRequests).toHaveLength(1)

    await user.click(screen.getByRole('button', { name: 'Discard' }))

    // The controls return to the applied selection; nothing was requested,
    // rendered or stored.
    expect(screen.getByRole('combobox', { name: 'Region' })).toHaveTextContent('North')
    expect(screen.getByLabelText('As of')).toHaveValue('')
    expect(mockAggregateRequests).toHaveLength(1)
    expect(plotRenders.count).toBe(renders)
    expect(sessionStorage.getItem('dashboard-filters-test-dashboard-id')).toBeNull()
  })

  it('keeps Reset local, with no second commit path before Apply', async () => {
    const user = await renderStaged()
    const renders = plotRenders.count

    await user.click(screen.getByRole('button', { name: 'Reset' }))
    await waitPastAutoCommitWindow()

    // Reset clears the draft only: the charts and the stored record are untouched
    // until Apply commits the cleared selection.
    expect(mockAggregateRequests).toHaveLength(1)
    expect(plotRenders.count).toBe(renders)
    expect(sessionStorage.getItem('dashboard-filters-test-dashboard-id')).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(mockAggregateRequests).toHaveLength(2))
    expect(mockAggregateRequests[1]).toEqual({})
    await waitFor(() => expect(plotRenders.count).toBe(renders + 1))
    // An applied empty selection is the explicit cleared state.
    expect(JSON.parse(sessionStorage.getItem('dashboard-filters-test-dashboard-id') ?? 'null'))
      .toEqual({ v: 2, cleared: true, values: {} })
  })
})
