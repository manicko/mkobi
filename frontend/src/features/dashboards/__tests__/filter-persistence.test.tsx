import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Suspense } from 'react'

// Mock react-router-dom. The location state is mutable so a test can drive a
// deliberate no-restore navigation (`preserveFilters: false`), and the route id
// is mutable so a test can drive a warm A -> B navigation on one mounted host.
const mockNavigate = vi.fn()
let mockLocationState: Record<string, unknown> = {}
let mockRouteId = 'test-dashboard-id'
vi.mock('react-router-dom', () => ({
   useParams: () => ({ id: mockRouteId }),
   useLocation: () => ({ state: mockLocationState }),
   useNavigate: () => mockNavigate,
}))

// Mock PlotlyChart component to avoid rendering issues in tests
vi.mock('../ui/charts/PlotlyChart', () => ({
  PlotlyChart: () => <div data-testid="plotly-chart">Chart</div>,
}))

// Mock LineChart component
vi.mock('../ui/charts/LineChart', () => ({
  LineChart: () => <div data-testid="line-chart">Line Chart</div>,
}))

// Mock TableChart component
vi.mock('../ui/charts/TableChart', () => ({
  TableChart: () => <div data-testid="table-chart">Table Chart</div>,
}))

// Mock UploadModal with lazy/suspense-compatible mock
vi.mock('../../upload/ui/UploadModal', () => ({
  UploadModal: () => null,
}))

// Mock DashboardFilters
vi.mock('../ui/DashboardFilters', () => ({
   DashboardFilters: ({ filters, values, onChange, onReset }: {
    filters: Array<{ field: string }>
    values: Record<string, string | string[] | number | number[]>
    onChange: (filters: Record<string, string | string[] | number | number[]>) => void
    onReset?: () => void
  }) => {
    // The edit names whichever field this dashboard declares first, so a test
    // can tell A's write from B's by value as well as by key.
    const editedField = filters[0]?.field ?? 'region'
    return (
      <div data-testid="dashboard-filters">
        <div data-testid="filter-values">{JSON.stringify(values)}</div>
        <button
          data-testid="set-filter-btn"
          onClick={() => onChange({ [editedField]: 'North' })}
        >
          Set Filter
        </button>
        <button
          data-testid="reset-filter-btn"
          onClick={() => { onChange({}); onReset?.() }}
        >
          Reset Filter
        </button>
      </div>
    )
  },
}))

// The served default, driven per test. `null` means no default is declared.
let mockDefault: string[] | null = null

interface AggregateCall {
  dashboardId: string
  filters: Record<string, unknown>
}

// Every `useAggregatedData` call, in order, so a test can assert which filters
// the first request for a dashboard carried.
const mockAggregateCalls: AggregateCall[] = []

const filterDefinition = (
  field: string,
  overrides: Record<string, unknown> = {},
) => ({
  field,
  name: field,
  type: 'select',
  multi: false,
  source: 'data',
  filter_id: `f-${field}`,
  origins: ['config'],
  options: [],
  // Read on every call, so a test can change the served default per test.
  default: mockDefault,
  availability: 'ready',
  ...overrides,
})

const dashboardDetail = (id: string, name: string, definitions: unknown[]) => ({
  id,
  name,
  description: `Filters for ${name}`,
  config: {
    graph_types: ['bar', 'line'],
    filters: [],
  },
  effective_filters: { definitions, conflicts: [] },
  permission: 'edit',
})

// Dashboard details keyed by route id, built per call: a warm A -> B navigation
// reads a different detail, so the control set changes with the id.
const buildDashboardDetail = (id: string) =>
  id === 'dashboard-b'
    ? dashboardDetail('dashboard-b', 'Dashboard B', [
        filterDefinition('segment', {
          name: 'Segment',
          default: ['Corporate'],
        }),
      ])
    : dashboardDetail('test-dashboard-id', 'Test Dashboard', [
        filterDefinition('region', { name: 'Region' }),
      ])

// Mock dashboard API
vi.mock('../api/dashboardApi', () => ({
  useDashboard: (id: string) => ({
    data: buildDashboardDetail(id),
    isLoading: false,
    error: null,
  }),
  useAggregatedData: (
    dashboardId: string,
    filters: Record<string, unknown>,
  ) => {
    mockAggregateCalls.push({ dashboardId, filters })
    return {
      data: {
        graphs: [
          {
            graph_id: `graph-${dashboardId}`,
            type: 'bar',
            name: 'Sales by Region',
            data: [{ x: ['North', 'South'], y: [100, 200], type: 'bar' }],
          },
        ],
      },
      isLoading: false,
      error: null,
    }
  },
  useFilterValues: () => ({ data: { values: [], total_values: 0 } }),
  useInvalidateDashboard: () => ({
    invalidateDashboard: vi.fn(),
    invalidateAggregatedData: vi.fn(),
    invalidateFilterValues: vi.fn(),
  }),
}))

import { DashboardView } from '../ui/DashboardView'

const createWrapper = () => {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  })
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>
      <Suspense fallback={null}>
        {children}
      </Suspense>
    </QueryClientProvider>
  )
}

interface StoredEnvelope {
  v: number
  cleared: boolean
  values: Record<string, unknown>
}

// The storage contract is the explicit envelope, so a helper that wrote a raw
// value map would test a shape the production reader rejects.
const setStoredEnvelope = (dashboardId: string, envelope: StoredEnvelope) => {
  sessionStorage.setItem(`dashboard-filters-${dashboardId}`, JSON.stringify(envelope))
}

const setStoredFilters = (dashboardId: string, values: Record<string, unknown>) => {
  setStoredEnvelope(dashboardId, { v: 2, cleared: false, values })
}

const getStoredEnvelope = (dashboardId: string): StoredEnvelope | null => {
  const stored = sessionStorage.getItem(`dashboard-filters-${dashboardId}`)
  return stored ? (JSON.parse(stored) as StoredEnvelope) : null
}

const clearStoredFilters = (dashboardId: string) => {
  sessionStorage.removeItem(`dashboard-filters-${dashboardId}`)
}

describe('DashboardView - Filter Persistence', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    sessionStorage.clear()
    mockLocationState = {}
    mockDefault = null
    mockRouteId = 'test-dashboard-id'
    mockAggregateCalls.length = 0
  })

  it('renders dashboard with filters component', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })
    expect(screen.getByTestId('dashboard-filters')).toBeInTheDocument()
  })

  it('persists filter values to sessionStorage on change', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })

    // Set a filter value
    const setFilterBtn = screen.getByTestId('set-filter-btn')
    fireEvent.click(setFilterBtn)

    // A user change writes the explicit envelope, never a bare value map.
    expect(getStoredEnvelope('test-dashboard-id')).toEqual({
      v: 2,
      cleared: false,
      values: { region: 'North' },
    })
  })

  it('restores filter values from sessionStorage on mount', async () => {
    // Pre-populate sessionStorage with a valid envelope
    setStoredFilters('test-dashboard-id', { region: 'South' })

    const Wrapper = createWrapper()
    const { unmount } = render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })

    // Verify filter values are restored
    const filterValues = screen.getByTestId('filter-values')
    const storedValues = JSON.parse(filterValues.textContent || '{}') as Record<string, unknown>
    expect(storedValues).toEqual({ region: 'South' })

    // Clean up for next test
    unmount()
  })

  it('persists an explicit cleared state on reset and keeps the key', async () => {
    // Plan 16 requires the distinction between "reset" and "never saved":
    // removing the key would let a reload resurrect the default. The old
    // expectation asserted removal; this pins the explicit-cleared-state
    // contract instead.
    setStoredFilters('test-dashboard-id', { region: 'East' })

    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })

    // Click reset button
    const resetFilterBtn = screen.getByTestId('reset-filter-btn')
    fireEvent.click(resetFilterBtn)

    // The key is present and records the explicit clear.
    expect(getStoredEnvelope('test-dashboard-id')).toEqual({
      v: 2,
      cleared: true,
      values: {},
    })
  })

  it('does not resurrect a default on reload after a reset', async () => {
    mockDefault = ['north']
    setStoredEnvelope('test-dashboard-id', { v: 2, cleared: true, values: {} })

    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })

    const filterValues = screen.getByTestId('filter-values')
    expect(JSON.parse(filterValues.textContent || '{}')).toEqual({})
  })

  it('seeds fresh defaults on a deliberate no-restore navigation', async () => {
    mockDefault = ['north']
    mockLocationState = { preserveFilters: false }
    setStoredFilters('test-dashboard-id', { region: 'South' })

    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })

    // The saved selection is discarded, the key is removed and the served
    // default seeds the control instead.
    expect(getStoredEnvelope('test-dashboard-id')).toBeNull()
    const filterValues = screen.getByTestId('filter-values')
    expect(JSON.parse(filterValues.textContent || '{}')).toEqual({ region: 'north' })
  })

  it('ignores a stale key written for another dashboard id', async () => {
    setStoredFilters('other-dashboard-id', { region: 'South' })

    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })

    const filterValues = screen.getByTestId('filter-values')
    expect(JSON.parse(filterValues.textContent || '{}')).toEqual({})
    // The other dashboard's entry is left untouched.
    expect(getStoredEnvelope('other-dashboard-id')?.values).toEqual({ region: 'South' })
  })

  it('preserves separate filter state for different dashboards', () => {
    // Set filters for two dashboards, each under its own key and envelope.
    setStoredFilters('dashboard-1', { region: 'North' })
    setStoredFilters('dashboard-2', { region: 'South' })

    // Verify both are stored separately.
    expect(getStoredEnvelope('dashboard-1')?.values).toEqual({ region: 'North' })
    expect(getStoredEnvelope('dashboard-2')?.values).toEqual({ region: 'South' })

    // Clean up
    clearStoredFilters('dashboard-1')
    clearStoredFilters('dashboard-2')
  })

  it('resets the restored and edited filter state on a warm A to B navigation', async () => {
    // A has a stored selection; B declares a different control set.
    setStoredFilters('test-dashboard-id', { region: 'South' })

    const Wrapper = createWrapper()
    const { rerender } = render(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Test Dashboard')).toBeInTheDocument()
    })
    expect(JSON.parse(screen.getByTestId('filter-values').textContent || '{}')).toEqual({
      region: 'South',
    })

    // The user edits A's panel: only an interaction persists.
    fireEvent.click(screen.getByTestId('set-filter-btn'))
    expect(getStoredEnvelope('test-dashboard-id')?.values).toEqual({ region: 'North' })

    // Warm navigation to another dashboard on the same mounted host.
    mockRouteId = 'dashboard-b'
    mockAggregateCalls.length = 0
    rerender(
      <Wrapper>
        <DashboardView />
      </Wrapper>
    )

    await waitFor(() => {
      expect(screen.getByText('Dashboard B')).toBeInTheDocument()
    })

    // B renders B's declared seed, never A's edited or restored values.
    const values = JSON.parse(
      screen.getByTestId('filter-values').textContent || '{}',
    ) as Record<string, unknown>
    expect(values).toEqual({ segment: 'Corporate' })
    expect(values).not.toHaveProperty('region')

    // B's first aggregate request carries B's filters and B's dashboard id.
    const firstRequestForB = mockAggregateCalls.find(
      (call) => call.dashboardId === 'dashboard-b',
    )
    expect(firstRequestForB).toBeDefined()
    expect(firstRequestForB?.filters).toEqual({ segment: 'Corporate' })

    // Navigating alone writes nothing under B.
    expect(getStoredEnvelope('dashboard-b')).toBeNull()

    // The next interaction writes under B's key only; A's entry is untouched.
    fireEvent.click(screen.getByTestId('set-filter-btn'))
    expect(getStoredEnvelope('dashboard-b')?.values).toEqual({ segment: 'North' })
    expect(getStoredEnvelope('test-dashboard-id')?.values).toEqual({ region: 'North' })
  })
})
