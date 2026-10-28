/**
 * Isolated managed-dashboard query client.
 *
 * This module is the typed, generation-safe boundary between the accepted B04
 * ``POST /dashboards/{dashboard_id}/package-query`` route and the managed host
 * (THEISS-B05-A2). It is deliberately additive: it touches no shared legacy hook
 * or renderer. The unmanaged pipeline (``/data/aggregated``, static filter
 * values) is untouched.
 *
 * Design decisions carried from ``THEISS-B05-GATE-decisions.md`` section 5:
 *
 * - The chart cache key is ``['managedQuery', dashboardId, generationFingerprint,
 *   contextSignature]``. ``dashboardId`` and the generation fingerprint come
 *   first so a dashboard- or generation-scoped invalidation is an O(1) prefix
 *   match.
 * - ``contextSignature`` is a deterministic JSON string over sorted set-valued
 *   inputs, so ``["a","b"]`` and ``["b","a"]`` share one cache entry.
 * - ``expected_generation`` is a staleness signal, NOT part of the cache key. It
 *   is sent with the request; a 409 triggers a bounded rebind-and-retry while
 *   the key stays stable and the new response replaces the old one atomically.
 * - Option pages are keyed separately as
 *   ``['managedOptionPage', dashboardId, fingerprint, controlId, offset, limit,
 *   contextSignature]``.
 *
 * All requests POST through the shared ``axiosInstance`` with an ``AbortSignal``
 * and inline error ownership (``skipErrorToast``); RFC 7807 extraction reuses
 * the shared ``extractApiError`` handler. Superseded responses are discarded
 * before they can replace newer state.
 */

import { useQuery } from '@tanstack/react-query'
import type { UseQueryResult } from '@tanstack/react-query'
import axiosInstance from '../../../shared/api/axiosInstance'
import { extractApiError } from '../../../shared/api/errorHandler'
import { useAuthToken } from '../../../shared/auth/tokenStore'
import { ErrorCode } from '../../../shared/types/enums'
import type {
  DashboardPackageQueryRequest,
  DashboardPackageQueryResponse,
  ExpectedGeneration,
  QueryDateInterval,
  QueryOptionControl,
} from '../../../shared/types/managedDashboard.types'

/** The chart query cache-key prefix; the dashboard id follows immediately. */
export const MANAGED_QUERY_KEY_PREFIX = 'managedQuery' as const

/** The option-page cache-key prefix; the dashboard id follows immediately. */
export const MANAGED_OPTION_PAGE_KEY_PREFIX = 'managedOptionPage' as const

/**
 * Bound on generation-conflict rebinds inside a single query function. One
 * retry is enough to absorb an ordinary concurrent publication; persistent
 * instability surfaces as an explicit conflict state rather than looping.
 */
export const MAX_GENERATION_RETRIES = 1

/**
 * The selection inputs that scope a managed query. Every field influences the
 * deterministic ``contextSignature`` and therefore the cache identity.
 */
export interface ManagedQueryContextInput {
  measure?: string | null
  audience?: string | null
  category?: string | null
  advertisers?: readonly string[] | null
  display_brands?: readonly string[] | null
  date_interval?: QueryDateInterval | null
  profile_year?: number | null
  active_week_threshold?: number | null
}

/** The optional non-context payload that still shapes one request. */
export interface ManagedQueryRequestOptions {
  chart_ids?: readonly string[] | null
  options?: readonly QueryOptionControl[] | null
}

/**
 * Normalize a set-valued input without mutating the caller's state.
 *
 * Returns a new sorted array; a nullish input normalizes to the empty array so
 * "absent" and "empty" produce one deterministic signature, matching the
 * backend's "empty means All" rule for advertisers and "empty pools all
 * eligible rows into OTHERS" for display brands.
 */
function normalizeSet(values: readonly string[] | null | undefined): string[] {
  if (!values || values.length === 0) {
    return []
  }
  return [...values].sort()
}

/**
 * Deterministic signature over every context input.
 *
 * The JSON key order is fixed here, never inherited from object iteration, so
 * the same selection always serializes to the same string. Set-valued inputs
 * are sorted (see {@link normalizeSet}); a reversed selection therefore yields
 * the same signature.
 */
export function managedDashboardContextSignature(
  input: ManagedQueryContextInput
): string {
  return JSON.stringify({
    measure: input.measure ?? null,
    audience: input.audience ?? null,
    category: input.category ?? null,
    advertisers: normalizeSet(input.advertisers),
    display_brands: normalizeSet(input.display_brands),
    date_interval: input.date_interval
      ? { start: input.date_interval.start, end: input.date_interval.end }
      : null,
    profile_year: input.profile_year ?? null,
    active_week_threshold: input.active_week_threshold ?? null,
  })
}

/**
 * The managed chart query key.
 *
 * ``dashboardId`` and ``generationFingerprint`` precede the context signature
 * so ``['managedQuery', dashboardId]`` invalidates every chart entry for one
 * dashboard in a single prefix match.
 */
export function managedDashboardQueryKey(
  dashboardId: string,
  generationFingerprint: string,
  contextSignature: string
) {
  return [
    MANAGED_QUERY_KEY_PREFIX,
    dashboardId,
    generationFingerprint,
    contextSignature,
  ] as const
}

/**
 * The managed option-page query key.
 *
 * ``contextSignature`` scopes the page to the selection context that produced
 * it, so changing the selection invalidates the option pages.
 */
export function managedOptionPageQueryKey(
  dashboardId: string,
  generationFingerprint: string,
  controlId: string,
  offset: number,
  limit: number,
  contextSignature: string
) {
  return [
    MANAGED_OPTION_PAGE_KEY_PREFIX,
    dashboardId,
    generationFingerprint,
    controlId,
    offset,
    limit,
    contextSignature,
  ] as const
}

/**
 * Outcome of a bounded generation rebind.
 *
 * The host (A2) owns the binding and supplies a refresher that re-reads
 * dashboard metadata after a 409. Returning ``null`` means the metadata could
 * not be refreshed, which surfaces as an explicit conflict state.
 */
export interface ManagedGenerationRefresh {
  generationFingerprint: string
  expectedGeneration: ExpectedGeneration | null
}

/** A distinct managed-query failure classification for the host's surfaces. */
export type ManagedQueryFailureKind =
  | 'generation_conflict'
  | 'data_incompatible'
  | 'forbidden'
  | 'not_found'
  | 'validation'
  | 'timeout'
  | 'unknown'

export interface ManagedQueryFailure {
  kind: ManagedQueryFailureKind
  status: number | null
  code: ErrorCode
  message: string
  details?: Record<string, unknown>
}

/** Raised when a newer request for the same cache key has superseded this one. */
export class SupersededManagedRequestError extends Error {
  constructor() {
    super('Superseded by a newer managed query request')
    this.name = 'SupersededManagedRequestError'
  }
}

/** Build the request path for one dashboard's managed query route. */
export function managedQueryPath(dashboardId: string): string {
  return `/dashboards/${dashboardId}/package-query`
}

/** The HTTP status a managed-query failure carries, when the response arrived. */
function responseStatus(error: unknown): number | null {
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as { response?: { status?: number } }).response
    return typeof response?.status === 'number' ? response.status : null
  }
  return null
}

/**
 * Classify a managed-query error into distinct failure kinds.
 *
 * A 409 generation conflict is deliberately distinct from a 409
 * data-incompatible response, and both are distinct from an output-limit result
 * (which is a *successful* response carrying ``status: 'output_limit'``, never
 * an error). 503 timeouts, 403 denials, 404 misses and 422 validation failures
 * each keep their own kind.
 */
export function classifyManagedQueryError(error: unknown): ManagedQueryFailure {
  const extracted = extractApiError(error)
  const status = responseStatus(error)

  if (
    status === 409 &&
    extracted.code === ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT
  ) {
    return { kind: 'generation_conflict', status, ...extracted }
  }
  if (
    status === 409 &&
    extracted.code === ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE
  ) {
    return { kind: 'data_incompatible', status, ...extracted }
  }
  if (status === 403) {
    return { kind: 'forbidden', status, ...extracted }
  }
  if (status === 404) {
    return { kind: 'not_found', status, ...extracted }
  }
  if (status === 422) {
    return { kind: 'validation', status, ...extracted }
  }
  if (status === 503) {
    return { kind: 'timeout', status, ...extracted }
  }
  return { kind: 'unknown', status, ...extracted }
}

/**
 * Oversight hook for the bounded 409 rebind. ``onConflict`` is invoked once
 * after a rebind is committed, so the host can record the replaced generation.
 */
export interface ManagedQueryClientHooks {
  refreshGeneration?: () => Promise<ManagedGenerationRefresh | null>
  onConflict?: (previousFingerprint: string, next: ManagedGenerationRefresh) => void
}

/**
 * Grouped public surface for the managed query boundary.
 *
 * Exported as one object so the host imports a single symbol and the metric of
 * "what the managed client offers" stays legible: request, classification,
 * context signature, request path and the two key factories.
 */
export const managedDashboardApi = {
  request: requestManagedQuery,
  classifyError: classifyManagedQueryError,
  contextSignature: managedDashboardContextSignature,
  queryPath: managedQueryPath,
  chartQueryKey: managedDashboardQueryKey,
  optionPageQueryKey: managedOptionPageQueryKey,
} as const

/** Options accepted by {@link requestManagedQuery}. */
export interface RequestManagedQueryOptions {
  signal?: AbortSignal
  generationFingerprint: string
  expectedGeneration?: ExpectedGeneration | null
  hooks?: ManagedQueryClientHooks
}

/**
 * Issue one managed query, rebinding once on a generation conflict.
 *
 * The request body always carries the current ``expected_generation``. On a 409
 * generation conflict the refresher supplies a fresh fingerprint and expected
 * generation; the request is retried exactly once. A conflict that persists
 * after the bounded retry is re-thrown so the caller renders an explicit
 * conflict state; the cache key never changes during the retry.
 */
export async function requestManagedQuery(
  dashboardId: string,
  request: DashboardPackageQueryRequest,
  options: RequestManagedQueryOptions
): Promise<DashboardPackageQueryResponse> {
  const { signal, hooks } = options

  const send = (expectedGeneration: ExpectedGeneration | null) =>
    axiosInstance.post<DashboardPackageQueryResponse>(
      managedQueryPath(dashboardId),
      { ...request, expected_generation: expectedGeneration },
      { signal, skipErrorToast: true }
    )

  let fingerprint = options.generationFingerprint
  let expected =
    options.expectedGeneration ?? request.expected_generation ?? null

  for (let attempt = 0; ; attempt += 1) {
    try {
      const response = await send(expected)
      return response.data
    } catch (error) {
      const failure = classifyManagedQueryError(error)
      if (
        failure.kind !== 'generation_conflict' ||
        attempt >= MAX_GENERATION_RETRIES ||
        !hooks?.refreshGeneration
      ) {
        throw error
      }
      const refreshed = await hooks.refreshGeneration()
      if (!refreshed) {
        throw error
      }
      hooks.onConflict?.(fingerprint, refreshed)
      fingerprint = refreshed.generationFingerprint
      expected = refreshed.expectedGeneration
    }
  }
}

/**
 * Track the latest request per cache key so a superseded response is discarded
 * before it can replace newer state.
 *
 * TanStack Query already cancels via ``AbortSignal`` on key change, but a
 * response that resolves in the same tick as a newer request's start could
 * otherwise still land. The token makes "newer wins" explicit and testable.
 * Exposed so the supersession rule is unit-testable independent of React.
 */
export const managedRequestGuard = (() => {
  const latestByKey = new Map<string, number>()
  let counter = 0
  return {
    /** Claim the newest request token for a key. */
    begin(key: string): number {
      counter += 1
      latestByKey.set(key, counter)
      return counter
    },
    /** Whether the given token is still the newest for its key. */
    isLatest(key: string, token: number): boolean {
      return latestByKey.get(key) === token
    },
  }
})()

/**
 * Run a managed query under the latest-request guard for one cache key.
 *
 * The guard wraps the resolver: a response produced by a request that has been
 * superseded for the same key is rejected rather than returned, so it can never
 * reach the cache as newer state.
 */
export async function guardedManagedQuery<T>(
  key: string,
  run: () => Promise<T>
): Promise<T> {
  const token = managedRequestGuard.begin(key)
  const result = await run()
  if (!managedRequestGuard.isLatest(key, token)) {
    throw new SupersededManagedRequestError()
  }
  return result
}

/**
 * Input consumed by {@link useManagedDashboardQuery}.
 *
 * ``generationFingerprint`` and ``expectedGeneration`` come from the activated
 * binding snapshot in A2. ``refreshGeneration`` is the bounded 409 rebind seam;
 * when omitted, a generation conflict is surfaced without a retry.
 */
export interface UseManagedDashboardQueryParams {
  dashboardId: string
  generationFingerprint: string
  expectedGeneration?: ExpectedGeneration | null
  context: ManagedQueryContextInput
  request?: ManagedQueryRequestOptions
  enabled?: boolean
  refreshGeneration?: () => Promise<ManagedGenerationRefresh | null>
}

/** Extra state the managed host needs beyond the plain query result. */
export interface ManagedDashboardQueryState {
  /** The deterministic context signature that produced the current key. */
  contextSignature: string
  /** Distinguishes a generation conflict from every other failure. */
  failure: ManagedQueryFailure | null
}

/**
 * The managed chart query hook.
 *
 * The cache identity is ``['managedQuery', dashboardId, generationFingerprint,
 * contextSignature]`` — the same value the A2 invalidation seam targets by
 * prefix. A changed generation fingerprint, a changed selection or a changed
 * dashboard yields a different key and therefore a distinct cache entry; a
 * changed ``expected_generation`` alone does not.
 */
export function useManagedDashboardQuery(
  params: UseManagedDashboardQueryParams
): UseQueryResult<DashboardPackageQueryResponse, Error> & ManagedDashboardQueryState {
  const {
    dashboardId,
    generationFingerprint,
    expectedGeneration = null,
    context,
    request,
    enabled = true,
    refreshGeneration,
  } = params

  const accessToken = useAuthToken()
  const contextSignature = managedDashboardContextSignature(context)
  const queryKey = managedDashboardQueryKey(
    dashboardId,
    generationFingerprint,
    contextSignature
  )
  const keyId = JSON.stringify(queryKey)

  const query = useQuery<DashboardPackageQueryResponse, Error>({
    queryKey,
    queryFn: async ({ signal }) =>
      guardedManagedQuery(keyId, () =>
        requestManagedQuery(
          dashboardId,
          {
            chart_ids: request?.chart_ids ? [...request.chart_ids] : null,
            measure: context.measure ?? null,
            audience: context.audience ?? null,
            category: context.category ?? null,
            advertisers: normalizeSet(context.advertisers),
            date_interval: context.date_interval ?? null,
            display_brands: normalizeSet(context.display_brands),
            profile_year: context.profile_year ?? null,
            active_week_threshold: context.active_week_threshold ?? null,
            options: [...(request?.options ?? [])],
          },
          {
            signal,
            generationFingerprint,
            expectedGeneration,
            hooks: { refreshGeneration },
          }
        )
      ),
    enabled: enabled && !!dashboardId && !!accessToken && !!generationFingerprint,
  })

  return {
    ...query,
    contextSignature,
    failure: query.error ? classifyManagedQueryError(query.error) : null,
  }
}
