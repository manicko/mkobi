import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act } from '@testing-library/react'
import { QueryClient } from '@tanstack/react-query'
import type { DashboardDetail } from '../../../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
} from '../../../shared/types/managedDashboard.types'
import { ErrorCode, PackageDataStatus } from '../../../shared/types/enums'
import { authIdentityQueryKey } from '../../../shared/auth/identity'
import { beginAuthenticatedSession, isAuthenticatedSessionCurrent } from '../../../shared/auth/tokenStore'
import {
  buildExpectedGeneration,
  buildManagedGeneration,
} from '../ui/managed/managedDashboardViewState'

// Task 022. Every case runs against a REAL `QueryClient` and the real callable
// fence in `managedDashboardApi`; only Axios is mocked. The assertions concern
// cache correctness after a data write, not rendering: a refresh must be forced
// (never served from a fresh cache), a late response issued under the fenced
// generation must not land, and one write refreshes each affected query once.
const { post, get } = vi.hoisted(() => ({
  post: vi.fn<(
    url: string,
    body: ManagedV2QueryRequest,
    config: { signal?: AbortSignal; skipErrorToast?: boolean; skipAuthRefresh?: boolean; authSessionRevision?: number },
  ) => Promise<{ data: DashboardPackageQueryResponse }>>(),
  get: vi.fn<(url: string, config: { signal?: AbortSignal; skipErrorToast?: boolean; skipAuthRefresh?: boolean;
    authSessionRevision?: number }) => Promise<{ data: DashboardDetail }>>(),
}))

vi.mock('../../../shared/api/axiosInstance', () => ({
  default: { post, get, delete: vi.fn(), put: vi.fn(), patch: vi.fn() },
}))

import type { ManagedV2QueryRequest } from '../api/managedDashboardApi'
import {
  acceptClearResult,
  managedGenerationSignature,
  managedV2DashboardQueryKey,
  managedV2OptionPageQueryKey,
  reconcileCurrentData,
  refreshAfterBatch,
  requestManagedV2Query,
} from '../api/managedDashboardApi'
import {
  dashboardDetailQueryKey,
} from '../api/dashboardApi'

const ACTOR_ID = 'actor-1'
const DASHBOARD_ID = 'managed-1'

function dashboard(): DashboardDetail {
  return {
    id: DASHBOARD_ID, name: 'Managed Dashboard', description: null,
    config: {
      graph_types: [],
      package_binding: {
        package_key: 'fixture', schema_version: 1, version: '1.0.0', processor_key: 'fixture',
        processor_version: 1, fingerprint: 'fp-abc', data_contract_fingerprint: 'contract-1',
        definition_revision: 7, runtime_ids: {},
        snapshot: {
          manifest: {
            key: 'fixture', schema_version: 1, version: '1.0.0', title: 'Fixture',
            processor: 'fixture', processor_version: 1, required_capabilities: ['entity_scope_v2'],
            files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
          },
          processing: {
            delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
            fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
            eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
            ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
          },
          metrics: {
            default: 'rating', duration_scale_seconds: 30, duration_families: [],
            measures: [{ id: 'rating', label: 'Rating', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
          },
          charts: [{
            id: 'annual', code: 'annual-volume', title: 'Annual volume', kind: 'stacked_bar',
            orientation: 'v', period: 'calendar_year', dimensions: ['year', 'group'],
            measure_ids: ['rating'], denominator: 'none', segment_labels: 'absolute',
          }],
          filters: [
            { id: 'audience', label: 'Audience', kind: 'select', binding: 'row', field: 'audience', scope: 'global', chart_ids: [], required: true, default_policy: 'require_choice' },
          ],
          layout: { top_filter_ids: ['audience'], sections: [{ id: 'overview', chart_ids: ['annual'], filter_ids: [] }], stack_on_narrow_screens: true },
        },
      },
      package_data_state: { published_revision: 3, reset_epoch: 2, status: PackageDataStatus.COMPATIBLE },
    },
    permission: 'view', layout_id: null, layout: null,
    created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
  }
}

function chartResult(value: number): ChartResult {
  return {
    chart_id: 'annual', status: 'complete',
    scope: {
      audience: 'Adults 18+', category: null, advertisers: [], date_start: null, date_end: null,
      profile_year: null, iso_year: null, iso_week_start: null, iso_week_end: null, current_partial_week: false,
      active_week_threshold: null, weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:Acme', value: 'Acme', label: 'Acme' }],
    rows: [{ key: { year: 2026 }, values: { value: { value, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
}

/** A dashboard response echoing the source dashboard's generation. */
function response(
  source: DashboardDetail,
  request: ManagedV2QueryRequest,
  value: number,
  generation = buildManagedGeneration(source.id, source.config.package_binding!, source.config.package_data_state),
): DashboardPackageQueryResponse {
  return {
    generation,
    entity_scope: request.entity_scope,
    context: {
      measures: {
        selected: 'rating', selected_label: 'Rating', family: 'ordinary', standardized: false,
        catalog: [{ id: 'rating', label: 'Rating', family: 'ordinary', standardized: false }],
      },
      controls: [], business_timezone: 'Europe/Podgorica', reference_date: '2026-01-31',
    },
    charts: request.chart_ids?.length ? [chartResult(value)] : [],
    options: (request.options ?? []).map(({ control_id, offset, limit }) => ({
      control_id, offset, limit, total_count: 1, values: [{ value: 'Adults 18+', label: 'Adults 18+' }], validity: null,
    })),
    coverage: { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31', observed_date_count: 3, observed_gaps: false },
    total_returned_rows: request.chart_ids?.length ? 1 : 0,
    output_limit_reached: false,
  }
}

function hold<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: Error) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function apiError(status: number, code: ErrorCode) {
  return Object.assign(new Error('Fixture failure'), {
    response: { status, data: { type: 'about:blank', title: 'Query failed', status, code, detail: 'Fixture failure' } },
  })
}

function detailAuthority(source: DashboardDetail, sessionRevision: number) {
  const binding = source.config.package_binding!
  return {
    actorId: ACTOR_ID,
    sessionRevision,
    generation: buildManagedGeneration(source.id, binding, source.config.package_data_state),
  }
}

/** The exact market request the V2 host builds for the accepted fixture. */
function marketRequest(source: DashboardDetail): ManagedV2QueryRequest {
  const binding = source.config.package_binding!
  return {
    chart_ids: ['annual'],
    measure: 'rating',
    audience: 'Adults 18+',
    date_interval: null,
    entity_scope: { dimension_mode: 'brand', category_ids: [], entity_ids: [] },
    options: [{ control_id: 'audience', offset: 0, limit: 100 }],
    expected_generation: buildExpectedGeneration(binding, source.config.package_data_state),
  }
}

/** The exact options-only request the host issues for a page read. */
function optionsRequest(source: DashboardDetail): ManagedV2QueryRequest {
  const binding = source.config.package_binding!
  return {
    chart_ids: [],
    measure: 'rating',
    audience: 'Adults 18+',
    date_interval: null,
    entity_scope: { dimension_mode: 'brand', category_ids: [], entity_ids: [] },
    options: [{ control_id: 'audience', offset: 0, limit: 100 }],
    expected_generation: buildExpectedGeneration(binding, source.config.package_data_state),
  }
}

/**
 * Seed a *fresh* market entry so cache reuse would be observable: the forced
 * refresh must replace this value rather than serve it.
 */
function seed(client: QueryClient, authority: ReturnType<typeof detailAuthority>, request: ManagedV2QueryRequest) {
  const key = managedV2DashboardQueryKey(DASHBOARD_ID, authority, request)
  client.setQueryData(key, response(dashboard(), request, 1))
  return key
}

/** Read the chart value stored under one market key, if any. */
function cachedValue(client: QueryClient, key: readonly unknown[]): unknown {
  return client.getQueryData<DashboardPackageQueryResponse>(key)?.charts[0]?.rows[0]?.values.value ?? null
}

let client: QueryClient
let source: DashboardDetail
let sessionRevision: number

beforeEach(() => {
  sessionRevision = beginAuthenticatedSession('test-token')
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(authIdentityQueryKey(sessionRevision), { id: ACTOR_ID })
  source = dashboard()
  post.mockReset()
  get.mockReset()
})

describe('fence refresh after a committed batch publication', () => {
  it('forces one metadata GET and one replacement chart read even when the cache is fresh', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const key = seed(client, authority, marketRequest(source))
    expect(cachedValue(client, key)).toEqual({ value: 1, reason: null })
    get.mockResolvedValue({ data: source })
    post.mockImplementation((_url, request) => Promise.resolve({ data: response(source, request, 2) }))

    const fence = await refreshAfterBatch(client, {
      dashboardId: DASHBOARD_ID, authority, scopedRequests: { market: marketRequest(source) },
    })

    expect(post).toHaveBeenCalledTimes(1)
    expect(post.mock.calls[0][1].chart_ids).toEqual(['annual'])
    const [url, detail] = get.mock.calls[0]
    expect(url).toBe(`/dashboards/${DASHBOARD_ID}`)
    expect(detail).toMatchObject({ skipErrorToast: true, skipAuthRefresh: true, authSessionRevision: sessionRevision })
    expect(fence.reason, `${String(fence.error)} rev=${sessionRevision} current=${isAuthenticatedSessionCurrent(sessionRevision)} actor=${JSON.stringify(client.getQueryData(authIdentityQueryKey(sessionRevision)))}`).toBeUndefined()
    expect(fence.refreshed).toBe(true)
    expect(fence.generationId).toBe(managedGenerationSignature(authority.generation))
    // The stale entry was replaced by one fresh read, not served from cache.
    expect(fence.replacedQueries).toBe(1)
    expect(cachedValue(client, key)).toEqual({ value: 2, reason: null })
  })

  it('coalesces concurrent writes into one refresh and reads nothing for zero eligible queries', async () => {
    const authority = detailAuthority(source, sessionRevision)
    seed(client, authority, marketRequest(source))
    get.mockResolvedValue({ data: source })
    post.mockImplementation((_url, request) => Promise.resolve({ data: response(source, request, 3) }))

    const scopedRequests = { market: marketRequest(source) }
    const [first, second] = await Promise.all([
      refreshAfterBatch(client, { dashboardId: DASHBOARD_ID, authority, scopedRequests }),
      refreshAfterBatch(client, { dashboardId: DASHBOARD_ID, authority, scopedRequests }),
    ])
    expect(post).toHaveBeenCalledTimes(1)
    expect(get).toHaveBeenCalledTimes(1)
    expect(second).toBe(first)

    const bare = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    bare.setQueryData(authIdentityQueryKey(sessionRevision), { id: ACTOR_ID })
    const zero = await refreshAfterBatch(bare, {
      dashboardId: DASHBOARD_ID, authority, eligible: false, scopedRequests,
    })
    expect(zero.refreshed).toBe(false)
    expect(zero.reason).toBe('no_eligible_queries')
    expect(zero.replacedQueries).toBe(0)
    expect(post).toHaveBeenCalledTimes(1)
    expect(get).toHaveBeenCalledTimes(1)
  })

  it('discards a late chart response issued under the fenced generation', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const market = marketRequest(source)
    const stale = hold<{ data: DashboardPackageQueryResponse }>()
    const fresh = hold<{ data: DashboardPackageQueryResponse }>()
    let calls = 0
    post.mockImplementation(() => (calls++ === 0 ? stale.promise : fresh.promise))
    get.mockResolvedValue({ data: source })

    const key = managedV2DashboardQueryKey(DASHBOARD_ID, authority, market)
    const before = client.fetchQuery({
      queryKey: key,
      staleTime: 0,
      retry: false,
      queryFn: ({ signal }) => sendQuery(`/dashboards/${DASHBOARD_ID}/package-query`, market, signal ?? new AbortController().signal),
    })
    // The fence cancels this read; its rejection is expected, not an error.
    const beforeSettled = before.catch((error: unknown) => error)
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(1))

    const refreshing = refreshAfterBatch(client, {
      dashboardId: DASHBOARD_ID, authority, scopedRequests: { market },
    })
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    const [staleSignal, freshSignal] = post.mock.calls.map(([, , config]) => config.signal)
    expect(staleSignal?.aborted).toBe(true)

    // The late response settles before the replacement: it must not enter.
    await act(() => { stale.resolve({ data: response(source, market, 10) }); return Promise.resolve() })
    await beforeSettled
    expect(cachedValue(client, key)).toBeNull()

    await act(() => { fresh.resolve({ data: response(source, market, 40) }); return Promise.resolve() })
    await refreshing

    expect(freshSignal?.aborted).toBe(false)
    expect(cachedValue(client, key)).toEqual({ value: 40, reason: null })
  })

  it('removes the fenced generation entries so only an admitted newer publication can win', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const key = seed(client, authority, marketRequest(source))
    get.mockResolvedValue({ data: source })
    const newer = { ...authority, generation: { ...authority.generation, published_revision: 4 } }
    post.mockImplementation((_url, request) =>
      Promise.resolve({ data: response(source, request, 50, newer.generation) }))

    const fence = await refreshAfterBatch(client, {
      dashboardId: DASHBOARD_ID, authority, admitted: newer.generation, scopedRequests: { market: marketRequest(source) },
    })
    expect(fence.generationId).toBe(managedGenerationSignature(newer.generation))
    expect(fence.fencedGenerationId).toBe(managedGenerationSignature(authority.generation))
    expect(post).toHaveBeenCalledTimes(1)
    // The old generation's entry is gone; the replacement landed under the
    // admitted newer generation, keyed by the same accepted body it sent.
    expect(client.getQueryData(key)).toBeUndefined()
    expect(post.mock.calls[0][1].expected_generation)
      .toEqual({ published_revision: 4, reset_epoch: 2, definition_revision: 7, fingerprint: 'fp-abc' })
    const acceptedKey = managedV2DashboardQueryKey(
      DASHBOARD_ID, newer, { ...marketRequest(source), expected_generation: post.mock.calls[0][1].expected_generation },
    )
    expect(cachedValue(client, acceptedKey)).toEqual({ value: 50, reason: null })
  })

  it('keeps a consistent state when the refresh read fails after an accepted write', async () => {
    const authority = detailAuthority(source, sessionRevision)
    seed(client, authority, marketRequest(source))
    get.mockRejectedValue(apiError(503, ErrorCode.INTERNAL_ERROR))

    const fence = await refreshAfterBatch(client, {
      dashboardId: DASHBOARD_ID, authority, scopedRequests: { market: marketRequest(source) },
    })
    expect(fence.refreshed).toBe(false)
    expect(fence.reason).toBe('refresh_failed')
    expect(fence.error).toBeInstanceOf(Error)
    expect(post).not.toHaveBeenCalled()
    // The accepted generation stays published even when the read failed.
    expect(fence.generationId).toBe(managedGenerationSignature(authority.generation))
    expect(fence.replacedQueries).toBe(0)
  })

  it('rejects restored history and a superseded actor without issuing a read', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const historical = { ...authority, generation: { ...authority.generation, published_revision: 2 } }
    await expect(refreshAfterBatch(client, {
      dashboardId: DASHBOARD_ID, authority, admitted: historical.generation,
    })).rejects.toThrow(/history|current/i)
    expect(post).not.toHaveBeenCalled()
    expect(get).not.toHaveBeenCalled()

    client.setQueryData(authIdentityQueryKey(sessionRevision), { id: 'other-actor' })
    await expect(refreshAfterBatch(client, { dashboardId: DASHBOARD_ID, authority })).rejects.toThrow()
    expect(post).not.toHaveBeenCalled()
    expect(get).not.toHaveBeenCalled()
  })
})

describe('fence after a verified data reset', () => {
  it('patches only the data state, forces one metadata GET and discards a late options response', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const options = optionsRequest(source)
    const optionKey = managedV2OptionPageQueryKey(DASHBOARD_ID, authority, options)
    const stale = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation(() => stale.promise)
    const before = client.fetchQuery({
      queryKey: optionKey,
      staleTime: 0,
      retry: false,
      queryFn: ({ signal }) => sendQuery(`/dashboards/${DASHBOARD_ID}/package-query`, options, signal ?? new AbortController().signal),
    })
    // The fence cancels this read; its rejection is expected, not an error.
    const beforeSettled = before.catch((error: unknown) => error)
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    const detailKey = dashboardDetailQueryKey(DASHBOARD_ID, authority)
    client.setQueryData(detailKey, source)
    const emptied = {
      ...source,
      config: {
        ...source.config,
        package_data_state: { published_revision: 3, reset_epoch: 3, status: PackageDataStatus.EMPTY },
      },
    }
    get.mockResolvedValue({ data: emptied })

    const result = await acceptClearResult(client, {
      dashboardId: DASHBOARD_ID,
      authority,
      dataState: { published_revision: 3, reset_epoch: 3, status: PackageDataStatus.EMPTY },
    })

    expect(result.accepted).toBe(true)
    expect(result.refreshed).toBe(true)
    const [staleSignal] = post.mock.calls.map(([, , config]) => config.signal)
    expect(staleSignal?.aborted).toBe(true)
    expect(get).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledTimes(1)
    const patched = client.getQueryData(detailKey) as DashboardDetail
    expect(patched.config.package_data_state)
      .toEqual({ published_revision: 3, reset_epoch: 3, status: PackageDataStatus.EMPTY })
    expect(patched.config.package_binding).toEqual(source.config.package_binding)
    expect(client.getQueryData(optionKey)).toBeUndefined()

    await act(() => { stale.resolve({ data: response(source, options, 9) }); return Promise.resolve() })
    await beforeSettled
    expect(client.getQueryData(optionKey)).toBeUndefined()
  })

  it('retains the accepted clear and offers a read-only retry when the metadata GET fails', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const detailKey = dashboardDetailQueryKey(DASHBOARD_ID, authority)
    client.setQueryData(detailKey, source)
    get.mockRejectedValue(apiError(503, ErrorCode.INTERNAL_ERROR))

    const result = await acceptClearResult(client, {
      dashboardId: DASHBOARD_ID,
      authority,
      dataState: { published_revision: 3, reset_epoch: 3, status: PackageDataStatus.EMPTY },
    })

    expect(result.accepted).toBe(true)
    expect(result.refreshed).toBe(false)
    expect(result.retry).toEqual({ kind: 'read_only', dashboardId: DASHBOARD_ID })
    expect((client.getQueryData(detailKey) as DashboardDetail).config.package_data_state?.status)
      .toBe(PackageDataStatus.EMPTY)
  })
})

describe('reconcile current data', () => {
  it('forces one fresh read after an ambiguous clear and never mutates the detail', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const detailKey = dashboardDetailQueryKey(DASHBOARD_ID, authority)
    client.setQueryData(detailKey, source)
    get.mockResolvedValue({ data: source })

    const reconciled = await reconcileCurrentData(client, { dashboardId: DASHBOARD_ID, authority })
    expect(reconciled.refreshed).toBe(true)
    expect(get).toHaveBeenCalledTimes(1)
    expect((client.getQueryData(detailKey) as DashboardDetail).config.package_data_state)
      .toEqual(source.config.package_data_state)
  })
})

/** One package-query send through the shared Axios boundary. */
async function sendQuery(url: string, body: ManagedV2QueryRequest, signal: AbortSignal) {
  return post(url, body, { signal, skipErrorToast: true })
}

/**
 * Task 182: the fence's replacement reads cross the same admission boundary as
 * the rendered host, so one dashboard's replacement read holds that scope until
 * it actually settles. These cases drive the real `refreshAfterBatch` and the
 * real callable read against the same actor, session revision and dashboard.
 */
describe('managed read admission at the fence boundary (task 182)', () => {
  it('holds the scope until a replacement read settles, then admits the next read', async () => {
    const authority = detailAuthority(source, sessionRevision)
    const market = marketRequest(source)
    const held = hold<{ data: DashboardPackageQueryResponse }>()
    post.mockImplementation(() => held.promise)
    get.mockResolvedValue({ data: source })

    const refreshing = refreshAfterBatch(client, {
      dashboardId: DASHBOARD_ID, authority, scopedRequests: { market },
    })
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(1))

    // The second read of the same scope is not dispatched while the fence's
    // replacement read is outstanding.
    const queued = requestManagedV2Query(DASHBOARD_ID, market, authority, new AbortController().signal)
    for (let index = 0; index < 8; index += 1) await Promise.resolve()
    expect(post).toHaveBeenCalledTimes(1)

    // Only the replacement read's own settlement releases the lease.
    await act(() => { held.resolve({ data: response(source, market, 7) }); return Promise.resolve() })
    await refreshing
    await expect(queued).resolves.toMatchObject({ total_returned_rows: 1 })

    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[0][2]).toMatchObject({ timeout: 45_000, transitional: { clarifyTimeoutError: true } })
    expect(post.mock.calls[1][2]).toMatchObject({ timeout: 45_000, transitional: { clarifyTimeoutError: true } })

    // The registry is drained: a further read of the same scope dispatches at
    // once instead of waiting behind a retained entry.
    post.mockResolvedValueOnce({ data: response(source, market, 8) })
    await expect(requestManagedV2Query(DASHBOARD_ID, market, authority, new AbortController().signal))
      .resolves.toMatchObject({ total_returned_rows: 1 })
    expect(post).toHaveBeenCalledTimes(3)
  })
})
