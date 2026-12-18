import { CancelledError, replaceEqualDeep, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import axiosInstance from '../../../shared/api/axiosInstance'
import { authIdentityQueryKey, useAuthIdentity } from '../../../shared/auth/identity'
import {
  AuthSessionSupersededError, isAuthenticatedSessionCurrent, useAuthenticatedSessionAuthority, useAuthToken,
} from '../../../shared/auth/tokenStore'
import {
  MANAGED_OPTION_PAGE_KEY_PREFIX,
  MANAGED_QUERY_KEY_PREFIX,
} from './managedDashboardApi'
import type {
  DashboardSummary,
  DashboardDetail,
  UserProfile,
} from '../../../shared/types/api.types'
import { registerFeatureErrorMessages } from '../../../shared/api/errorSurfaces'
import { dashboardErrorMessages } from '../model/errorMessages'

// The dashboards feature owns its error wording: register the pure map at this
// API boundary so it is present exactly when the feature loads, never as a
// global side effect. Every request below carries the same scope for the
// interceptor.
registerFeatureErrorMessages('dashboards', dashboardErrorMessages)

export interface DashboardDetailAuthority {
  actorId: string
  sessionRevision: number
}

/**
 * The authenticated-session identity every protected key carries.
 *
 * ``actorId`` is the cached profile's id when the identity has resolved and
 * ``null`` before that; ``sessionRevision`` is the token store's boundary and is
 * always present. A key that carries both cannot be served to a later session,
 * even when the same actor signs in again.
 */
export interface QueryAuthority {
  actorId: string | null
  sessionRevision: number
}

/**
 * Reads the authority the protected list and detail keys are scoped by. The
 * revision comes from the token store (the single session boundary); the actor
 * id comes from the cached identity and is ``null`` only while that identity is
 * still resolving.
 */
export function useQueryAuthority(): QueryAuthority {
  const { revision } = useAuthenticatedSessionAuthority()
  const { user } = useAuthIdentity()
  return { actorId: user?.id ?? null, sessionRevision: revision }
}

export function dashboardDetailQueryKey(dashboardId: string, authority: DashboardDetailAuthority | null) {
  return ['dashboards', dashboardId, authority?.actorId ?? null, authority?.sessionRevision ?? null] as const
}

/**
 * The registration prefix of the regular "my dashboards" list.
 *
 * It stays an invalidation prefix, not a registered key: the hook appends the
 * authority through {@link myDashboardsScopedQueryKey}, and the admin view
 * refreshes the list by this prefix, so every session revision of the list is
 * invalidated by one exact call. That is the one owner of the key.
 */
export const myDashboardsQueryKey = ['dashboards', 'my'] as const

/** The registered key of one authenticated session's dashboard list. */
export function myDashboardsScopedQueryKey(authority: QueryAuthority) {
  return [...myDashboardsQueryKey, authority.actorId, authority.sessionRevision] as const
}

interface ReservedDetail {
  accepted: DashboardDetail | undefined
  validated?: DashboardDetail
  /** Cancels a held recovery's own work when a data write supersedes it. */
  controller?: AbortController
}

const detailRecoveries = new WeakMap<QueryClient, Map<string, ReservedDetail>>()

/** Reserve the exact detail key while a V2 host cancels work and validates replacement metadata. */
export function reserveDashboardDetailRecovery(
  queryClient: QueryClient, dashboardId: string, authority: DashboardDetailAuthority,
) {
  let recoveries = detailRecoveries.get(queryClient)
  if (!recoveries) {
    recoveries = new Map()
    detailRecoveries.set(queryClient, recoveries)
  }
  const active = recoveries
  const queryKey = dashboardDetailQueryKey(dashboardId, authority)
  const key = JSON.stringify(queryKey)
  if (active.has(key)) return null
  const owner: ReservedDetail = { accepted: queryClient.getQueryData(queryKey) }
  active.set(key, owner)
  return {
    validate: (detail: DashboardDetail) => {
      if (active.get(key) !== owner) return false
      owner.validated = detail
      owner.accepted = detail
      return true
    },
    /**
     * Rebase a held reservation after a data write advanced the generation.
     *
     * The held recovery's own work is cancelled and the reservation now accepts
     * the locally patched metadata as the baseline, so only the forced read's
     * validated replacement can land.
     */
    supersede: (accepted: DashboardDetail) => {
      owner.controller?.abort()
      owner.validated = undefined
      owner.accepted = accepted
    },
    release: () => {
      if (active.get(key) === owner) active.delete(key)
    },
  }
}

export function ownsDashboardAuthority(queryClient: QueryClient, authority: DashboardDetailAuthority): boolean {
  return isAuthenticatedSessionCurrent(authority.sessionRevision) &&
    queryClient.getQueryData<UserProfile | null>(authIdentityQueryKey(authority.sessionRevision))?.id === authority.actorId
}

/**
 * The recovery reservation currently held on one dashboard's exact detail key.
 *
 * A data write must supersede a held recovery through this handle: the fence
 * cancels it, rebases the reservation on the accepted data state and releases
 * it once the forced read settles, so a routine response can never replace the
 * accepted metadata.
 */
export function getDashboardDetailRecovery(
  queryClient: QueryClient, dashboardId: string, authority: DashboardDetailAuthority,
) {
  const recoveries = detailRecoveries.get(queryClient)
  const key = JSON.stringify(dashboardDetailQueryKey(dashboardId, authority))
  const owner = recoveries?.get(key)
  if (!recoveries || !owner) return null
  return {
    supersede: (accepted: DashboardDetail) => {
      owner.controller?.abort()
      owner.validated = undefined
      owner.accepted = accepted
    },
    release: () => {
      if (recoveries.get(key) === owner) recoveries.delete(key)
    },
  }
}

/** Admit detail at the cache write, including the interval between query resolution and setData. */
export function dashboardDetailCacheWrite(
  queryClient: QueryClient, dashboardId: string, authority: DashboardDetailAuthority | null,
) {
  const key = JSON.stringify(dashboardDetailQueryKey(dashboardId, authority))
  return (previous: unknown, incoming: unknown): unknown => {
    if (!authority || !ownsDashboardAuthority(queryClient, authority)) return previous
    const recovery = detailRecoveries.get(queryClient)?.get(key)
    if (!recovery) return replaceEqualDeep(previous, incoming)

    // Post-mutation invalidation must await or cancel recovery before replacing this detail key.
    const validated = recovery.validated
    if (validated && incoming === validated) recovery.accepted = replaceEqualDeep(recovery.accepted, validated)
    return recovery.accepted
  }
}

export interface DashboardDetailRequest {
  authority: DashboardDetailAuthority
  signal?: AbortSignal
  singleSend?: boolean
}

export const dashboardApi = {
  // The dashboard list renders a persistent inline error, so it owns the one
  // message for this query (`skipErrorToast`); the interceptor stays silent.
  getMyDashboards: async (): Promise<DashboardSummary[]> => {
    const response = await axiosInstance.get<DashboardSummary[]>('/dashboards/my', {
      skipErrorToast: true,
      errorScope: 'dashboards',
    })
    return response.data
  },

  // The dashboard main view renders a persistent inline error, so the shared
  // interceptor must not also raise a toast for these requests (`skipErrorToast`).
  getDashboard: async (id: string, request?: DashboardDetailRequest): Promise<DashboardDetail> => {
    const revision = request?.authority.sessionRevision
    request?.signal?.throwIfAborted()
    if (revision !== undefined && !isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
    const response = await axiosInstance.get<DashboardDetail>(`/dashboards/${id}`, {
      skipErrorToast: true,
      errorScope: 'dashboards',
      ...(request ? { authSessionRevision: revision, signal: request.signal } : {}),
      ...(request?.singleSend ? { skipAuthRefresh: true } : {}),
    })
    request?.signal?.throwIfAborted()
    if (revision !== undefined && !isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
    if (response.data?.id !== id) throw new Error('Dashboard response does not match the request')
    return response.data
  },
}

/** The normal detail query cannot write to a key reserved for validated recovery. */
export async function readDashboardDetail(
  queryClient: QueryClient, dashboardId: string, authority: DashboardDetailAuthority, signal: AbortSignal,
): Promise<DashboardDetail> {
  const requireReadable = () => {
    signal.throwIfAborted()
    if (!ownsDashboardAuthority(queryClient, authority)) throw new AuthSessionSupersededError()
    const key = dashboardDetailQueryKey(dashboardId, authority)
    if (detailRecoveries.get(queryClient)?.has(JSON.stringify(key))) {
      // Cancel this retryer so the observer retains its last accepted detail and never retries the blocked read.
      void queryClient.cancelQueries({ queryKey: key, exact: true })
      throw new CancelledError({ revert: true })
    }
  }
  requireReadable()
  const dashboard = await dashboardApi.getDashboard(dashboardId, { authority, signal })
  requireReadable()
  return dashboard
}

export function useMyDashboards() {
  const accessToken = useAuthToken()
  const authority = useQueryAuthority()
  return useQuery({
    // Session-scoped like the detail key: a result read under one authenticated
    // session is never served to another.
    queryKey: myDashboardsScopedQueryKey(authority),
    queryFn: () => dashboardApi.getMyDashboards(),
    enabled: !!accessToken,
  })
}

export function useDashboard(id: string) {
  const queryClient = useQueryClient()
  const { user, isLoading: identityLoading } = useAuthIdentity()
  const { revision, revoked } = useAuthenticatedSessionAuthority()
  const accessToken = useAuthToken()
  const authority = user && !revoked ? { actorId: user.id, sessionRevision: revision } : null
  const owned = authority !== null && ownsDashboardAuthority(queryClient, authority)
  const query = useQuery({
    queryKey: dashboardDetailQueryKey(id, authority),
    structuralSharing: dashboardDetailCacheWrite(queryClient, id, authority),
    queryFn: ({ signal }) => {
      if (!authority) throw new AuthSessionSupersededError()
      return readDashboardDetail(queryClient, id, authority, signal)
    },
    enabled: !!id && !!accessToken && owned,
  })
  return { ...query, data: owned ? query.data : undefined, isLoading: identityLoading || query.isLoading, authority }
}

export function useInvalidateDashboard() {
  const queryClient = useQueryClient()
  return {
    invalidateDashboard: (id: string) =>
      queryClient.invalidateQueries({ queryKey: ['dashboards', id] }),
    // Managed seam for B06: a committed publication or reset changes the chart
    // results and the contextual option pages together. Both are dashboard- and
    // generation-scoped, so a single prefix match on the dashboard id is exact
    // and never touches another dashboard or user's cache. The keys come from
    // the A1 factories' prefixes so the seam cannot drift from the hook keys.
    // Any query in flight for this dashboard is cancelled first: a superseded
    // request must not land after the invalidation marked the cache stale.
    invalidateManagedCharts: (dashboardId: string) => {
      void queryClient.cancelQueries({
        queryKey: [MANAGED_QUERY_KEY_PREFIX, dashboardId],
      })
      return queryClient.invalidateQueries({
        queryKey: [MANAGED_QUERY_KEY_PREFIX, dashboardId],
      })
    },
    invalidateManagedOptions: (dashboardId: string) => {
      void queryClient.cancelQueries({
        queryKey: [MANAGED_OPTION_PAGE_KEY_PREFIX, dashboardId],
      })
      return queryClient.invalidateQueries({
        queryKey: [MANAGED_OPTION_PAGE_KEY_PREFIX, dashboardId],
      })
    },
  }
}
