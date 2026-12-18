import { describe, it, expect, vi } from 'vitest'
import { act, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { DashboardDetail, DashboardSummary, UserProfile } from '../../../shared/types/api.types'
import { authIdentityQueryKey, getIdentityLoader, registerIdentityLoader } from '../../../shared/auth/identity'
import { beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import { UserRole } from '../../../shared/types/enums'

const { detailGet, myDashboardsGet } = vi.hoisted(() => ({
  detailGet: vi.fn<(url: string, config: { signal?: AbortSignal; authSessionRevision?: number }) => Promise<{ data: DashboardDetail }>>(),
  myDashboardsGet: vi.fn<() => Promise<{ data: DashboardSummary[] }>>(),
}))

vi.mock('../../../shared/api/axiosInstance', () => ({
  default: {
    get: (
      url: string,
      config: { signal?: AbortSignal; authSessionRevision?: number }
    ) =>
      url === '/dashboards/my' ? myDashboardsGet() : detailGet(url, config),
  },
}))

vi.mock('../../../shared/auth/tokenStore', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../../shared/auth/tokenStore')>(), useAuthToken: () => 'test-token',
}))

import {
  dashboardDetailQueryKey,
  myDashboardsQueryKey,
  useDashboard,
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
