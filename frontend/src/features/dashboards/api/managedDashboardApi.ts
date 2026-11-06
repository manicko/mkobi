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
import { AuthSessionSupersededError, isAuthenticatedSessionCurrent, useAuthToken } from '../../../shared/auth/tokenStore'
import { ErrorCode } from '../../../shared/types/enums'
import type { DashboardPackageBinding, PackageChartDefinition } from '../../../shared/types/api.types'
import {
  DEFAULT_OPTION_PAGE_LIMIT,
  MAX_OPTION_PAGE_LIMIT,
  MAX_SELECTION_VALUES,
} from '../../../shared/types/managedDashboard.types'
import type {
  DashboardPackageQueryRequest,
  DashboardPackageQueryResponse,
  DashboardQueryGeneration,
  ExpectedGeneration,
  QueryDateInterval,
  QueryEntityScope,
  QueryOptionControl,
} from '../../../shared/types/managedDashboard.types'
import {
  normalizeManagedV2Context,
  normalizeManagedV2Ids,
  type ManagedControlSelections,
  type ManagedV2QueryContext,
} from '../model/managedDashboardState'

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

/** Complete wire identity, including null publication and reset epochs. */
export function managedGenerationSignature(generation: DashboardQueryGeneration): string {
  return JSON.stringify([
    generation.dashboard_id, generation.package_key, generation.schema_version,
    generation.version, generation.definition_revision, generation.data_contract_fingerprint,
    generation.fingerprint, generation.published_revision, generation.reset_epoch,
  ])
}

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
  input: ManagedQueryContextInput | ManagedV2QueryContext
): string {
  if ('entity_scope' in input) {
    return JSON.stringify({
      measure: input.measure,
      audience: input.audience,
      date_interval: input.date_interval && { start: input.date_interval.start, end: input.date_interval.end },
      profile_year: input.profile_year,
      entity_scope: {
        dimension_mode: input.entity_scope.dimension_mode,
        category_ids: normalizeManagedV2Ids(input.entity_scope.category_ids),
        entity_ids: normalizeManagedV2Ids(input.entity_scope.entity_ids),
      },
    })
  }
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

export type ManagedV2Scope = 'market' | 'structure'

export type ManagedV2QueryRequest = Omit<
  DashboardPackageQueryRequest,
  'category' | 'advertisers' | 'display_brands' | 'active_week_threshold' | 'entity_scope'
> & { entity_scope: QueryEntityScope }

export interface ManagedV2RequestInput {
  binding: DashboardPackageBinding
  selections: ManagedControlSelections
  scope: ManagedV2Scope
  expectedGeneration: ExpectedGeneration
  options?: readonly QueryOptionControl[]
}

const PROFILE_SHARE_SEGMENTS = new Set(['ad_type', 'distribution', 'prime_status', 'position', 'channel'])

function chartScope(chart: PackageChartDefinition): ManagedV2Scope | null {
  const { kind, period, denominator, segment_field: segment } = chart
  if (segment == null) {
    if (period === 'calendar_year' && (
      (kind === 'stacked_bar' && denominator === 'none') || (kind === 'share_bar' && denominator === 'eligible_year')
    )) return 'market'
    if (period === 'comparable_ytd' && kind === 'grouped_bar' && denominator === 'none') return 'market'
    if (period === 'iso_week_previous_year' && kind === 'bar_line' && denominator === 'none' && chart.previous_year_total_line) {
      return 'market'
    }
    if (period === 'profile_year' && kind === 'scatter' && denominator === 'observed_weeks' &&
        chart.scatter == null && !chart.prior_to_current_arrows) return 'structure'
  }
  if (period === 'profile_year' && denominator === 'display_group') {
    if (kind === 'stacked_bar' && segment === 'duration_seconds' && chart.show_duration_average) return 'structure'
    if (kind === 'share_bar' && segment != null && PROFILE_SHARE_SEGMENTS.has(segment)) return 'structure'
  }
  return null
}

function copyOption({ control_id, offset, limit, search }: QueryOptionControl): QueryOptionControl {
  return { control_id, offset, limit, ...(search === undefined ? {} : { search }) }
}

function copyExpectedGeneration(expected: ExpectedGeneration): ExpectedGeneration {
  return {
    published_revision: expected.published_revision,
    reset_epoch: expected.reset_epoch,
    definition_revision: expected.definition_revision,
    fingerprint: expected.fingerprint,
  }
}

function buildManagedV2Request(input: ManagedV2RequestInput, optionsOnly: boolean): ManagedV2QueryRequest {
  const { binding, scope, selections, expectedGeneration, options } = input
  const { measure, audience, date_interval, profile_year, entity_scope } = normalizeManagedV2Context(binding, selections)
  let chart_ids: string[] = []
  if (!optionsOnly && audience) {
    const allowed = new Set(binding.snapshot.charts.filter((chart) => chartScope(chart) === scope).map((chart) => chart.id))
    chart_ids = binding.snapshot.layout.sections.flatMap((section) => section.chart_ids.filter((id) => allowed.has(id)))
  }
  return {
    chart_ids, measure, audience, date_interval, entity_scope,
    ...(scope === 'structure' && profile_year != null ? { profile_year } : {}),
    options: (options ?? []).map(copyOption),
    expected_generation: copyExpectedGeneration(expectedGeneration),
  }
}

/** Build a scoped chart request, or initial discovery when audience is still unset. */
export function buildManagedV2ChartRequest(input: ManagedV2RequestInput): ManagedV2QueryRequest {
  return buildManagedV2Request(input, false)
}

/** Build a page/search request that cannot fall through to implicit all-chart selection. */
export function buildManagedV2OptionsRequest(input: ManagedV2RequestInput): ManagedV2QueryRequest {
  return buildManagedV2Request(input, true)
}

export interface ManagedV2RequestAuthority {
  actorId: string
  sessionRevision: number
  generation: DashboardQueryGeneration
}

export const MANAGED_V2_QUERY_POLICY = {
  retry: false, retryOnMount: false, refetchOnMount: false,
  refetchOnWindowFocus: false, refetchOnReconnect: false,
} as const

export class ManagedV2ResponseMismatchError extends Error {
  constructor() {
    super('Managed response does not match its request scope and generation')
    this.name = 'ManagedV2ResponseMismatchError'
  }
}

function managedV2Key(
  prefix: typeof MANAGED_QUERY_KEY_PREFIX | typeof MANAGED_OPTION_PAGE_KEY_PREFIX,
  dashboardId: string,
  authority: ManagedV2RequestAuthority,
  request: ManagedV2QueryRequest,
) {
  const expected = request.expected_generation
  const shape = JSON.stringify({
    chart_ids: request.chart_ids,
    options: request.options?.map(copyOption),
    expected_generation: expected ? copyExpectedGeneration(expected) : expected,
  })
  return [
    prefix, dashboardId, 'v2', authority.actorId, authority.sessionRevision,
    managedGenerationSignature(authority.generation), managedDashboardContextSignature(request), shape,
  ] as const
}

export function managedV2DashboardQueryKey(
  dashboardId: string, authority: ManagedV2RequestAuthority, request: ManagedV2QueryRequest,
) {
  return managedV2Key(MANAGED_QUERY_KEY_PREFIX, dashboardId, authority, request)
}

export function managedV2OptionPageQueryKey(
  dashboardId: string, authority: ManagedV2RequestAuthority, request: ManagedV2QueryRequest,
) {
  return managedV2Key(MANAGED_OPTION_PAGE_KEY_PREFIX, dashboardId, authority, request)
}

/** Send the exact V2 key body once. The host owns recovery on a typed conflict. */
export async function requestManagedV2Query(
  dashboardId: string,
  request: ManagedV2QueryRequest,
  authority: ManagedV2RequestAuthority,
  signal: AbortSignal,
): Promise<DashboardPackageQueryResponse> {
  const requireCurrent = () => {
    signal.throwIfAborted()
    if (!isAuthenticatedSessionCurrent(authority.sessionRevision)) throw new AuthSessionSupersededError()
  }
  requireCurrent()
  const { data } = await axiosInstance.post<DashboardPackageQueryResponse>(managedQueryPath(dashboardId), request, {
    signal, authSessionRevision: authority.sessionRevision, skipErrorToast: true, skipAuthRefresh: true,
  })
  requireCurrent()
  const echoed = data.entity_scope
  const expected = request.entity_scope
  const matches = data.generation && managedGenerationSignature(data.generation) === managedGenerationSignature(authority.generation) &&
    echoed?.dimension_mode === expected.dimension_mode &&
    JSON.stringify(echoed.category_ids) === JSON.stringify(expected.category_ids) &&
    JSON.stringify(echoed.entity_ids) === JSON.stringify(expected.entity_ids) &&
    (request.chart_ids == null || JSON.stringify(data.charts.map((chart) => chart.chart_id)) === JSON.stringify(request.chart_ids)) &&
    data.options.length === (request.options?.length ?? 0) &&
    (request.options ?? []).every((option, index) => {
      const page = data.options[index]
      return page.control_id === option.control_id && page.offset === option.offset && page.limit === option.limit
    })
  if (!matches) throw new ManagedV2ResponseMismatchError()
  return data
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


// ---------------------------------------------------------------------------
// Contextual option pages (B05-B)
//
// Option discovery and page reads are additive to the chart boundary above.
// They POST to the same package-query route but as an options-only request
// (``chart_ids: []``), which the accepted contract permits without an audience,
// so a control can offer its own alternatives before any chart is requested.
// Each page is keyed through ``managedOptionPageQueryKey`` so a changed
// selection context invalidates it.
// ---------------------------------------------------------------------------

/** The control-id slot used for a multi-control discovery page read. */
export const MANAGED_DISCOVERY_PAGE_KEY = '__discovery__'

/** The bound on generation-conflict restarts during a full-page enumeration. */
export const MAX_SELECT_ALL_RESTARTS = 1

/** Params shared by the option-page reader. */
export interface ManagedOptionPageParams {
  dashboardId: string
  generationFingerprint: string
  expectedGeneration?: ExpectedGeneration | null
  context: ManagedQueryContextInput
  /** The declared control ids to read pages for in one options-only request. */
  controlIds: readonly string[]
  offset?: number
  limit?: number
  enabled?: boolean
  refreshGeneration?: () => Promise<ManagedGenerationRefresh | null>
  signal?: AbortSignal
  operationId?: number
}

/** Clamp a requested page limit into the accepted bounds. */
function clampPageLimit(limit: number | undefined): number {
  if (limit === undefined) {
    return DEFAULT_OPTION_PAGE_LIMIT
  }
  return Math.max(1, Math.min(MAX_OPTION_PAGE_LIMIT, Math.trunc(limit)))
}

/** Build the options-only request body for one set of control pages. */
function optionRequest(
  context: ManagedQueryContextInput,
  controlIds: readonly string[],
  offset: number,
  limit: number
): DashboardPackageQueryRequest {
  return {
    chart_ids: [],
    measure: context.measure ?? null,
    audience: context.audience ?? null,
    category: context.category ?? null,
    advertisers: normalizeSet(context.advertisers),
    date_interval: context.date_interval ?? null,
    display_brands: normalizeSet(context.display_brands),
    profile_year: context.profile_year ?? null,
    active_week_threshold: context.active_week_threshold ?? null,
    options: controlIds.map((controlId) => ({ control_id: controlId, offset, limit })),
  }
}

/**
 * Read one options-only page set through the generation-safe boundary.
 *
 * The same bounded 409 rebind and latest-request guard apply as for charts, so
 * a superseded option read can never replace a newer one.
 */
export async function requestManagedOptions(
  dashboardId: string,
  context: ManagedQueryContextInput,
  controlIds: readonly string[],
  offset: number,
  limit: number,
  options: RequestManagedQueryOptions
): Promise<DashboardPackageQueryResponse> {
  const guardKey = JSON.stringify(
    managedOptionPageQueryKey(
      dashboardId,
      options.generationFingerprint,
      [...controlIds].sort().join('+'),
      offset,
      limit,
      managedDashboardContextSignature(context)
    )
  )
  return guardedManagedQuery(guardKey, () =>
    requestManagedQuery(
      dashboardId,
      optionRequest(context, controlIds, offset, limit),
      options
    )
  )
}

/**
 * The contextual option-page hook.
 *
 * Enabled without an audience (options-only discovery). Keyed through
 * ``managedOptionPageQueryKey`` so a changed selection context yields a distinct
 * cache entry and the previous page cannot be shown as current.
 */
export function useManagedOptionPage(
  params: ManagedOptionPageParams
): UseQueryResult<DashboardPackageQueryResponse, Error> & ManagedDashboardQueryState {
  const {
    dashboardId,
    generationFingerprint,
    expectedGeneration = null,
    context,
    controlIds,
    offset = 0,
    limit = DEFAULT_OPTION_PAGE_LIMIT,
    enabled = true,
    refreshGeneration,
    signal: operationSignal,
    operationId,
  } = params

  const accessToken = useAuthToken()
  const contextSignature = managedDashboardContextSignature(context)
  const pageLimit = clampPageLimit(limit)
  const controlKey = [...controlIds].sort().join('+')
  const discovery = controlIds.length > 1
  const queryKey = [...managedOptionPageQueryKey(
    dashboardId,
    generationFingerprint,
    discovery ? MANAGED_DISCOVERY_PAGE_KEY : controlKey,
    offset,
    pageLimit,
    contextSignature
  ), expectedGeneration, operationId]
  const keyId = JSON.stringify(queryKey)

  const query = useQuery<DashboardPackageQueryResponse, Error>({
    queryKey,
    queryFn: async ({ signal }) =>
      guardedManagedQuery(keyId, () =>
        requestManagedQuery(
          dashboardId,
          optionRequest(context, controlIds, offset, pageLimit),
          {
            signal: operationSignal ? AbortSignal.any([signal, operationSignal]) : signal,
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

/** Outcome of a full-page enumeration: the value set plus its completeness. */
export interface ManagedEnumerationResult {
  controlId: string
  values: string[]
  totalCount: number
  /**
   * True only when every page was read under ONE coherent generation and the
   * union covers ``totalCount``. A partial or cross-generation read is never
   * reported complete, so a first-page-only result can never be committed as All.
   */
  complete: boolean
  restartCount: number
  generation: DashboardQueryGeneration | null
  validSelectedValues: string[]
}

/** Options accepted by {@link enumerateAllOptionValues}. */
export interface EnumerateOptionValuesOptions {
  signal?: AbortSignal
  generationFingerprint: string
  expectedGeneration?: ExpectedGeneration | null
  hooks?: ManagedQueryClientHooks
}

/**
 * Enumerate EVERY page of one control's options under one generation.
 *
 * The loop walks ``offset`` from zero until it has read ``total_count`` values,
 * and compares every field of each page's generation. On a generation change it discards the partial enumeration
 * and restarts from zero with a refreshed expected generation, bounded by
 * ``MAX_SELECT_ALL_RESTARTS``. A partial, cross-generation or over-limit
 * enumeration is returned with ``complete: false`` and must never be committed as
 * a Select-all.
 */
export async function enumerateAllOptionValues(
  dashboardId: string,
  context: ManagedQueryContextInput,
  controlId: string,
  options: EnumerateOptionValuesOptions
): Promise<ManagedEnumerationResult> {
  let restarts = 0
  let generation = options.generationFingerprint
  let expected = options.expectedGeneration ?? null
  const immutableContext: ManagedQueryContextInput = {
    ...context,
    advertisers: [...(context.advertisers ?? [])],
    display_brands: [...(context.display_brands ?? [])],
    date_interval: context.date_interval ? { ...context.date_interval } : null,
  }
  const incomplete = (totalCount: number): ManagedEnumerationResult => ({
    controlId, values: [], totalCount, complete: false, restartCount: restarts,
    generation: null, validSelectedValues: [],
  })

  for (;;) {
    const collected = new Set<string>()
    let offset = 0
    let totalCount = 0
    let passGeneration: DashboardQueryGeneration | null = null
    let validSelectedValues: string[] = []
    let incoherent = false

    for (;;) {
      options.signal?.throwIfAborted()
      const response = await requestManagedOptions(
        dashboardId,
        immutableContext,
        [controlId],
        offset,
        MAX_OPTION_PAGE_LIMIT,
        {
          signal: options.signal,
          generationFingerprint: generation,
          expectedGeneration: expected,
          hooks: options.hooks,
        }
      )
      options.signal?.throwIfAborted()
      if (passGeneration === null) {
        passGeneration = response.generation
      } else if (managedGenerationSignature(response.generation) !== managedGenerationSignature(passGeneration)) {
        incoherent = true
        break
      }
      const page = response.options.find(
        (candidate) => candidate.control_id === controlId
      )
      if (!page || page.offset !== offset || page.limit <= 0) return incomplete(totalCount)
      if (offset === 0) {
        totalCount = page.total_count
        validSelectedValues = [...(page.validity?.valid ?? [])]
      } else if (page.total_count !== totalCount) {
        incoherent = true
        break
      }
      for (const value of page.values) {
        collected.add(value.value)
      }
      if (new Set([...collected, ...validSelectedValues]).size > MAX_SELECTION_VALUES) return incomplete(totalCount)
      offset += page.limit
      if (offset >= totalCount) {
        break
      }
    }

    if (!incoherent && collected.size === totalCount) {
      return {
        controlId,
        values: [...collected].sort(),
        totalCount,
        complete: true,
        restartCount: restarts,
        generation: passGeneration,
        validSelectedValues,
      }
    }

    // A short or cross-generation read means the generation moved under us.
    // Restart from zero, bounded, under a refreshed generation.
    if (restarts >= MAX_SELECT_ALL_RESTARTS || !options.hooks?.refreshGeneration) {
      return incomplete(totalCount)
    }
    options.signal?.throwIfAborted()
    const refreshed = await options.hooks.refreshGeneration()
    options.signal?.throwIfAborted()
    if (!refreshed) return incomplete(totalCount)
    restarts += 1
    generation = refreshed.generationFingerprint
    expected = refreshed.expectedGeneration
  }
}
