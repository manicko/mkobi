import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import type { DashboardPackageBinding, PackageChartDefinition } from '../../../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
  DashboardPackageQueryRequest,
} from '../../../shared/types/managedDashboard.types'
import { beginAuthenticatedSession, AuthSessionSupersededError } from '../../../shared/auth/tokenStore'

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
      config: { signal?: AbortSignal; skipErrorToast?: boolean; skipAuthRefresh?: boolean; authSessionRevision?: number }
    ) => Promise<{ data: DashboardPackageQueryResponse }>
  >(),
}))

// Task 182: the module holds one admission instance, so this suite wraps the
// factory to count acquisitions of that instance. The wrapper delegates to the
// real implementation; nothing about admission behaviour is replaced.
const { admissionInstances } = vi.hoisted(() => ({ admissionInstances: [] as unknown[] }))

vi.mock('../model/managedDashboardReadAdmission', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../model/managedDashboardReadAdmission')>()
  return {
    ...actual,
    createManagedReadAdmission: () => {
      const instance = actual.createManagedReadAdmission()
      const wrapped = {
        acquire: vi.fn((scope: Parameters<typeof instance.acquire>[0], signal: AbortSignal) =>
          instance.acquire(scope, signal)),
        retainedScopeCount: () => instance.retainedScopeCount(),
      }
      admissionInstances.push(wrapped)
      return wrapped
    },
  }
})

vi.mock('../../../shared/api/axiosInstance', () => ({
  default: { post },
}))

vi.mock('../../../shared/auth/tokenStore', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../../shared/auth/tokenStore')>(), useAuthToken: () => 'test-token',
}))

import {
  managedDashboardApi,
  buildManagedV2ChartRequest,
  buildManagedV2OptionsRequest,
  managedDashboardContextSignature,
  managedDashboardQueryKey,
  managedOptionPageQueryKey,
  managedV2DashboardQueryKey,
  managedV2OptionPageQueryKey,
  ManagedV2ResponseMismatchError,
  managedQueryPath,
  requestManagedV2Query,
  useManagedDashboardQuery,
  guardedManagedQuery,
  SupersededManagedRequestError,
  type ManagedQueryContextInput,
  type ManagedGenerationRefresh,
  enumerateAllOptionValues,
  MAX_SELECT_ALL_RESTARTS,
  MANAGED_READ_TIMEOUT_MS,
} from '../api/managedDashboardApi'
import { transitionManagedV2Selection, type ManagedControlSelections } from '../model/managedDashboardState'
import { buildExpectedGeneration, buildManagedGeneration } from '../ui/managed/managedDashboardViewState'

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

function chartResultFor(chartId: string, year: number | null): ChartResult {
  return {
    chart_id: chartId,
    status: 'complete',
    scope: {
      audience: 'A',
      category: null,
      advertisers: [],
      date_start: year === null ? null : `${year}-01-01`,
      date_end: year === null ? null : `${year}-12-31`,
      profile_year: year,
      iso_year: null,
      iso_week_start: null,
      iso_week_end: null,
      current_partial_week: false,
      active_week_threshold: null,
      weekly_periods: [],
      prior_date_start: null,
      prior_date_end: null,
      prior_reason: null,
    },
    groups: [],
    rows: [],
    comparisons: [],
    annotations: [],
    scatter_points: [],
    scatter_summaries: [],
    true_row_count: 0,
    returned_row_count: 0,
    unavailable_reason: null,
  }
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

function v2Binding(): DashboardPackageBinding {
  const profileShares: Partial<PackageChartDefinition>[] =
    ['ad_type', 'distribution', 'prime_status', 'position', 'channel'].map((segment) => ({
      id: `profile-${segment}`, kind: 'share_bar', period: 'profile_year', denominator: 'display_group', segment_field: segment,
    }))
  const declarations: Partial<PackageChartDefinition>[] = [
    { id: 'volume' },
    { id: 'share', kind: 'share_bar', denominator: 'eligible_year' },
    { id: 'ytd', kind: 'grouped_bar', period: 'comparable_ytd' },
    { id: 'week', kind: 'bar_line', period: 'iso_week_previous_year', previous_year_total_line: true },
    { id: 'duration', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds', show_duration_average: true },
    ...profileShares,
    { id: 'points', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' },
    { id: 'unsupported', kind: 'grouped_bar' },
  ]
  const charts = declarations.map((chart, index): PackageChartDefinition => ({
    id: `chart-${index}`, code: `G${index + 20}`, title: 'Renamed chart', kind: 'stacked_bar', orientation: 'v',
    period: 'calendar_year', denominator: 'none', segment_labels: 'absolute', dimensions: [], measure_ids: ['rate'], ...chart,
  }))
  const chartIds = charts.map(({ id }) => id)
  return {
    package_key: 'marked-fixture', schema_version: 1, version: '2.0.0', processor_key: 'fixture', processor_version: 1,
    definition_revision: 4, fingerprint: 'def-4', data_contract_fingerprint: 'data-1', runtime_ids: {},
    snapshot: {
      manifest: {
        key: 'marked-fixture', schema_version: 1, version: '2.0.0', title: 'Fixture', processor: 'fixture', processor_version: 1,
        required_capabilities: ['entity_scope_v2'], files: { processing: '', metrics: '', charts: '', filters: '', layout: '' },
      },
      processing: {
        delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
        fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible', eligibility_value: 'yes',
        channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown', ratings_are_supplied_sums: true,
        multiply_ratings_by_quantity: false, preserve_zero_duration: true,
      },
      metrics: { default: 'rate', duration_scale_seconds: 20, duration_families: [], measures: [] },
      charts,
      filters: [
        { id: 'rating-mode', label: 'Rating', kind: 'select', binding: 'measure', parameter: 'measure', scope: 'global', chart_ids: chartIds, default: 'rate' },
        { id: 'sample', label: 'Audience', kind: 'select', binding: 'row', field: 'audience', scope: 'global', chart_ids: chartIds },
        { id: 'market-cats', label: 'Categories', kind: 'multiselect', binding: 'row', field: 'category', scope: 'global', chart_ids: chartIds },
        { id: 'group-by', label: 'Mode', kind: 'select', binding: 'parameter', parameter: 'dimension_mode', scope: 'global', chart_ids: chartIds, default: 'brand' },
        { id: 'names', label: 'Names', kind: 'multiselect', binding: 'parameter', parameter: 'entity_ids', scope: 'global', chart_ids: chartIds },
        { id: 'p', label: 'Period', kind: 'date_interval', binding: 'row', field: 'date', scope: 'global', chart_ids: chartIds },
        { id: 'y', label: 'Year', kind: 'segmented', binding: 'row', field: 'year', scope: 'profile', chart_ids: ['points'] },
      ],
      layout: {
        top_filter_ids: ['rating-mode', 'sample', 'market-cats', 'group-by', 'names', 'p'], stack_on_narrow_screens: true,
        sections: [
          { id: 'before', chart_ids: ['points', 'week'], filter_ids: ['y'] },
          { id: 'annual', chart_ids: ['volume', 'ytd'], filter_ids: [] },
          { id: 'profiles-1', chart_ids: ['profile-channel', 'duration'], filter_ids: [] },
          { id: 'profiles-2', chart_ids: ['profile-position', 'profile-prime_status'], filter_ids: [] },
          { id: 'profiles-3', chart_ids: ['profile-distribution', 'profile-ad_type'], filter_ids: [] },
          { id: 'last', chart_ids: ['unsupported', 'share'], filter_ids: [] },
        ],
      },
    },
  }
}

describe('callable V2 managed query commands', () => {
  const binding = v2Binding()
  const publication = { published_revision: null, reset_epoch: 3 }
  const expectedGeneration = buildExpectedGeneration(binding, publication)
  const generation = buildManagedGeneration('dash-1', binding, publication)
  const authority = { actorId: 'actor-1', sessionRevision: 12, generation }
  const input = {
    binding, expectedGeneration, scope: 'market' as const,
    selections: {
      sample: 'A', 'market-cats': ['Z', 'B', 'Z'], names: ['same', ' Same ', 'same'],
      p: { start: '0001-01-01', end: '9999-12-31' }, y: 2026,
      category: null, advertisers: [], display_brands: [], active_week_threshold: null,
    },
  }

  it('sends the key body once, rejects a mismatched response and lets the interceptor recover the credential', async () => {
    const sessionRevision = beginAuthenticatedSession('current')
    const request = buildManagedV2OptionsRequest({ ...input, options: [{ control_id: 'names', offset: 12, limit: 20, search: '%_' }] })
    const { signal } = new AbortController()
    const caller = { ...authority, sessionRevision }
    const valid: DashboardPackageQueryResponse = {
      ...makeResponse(), generation, entity_scope: request.entity_scope,
      options: [{ control_id: 'names', offset: 12, limit: 20, total_count: 0, values: [], validity: null }],
    }
    post.mockResolvedValueOnce({ data: valid }).mockResolvedValueOnce({ data: { ...valid,
      entity_scope: { ...request.entity_scope, entity_ids: [] } } })
    await expect(requestManagedV2Query('dash-1', request, caller, signal)).resolves.toEqual(valid)
    expect(post.mock.calls[0]).toEqual([managedQueryPath('dash-1'), request,
      { signal, skipErrorToast: true, authSessionRevision: sessionRevision,
        timeout: 45_000, transitional: { clarifyTimeoutError: true } }])
    await expect(requestManagedV2Query('dash-1', request, caller, signal)).rejects.toBeInstanceOf(ManagedV2ResponseMismatchError)
    beginAuthenticatedSession('replacement')
    await expect(requestManagedV2Query('dash-1', request, caller, signal)).rejects.toBeInstanceOf(AuthSessionSupersededError)
    expect(post).toHaveBeenCalledTimes(2)
  })

  it('emits exact market and structure wire objects from declaration tuples and layout order', () => {
    const market = buildManagedV2ChartRequest({ ...input, options: [{ control_id: 'sample', offset: 0, limit: 100 }] })
    expect(market).toEqual({
      chart_ids: ['week', 'volume', 'ytd', 'share'], measure: 'rate', audience: 'A',
      date_interval: { start: '0001-01-01', end: '9999-12-31' },
      entity_scope: { dimension_mode: 'brand', category_ids: ['B', 'Z'], entity_ids: [' Same ', 'same'] },
      options: [{ control_id: 'sample', offset: 0, limit: 100 }],
      expected_generation: { published_revision: null, reset_epoch: 3, definition_revision: 4, fingerprint: 'def-4' },
    })
    const structure = buildManagedV2ChartRequest({ ...input, scope: 'structure' })
    expect(structure).toEqual({
      ...market,
      chart_ids: ['points', 'profile-channel', 'duration', 'profile-position', 'profile-prime_status', 'profile-distribution', 'profile-ad_type'],
      all_profile_years: true, options: [],
    })
    expect(structure).not.toHaveProperty('profile_year')
    expect(buildManagedV2ChartRequest({ ...input, scope: 'structure', selections: { ...input.selections, y: null } }))
      .toEqual(structure)
    expect(buildManagedV2ChartRequest({ ...input, scope: 'structure', selections: { ...input.selections, y: null } }))
      .not.toHaveProperty('profile_year')
    expect(buildManagedV2ChartRequest({ ...input, selections: { ...input.selections, sample: null } }))
      .toMatchObject({ audience: null, chart_ids: [] })
    expect(() => buildManagedV2ChartRequest({ ...input, binding: {
      ...binding, snapshot: { ...binding.snapshot, manifest: { ...binding.snapshot.manifest, required_capabilities: [] } },
    } })).toThrow('entity_scope_v2')
    expect(post).not.toHaveBeenCalled()
  })

  it('deduplicates exact sets, keeps palette out, and keys structure independently of the year', () => {
    const marketKey = (request = buildManagedV2ChartRequest(input)) => managedV2DashboardQueryKey('dash-1', authority, request)
    const structureRequest = (year: number) => buildManagedV2ChartRequest({
      ...input, scope: 'structure', selections: { ...input.selections, y: year },
    })
    const structureKey = (year: number) => managedV2DashboardQueryKey('dash-1', authority, structureRequest(year))
    const equivalent = buildManagedV2ChartRequest({ ...input, selections: {
      ...input.selections, 'market-cats': ['B', 'Z'], names: [' Same ', 'same'], y: 2025, palette: 'E',
    } })
    expect(marketKey(equivalent)).toEqual(marketKey())
    const changedSelections: ManagedControlSelections[] = [
      { sample: 'B' }, { 'rating-mode': 'alternate' }, { names: ['another'] }, { 'market-cats': ['Z'] },
      { p: { start: '2026-01-01', end: '2026-01-02' } },
    ]
    for (const selections of changedSelections) {
      expect(marketKey(buildManagedV2ChartRequest({ ...input, selections: { ...input.selections, ...selections } })))
        .not.toEqual(marketKey())
    }
    // The structure request carries no profile year: every year selects the same
    // cached all-years entry, and its key differs from a legacy single-year key.
    expect(structureRequest(2025)).toEqual(structureRequest(2026))
    expect(structureKey(2025)).toEqual(structureKey(2026))
    const legacy = {
      ...structureRequest(2026),
      profile_year: 2025,
    }
    delete (legacy as { all_profile_years?: boolean }).all_profile_years
    expect(managedV2DashboardQueryKey('dash-1', authority, legacy)).not.toEqual(structureKey(2026))
    const advertiser = { ...input.selections, 'group-by': 'advertiser' }
    expect(marketKey(buildManagedV2ChartRequest({ ...input, selections: advertiser }))).not.toEqual(marketKey())
    expect(managedV2DashboardQueryKey('dash-1', authority, buildManagedV2ChartRequest({
      ...input, scope: 'structure', selections: advertiser,
    }))).not.toEqual(structureKey(2026))
  })

  it('uses full metadata and authority and distinguishes omitted, null and empty chart selections', () => {
    const request = buildManagedV2ChartRequest(input)
    const key = managedV2DashboardQueryKey('dash-1', authority, request)
    expect(key.slice(0, 2)).toEqual(['managedQuery', 'dash-1'])
    expect(generation).toEqual({
      dashboard_id: 'dash-1', package_key: 'marked-fixture', schema_version: 1, version: '2.0.0',
      data_contract_fingerprint: 'data-1', ...expectedGeneration,
    })
    for (const change of [{ actorId: 'actor-2' }, { sessionRevision: 13 }, ...[
      { dashboard_id: 'dash-2' }, { package_key: 'another' }, { schema_version: 2 }, { version: '2.1.0' },
      { data_contract_fingerprint: 'data-2' }, { fingerprint: 'def-5' }, { definition_revision: 5 },
      { published_revision: 1 }, { reset_epoch: 4 },
    ].map((patch) => ({ generation: { ...generation, ...patch } }))]) {
      expect(managedV2DashboardQueryKey('dash-1', { ...authority, ...change }, request)).not.toEqual(key)
    }
    expect(new Set([undefined, null, []].map((chart_ids) => JSON.stringify(
      managedV2DashboardQueryKey('dash-1', authority, { ...request, chart_ids }),
    ))).size).toBe(3)
    expect(managedV2DashboardQueryKey('dash-1', authority, { ...request, chart_ids: ['share'] })).not.toEqual(key)
  })

  it('keeps options-only page shape and literal search independent of chart identity', () => {
    const search = ' 100%_\\ Case '
    const options = [
      { control_id: 'names', offset: 200, limit: 25, search },
      { control_id: 'market-cats', offset: 0, limit: 15 },
    ]
    const read = buildManagedV2OptionsRequest({ ...input, options })
    expect(read).toMatchObject({ chart_ids: [], options })
    expect(read).not.toHaveProperty('profile_year')
    const optionKey = managedV2OptionPageQueryKey('dash-1', authority, read)
    expect(optionKey.slice(0, 2)).toEqual(['managedOptionPage', 'dash-1'])
    for (const change of [
      { search: search.toLowerCase() }, { search: null }, { search: undefined },
      { control_id: 'market-cats' }, { offset: 201 }, { limit: 26 },
    ]) {
      const changed = buildManagedV2OptionsRequest({ ...input, options: [{ ...options[0], ...change }, options[1]] })
      expect(managedV2OptionPageQueryKey('dash-1', authority, changed)).not.toEqual(optionKey)
    }
    expect(managedV2OptionPageQueryKey('dash-1', authority, buildManagedV2OptionsRequest({
      ...input, options, selections: { ...input.selections, y: 2027 },
    }))).toEqual(optionKey)
    expect(managedV2OptionPageQueryKey('dash-1', authority, buildManagedV2OptionsRequest({
      ...input, options: [{ ...options[0], search: undefined }, { ...options[1], limit: 16 }],
    }))).not.toEqual(optionKey)
    expect(buildManagedV2ChartRequest({ ...input, selections: { ...input.selections, 'search-draft': search } }))
      .toEqual(buildManagedV2ChartRequest(input))
    expect(buildManagedV2OptionsRequest({ ...input, scope: 'structure', options: [{ control_id: 'y', offset: 0, limit: 1 }] }))
      .toMatchObject({ chart_ids: [], profile_year: 2026, options: [{ control_id: 'y', offset: 0, limit: 1 }] })
  })

  it('switches mode and clears prior IDs in one transition, and clears complete populations without pages', () => {
    const switched = transitionManagedV2Selection(binding, input.selections, 'group-by', 'advertiser')
    expect(switched).toEqual({ ...input.selections, 'group-by': 'advertiser', names: [] })
    expect(input.selections.names).toEqual(['same', ' Same ', 'same'])
    const selected = transitionManagedV2Selection(binding, switched, 'names', ['B', ' A ', 'B'])
    expect(selected.names).toEqual([' A ', 'B'])
    expect(transitionManagedV2Selection(binding, selected, 'group-by', 'advertiser')).toBe(selected)
    const all = transitionManagedV2Selection(binding,
      transitionManagedV2Selection(binding, selected, 'names', []), 'market-cats', [])
    expect(buildManagedV2ChartRequest({ ...input, selections: all }).entity_scope)
      .toEqual({ dimension_mode: 'advertiser', category_ids: [], entity_ids: [] })
  })

  it('commits a complete same-day civil interval atomically and leaves incomplete drafts untouched', () => {
    const draft = { start: '2000-02-29', end: '2000-02-29' }
    const committed = transitionManagedV2Selection(binding, input.selections, 'p', draft)
    draft.end = ''
    expect(committed.p).toEqual({ start: '2000-02-29', end: '2000-02-29' })
    expect(transitionManagedV2Selection(binding, committed, 'p', draft)).toBe(committed)
    expect(transitionManagedV2Selection(binding, committed, 'p', { start: '2000-03-01', end: '2000-02-29' })).toBe(committed)
    expect(transitionManagedV2Selection(binding, committed, 'p', { start: '1900-02-29', end: '1900-03-01' })).toBe(committed)
    expect(buildManagedV2ChartRequest({ ...input, selections: transitionManagedV2Selection(binding, committed, 'p', null) }).date_interval).toBeNull()
  })

  it('validates an all-years response echo in chart-order x year-ascending blocks', async () => {
    const sessionRevision = beginAuthenticatedSession('all-years-accept')
    const request = {
      ...buildManagedV2ChartRequest({ ...input, scope: 'structure' }),
      chart_ids: ['points', 'duration'],
    }
    const caller = { ...authority, sessionRevision }
    const valid: DashboardPackageQueryResponse = {
      ...makeResponse(),
      generation,
      entity_scope: request.entity_scope,
      profile_years: [2025, 2026],
      charts: [
        chartResultFor('points', 2025),
        chartResultFor('points', 2026),
        chartResultFor('duration', 2025),
        chartResultFor('duration', 2026),
      ],
      options: [],
    }
    post.mockResolvedValueOnce({ data: valid })
    const { signal } = new AbortController()
    await expect(requestManagedV2Query('dash-1', request, caller, signal)).resolves.toEqual(valid)

    const emptyYears: DashboardPackageQueryResponse = {
      ...valid,
      profile_years: [],
      charts: [chartResultFor('points', null), chartResultFor('duration', null)],
      total_returned_rows: 0,
    }
    post.mockResolvedValueOnce({ data: emptyYears })
    await expect(requestManagedV2Query('dash-1', request, caller, signal)).resolves.toEqual(emptyYears)
  })

  it('rejects malformed all-years response echoes', async () => {
    const sessionRevision = beginAuthenticatedSession('all-years-reject')
    const request = {
      ...buildManagedV2ChartRequest({ ...input, scope: 'structure' }),
      chart_ids: ['points', 'duration'],
    }
    const caller = { ...authority, sessionRevision }
    const base = (): DashboardPackageQueryResponse => ({
      ...makeResponse(),
      generation,
      entity_scope: request.entity_scope,
      profile_years: [2025, 2026],
      charts: [
        chartResultFor('points', 2025),
        chartResultFor('points', 2026),
        chartResultFor('duration', 2025),
        chartResultFor('duration', 2026),
      ],
      options: [],
    })
    const cases: DashboardPackageQueryResponse[] = [
      { ...base(), profile_years: undefined },
      { ...base(), profile_years: null },
      { ...base(), profile_years: [2026, 2025] },
      { ...base(), profile_years: [2025, 2025] },
      { ...base(), profile_years: [2025.5, 2026] },
      {
        ...base(),
        charts: [
          chartResultFor('points', 2025),
          chartResultFor('duration', 2025),
          chartResultFor('points', 2026),
          chartResultFor('duration', 2026),
        ],
      },
      {
        ...base(),
        charts: [
          chartResultFor('points', 2026),
          chartResultFor('points', 2025),
          chartResultFor('duration', 2025),
          chartResultFor('duration', 2026),
        ],
      },
      {
        ...base(),
        charts: [
          chartResultFor('points', 2025),
          chartResultFor('points', 2025),
          chartResultFor('duration', 2025),
          chartResultFor('duration', 2026),
        ],
      },
      { ...base(), charts: [] },
      {
        ...base(),
        profile_years: [],
        charts: [chartResultFor('points', 2025), chartResultFor('duration', 2025)],
      },
      {
        ...base(),
        profile_years: [],
        charts: [chartResultFor('points', null)],
      },
      { ...base(), charts: [chartResultFor('points', 2025), chartResultFor('duration', 2026)] },
    ]
    for (const data of cases) {
      post.mockResolvedValueOnce({ data })
      const { signal } = new AbortController()
      await expect(requestManagedV2Query('dash-1', request, caller, signal))
        .rejects.toBeInstanceOf(ManagedV2ResponseMismatchError)
    }
  })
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

// Task 182. The shared boundary now admits one managed read per actor, session
// revision and dashboard, and every managed V2 read POST carries a finite
// transport ceiling. Each case uses its own dashboard id and a fresh session
// revision, because the API module holds exactly one admission instance: an
// unsettled lease would wedge every later case of the same scope.
function admissionProbe() {
  return admissionInstances[0] as {
    acquire: { mock: { calls: unknown[][] } }
    retainedScopeCount: () => number
  }
}

describe('managed read admission and transport ceiling', () => {
  /** One valid options-only read fixture for its own dashboard scope. */
  function fixture(dashboardId: string) {
    const binding = v2Binding()
    const publication = { published_revision: null, reset_epoch: 3 }
    const generation = buildManagedGeneration(dashboardId, binding, publication)
    const request = buildManagedV2OptionsRequest({
      binding, expectedGeneration: buildExpectedGeneration(binding, publication), scope: 'market',
      selections: { sample: 'A' }, options: [{ control_id: 'sample', offset: 0, limit: 100 }],
    })
    const response: DashboardPackageQueryResponse = {
      ...makeResponse(), generation, entity_scope: request.entity_scope,
      options: [{ control_id: 'sample', offset: 0, limit: 100, total_count: 0, values: [], validity: null }],
    }
    return { request, response, generation }
  }

  /** A caller authority for one fresh session revision. */
  function callerFor(dashboardId: string, generation: ReturnType<typeof fixture>['generation']) {
    return { actorId: 'actor-1', sessionRevision: beginAuthenticatedSession(`admission-${dashboardId}`), generation }
  }

  /** Let every queued microtask of the admission handoff run. */
  async function flush(): Promise<void> {
    for (let index = 0; index < 8; index += 1) await Promise.resolve()
  }

  it('records the 45 s ceiling and the clarified timeout on the managed read POST', async () => {
    const dashboardId = 'dash-ceiling'
    const { request, response, generation } = fixture(dashboardId)
    const caller = callerFor(dashboardId, generation)
    post.mockResolvedValueOnce({ data: response })
    const { signal } = new AbortController()

    await expect(requestManagedV2Query(dashboardId, request, caller, signal)).resolves.toEqual(response)

    expect(MANAGED_READ_TIMEOUT_MS).toBe(45_000)
    expect(post.mock.calls[0][2]).toEqual({
      signal, authSessionRevision: caller.sessionRevision, skipErrorToast: true,
      timeout: MANAGED_READ_TIMEOUT_MS, transitional: { clarifyTimeoutError: true },
    })
  })

  it('surfaces a clarified transport timeout as the existing timeout kind and admits the next read', async () => {
    const dashboardId = 'dash-timeout'
    const { request, response, generation } = fixture(dashboardId)
    const caller = callerFor(dashboardId, generation)
    const timedOut = Object.assign(new Error('timeout of 45000ms exceeded'), { code: 'ETIMEDOUT', isAxiosError: true })
    post.mockRejectedValueOnce(timedOut).mockResolvedValueOnce({ data: response })
    const { signal } = new AbortController()

    const error = await requestManagedV2Query(dashboardId, request, caller, signal).catch((reason: unknown) => reason)
    expect(managedDashboardApi.classifyError(error)).toMatchObject({ kind: 'timeout', status: null })

    // The failed read released its lease, so the next read dispatches at once
    // with its own fresh ceiling rather than inheriting the failed one.
    await expect(requestManagedV2Query(dashboardId, request, caller, signal)).resolves.toEqual(response)
    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[1][2]).toMatchObject({ timeout: 45_000, transitional: { clarifyTimeoutError: true } })
    expect(admissionProbe().retainedScopeCount()).toBe(0)
  })

  it('holds a queued read until the first settles, so each POST starts its own ceiling', async () => {
    const dashboardId = 'dash-queue'
    const { request, response, generation } = fixture(dashboardId)
    const caller = callerFor(dashboardId, generation)
    let releaseFirst!: (value: { data: DashboardPackageQueryResponse }) => void
    const firstReply = new Promise<{ data: DashboardPackageQueryResponse }>((resolve) => { releaseFirst = resolve })
    post.mockReturnValueOnce(firstReply).mockResolvedValueOnce({ data: response })
    const probe = admissionProbe()
    const acquisitionsBefore = probe.acquire.mock.calls.length

    const first = requestManagedV2Query(dashboardId, request, caller, new AbortController().signal)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    const second = requestManagedV2Query(dashboardId, request, caller, new AbortController().signal)
    await flush()
    // The queued read has not been dispatched, so no HTTP allowance has started
    // for it and the first read's ceiling is the only one running.
    expect(post).toHaveBeenCalledTimes(1)

    releaseFirst({ data: response })
    await expect(first).resolves.toEqual(response)
    await expect(second).resolves.toEqual(response)
    expect(post).toHaveBeenCalledTimes(2)
    // One acquisition per call: no lease is nested and none is skipped.
    expect(probe.acquire.mock.calls).toHaveLength(acquisitionsBefore + 2)
    expect(post.mock.calls[1][2]).toMatchObject({ timeout: MANAGED_READ_TIMEOUT_MS, transitional: { clarifyTimeoutError: true } })
    expect(probe.retainedScopeCount()).toBe(0)
  })

  it('keeps cancellation and supersession out of the timeout kind and names a 401 as a session fault', () => {
    const classify = (error: unknown) => managedDashboardApi.classifyError(error).kind
    // Cancellation keeps today's `unknown` so a filter change never renders a
    // failed read; only the clarified transport timeout joins `503`.
    expect(classify(Object.assign(new Error('aborted'), { name: 'CanceledError', code: 'ERR_CANCELED' }))).toBe('unknown')
    expect(classify(Object.assign(new Error('aborted'), { name: 'CanceledError', code: 'ECONNABORTED' }))).toBe('unknown')
    expect(classify(Object.assign(new Error('The operation was aborted'), { name: 'AbortError' }))).toBe('unknown')
    expect(classify(new AuthSessionSupersededError())).toBe('unknown')
    // A 401 is a recoverable credential/session fault, never an authorization
    // decision: the host renders its own recovery surface for this kind.
    expect(managedDashboardApi.classifyError({ response: { status: 401, data: {} } }))
      .toMatchObject({ kind: 'unauthenticated', status: 401 })
    // The existing server-side timeout keeps its kind.
    expect(classify({ response: { status: 503, data: {} } })).toBe('timeout')
    expect(classify(Object.assign(new Error('timeout'), { code: 'ETIMEDOUT', isAxiosError: true }))).toBe('timeout')
  })

  /**
   * The post-admission authority check sits between the lease grant and the
   * POST, so its refusal must run the same release as a settled read. A queued
   * caller whose revision is no longer current proves both halves: it is
   * refused before any HTTP, and the next current read of that scope dispatches
   * instead of waiting behind a leaked lease.
   */
  it('refuses a queued caller whose session revision is no longer current and releases its scope', async () => {
    const dashboardId = 'dash-superseded'
    const { request, response, generation } = fixture(dashboardId)
    const caller = callerFor(dashboardId, generation)
    const probe = admissionProbe()
    const acquisitionsBefore = probe.acquire.mock.calls.length
    let releaseHeld!: (value: { data: DashboardPackageQueryResponse }) => void
    const heldReply = new Promise<{ data: DashboardPackageQueryResponse }>((resolve) => { releaseHeld = resolve })
    post.mockReturnValueOnce(heldReply)

    const held = requestManagedV2Query(dashboardId, request, caller, new AbortController().signal)
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))

    // Same actor, revision and dashboard: the second caller queues behind the
    // held lease instead of dispatching a second POST.
    const queued = requestManagedV2Query(dashboardId, request, caller, new AbortController().signal)
    await flush()
    expect(post).toHaveBeenCalledTimes(1)

    // The session moves on while the queued caller waits.
    beginAuthenticatedSession(`superseded-${dashboardId}`)

    releaseHeld({ data: response })
    await expect(held).rejects.toBeInstanceOf(AuthSessionSupersededError)
    await expect(queued).rejects.toBeInstanceOf(AuthSessionSupersededError)
    // The refusal happened after admission, before the POST, and released the
    // scope rather than leaking its lease.
    expect(post).toHaveBeenCalledTimes(1)
    expect(probe.acquire.mock.calls).toHaveLength(acquisitionsBefore + 2)
    expect(probe.retainedScopeCount()).toBe(0)

    // A current read of the same actor and dashboard is admitted at once.
    const current = callerFor(dashboardId, generation)
    post.mockResolvedValueOnce({ data: response })
    await expect(requestManagedV2Query(dashboardId, request, current, new AbortController().signal))
      .resolves.toEqual(response)
    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[1][2]).toMatchObject({ timeout: MANAGED_READ_TIMEOUT_MS })
    expect(probe.retainedScopeCount()).toBe(0)
  })
})
