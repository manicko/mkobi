import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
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

vi.mock('../ui/charts/PlotlyChart', () => ({
  PlotlyChart: () => <div data-testid="plotly-chart">Chart</div>,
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

vi.mock('../api/dashboardApi', () => ({
  useDashboard: () => ({
    data: {
      id: 'test-dashboard-id',
      name: 'Test Dashboard',
      description: null,
      config: {},
      permission: 'view',
    },
    isLoading: false,
    error: null,
  }),
  useAggregatedData: () => ({
    data: mockAggregatedData,
    isLoading: false,
    error: null,
    dataUpdatedAt: 0,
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
