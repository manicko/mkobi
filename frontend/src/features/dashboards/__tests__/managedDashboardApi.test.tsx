import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import type { DashboardPackageQueryResponse, DashboardPackageQueryRequest } from '../../../shared/types/managedDashboard.types'

// ---------------------------------------------------------------------------
// The managed query client is the generation-safe boundary for B05-A. These
// tests pin the contract A2 and B05-B/C code against: the request shape and its
// abort signal, the cache identity of every context input, order-insensitive
// set inputs, the deliberate exclusion of `expected_generation` from the key,
// superseded-response rejection, the 409 generation/data error split, and the
// falsey-versus-null distinction the backend XOR semantics depend on.
// ---------------------------------------------------------------------------

const { post } = vi.hoisted(() => ({
  post: vi.fn<
    (
      url: string,
      body: unknown,
      config: { signal?: AbortSignal; skipErrorToast?: boolean }
    ) => Promise<{ data: DashboardPackageQueryResponse }>
  >(),
}))

vi.mock('../../../shared/api/axiosInstance', () => ({
  default: { post },
}))

vi.mock('../../../shared/auth/tokenStore', () => ({
  useAuthToken: () => 'test-token',
}))

import {
  managedDashboardApi,
  managedDashboardContextSignature,
  managedDashboardQueryKey,
  managedOptionPageQueryKey,
  managedQueryPath,
  useManagedDashboardQuery,
  guardedManagedQuery,
  SupersededManagedRequestError,
  type ManagedQueryContextInput,
  type ManagedGenerationRefresh,
  enumerateAllOptionValues,
  MAX_SELECT_ALL_RESTARTS,
} from '../api/managedDashboardApi'

/** A minimal response whose shape matches the accepted B04 contract. */
function makeResponse(
  fingerprint = 'fp',
  marker = 'gen'
): DashboardPackageQueryResponse {
  return {
    generation: {
      dashboard_id: 'dash-1',
      package_key: 'theiss',
      schema_version: 1,
      version: '1.0.0',
      definition_revision: 1,
      data_contract_fingerprint: 'dcf',
      fingerprint,
      published_revision: 1,
      reset_epoch: 0,
    },
    context: {
      measures: {
        selected: 'RtgPerSum',
        selected_label: 'Rating',
        family: 'ordinary',
        standardized: false,
        catalog: [],
      },
      controls: [],
      business_timezone: 'Europe/Podgorica',
      reference_date: '2026-10-28',
    },
    charts: [],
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
    // test-only marker used to identify which response landed
    marker,
  } as DashboardPackageQueryResponse & { marker: string }
}

function wrapper(queryClient: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

function newClient(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

beforeEach(() => {
  post.mockReset()
  post.mockResolvedValue({ data: makeResponse() })
})

describe('complete candidate enumeration', () => {
  const values = (prefix: string, count: number) => Array.from({ length: count }, (_, index) => `${prefix}-${index}`)
  function page(
    candidates: string[], offset: number, totalCount: number,
    generation: Partial<DashboardPackageQueryResponse['generation']> = {},
    valid: string[] = [],
  ): DashboardPackageQueryResponse {
    const response = makeResponse()
    return {
      ...response, generation: { ...response.generation, ...generation },
      options: [{ control_id: 'brands', offset, limit: 200, total_count: totalCount,
        values: candidates.map((value) => ({ value, label: value })),
        validity: { control_id: 'brands', valid, invalid: [] } }],
    }
  }
  const expected = { fingerprint: 'fp', definition_revision: 1, published_revision: 1, reset_epoch: 0 }

  it('enumerates more than 200 candidates under immutable context and returns accepted selected validity', async () => {
    const context = { audience: 'A', display_brands: ['selected'], advertisers: ['original'] }
    post.mockImplementation((_url, body) => {
      const request = body as DashboardPackageQueryRequest
      const offset = request.options![0].offset
      context.advertisers[0] = 'mutated'
      context.display_brands.push('intermediate')
      return Promise.resolve({ data: page(offset === 0 ? values('candidate', 200) : ['last'], offset, 201, {}, ['selected']) })
    })
    const result = await enumerateAllOptionValues('dash-1', context, 'brands', { generationFingerprint: 'fp', expectedGeneration: expected })
    expect(result).toMatchObject({ complete: true, totalCount: 201, generation: makeResponse().generation, validSelectedValues: ['selected'] })
    expect(result.values).toEqual([...values('candidate', 200), 'last'].sort())
    expect(post.mock.calls.map((call) => call[1])).toEqual([
      expect.objectContaining({ chart_ids: [], display_brands: ['selected'], advertisers: ['original'], options: [{ control_id: 'brands', offset: 0, limit: 200 }] }),
      expect.objectContaining({ chart_ids: [], display_brands: ['selected'], advertisers: ['original'], options: [{ control_id: 'brands', offset: 200, limit: 200 }] }),
    ])
  })

  it.each([
    { dashboard_id: 'other' }, { package_key: 'other' }, { schema_version: 2 },
    { version: '2.0.0' }, { definition_revision: 2 }, { data_contract_fingerprint: 'other' },
    { fingerprint: 'other' }, { published_revision: 2 }, { reset_epoch: 1 },
  ])('discards all partial candidates and restarts from zero for generation drift %j', async (changed) => {
    post.mockResolvedValueOnce({ data: page(values('old', 200), 0, 201) })
      .mockResolvedValueOnce({ data: page(['mixed'], 200, 201, changed) })
      .mockResolvedValueOnce({ data: page(['fresh'], 0, 1, changed) })
    const refreshGeneration = vi.fn(() => Promise.resolve({ generationFingerprint: changed.fingerprint ?? 'fp', expectedGeneration: { ...expected, ...changed } }))
    const result = await enumerateAllOptionValues('dash-1', {}, 'brands', { generationFingerprint: 'fp', hooks: { refreshGeneration } })
    expect(result).toMatchObject({ complete: true, values: ['fresh'], restartCount: 1, generation: { ...makeResponse().generation, ...changed } })
    expect(post.mock.calls.map((call) => (call[1] as DashboardPackageQueryRequest).options![0].offset)).toEqual([0, 200, 0])
  })

  it('distinguishes an unpublished generation from the first publication under the same fingerprint', async () => {
    post.mockResolvedValueOnce({ data: page(values('unpublished', 200), 0, 201, { published_revision: null }) })
      .mockResolvedValueOnce({ data: page(['published'], 200, 201, { published_revision: 1 }) })
    const result = await enumerateAllOptionValues('dash-1', {}, 'brands', { generationFingerprint: 'fp' })
    expect(result).toMatchObject({ complete: false, values: [], generation: null })
  })

  it('bounds unstable restarts and returns no partial candidates after exhaustion', async () => {
    post.mockImplementation((_url, body) => {
      const offset = (body as DashboardPackageQueryRequest).options![0].offset
      return Promise.resolve({ data: page(offset ? ['mixed'] : values('partial', 200), offset, 201, { reset_epoch: offset ? 1 : 0 }) })
    })
    const refreshGeneration = vi.fn(() => Promise.resolve({ generationFingerprint: 'fp', expectedGeneration: expected }))
    const result = await enumerateAllOptionValues('dash-1', {}, 'brands', { generationFingerprint: 'fp', hooks: { refreshGeneration } })
    expect(result).toMatchObject({ complete: false, values: [], generation: null, restartCount: MAX_SELECT_ALL_RESTARTS })
    expect(refreshGeneration).toHaveBeenCalledTimes(MAX_SELECT_ALL_RESTARTS)
    expect(post).toHaveBeenCalledTimes(4)
  })

  it('refuses a candidate and valid-selection union over the selection bound', async () => {
    post.mockResolvedValue({ data: page(['candidate'], 0, 1, {}, values('selected', 10_000)) })
    expect(await enumerateAllOptionValues('dash-1', {}, 'brands', { generationFingerprint: 'fp' })).toMatchObject({ complete: false, values: [] })
    expect(post).toHaveBeenCalledTimes(1)
  })

  it('does not accept a deferred page after abort or continue to the next page', async () => {
    let resolve!: (value: { data: DashboardPackageQueryResponse }) => void
    post.mockImplementation(() => new Promise((done) => { resolve = done }))
    const controller = new AbortController()
    const result = enumerateAllOptionValues('dash-1', {}, 'brands', { generationFingerprint: 'fp', signal: controller.signal })
    const assertion = expect(result).rejects.toThrow()
    controller.abort()
    resolve({ data: page(values('late', 200), 0, 201) })
    await assertion
    expect(post).toHaveBeenCalledTimes(1)
  })
})

describe('managedDashboardApi.request — request shape and abort', () => {
  it('POSTs to the package-query route with skipErrorToast and the abort signal', async () => {
    const controller = new AbortController()
    await managedDashboardApi.request(
      'dash-1',
      { chart_ids: ['c1'], audience: 'A' },
      { signal: controller.signal, generationFingerprint: 'fp-1' }
    )

    expect(post).toHaveBeenCalledTimes(1)
    const [url, body, config] = post.mock.calls[0]
    expect(url).toBe('/dashboards/dash-1/package-query')
    expect(managedQueryPath('dash-1')).toBe('/dashboards/dash-1/package-query')
    expect(config.skipErrorToast).toBe(true)
    expect(config.signal).toBe(controller.signal)
    expect(body).toMatchObject({ chart_ids: ['c1'], audience: 'A' })
  })

  it('sends the expected_generation on the request body when supplied', async () => {
    const expected = {
      published_revision: null,
      reset_epoch: 3,
      definition_revision: 2,
      fingerprint: 'fp-1',
    }
    await managedDashboardApi.request(
      'dash-1',
      { chart_ids: ['c1'], audience: 'A' },
      { generationFingerprint: 'fp-1', expectedGeneration: expected }
    )
    expect(post.mock.calls[0][1]).toMatchObject({
      expected_generation: expected,
    })
  })
})

describe('managedDashboardContextSignature — determinism and normalization', () => {
  it('is order-insensitive over set-valued inputs', () => {
    const a = managedDashboardContextSignature({
      advertisers: ['b', 'a', 'c'],
      display_brands: ['y', 'x'],
    })
    const b = managedDashboardContextSignature({
      advertisers: ['c', 'a', 'b'],
      display_brands: ['x', 'y'],
    })
    expect(a).toBe(b)
  })

  it('normalizes an absent set and an empty set to one signature', () => {
    expect(managedDashboardContextSignature({ advertisers: null })).toBe(
      managedDashboardContextSignature({ advertisers: [] })
    )
  })

  it('distinguishes falsey numerics and strings from null', () => {
    expect(managedDashboardContextSignature({ profile_year: 0 })).not.toBe(
      managedDashboardContextSignature({ profile_year: null })
    )
    expect(
      managedDashboardContextSignature({ active_week_threshold: 0 })
    ).not.toBe(
      managedDashboardContextSignature({ active_week_threshold: null })
    )
    // Known zero is a real value, not an absent selection.
    expect(managedDashboardContextSignature({ profile_year: 0 })).toContain(
      '"profile_year":0'
    )
    expect(managedDashboardContextSignature({ profile_year: null })).toContain(
      '"profile_year":null'
    )
  })

  it('changes when any single context input changes', () => {
    const base: ManagedQueryContextInput = {
      measure: 'RtgPerSum',
      audience: 'A',
      category: 'C',
      advertisers: ['x'],
      display_brands: ['y'],
      date_interval: { start: '2026-01-01', end: '2026-01-31' },
      profile_year: 2026,
      active_week_threshold: 10,
    }
    const baseSig = managedDashboardContextSignature(base)
    const mutations: ManagedQueryContextInput[] = [
      { ...base, measure: 'Other' },
      { ...base, audience: 'B' },
      { ...base, category: 'D' },
      { ...base, advertisers: ['z'] },
      { ...base, display_brands: ['z'] },
      { ...base, date_interval: { start: '2026-02-01', end: '2026-02-28' } },
      { ...base, profile_year: 2025 },
      { ...base, active_week_threshold: 20 },
    ]
    for (const mutation of mutations) {
      expect(managedDashboardContextSignature(mutation)).not.toBe(baseSig)
    }
  })
})

describe('cache keys', () => {
  it('builds the chart key as [managedQuery, dashboardId, fingerprint, signature]', () => {
    expect(managedDashboardQueryKey('d1', 'fp', 'sig')).toEqual([
      'managedQuery',
      'd1',
      'fp',
      'sig',
    ])
  })

  it('builds the option-page key with control/offset/limit/signature', () => {
    expect(managedOptionPageQueryKey('d1', 'fp', 'ctrl', 0, 100, 'sig')).toEqual([
      'managedOptionPage',
      'd1',
      'fp',
      'ctrl',
      0,
      100,
      'sig',
    ])
  })

  it('is stable regardless of expected_generation (not part of the key)', () => {
    // expected_generation is a staleness signal, never a cache identity.
    const key = managedDashboardQueryKey('d1', 'fp', 'sig')
    expect(key).toEqual(['managedQuery', 'd1', 'fp', 'sig'])
    expect(JSON.stringify(key)).not.toContain('expected_generation')
  })
})

describe('useManagedDashboardQuery — cache identity', () => {
  it('changes the cache identity when any query input changes', async () => {
    const queryClient = newClient()
    interface IdentityProps {
      context: ManagedQueryContextInput
      fingerprint?: string
    }
    const { rerender } = renderHook<unknown, IdentityProps>(
      (props) =>
        useManagedDashboardQuery({
          dashboardId: 'dash-1',
          generationFingerprint: props.fingerprint ?? 'fp',
          context: props.context,
        }),
      {
        wrapper: wrapper(queryClient),
        initialProps: {
          context: { audience: 'A' },
          fingerprint: 'fp',
        },
      }
    )

    await waitFor(() =>
      expect(
        queryClient
          .getQueryCache()
          .findAll({ queryKey: ['managedQuery', 'dash-1'] }).length
      ).toBe(1)
    )

    const inputs: Array<{
      context: ManagedQueryContextInput
      fingerprint?: string
    }> = [
      { context: { audience: 'B' } },
      { context: { audience: 'A', measure: 'Other' } },
      { context: { audience: 'A', category: 'C' } },
      { context: { audience: 'A', advertisers: ['x'] } },
      { context: { audience: 'A', display_brands: ['y'] } },
      {
        context: {
          audience: 'A',
          date_interval: { start: '2026-01-01', end: '2026-01-31' },
        },
      },
      { context: { audience: 'A', profile_year: 2026 } },
      { context: { audience: 'A', active_week_threshold: 10 } },
      { context: { audience: 'A' }, fingerprint: 'fp-2' },
    ]

    let expected = 1
    for (const next of inputs) {
      rerender(next)
      expected += 1
      const count = expected
      await waitFor(() =>
        expect(
          queryClient
            .getQueryCache()
            .findAll({ queryKey: ['managedQuery', 'dash-1'] }).length
        ).toBe(count)
      )
    }

    expect(
      queryClient
        .getQueryCache()
        .findAll({ queryKey: ['managedQuery', 'dash-1'] }).length
    ).toBe(inputs.length + 1)
  })

  it('keeps two orderings of a set input on one cache entry', async () => {
    const queryClient = newClient()
    const { rerender } = renderHook(
      (props: { context: ManagedQueryContextInput }) =>
        useManagedDashboardQuery({
          dashboardId: 'dash-1',
          generationFingerprint: 'fp',
          context: props.context,
        }),
      {
        wrapper: wrapper(queryClient),
        initialProps: { context: { advertisers: ['a', 'b'] } },
      }
    )

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    rerender({ context: { advertisers: ['b', 'a'] } })

    const entries = queryClient
      .getQueryCache()
      .findAll({ queryKey: ['managedQuery', 'dash-1'] })
    expect(entries).toHaveLength(1)
    expect(post).toHaveBeenCalledTimes(1)
  })
})

describe('superseded responses', () => {
  it('discards a superseded response so it cannot replace newer state', async () => {
    // Two requests for the SAME cache key, resolving stale-last. Only the
    // latest-request guard can stop the stale response from winning; the newer
    // result must be the one that resolves.
    let releaseFirst: (value: string) => void = () => {}
    let releaseSecond: (value: string) => void = () => {}
    const first = new Promise<string>((resolve) => {
      releaseFirst = resolve
    })
    const second = new Promise<string>((resolve) => {
      releaseSecond = resolve
    })

    const key = JSON.stringify(managedDashboardQueryKey('dash-1', 'fp', 'sig'))
    const firstRun = guardedManagedQuery(key, () => first)
    const secondRun = guardedManagedQuery(key, () => second)

    releaseSecond('newer')
    releaseFirst('older')

    await expect(secondRun).resolves.toBe('newer')
    // The superseded first response is rejected, never returned as newer state.
    await expect(firstRun).rejects.toBeInstanceOf(SupersededManagedRequestError)
  })

  it('lets a same-key request that is still latest resolve normally', async () => {
    const key = JSON.stringify(managedDashboardQueryKey('dash-1', 'fp', 'sig'))
    await expect(
      guardedManagedQuery(key, () => Promise.resolve('only'))
    ).resolves.toBe('only')
  })

  it('aborts the request when the query key changes before resolution', async () => {
    const seen: AbortSignal[] = []
    post.mockImplementation(
      (_url, _body, config) =>
        new Promise((_resolve, reject) => {
          const signal = config.signal
          if (signal) {
            seen.push(signal)
            signal.addEventListener('abort', () => {
              reject(Object.assign(new Error('aborted'), { name: 'CanceledError' }))
            })
          }
        })
    )

    const queryClient = newClient()
    const { result, rerender } = renderHook(
      (props: { context: ManagedQueryContextInput }) =>
        useManagedDashboardQuery({
          dashboardId: 'dash-1',
          generationFingerprint: 'fp',
          context: props.context,
        }),
      { wrapper: wrapper(queryClient), initialProps: { context: { audience: 'A' } } }
    )

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    rerender({ context: { audience: 'B' } })

    await waitFor(() => expect(seen.length).toBeGreaterThanOrEqual(1))
    await waitFor(() => expect(seen[0].aborted).toBe(true))
    // The first query is cancelled and never reports the stale selection.
    expect(result.current.failure?.kind).not.toBe('generation_conflict')
  })
})

describe('generation-safe reconciliation', () => {
  it('rebinds once on a 409 generation conflict and retries with fresh state', async () => {
    const conflict = {
      response: {
        status: 409,
        data: {
          code: 'DASHBOARD_PACKAGE_GENERATION_CONFLICT',
          title: 'Conflict',
          detail: 'stale generation',
        },
      },
    }
    post
      .mockRejectedValueOnce(conflict)
      .mockResolvedValueOnce({ data: makeResponse('fp-2', 'retried') })

    const refreshGeneration = vi.fn<
      () => Promise<ManagedGenerationRefresh | null>
    >(() =>
      Promise.resolve({
        generationFingerprint: 'fp-2',
        expectedGeneration: {
          published_revision: 2,
          reset_epoch: 0,
          definition_revision: 2,
          fingerprint: 'fp-2',
        },
      })
    )

    const queryClient = newClient()
    const { result } = renderHook(
      () =>
        useManagedDashboardQuery({
          dashboardId: 'dash-1',
          generationFingerprint: 'fp-1',
          context: { audience: 'A' },
          refreshGeneration,
        }),
      { wrapper: wrapper(queryClient) }
    )

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(refreshGeneration).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledTimes(2)
    // The retry carried the refreshed expected_generation.
    expect(post.mock.calls[1][1]).toMatchObject({
      expected_generation: { fingerprint: 'fp-2' },
    })
  })

  it('surfaces a conflict state when instability persists beyond the bound', async () => {
    const conflict = {
      response: {
        status: 409,
        data: {
          code: 'DASHBOARD_PACKAGE_GENERATION_CONFLICT',
          title: 'Conflict',
          detail: 'stale generation',
        },
      },
    }
    post.mockRejectedValue(conflict)
    const refreshGeneration = vi.fn(() =>
      Promise.resolve({
        generationFingerprint: 'fp-2',
        expectedGeneration: null,
      })
    )

    const queryClient = newClient()
    const { result } = renderHook(
      () =>
        useManagedDashboardQuery({
          dashboardId: 'dash-1',
          generationFingerprint: 'fp-1',
          context: { audience: 'A' },
          refreshGeneration,
        }),
      { wrapper: wrapper(queryClient) }
    )

    await waitFor(() => expect(result.current.isError).toBe(true))
    // Bounded: initial attempt plus exactly one rebind retry.
    expect(post).toHaveBeenCalledTimes(2)
    expect(result.current.failure?.kind).toBe('generation_conflict')
  })
})

describe('error classification — 409 conflict vs incompatible', () => {
  it('keeps generation conflict distinct from data incompatible', () => {
    const conflict = managedDashboardApi.classifyError({
      response: {
        status: 409,
        data: {
          code: 'DASHBOARD_PACKAGE_GENERATION_CONFLICT',
          title: 'Conflict',
        },
      },
    })
    const incompatible = managedDashboardApi.classifyError({
      response: {
        status: 409,
        data: {
          code: 'DASHBOARD_PACKAGE_DATA_INCOMPATIBLE',
          title: 'Incompatible',
        },
      },
    })
    expect(conflict.kind).toBe('generation_conflict')
    expect(incompatible.kind).toBe('data_incompatible')
    expect(conflict.kind).not.toBe(incompatible.kind)
  })

  it('classifies 403, 404, 422 and 503 distinctly', () => {
    expect(
      managedDashboardApi.classifyError({ response: { status: 403, data: {} } }).kind
    ).toBe('forbidden')
    expect(
      managedDashboardApi.classifyError({ response: { status: 404, data: {} } }).kind
    ).toBe('not_found')
    expect(
      managedDashboardApi.classifyError({ response: { status: 422, data: {} } }).kind
    ).toBe('validation')
    expect(
      managedDashboardApi.classifyError({ response: { status: 503, data: {} } }).kind
    ).toBe('timeout')
  })
})

describe('falsey versus null in the request body', () => {
  it('preserves known zero threshold and null as distinct body fields', async () => {
    const queryClient = newClient()
    const { rerender } = renderHook<unknown, { context: ManagedQueryContextInput }>(
      (props) =>
        useManagedDashboardQuery({
          dashboardId: 'dash-1',
          generationFingerprint: 'fp',
          context: props.context,
        }),
      {
        wrapper: wrapper(queryClient),
        initialProps: { context: { audience: 'A', active_week_threshold: 0 } },
      }
    )

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    expect(post.mock.calls[0][1]).toMatchObject({ active_week_threshold: 0 })

    rerender({ context: { audience: 'A', active_week_threshold: null } })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    expect(post.mock.calls[1][1]).toMatchObject({ active_week_threshold: null })

    const keyWithZero = managedDashboardContextSignature({
      active_week_threshold: 0,
    })
    const keyWithNull = managedDashboardContextSignature({
      active_week_threshold: null,
    })
    expect(keyWithZero).not.toBe(keyWithNull)
  })
})
