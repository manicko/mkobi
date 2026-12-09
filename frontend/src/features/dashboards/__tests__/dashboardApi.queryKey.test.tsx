import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import type { AggregatedDataResponse, DashboardDetail, DashboardSummary, FilterState, FilterValuesResponse, UserProfile } from '../../../shared/types/api.types'
import { authIdentityQueryKey, getIdentityLoader, registerIdentityLoader } from '../../../shared/auth/identity'
import { beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import { UserRole } from '../../../shared/types/enums'

// The aggregated-data cache key must include the graph id. Two per-graph
// fetches for one dashboard with identical filters must land on two distinct
// cache entries; otherwise the second graph renders the first graph's data.

const { aggregatedGet, filterValuesGet, detailGet, myDashboardsGet } = vi.hoisted(() => ({
  detailGet: vi.fn<(url: string, config: { signal?: AbortSignal; authSessionRevision?: number }) => Promise<{ data: DashboardDetail }>>(),
  aggregatedGet: vi.fn<
    (url: string, config: { params: { graph_id?: string } }) => Promise<{
      data: AggregatedDataResponse
    }>
  >(),
  filterValuesGet: vi.fn<
    (url: string, config: { params: { filter_name?: string } }) => Promise<{
      data: FilterValuesResponse
    }>
  >(),
  myDashboardsGet: vi.fn<() => Promise<{ data: DashboardSummary[] }>>(),
}))

vi.mock('../../../shared/api/axiosInstance', () => ({
  default: {
    get: (
      url: string,
      config: { params: { graph_id?: string; filter_name?: string }; signal?: AbortSignal; authSessionRevision?: number }
    ) =>
      url === '/dashboards/my' ? myDashboardsGet()
        : url.endsWith('/filter-values')
          ? filterValuesGet(url, config)
          : url.startsWith('/dashboards/') ? detailGet(url, config) : aggregatedGet(url, config),
  },
}))

vi.mock('../../../shared/auth/tokenStore', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../../shared/auth/tokenStore')>(), useAuthToken: () => 'test-token',
}))

import {
  dashboardDetailQueryKey,
  myDashboardsQueryKey,
  useAggregatedData,
  useDashboard,
  useFilterValues,
  useInvalidateDashboard,
  useMyDashboards,
} from '../api/dashboardApi'

describe('useDashboard actor and revision detail key', () => {
  it('waits for identity, deduplicates subscribers, aborts old reads and ignores their same-actor relogin results', async ({ onTestFinished }) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
    const actor: UserProfile = { id: 'same-actor', email: 'actor@example.test', display_name: 'Actor', role: UserRole.VIEWER,
      created_at: '', force_password_change: false, is_active: true }
    const oldRevision = beginAuthenticatedSession('old')
    const detail = (name: string): DashboardDetail => ({ id: 'dash-1', name, description: '', config: { graph_types: [] },
      permission: 'view', layout_id: null, layout: null, created_at: '', updated_at: '' })
    client.setQueryData(['dashboards', 'dash-1'], detail('Actorless old cache'))
    let release!: (value: { data: DashboardDetail }) => void
    const old = new Promise<{ data: DashboardDetail }>((resolve) => { release = resolve })
    let resolveIdentity!: (value: UserProfile) => void
    const identity = new Promise<UserProfile>((resolve) => { resolveIdentity = resolve })
    const originalLoader = getIdentityLoader()
    registerIdentityLoader(() => identity)
    onTestFinished(() => { registerIdentityLoader(originalLoader ?? (() => Promise.resolve(null))); client.clear() })
    detailGet.mockReset().mockReturnValueOnce(old).mockResolvedValueOnce({ data: detail('Current') })
    const { result, unmount } = renderHook(() => [useDashboard('dash-1'), useDashboard('dash-1')], {
      wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
    })
    expect(result.current.every((view) => !view.data)).toBe(true)
    expect(detailGet).not.toHaveBeenCalled()
    await act(async () => { resolveIdentity(actor); await identity })
    await waitFor(() => expect(detailGet).toHaveBeenCalledTimes(1))
    const oldSignal = detailGet.mock.calls[0][1].signal
    expect(oldSignal).toBeInstanceOf(AbortSignal)
    let nextRevision = 0
    act(() => { nextRevision = beginAuthenticatedSession('next', (revision) => client.setQueryData(authIdentityQueryKey(revision), actor)) })
    await waitFor(() => expect(result.current.map((view) => view.data?.name)).toEqual(['Current', 'Current']))
    expect(oldSignal?.aborted).toBe(true)
    await act(async () => { release({ data: detail('Late old') }); await old })
    expect(detailGet).toHaveBeenCalledTimes(2)
    expect(detailGet.mock.calls.map(([, config]) => config.authSessionRevision)).toEqual([oldRevision, nextRevision])
    expect(client.getQueryData(dashboardDetailQueryKey('dash-1', { actorId: actor.id, sessionRevision: oldRevision }))).toBeUndefined()
    expect(client.getQueryData(dashboardDetailQueryKey('dash-1', { actorId: actor.id, sessionRevision: nextRevision }))).toEqual(detail('Current'))
    unmount()
  })
})

function renderProbe(children: ReactNode, queryClient: QueryClient) {
  return render(
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

function AggregatedProbe({
  dashboardId,
  filters,
  graphId,
}: {
  dashboardId: string
  filters: FilterState
  graphId: string
}) {
  useAggregatedData(dashboardId, filters, graphId)
  return null
}

function NoGraphProbe({
  dashboardId,
  filters,
}: {
  dashboardId: string
  filters: FilterState
}) {
  useAggregatedData(dashboardId, filters)
  return null
}

describe('useAggregatedData cache key', () => {
  beforeEach(() => {
    aggregatedGet.mockReset()
    aggregatedGet.mockImplementation(
      (_url: string, config: { params: { graph_id?: string } }) => {
        const graphId = config.params.graph_id
        return Promise.resolve({
          data: {
            graphs: [
              {
                graph_id: graphId ?? 'no-graph',
                type: 'bar',
                name: `Graph ${graphId ?? 'none'}`,
                data: [{ x: [graphId ?? 'none'], y: [1], type: 'bar' }],
                returned_rows: 1,
                total_rows: 1,
                rows_truncated: false,
              },
            ],
            total_rows: 1,
            truncated: false,
          },
        })
      }
    )
  })

  it('keys two per-graph fetches for one dashboard on distinct cache entries', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    const filters = { region: 'North' }

    renderProbe(
      <>
        <AggregatedProbe dashboardId="dash-1" filters={filters} graphId="graph-a" />
        <AggregatedProbe dashboardId="dash-1" filters={filters} graphId="graph-b" />
      </>,
      queryClient
    )

    await waitFor(() => {
      expect(aggregatedGet).toHaveBeenCalledTimes(2)
    })

    const aggregatedEntries = queryClient
      .getQueryCache()
      .findAll({ queryKey: ['aggregatedData', 'dash-1'] })

    // Two distinct graphs must occupy two distinct cache entries.
    expect(aggregatedEntries).toHaveLength(2)

    const graphA = aggregatedEntries.find((entry) =>
      JSON.stringify(entry.queryKey).includes('graph-a')
    )
    const graphB = aggregatedEntries.find((entry) =>
      JSON.stringify(entry.queryKey).includes('graph-b')
    )

    expect(graphA).toBeDefined()
    expect(graphB).toBeDefined()

    // Each entry must retain its own response, not the other graph's data.
    expect(graphA?.state.data).toMatchObject({
      graphs: [{ graph_id: 'graph-a' }],
    })
    expect(graphB?.state.data).toMatchObject({
      graphs: [{ graph_id: 'graph-b' }],
    })
  })

  it('keeps the absent-graph key unambiguous against a present graph id', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    const filters = { region: 'North' }

    renderProbe(
      <>
        <AggregatedProbe dashboardId="dash-1" filters={filters} graphId="graph-a" />
        <NoGraphProbe dashboardId="dash-1" filters={filters} />
      </>,
      queryClient
    )

    await waitFor(() => {
      expect(aggregatedGet).toHaveBeenCalledTimes(2)
    })

    const aggregatedEntries = queryClient
      .getQueryCache()
      .findAll({ queryKey: ['aggregatedData', 'dash-1'] })

    expect(aggregatedEntries).toHaveLength(2)
  })
})

// D-16-7: after an upload, the filter-option lists must stop describing the
// previous file. The invalidation must target exactly the key the hook
// registers, so the option lists are re-fetched rather than left pinned.
function FilterValuesProbe({
  dashboardId,
  filterName,
}: {
  dashboardId: string
  filterName: string
}) {
  useFilterValues(dashboardId, filterName)
  return null
}

describe('filter-values invalidation matches the registered key', () => {
  beforeEach(() => {
    filterValuesGet.mockReset()
    filterValuesGet.mockImplementation(
      (_url: string, config: { params: { filter_name?: string } }) =>
        Promise.resolve({
          data: {
            filter_name: config.params.filter_name ?? 'region',
            values: ['North', 'South'],
            total_values: 2,
          },
        })
    )
  })

  it('pins staleTime on the hook so the list stops background refetching', () => {
    // Discriminates the D-16-7 option (b) placement: HEAD carries no staleTime
    // here, so this fails before the change and passes after. The option list is
    // a function of the uploaded file and changes only on upload.
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })

    const { result } = renderHook(() => useFilterValues('dash-1', 'region'), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={queryClient}>
          {children}
        </QueryClientProvider>
      ),
    })

    expect(result.current).toBeDefined()
    // The registered key carries the dashboard, the filter and the session
    // suffix; the dashboard/filter prefix still selects it, which is what the
    // upload invalidation below relies on.
    const entries = queryClient
      .getQueryCache()
      .findAll({ queryKey: ['filterValues', 'dash-1', 'region'] })
    expect(entries).toHaveLength(1)
    const registeredKey = entries[0].queryKey
    expect(registeredKey).toHaveLength(5)
    expect(registeredKey.slice(0, 3)).toEqual(['filterValues', 'dash-1', 'region'])
    // The resolved option wins over the five-minute global default.
    const resolved = queryClient.defaultQueryOptions({
      ...entries[0].options,
      queryKey: registeredKey,
    })
    expect(resolved.staleTime).toBe(Infinity)
  })

  it('invalidates exactly the key the hook registered, and only that key', async () => {
    // Discriminates the invalidation branch: HEAD's returned object has no
    // invalidateFilterValues and never names the filterValues key, so the
    // assertion below cannot hold before the change. `invalidateQueries` marks
    // the matching entry stale; a key that does not match leaves it fresh.
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })

    renderProbe(
      <FilterValuesProbe dashboardId="dash-1" filterName="region" />,
      queryClient
    )

    await waitFor(() => {
      expect(filterValuesGet).toHaveBeenCalledTimes(1)
    })

    const key = ['filterValues', 'dash-1', 'region']
    const entry = queryClient.getQueryCache().findAll({ queryKey: key })
    expect(entry).toHaveLength(1)
    // The registered key is the dashboard/filter prefix plus the session suffix,
    // so one dashboard's options are cached once per authenticated session.
    expect(entry[0].queryKey.slice(0, 3)).toEqual(key)
    expect(entry[0].queryKey).toHaveLength(5)

    const { result } = renderHook(() => useInvalidateDashboard(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={queryClient}>
          {children}
        </QueryClientProvider>
      ),
    })

    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries')
    await result.current.invalidateFilterValues('dash-1')

    // The payload names the dashboard-scoped filterValues prefix -- the same
    // key the hook registers above -- and nothing else.
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: ['filterValues', 'dash-1'],
    })

    const invalidated = queryClient
      .getQueryCache()
      .findAll({ queryKey: ['filterValues', 'dash-1'] })
    expect(invalidated).toHaveLength(1)
    expect(invalidated[0].queryKey.slice(0, 3)).toEqual(key)
  })
})

// FE-005: the admin view may only refresh the regular list through the key the
// dashboards feature owns; a hand-written duplicate is the drift this pins.
describe('my-dashboards list key', () => {
  it('registers the list under the exported my-dashboards key', async () => {
    myDashboardsGet.mockResolvedValue({ data: [] })
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })

    renderHook(() => useMyDashboards(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      ),
    })

    await waitFor(() => expect(myDashboardsGet).toHaveBeenCalledTimes(1))
    expect(myDashboardsQueryKey).toEqual(['dashboards', 'my'])
    // The prefix is the invalidation handle; the registered key appends the
    // authenticated actor and session revision.
    const entries = queryClient
      .getQueryCache()
      .findAll({ queryKey: myDashboardsQueryKey })
    expect(entries).toHaveLength(1)
    expect(entries[0].queryKey[0]).toBe('dashboards')
    expect(entries[0].queryKey[1]).toBe('my')
    expect(entries[0].queryKey).toHaveLength(4)

    // A mutation's prefix invalidation still reaches the scoped entry: it is
    // re-read because the scoped key starts with the exported prefix.
    const callsBefore = myDashboardsGet.mock.calls.length
    await queryClient.invalidateQueries({ queryKey: myDashboardsQueryKey })
    expect(myDashboardsGet.mock.calls.length).toBeGreaterThan(callsBefore)
  })
})

// FE-005: an edit refreshes the edited dashboard's whole authority-scoped detail
// family and nothing else. The negative half is the assertion that matters: a
// sibling dashboard and the list keep their accepted answers.
describe('dashboard detail-family invalidation', () => {
  it('invalidates the edited dashboard family and leaves other details valid', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    const editedFamily = ['dashboards', 'dash-1', 'actor', 1]
    const siblingDetail = ['dashboards', 'dash-2', 'actor', 1]
    const listEntry = ['dashboards', 'my', 'actor', 1]
    queryClient.setQueryData(editedFamily, { id: 'dash-1' })
    queryClient.setQueryData(siblingDetail, { id: 'dash-2' })
    queryClient.setQueryData(listEntry, [])

    const { result } = renderHook(() => useInvalidateDashboard(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      ),
    })

    await act(async () => {
      await result.current.invalidateDashboard('dash-1')
    })

    // The prefix the helper already used covers every authority revision of the
    // edited dashboard...
    expect(queryClient.getQueryState(editedFamily)?.isInvalidated).toBe(true)
    // ...and stops at the id: a sibling detail and the list stay valid.
    expect(queryClient.getQueryState(siblingDetail)?.isInvalidated).toBe(false)
    expect(queryClient.getQueryState(listEntry)?.isInvalidated).toBe(false)
  })
})
