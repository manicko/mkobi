import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Suspense } from 'react'
import type { ReactNode } from 'react'
import type { DashboardDetail } from '../../../shared/types/api.types'
import type { DashboardPackageQueryResponse, ChartResult } from '../../../shared/types/managedDashboard.types'

// The managed hook is the boundary this view drives. Mock it so each explicit
// pre-chart state can be reproduced without a network round trip; the real key
// factory, generation derivation and state precedence stay under test.
const queryMock = vi.hoisted(() => vi.fn())

vi.mock('../api/managedDashboardApi', () => ({
  useManagedDashboardQuery: (...args: unknown[]): unknown => queryMock(...args) as unknown,
}))

// refreshGeneration refetches dashboard detail through dashboardApi.getDashboard.
const getDashboardMock = vi.hoisted(() => vi.fn())
vi.mock('../api/dashboardApi', () => ({
  dashboardApi: {
    getDashboard: (...args: unknown[]): unknown => getDashboardMock(...args),
  },
}))

import { ManagedDashboardView } from '../ui/managed/ManagedDashboardView'
import type { ManagedHeaderActions } from '../ui/managed/managedDashboardViewState'
import {
  ManagedDashboardQueryLifecycle,
  buildExpectedGeneration,
  MANAGED_AUDIENCE_REQUIRED_MESSAGE,
  MANAGED_DATA_INCOMPATIBLE_MESSAGE,
  MANAGED_EMPTY_DATA_MESSAGE,
  MANAGED_GENERATION_CONFLICT_MESSAGE,
  MANAGED_ACCESS_DENIED_MESSAGE,
  MANAGED_QUERY_FAILED_MESSAGE,
  UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE,
} from '../ui/managed/managedDashboardViewState'

function makeDashboard(
  overrides: Partial<DashboardDetail> = {},
  configOverrides: Partial<DashboardDetail['config']> = {},
): DashboardDetail {
  return {
    id: 'managed-1',
    name: 'Managed Dashboard',
    description: 'A managed dashboard',
    config: {
      graph_types: [],
      package_binding: {
        package_key: 'theiss',
        schema_version: 1,
        version: '1.0.0',
        processor_key: 'theiss',
        processor_version: 1,
        snapshot: {} as never,
        fingerprint: 'fp-abc',
        data_contract_fingerprint: 'contract-1',
        definition_revision: 7,
        runtime_ids: {},
      },
      package_data_state: { published_revision: 3, reset_epoch: 2, status: 'compatible' },
      ...configOverrides,
    },
    permission: 'view',
    layout_id: null,
    layout: null,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

function makeResponse(chartCount: number): DashboardPackageQueryResponse {
  return {
    generation: {
      dashboard_id: 'managed-1',
      package_key: 'theiss',
      schema_version: 1,
      version: '1.0.0',
      definition_revision: 7,
      data_contract_fingerprint: 'contract-1',
      fingerprint: 'fp-abc',
      published_revision: 3,
      reset_epoch: 2,
    },
    context: {
      measures: {
        selected: 'm1',
        selected_label: 'Measure',
        family: 'volume' as never,
        standardized: false,
        catalog: [],
      },
      controls: [],
      business_timezone: 'UTC',
      reference_date: '2026-01-01',
    },
    charts: Array.from({ length: chartCount }, (_, i) => ({
      chart_id: `chart-${i}`,
    })) as unknown as ChartResult[],
    options: [],
    coverage: {
      coverage: 'observed_only',
      observed_start: null,
      observed_end: null,
      observed_date_count: 0,
      observed_gaps: false,
    },
    total_returned_rows: 0,
    output_limit_reached: false,
  }
}

function setQuery(state: {
  data?: DashboardPackageQueryResponse
  isLoading?: boolean
  failure?: unknown
}) {
  queryMock.mockReturnValue({
    data: state.data,
    isLoading: state.isLoading ?? false,
    failure: state.failure ?? null,
    contextSignature: '{}',
  })
}

const createWrapper = () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>
      <Suspense fallback={null}>{children}</Suspense>
    </QueryClientProvider>
  )
}

function renderView(
  dashboard: DashboardDetail = makeDashboard(),
  headerActions?: ManagedHeaderActions,
) {
  const Wrapper = createWrapper()
  return render(
    <Wrapper>
      <ManagedDashboardView
        dashboardId={dashboard.id}
        dashboard={dashboard}
        headerActions={headerActions}
      />
    </Wrapper>,
  )
}

describe('ManagedDashboardView', () => {
  beforeEach(() => {
    queryMock.mockReset()
    getDashboardMock.mockReset()
    setQuery({})
  })

  it('derives the generation fingerprint and expected generation from the binding and data state', () => {
    const dashboard = makeDashboard()
    renderView(dashboard)

    expect(queryMock).toHaveBeenCalledTimes(1)
    const params = queryMock.mock.calls[0][0] as {
      generationFingerprint: string
      expectedGeneration: unknown
    }
    expect(params.generationFingerprint).toBe('fp-abc')
    expect(params.expectedGeneration).toEqual({
      published_revision: 3,
      reset_epoch: 2,
      definition_revision: 7,
      fingerprint: 'fp-abc',
    })
  })

  it('builds the expected generation with a null published revision and zero epoch default', () => {
    const expected = buildExpectedGeneration(
      {
        fingerprint: 'fp-x',
        definition_revision: 4,
      } as never,
      null,
    )
    expect(expected).toEqual({
      published_revision: null,
      reset_epoch: 0,
      definition_revision: 4,
      fingerprint: 'fp-x',
    })
  })

  it('renders the unsupported state, never an empty pane, for a blank fingerprint', () => {
    const dashboard = makeDashboard({}, {
      package_binding: {
        ...makeDashboard().config.package_binding!,
        fingerprint: '   ',
      },
    })

    renderView(dashboard)

    expect(screen.getByText(UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE)).toBeInTheDocument()
    // The hook is disabled for the blank fingerprint, so it must not report a
    // ready result and the empty pane must never be shown instead.
    const params = queryMock.mock.calls[0][0] as { enabled: boolean }
    expect(params.enabled).toBe(false)
    expect(screen.queryByText(MANAGED_EMPTY_DATA_MESSAGE)).not.toBeInTheDocument()
  })

  it('renders loading while the managed query is in flight', () => {
    setQuery({ isLoading: true })
    renderView()
    expect(screen.getByText('Loading managed dashboard…')).toBeInTheDocument()
  })

  it('renders the data-incompatible state distinctly', () => {
    setQuery({ failure: { kind: 'data_incompatible', status: 409, code: 'x', message: '' } })
    renderView()
    expect(screen.getByText(MANAGED_DATA_INCOMPATIBLE_MESSAGE)).toBeInTheDocument()
  })

  it('renders the generation-conflict state distinctly from data-incompatible', () => {
    setQuery({ failure: { kind: 'generation_conflict', status: 409, code: 'x', message: '' } })
    renderView()
    expect(screen.getByText(MANAGED_GENERATION_CONFLICT_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(MANAGED_DATA_INCOMPATIBLE_MESSAGE)).not.toBeInTheDocument()
  })

  it('renders the denied-access state for a forbidden failure', () => {
    setQuery({ failure: { kind: 'forbidden', status: 403, code: 'x', message: '' } })
    renderView()
    expect(screen.getByText(MANAGED_ACCESS_DENIED_MESSAGE)).toBeInTheDocument()
  })

  it('renders a generic failure for an unclassified managed error', () => {
    setQuery({ failure: { kind: 'unknown', status: null, code: 'x', message: '' } })
    renderView()
    expect(screen.getByText(MANAGED_QUERY_FAILED_MESSAGE)).toBeInTheDocument()
  })

  it('renders the empty-data state for a successful response with no charts', () => {
    setQuery({ data: makeResponse(0) })
    renderView()
    expect(screen.getByText(MANAGED_EMPTY_DATA_MESSAGE)).toBeInTheDocument()
  })

  it('renders the audience-required state before any chart when no response arrived', () => {
    setQuery({})
    renderView()
    expect(screen.getByText(MANAGED_AUDIENCE_REQUIRED_MESSAGE)).toBeInTheDocument()
  })

  it('exposes the dashboard and managed query result to the header seam', () => {
    setQuery({ data: makeResponse(2) })
    const seen: Array<{
      status: string
      fingerprint: string | null
      dataStatus: string | null
      name: string
    }> = []

    renderView(makeDashboard(), (ctx: {
      dashboard: { name: string }
      query: { generation: { fingerprint: string } | null; status: string }
      dataStatus: string | null
    }) => {
      seen.push({
        status: ctx.query.status,
        fingerprint: ctx.query.generation?.fingerprint ?? null,
        dataStatus: ctx.dataStatus,
        name: ctx.dashboard.name,
      })
      return <button>Reset</button>
    })

    expect(screen.getByRole('button', { name: 'Reset' })).toBeInTheDocument()
    expect(seen[0]).toMatchObject({
      status: ManagedDashboardQueryLifecycle.READY,
      fingerprint: 'fp-abc',
      dataStatus: 'compatible',
      name: 'Managed Dashboard',
    })
  })

  it('renders a static header action node unchanged', () => {
    setQuery({ data: makeResponse(1) })
    renderView(makeDashboard(), <span>Static action</span>)
    expect(screen.getByText('Static action')).toBeInTheDocument()
  })

  it('refetches the dashboard detail and re-derives the generation on refresh', async () => {
    const refreshed = makeDashboard({}, {
      package_binding: {
        ...makeDashboard().config.package_binding!,
        fingerprint: 'fp-next',
        definition_revision: 9,
      },
      package_data_state: { published_revision: 5, reset_epoch: 1, status: 'compatible' },
    })
    getDashboardMock.mockResolvedValue(refreshed)

    setQuery({})
    renderView()

    const params = queryMock.mock.calls[0][0] as {
      refreshGeneration: () => Promise<unknown>
    }
    const result = await params.refreshGeneration()
    await waitFor(() => expect(getDashboardMock).toHaveBeenCalledWith('managed-1'))
    expect(result).toEqual({
      generationFingerprint: 'fp-next',
      expectedGeneration: {
        published_revision: 5,
        reset_epoch: 1,
        definition_revision: 9,
        fingerprint: 'fp-next',
      },
    })
  })

  it('returns null from refreshGeneration when the binding is gone', async () => {
    getDashboardMock.mockResolvedValue(
      makeDashboard({}, { package_binding: null }),
    )
    setQuery({})
    renderView()

    const params = queryMock.mock.calls[0][0] as {
      refreshGeneration: () => Promise<unknown>
    }
    expect(await params.refreshGeneration()).toBeNull()
  })

  it('returns null from refreshGeneration when the refetch fails', async () => {
    getDashboardMock.mockRejectedValue(new Error('boom'))
    setQuery({})
    renderView()

    const params = queryMock.mock.calls[0][0] as {
      refreshGeneration: () => Promise<unknown>
    }
    expect(await params.refreshGeneration()).toBeNull()
  })
})
