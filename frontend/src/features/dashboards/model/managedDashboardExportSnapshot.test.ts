import { describe, it, expect } from 'vitest'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
  PackageFilterDefinition,
} from '../../../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
  OptionPage,
  QueryDateInterval,
  QueryEntityScope,
} from '../../../shared/types/managedDashboard.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
  revokeAuthenticatedSession,
} from '../../../shared/auth/tokenStore'
import type { DashboardDetailAuthority } from '../api/dashboardApi'
import {
  buildManagedV2ChartRequest,
  managedDashboardContextSignature,
  managedGenerationSignature,
  type ManagedV2QueryRequest,
} from '../api/managedDashboardApi'
import { normalizeManagedV2Context, resolveRequestSlot, type ManagedControlSelections } from './managedDashboardState'
import {
  MANAGED_EXPORT_SNAPSHOT_KEY,
  MANAGED_EXPORT_SNAPSHOT_VERSION,
  MANAGED_EXPORT_UNAVAILABLE_LABEL,
  captureManagedExportSnapshot,
  type ManagedExportCaptureInput,
  type ManagedExportCaptureTarget,
  type ManagedExportRefusalReason,
} from './managedDashboardExportSnapshot'
import { managedPdfSnapshotContext } from './managedDashboardPdfPlan'
import { structureResponseForYear } from './managedDashboardStructureYear'

// ---------------------------------------------------------------------------
// Fixture: a two-scope V2 binding whose declared layout is
//   market:    G01 (stacked bar) + G02 (share bar)
//   structure: G05 (profile stack) + G11 (scatter)
// ---------------------------------------------------------------------------

const audienceControl: PackageFilterDefinition = {
  id: 'audience', label: 'Аудитория', kind: 'select', binding: 'row', field: 'audience',
  scope: 'global', required: true, default_policy: 'require_choice', chart_ids: [],
}

const yearControl: PackageFilterDefinition = {
  id: 'profile-year', label: 'Год', kind: 'segmented', binding: 'row', field: 'year',
  scope: 'profile', required: true, default_policy: 'latest_year', chart_ids: [],
}

const modeControl: PackageFilterDefinition = {
  id: 'dimension_mode', label: 'Режим', kind: 'select', binding: 'parameter', parameter: 'dimension_mode',
  scope: 'global', default: 'brand', chart_ids: [],
}

function chart(partial: Partial<PackageChartDefinition> & Pick<PackageChartDefinition, 'id' | 'code' | 'title' | 'kind' | 'period' | 'denominator'>): PackageChartDefinition {
  return { orientation: 'v', dimensions: [], measure_ids: [], segment_labels: 'absolute', ...partial }
}

const marketVolume = chart({ id: 'annual-brand-volume', code: 'G01', title: 'Динамика объемов', kind: 'stacked_bar', period: 'calendar_year', denominator: 'none' })
const marketShare = chart({ id: 'annual-brand-share', code: 'G02', title: 'Динамика доли', kind: 'share_bar', period: 'calendar_year', denominator: 'eligible_year', segment_labels: 'percent' })
const structureDuration = chart({ id: 'duration-mix', code: 'G05', title: 'Хронометражи', kind: 'stacked_bar', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds', orientation: 'h', segment_labels: 'percent', show_duration_average: true })
const structureScatter = chart({ id: 'weekly-weight-scatter', code: 'G11', title: 'Недельные веса YTD vs YA', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })

function makeDefinition(): DashboardPackageDefinition {
  return {
    manifest: {
      key: 'theiss', schema_version: 1, version: '2.0.0', title: 'Theiss',
      processor: 'theiss_v2', processor_version: 2, required_capabilities: ['entity_scope_v2'],
      files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
    },
    processing: {
      delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
      fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
      eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
      ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
    },
    metrics: {
      default: 'RtgPerSum', duration_scale_seconds: 30, duration_families: [],
      measures: [{ id: 'RtgPerSum', label: 'Рейтинг', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
    },
    charts: [marketVolume, marketShare, structureDuration, structureScatter],
    filters: [audienceControl, yearControl, modeControl],
    layout: {
      top_filter_ids: ['audience'],
      sections: [
        { id: 'overview', chart_ids: [marketVolume.id, marketShare.id], filter_ids: [] },
        { id: 'structure', chart_ids: [structureDuration.id, structureScatter.id], filter_ids: ['profile-year'], heading: '02 · Структура размещения' },
      ],
      stack_on_narrow_screens: true,
    },
  }
}

const binding: DashboardPackageBinding = {
  package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
  processor_version: 2, fingerprint: 'fp-abc', data_contract_fingerprint: 'contract-1',
  definition_revision: 7, runtime_ids: {}, snapshot: makeDefinition(),
}

const authority: DashboardDetailAuthority = { actorId: 'actor-1', sessionRevision: 0 }

const interval: QueryDateInterval = { start: '2026-01-01', end: '2026-01-31' }

function selections(overrides: ManagedControlSelections = {}): ManagedControlSelections {
  return { audience: 'Adults 18+', 'profile-year': 2026, ...overrides }
}

function requests(values: ManagedControlSelections = selections()): { market: ManagedV2QueryRequest; structure: ManagedV2QueryRequest } {
  const context = normalizeManagedV2Context(binding, values)
  const expectedGeneration = { published_revision: 3, reset_epoch: 2, definition_revision: 7, fingerprint: 'fp-abc' }
  const entityScope: QueryEntityScope = { ...context.entity_scope, category_ids: ['cat-1'], entity_ids: ['brand:A', 'brand:B'] }
  const common = {
    binding, selections: values, expectedGeneration,
    options: [],
  }
  const market = buildManagedV2ChartRequest({ ...common, scope: 'market' })
  const structure = buildManagedV2ChartRequest({ ...common, scope: 'structure' })
  const audience = typeof values.audience === 'string' ? values.audience : null
  return {
    market: {
      ...market,
      measure: 'RtgPerSum',
      audience,
      date_interval: interval,
      entity_scope: entityScope,
    },
    structure: {
      ...structure,
      measure: 'RtgPerSum',
      audience,
      date_interval: interval,
      entity_scope: entityScope,
    },
  }
}

function generation(overrides: Partial<DashboardPackageQueryResponse['generation']> = {}): DashboardPackageQueryResponse['generation'] {
  return {
    dashboard_id: 'dash-1', package_key: 'theiss', schema_version: 1, version: '2.0.0',
    definition_revision: 7, data_contract_fingerprint: 'contract-1', fingerprint: 'fp-abc',
    published_revision: 3, reset_epoch: 2, ...overrides,
  }
}

function chartResult(chartId: string, overrides: Partial<ChartResult> = {}, scopeYear: number | null = null): ChartResult {
  return {
    chart_id: chartId,
    status: 'complete',
    scope: {
      audience: 'Adults 18+', category: null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: scopeYear,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд A' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 1379, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
    ...overrides,
  }
}

/**
 * The audience control's candidate page.
 *
 * A control's own selection is excluded from its own candidate page (the
 * backend's option context drops the audience field), so the selected value is
 * evidenced only by the complete-relation `validity.valid` list — exactly the
 * production shape the export must resolve a label from.
 */
function audienceOptionPage(valid: readonly string[] = ['Adults 18+']): OptionPage {
  return {
    control_id: 'audience', total_count: 0, offset: 0, limit: 100, values: [],
    validity: { control_id: 'audience', valid: [...valid], invalid: [] },
  }
}

function response(
  requested: readonly string[],
  overrides: Partial<DashboardPackageQueryResponse> = {},
  chartOverrides: (chartId: string) => Partial<ChartResult> = () => ({}),
): DashboardPackageQueryResponse {
  return {
    generation: generation(),
    context: {
      measures: {
        selected: 'RtgPerSum', selected_label: 'Рейтинг', family: 'ordinary', standardized: false,
        catalog: [{ id: 'RtgPerSum', label: 'Рейтинг', family: 'ordinary', standardized: false }],
      },
      controls: [], business_timezone: 'Europe/Podgorica', reference_date: '2026-01-31',
    },
    charts: requested.map((id) => chartResult(id, chartOverrides(id), id === structureDuration.id ? 2026 : null)),
    options: [audienceOptionPage()],
    coverage: { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31', observed_date_count: 3, observed_gaps: false },
    total_returned_rows: requested.length,
    output_limit_reached: false,
    ...overrides,
  }
}

/** Attach each scope's request echo to responses a test only customised by chart set. */
function withScope(res: DashboardPackageQueryResponse, request: ManagedV2QueryRequest): DashboardPackageQueryResponse {
  if (res.entity_scope) return res
  return {
    ...res,
    entity_scope: { ...request.entity_scope, category_ids: [...request.entity_scope.category_ids], entity_ids: [...request.entity_scope.entity_ids] },
  }
}

/** Attach each scope echo to the whole input, used by `capture`. */
function withInputScope(value: ManagedExportCaptureInput, market: ManagedV2QueryRequest, structure: ManagedV2QueryRequest): ManagedExportCaptureInput {
  return {
    ...value,
    market: value.market,
    structure: value.structure,
    marketResponse: value.marketResponse ? withScope(value.marketResponse, market) : value.marketResponse,
    structureResponse: value.structureResponse ? withScope(value.structureResponse, structure) : value.structureResponse,
  }
}

function input(overrides: Partial<ManagedExportCaptureInput> = {}): ManagedExportCaptureInput {
  const { market, structure } = requests()
  return {
    actorId: authority.actorId,
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    dashboardId: 'dash-1',
    binding,
    generation: generation(),
    market,
    structure,
    marketResponse: withScope(response(market.chart_ids ?? []), market),
    structureResponse: withScope(response(structure.chart_ids ?? []), structure),
    paletteId: 'D',
    ...overrides,
  }
}

const pdfTarget: ManagedExportCaptureTarget = { kind: 'pdf' }
const marketPngTarget: ManagedExportCaptureTarget = { kind: 'png', chartId: marketVolume.id }
const structurePngTarget: ManagedExportCaptureTarget = { kind: 'png', chartId: structureDuration.id }

function refusalReason(result: ReturnType<typeof captureManagedExportSnapshot>): ManagedExportRefusalReason {
  if (result.ok) throw new Error('expected a typed refusal')
  return result.reason
}

/**
 * Capture against the request pair built from `source` selections, so a test
 * that changes one scoped request keeps its response echo consistent with it.
 */
function capture(
  overrides: Partial<ManagedExportCaptureInput> = {},
  target: ManagedExportCaptureTarget = pdfTarget,
  source: ManagedControlSelections = selections(),
) {
  const requestsForSource = requests(source)
  const base = input(overrides)
  const resolved: ManagedExportCaptureInput = {
    ...base,
    marketResponse: overrides.marketResponse ?? base.marketResponse,
    structureResponse: overrides.structureResponse ?? base.structureResponse,
  }
  return captureManagedExportSnapshot(
    withInputScope(resolved, requestsForSource.market, requestsForSource.structure),
    target,
  )
}

// ---------------------------------------------------------------------------

describe('captureManagedExportSnapshot — shared metadata projection', () => {
  it('returns one frozen snapshot carrying the full metadata projection for both scopes', () => {
    const result = capture()
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    const metadata = result.snapshot.metadata
    expect(metadata.version).toBe(MANAGED_EXPORT_SNAPSHOT_VERSION)
    expect(MANAGED_EXPORT_SNAPSHOT_KEY).toBe('mkobi.export.snapshot.v2')
    expect(metadata.dimension_mode).toBe('brand')
    expect(metadata.category_ids).toEqual(['cat-1'])
    expect(metadata.date_from).toBe('2026-01-01')
    expect(metadata.date_to).toBe('2026-01-31')
    expect(metadata.audience_id).toBe('Adults 18+')
    expect(metadata.rating_type).toBe('RtgPerSum')
    expect(metadata.entity_ids).toEqual(['brand:A', 'brand:B'])
    expect(metadata.structure_year).toBe(2026)
    expect(metadata.palette_id).toBe('D')
    expect(metadata.generation).toEqual({
      fingerprint: 'fp-abc', definition_revision: 7, published_revision: 3,
      reset_epoch: 2, schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract-1',
    })
  })

  it('carries full human labels for every declared layout position', () => {
    const result = capture()
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.audience).toBe('Adults 18+')
    expect(result.snapshot.metadata.labels.measure).toBe('Рейтинг')
    expect(result.snapshot.metadata.labels.rating_type).toBe('Рейтинг')
    expect(result.snapshot.metadata.labels.dimension_mode).toBe('brand')
    expect(result.snapshot.metadata.labels.profile_year).toBe('Год')
    expect(result.snapshot.metadata.labels.sections).toEqual([
      { id: 'overview', heading: null },
      { id: 'structure', heading: '02 · Структура размещения' },
    ])
    expect(result.snapshot.metadata.labels.charts).toEqual([
      { chart_id: 'annual-brand-volume', code: 'G01', title: 'Динамика объемов' },
      { chart_id: 'annual-brand-share', code: 'G02', title: 'Динамика доли' },
      { chart_id: 'duration-mix', code: 'G05', title: 'Хронометражи' },
      { chart_id: 'weekly-weight-scatter', code: 'G11', title: 'Недельные веса YTD vs YA' },
    ])
  })

  it('never exposes actor, session revision, query keys or request keys in the serialized projection', () => {
    const result = capture()
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    const serialized = result.snapshot.serialized
    expect(serialized).toBe(JSON.stringify(result.snapshot.metadata))
    expect(serialized).not.toContain(authority.actorId)
    expect(serialized).not.toContain('sessionRevision')
    expect(serialized).not.toContain('managedQuery')
    expect(serialized).not.toContain('expected_generation')
    expect(serialized).not.toContain('chart_ids')
  })

  it('keeps chart ids in a PNG projection and omits them for the whole-dashboard document', () => {
    const png = capture({}, marketPngTarget)
    if (!png.ok) throw new Error(`unexpected refusal: ${png.reason}`)
    expect(png.snapshot.metadata.chart_id).toBe(marketVolume.id)
    const pdf = capture()
    if (!pdf.ok) throw new Error(`unexpected refusal: ${pdf.reason}`)
    expect(pdf.snapshot.metadata.chart_id).toBeUndefined()
  })
})

describe('captureManagedExportSnapshot — selected scope labels', () => {
  const categoryControl: PackageFilterDefinition = {
    id: 'category', label: 'Категории', kind: 'multiselect', binding: 'row', field: 'category',
    scope: 'global', default_policy: 'all', multiple: true, empty_means_all: true, chart_ids: [],
  }
  const categoryBinding: DashboardPackageBinding = {
    ...binding,
    snapshot: { ...binding.snapshot, filters: [categoryControl, ...binding.snapshot.filters] },
  }

  function bindingWithCategory(overrides: Partial<PackageFilterDefinition>): DashboardPackageBinding {
    return {
      ...binding,
      snapshot: { ...binding.snapshot, filters: [{ ...categoryControl, ...overrides }, ...binding.snapshot.filters] },
    }
  }

  function categoryPage(values: OptionPage['values'], valid: readonly string[]): OptionPage {
    return {
      control_id: 'category', total_count: values.length, offset: 0, limit: 100, values,
      validity: { control_id: 'category', valid: [...valid], invalid: [] },
    }
  }

  /**
   * A page for an arbitrary control, as one response would carry it.
   *
   * `page` lets a test place the same control id in the wrong scope, or leave
   * out the relation evidence, without changing the selection under test.
   */
  function pageFor(
    controlId: string,
    values: OptionPage['values'],
    valid: readonly string[] = [],
  ): OptionPage {
    return {
      control_id: controlId, total_count: values.length, offset: 0, limit: 100, values,
      validity: { control_id: controlId, valid: [...valid], invalid: [] },
    }
  }

  /**
   * Capture against a category selection whose requested scope and accepted
   * response echoes agree, so only the label projection under test varies.
   *
   * `marketPages` and `structurePages` are the page sets the two accepted
   * responses carry; a test places a page in one scope or the other to prove
   * which scope may label the selection. `audiencePage` replaces the accepted
   * market audience page the shared fixture carries.
   */
  function captureCategories(
    categoryIds: readonly string[],
    marketPages: readonly OptionPage[],
    config: {
      binding?: DashboardPackageBinding
      structurePages?: readonly OptionPage[]
      audiencePage?: OptionPage | null
    } = {},
  ) {
    const base = input()
    const market: ManagedV2QueryRequest = {
      ...base.market, entity_scope: { ...base.market.entity_scope, category_ids: [...categoryIds] },
    }
    const structure: ManagedV2QueryRequest = {
      ...base.structure, entity_scope: { ...base.structure.entity_scope, category_ids: [...categoryIds] },
    }
    const audiencePages = config.audiencePage === null ? [] : [config.audiencePage ?? audienceOptionPage()]
    return captureManagedExportSnapshot(withInputScope({
      ...base, binding: config.binding ?? categoryBinding, market, structure,
      marketResponse: response(market.chart_ids ?? [], { options: [...marketPages, ...audiencePages] }),
      structureResponse: response(structure.chart_ids ?? [], { options: [...(config.structurePages ?? [])] }),
    }, market, structure), pdfTarget)
  }

  it('labels a selected multiselect in selection order using current option labels', () => {
    const pages = [categoryPage([
      { value: 'cat-alpha', label: 'Alpha Category' },
      { value: 'cat-beta', label: 'Beta Category' },
    ], ['cat-alpha', 'cat-beta'])]
    const result = captureCategories(['cat-beta', 'cat-alpha'], pages)
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe('Beta Category, Alpha Category')
  })

  it('prefers a scoped friendly option label that differs from the identifier', () => {
    const pages = [categoryPage([{ value: 'A20-54', label: 'Adults 20-54' }], ['A20-54'])]
    const result = captureCategories(['A20-54'], pages)
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe('Adults 20-54')
  })

  it('keeps an eligible row-option selection absent from candidates under its canonical label', () => {
    // A row option control's own selection is excluded from its own candidate
    // page, so the accepted relation evidences it only through `validity.valid`;
    // the row option API labels values by themselves, so the value is the label.
    const result = captureCategories(['Cat Export Zero'], [categoryPage([], ['Cat Export Zero'])])
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe('Cat Export Zero')
  })

  it('names a valid audience excluded from candidate options under its canonical label', () => {
    const result = captureCategories(['Cat Export Zero'], [categoryPage([], ['Cat Export Zero'])])
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.audience).toBe('Adults 18+')
    expect(result.snapshot.metadata.labels.audience).not.toBe(audienceControl.label)
  })

  it('refuses a drifted generation response in validateIdentity before any label resolution', () => {
    // Authority precedes labels: a response from another generation is refused
    // outright, so its page can never name the selected value.
    const { market, structure } = requests()
    const { market: otherMarket } = requests(selections({ audience: 'Adults 25+' }))
    const drifted = response(otherMarket.chart_ids ?? [], { generation: generation({ definition_revision: 8 }) })
    const result = captureManagedExportSnapshot({
      ...input(),
      binding: categoryBinding,
      marketResponse: withScope(drifted, market),
      structureResponse: withScope(response(structure.chart_ids ?? []), structure),
    }, pdfTarget)
    expect(refusalReason(result)).toBe('generation_mismatch')
  })

  it('marks a selected category unavailable when no accepted page carries a label', () => {
    // No accepted page names the value and the control's relation does not
    // evidence it, so there is no label evidence at all: unavailable, never the
    // control title and never the raw identifier.
    const result = captureCategories(['A20-54'], [], { audiencePage: null })
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe(MANAGED_EXPORT_UNAVAILABLE_LABEL)
    expect(result.snapshot.metadata.labels.categories).not.toBe(categoryControl.label)
    expect(result.snapshot.metadata.labels.categories).not.toBe('A20-54')
  })

  it('ignores a label carried by the wrong request scope', () => {
    // The category control is a market/global slot, so its own accepted relation
    // evidences the canonical value. A structure-scope page that names the same
    // value is not evidence for the category control, so the label comes from the
    // market relation — never the foreign label.
    const marketEvidence = pageFor('category', [], ['Cat Export Zero'])
    const foreign = pageFor('category', [{ value: 'Cat Export Zero', label: 'Wrong Scope Label' }], ['Cat Export Zero'])
    const result = captureCategories(['Cat Export Zero'], [marketEvidence], { structurePages: [foreign] })
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe('Cat Export Zero')
    expect(result.snapshot.metadata.labels.categories).not.toBe('Wrong Scope Label')
  })

  it('ignores the correct-scope page when the evidence only lives in the other scope', () => {
    // The same control id in the structure scope does not make a friendly label
    // available to a global control: absent from its own scope, the value falls
    // back to unavailable rather than borrowing the other scope's label.
    const result = captureCategories(['opaque-9'], [], {
      structurePages: [pageFor('category', [{ value: 'opaque-9', label: 'Wrong Scope Label' }], ['opaque-9'])],
      binding: bindingWithCategory({ options_from_data: false }),
    })
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe(MANAGED_EXPORT_UNAVAILABLE_LABEL)
    expect(result.snapshot.metadata.labels.categories).not.toBe('Wrong Scope Label')
  })

  it('gives an unsupported control no evidence from either response', () => {
    // An unsupported reference resolves to no request slot, so no declared control
    // owns the export's category lookup: `controlFor` finds none, so neither
    // response may evidence a label and the value is unavailable — never a foreign
    // label, the control title or the raw identifier. Non-vacuity is proven by the
    // control below it: with a declared category slot the same pages are consumed.
    const unsupportedCategory: PackageFilterDefinition = {
      id: 'category', label: 'Категории', kind: 'multiselect', binding: 'row', field: 'unsupported_field',
      scope: 'global', default_policy: 'all', multiple: true, empty_means_all: true, chart_ids: [],
    }
    expect(resolveRequestSlot(unsupportedCategory, true)).toBeNull()
    const definition = makeDefinition()
    definition.filters = [unsupportedCategory, ...definition.filters]
    const unsupportedBinding: DashboardPackageBinding = { ...binding, snapshot: definition }
    const promoted = (label: string) => pageFor('category', [{ value: 'opaque-9', label }], ['opaque-9'])
    const base = input()
    const market: ManagedV2QueryRequest = {
      ...base.market, entity_scope: { ...base.market.entity_scope, category_ids: ['opaque-9'] },
    }
    const structure: ManagedV2QueryRequest = {
      ...base.structure, entity_scope: { ...base.structure.entity_scope, category_ids: ['opaque-9'] },
    }
    const captureWith = (unsupported: boolean) => captureManagedExportSnapshot({
      ...base,
      binding: unsupported ? unsupportedBinding : categoryBinding,
      market,
      structure,
      marketResponse: withScope(response(market.chart_ids ?? [], {
        options: [audienceOptionPage(), promoted('Market Scope Label')],
      }), market),
      structureResponse: withScope(response(structure.chart_ids ?? [], {
        options: [promoted('Structure Scope Label')],
      }), structure),
    }, pdfTarget)

    const suppressed = captureWith(true)
    if (!suppressed.ok) throw new Error(`unexpected refusal: ${suppressed.reason}`)
    expect(suppressed.snapshot.metadata.category_ids).toEqual(['opaque-9'])
    expect(suppressed.snapshot.metadata.labels.categories).toBe(MANAGED_EXPORT_UNAVAILABLE_LABEL)
    expect(suppressed.snapshot.metadata.labels.categories).not.toBe('Market Scope Label')
    expect(suppressed.snapshot.metadata.labels.categories).not.toBe('Structure Scope Label')
    expect(suppressed.snapshot.metadata.labels.categories).not.toBe(unsupportedCategory.label)
    expect(suppressed.snapshot.metadata.labels.categories).not.toBe('opaque-9')

    // The same responses do label the value when the category control resolves to
    // its slot: this is what the unsupported declaration must never fall back to,
    // so the assertion above cannot pass for an unrelated reason.
    const supported = captureWith(false)
    if (!supported.ok) throw new Error(`unexpected refusal: ${supported.reason}`)
    expect(supported.snapshot.metadata.labels.categories).toBe('Market Scope Label')
  })

  it('marks an eligible value with no row option contract unavailable instead of the control title', () => {
    // A row control with `options_from_data: false` does not use the row option
    // API, so eligibility alone must not promote its identifier to a label.
    const result = captureCategories(['opaque-9'], [categoryPage([], ['opaque-9'])], {
      binding: bindingWithCategory({ options_from_data: false }),
    })
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe(MANAGED_EXPORT_UNAVAILABLE_LABEL)
    expect(result.snapshot.metadata.labels.categories).not.toBe(categoryControl.label)
  })

  it('marks a valid opaque identifier with no label evidence unavailable', () => {
    // Not eligible and not named by any page, so there is no label evidence.
    const result = captureCategories(['opaque-9'], [categoryPage([], [])])
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe(MANAGED_EXPORT_UNAVAILABLE_LABEL)
    expect(result.snapshot.metadata.labels.categories).not.toBe(categoryControl.label)
    expect(result.snapshot.metadata.labels.categories).not.toBe('opaque-9')
  })

  it('does not borrow a label from the audience page for a category identifier', () => {
    // The audience page evidences `Adults 18+`; the category value is different,
    // so the category must not inherit that label.
    const result = captureCategories(['Adults 18+'], [categoryPage([], [])])
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.labels.categories).toBe(MANAGED_EXPORT_UNAVAILABLE_LABEL)
  })
})

describe('captureManagedExportSnapshot — authority and generation identity', () => {
  it('refuses when the live session revision no longer matches the captured actor session', () => {
    expect(refusalReason(capture({ sessionRevision: getAuthenticatedSessionAuthority().revision + 1 }))).toBe('authority')
  })

  it('refuses after the live session was revoked, even for a captured revision that once matched', () => {
    const capturedRevision = getAuthenticatedSessionAuthority().revision
    revokeAuthenticatedSession()
    try {
      expect(refusalReason(capture({ sessionRevision: capturedRevision }))).toBe('authority')
    } finally {
      beginAuthenticatedSession()
    }
  })

  it('refuses when the captured actor does not belong to the current generation dashboard', () => {
    expect(refusalReason(capture({ actorId: '' }))).toBe('authority')
  })

  it('refuses a response whose full generation signature differs from the expected generation', () => {
    const { market } = requests()
    const drifted = response(market.chart_ids ?? [], { generation: generation({ definition_revision: 8 }) })
    expect(refusalReason(capture({ marketResponse: drifted }))).toBe('generation_mismatch')
  })

  it('refuses when a scoped response echoes a different entity scope than its request', () => {
    const { structure } = requests()
    const echoed = response(structure.chart_ids ?? [], {
      entity_scope: { ...structure.entity_scope, entity_ids: ['brand:A'] },
    })
    expect(refusalReason(captureManagedExportSnapshot({
      ...input(),
      structureResponse: echoed,
    }, pdfTarget))).toBe('scope_mismatch')
  })

  it('refuses a market and structure pair that were not requested for the same committed scope', () => {
    const other = selections({ audience: 'Adults 25+' })
    const mismatched = requests(other)
    const result = captureManagedExportSnapshot({
      ...input(),
      structure: mismatched.structure,
    }, pdfTarget)
    expect(refusalReason(result)).toBe('scope_mismatch')
  })
})

describe('captureManagedExportSnapshot — full PDF chart set', () => {
  it('refuses a missing declared chart result', () => {
    const { market } = requests()
    const missing = response((market.chart_ids ?? []).slice(0, 1))
    expect(refusalReason(capture({ marketResponse: missing }))).toBe('missing')
  })

  it('refuses a duplicated chart result', () => {
    const { market } = requests()
    const [first, second] = market.chart_ids ?? []
    const duplicated = response([first, first, second])
    expect(refusalReason(capture({ marketResponse: duplicated }))).toBe('duplicate')
  })

  it('refuses an unexpected chart result outside the requested set', () => {
    const { market } = requests()
    const unexpected = response([...(market.chart_ids ?? []), 'annual-brand-share-extra'])
    expect(refusalReason(capture({ marketResponse: unexpected }))).toBe('unexpected')
  })

  it('refuses the whole PDF when any declared chart is OUTPUT_LIMIT', () => {
    const { structure } = requests()
    const limited = response(structure.chart_ids ?? [], {}, (id) =>
      id === structureScatter.id ? { status: 'output_limit', true_row_count: 90_000, rows: [] } : {})
    expect(refusalReason(capture({ structureResponse: limited }))).toBe('output_limit')
  })

  it('includes a labelled placeholder for a coherent empty or unavailable chart instead of refusing', () => {
    const { structure } = requests()
    const noData = { value: null, reason: 'no_data' } as const
    const labelled = response(structure.chart_ids ?? [], {}, (id) =>
      id === structureScatter.id
        ? {
          status: 'empty',
          scope: { ...chartResult(id).scope, profile_year: 2026 },
          profile_scatter: { year: 2026, points: [], x_center: noData, y_center: noData },
        }
        : {})
    const result = capture({ structureResponse: labelled })
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    const position = result.snapshot.positions.find((entry) => entry.chartId === structureScatter.id)
    expect(position).toBeDefined()
    expect(position?.kind).toBe('placeholder')
    expect(position?.state.kind).toBe('profile_empty_market')
    expect(position?.label).toBe('Недельные веса YTD vs YA')
  })

  it('keeps every declared position when every chart is empty or unavailable', () => {
    const { market, structure } = requests()
    const empty = (charts: readonly string[], responseFor: (ids: readonly string[]) => DashboardPackageQueryResponse) => responseFor(charts)
    const result = capture({
      marketResponse: empty(market.chart_ids ?? [], (ids) => response(ids, {}, () => ({ status: 'empty', rows: [] }))),
      structureResponse: empty(structure.chart_ids ?? [], (ids) => response(ids, {}, () => ({
        status: 'empty', rows: [], scope: { ...chartResult('x').scope, profile_year: 2026 },
      }))),
    })
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.positions.map((entry) => entry.chartId)).toEqual([
      'annual-brand-volume', 'annual-brand-share', 'duration-mix', 'weekly-weight-scatter',
    ])
    expect(result.snapshot.positions.every((entry) => entry.kind === 'placeholder')).toBe(true)
    expect(result.snapshot.positions.every((entry) => entry.label.length > 0)).toBe(true)
  })

  it('freezes the declared layout order and each position scoped figure input', () => {
    const result = capture()
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.positions.map((entry) => ({ chartId: entry.chartId, section: entry.sectionId }))).toEqual([
      { chartId: 'annual-brand-volume', section: 'overview' },
      { chartId: 'annual-brand-share', section: 'overview' },
      { chartId: 'duration-mix', section: 'structure' },
      { chartId: 'weekly-weight-scatter', section: 'structure' },
    ])
    expect(result.snapshot.figureInput).toEqual({ paletteId: 'D', dimensionMode: 'brand' })
    expect(result.snapshot.positions[0].kind).toBe('chart')
  })
})

describe('captureManagedExportSnapshot — single-chart PNG', () => {
  it('refuses a whole-dashboard PDF limit on an unrelated chart but allows the complete target PNG', () => {
    const { market } = requests()
    const unrelatedLimit = response(market.chart_ids ?? [], {}, (id) =>
      id === marketShare.id ? { status: 'output_limit', true_row_count: 5000, rows: [] } : {})
    expect(refusalReason(capture({ marketResponse: unrelatedLimit }))).toBe('output_limit')
    const png = capture({ marketResponse: unrelatedLimit }, marketPngTarget)
    if (!png.ok) throw new Error(`unexpected refusal: ${png.reason}`)
    expect(png.snapshot.positions.map((entry) => entry.chartId)).toEqual([marketVolume.id])
  })

  it('keeps a known numerical zero drawable rather than treating it as unavailable', () => {
    const { market } = requests()
    const knownZero = response(market.chart_ids ?? [], {}, (id) =>
      id === marketVolume.id
        ? { rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 0, reason: null } } }] }
        : {})
    const result = capture({ marketResponse: knownZero }, marketPngTarget)
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.positions[0].kind).toBe('chart')
    expect(result.snapshot.positions[0].state.kind).toBe('ready')
  })

  it('refuses the PNG when the target has no drawable figure', () => {
    const { market } = requests()
    const empty = response(market.chart_ids ?? [], {}, (id) => id === marketVolume.id ? { status: 'empty', rows: [] } : {})
    expect(refusalReason(capture({ marketResponse: empty }, marketPngTarget))).toBe('not_drawable')
  })

  it('refuses with the documented reason when a target chart is limited even for its own PNG', () => {
    const { market } = requests()
    const ownLimit = response(market.chart_ids ?? [], {}, (id) =>
      id === marketVolume.id ? { status: 'output_limit', true_row_count: 5000, rows: [] } : {})
    expect(refusalReason(capture({ marketResponse: ownLimit }, marketPngTarget))).toBe('output_limit')
  })

  it('refuses a PNG for a chart that is not declared in the layout', () => {
    expect(refusalReason(capture({}, { kind: 'png', chartId: 'unknown-chart' }))).toBe('unknown_target')
  })

  it('requires current server-resolved year evidence for a structure PNG', () => {
    const { structure } = requests()
    const unresolved = response(structure.chart_ids ?? [], {}, (id) =>
      ({ scope: { ...chartResult(id).scope, profile_year: null } }))
    expect(refusalReason(capture({ structureResponse: unresolved }, structurePngTarget))).toBe('year_unresolved')
    const resolved = capture({}, structurePngTarget)
    if (!resolved.ok) throw new Error(`unexpected refusal: ${resolved.reason}`)
    expect(resolved.snapshot.metadata.structure_year).toBe(2026)
  })

  it('does not require a structure year for a market PNG', () => {
    const result = capture({}, marketPngTarget)
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.metadata.structure_year).toBeNull()
  })

  it('refuses an unresolved structure year for the whole-dashboard PDF', () => {
    const { structure } = requests()
    const unresolved = response(structure.chart_ids ?? [], {}, () => ({ scope: { ...chartResult('x').scope, profile_year: null } }))
    expect(refusalReason(capture({ structureResponse: unresolved }))).toBe('year_unresolved')
  })

  it('captures the projected presented year of one all-years response with stable structure query identity', () => {
    const base = input()
    const chartIds = base.structure.chart_ids ?? []
    const allYears = withScope({
      ...response(chartIds),
      profile_years: [2025, 2026],
      charts: chartIds.flatMap((chartId) => [2025, 2026].map((year) => chartResult(
        chartId,
        {
          scope: {
            ...chartResult(chartId).scope,
            date_start: `${year}-01-01`,
            date_end: `${year}-12-31`,
            profile_year: year,
          },
        },
        year,
      ))),
      total_returned_rows: chartIds.length * 2,
    }, base.structure)
    const captured = (year: number) => {
      const result = captureManagedExportSnapshot({
        ...base,
        structureResponse: structureResponseForYear(allYears, year),
      }, pdfTarget)
      if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
      return result.snapshot
    }
    const first = captured(2025)
    const second = captured(2026)
    // The year is frozen from the projected scopes; the request context no
    // longer distinguishes presented years.
    expect(first.metadata.structure_year).toBe(2025)
    expect(second.metadata.structure_year).toBe(2026)
    expect(first.queryIdentity.structure).toBe(second.queryIdentity.structure)
    expect(first.queryIdentity.structure).toBe(managedDashboardContextSignature(base.structure))
    expect(first.queryIdentity.market).toBe(second.queryIdentity.market)
    expect(chartIds.map((chartId) => first.results[chartId]?.chart_id)).toEqual(chartIds)
    expect(chartIds.every((chartId) => first.results[chartId]?.scope.profile_year === 2025)).toBe(true)
    expect(chartIds.every((chartId) => second.results[chartId]?.scope.profile_year === 2026)).toBe(true)
    expect(chartIds.every((chartId) => first.results[chartId] !== second.results[chartId])).toBe(true)
  })
})

describe('captureManagedExportSnapshot — a source-blank gap leaves no printed coverage line', () => {
  /**
   * One source-null chart in the full document: every fact in scope was read and
   * served, but two of the twelve source cells never carried the measure.
   */
  const gapCoverage: ChartResult['metric_coverage'] = {
    strict: true,
    observed_facts: 12,
    applicable_facts: 12,
    measured_facts: 12,
    missing_dimension_facts: 0,
    ratio_observed_weeks: null,
    measures: { RtgPerSum: { observed: 10, available: true } },
    unavailable_reason: null,
  }

  it('freezes a source_gap entry with no note and prints no Покрытие line', () => {
    // Re-capture with the source-null chart carried by the G01 result.
    const withGap = captureManagedExportSnapshot(
      {
        ...input(),
        marketResponse: (() => {
          const { market } = requests()
          return withScope(response(market.chart_ids ?? [], {}, (id) =>
            id === marketVolume.id ? { metric_coverage: gapCoverage } : {}), market)
        })(),
      },
      pdfTarget,
    )
    if (!withGap.ok) throw new Error(`unexpected refusal: ${withGap.reason}`)
    const entry = withGap.snapshot.metadata.charts?.find((chart) => chart.chart_id === marketVolume.id)
    expect(entry).toEqual({ chart_id: marketVolume.id, state: 'source_gap', note: null })

    // The frozen result keeps the machine-readable diagnostic the manifest
    // carries, verbatim, so the gap is still auditable from the artifact.
    expect(withGap.snapshot.results[marketVolume.id].metric_coverage?.measures.RtgPerSum.observed).toBe(10)
    expect(withGap.snapshot.results[marketVolume.id].metric_coverage?.missing_dimension_facts).toBe(0)

    // The PDF context derives its line from the frozen note, so a null note is
    // no line at all — with the other Russian context lines untouched.
    const context = managedPdfSnapshotContext(withGap.snapshot)
    expect(context).not.toContain('Покрытие')
    expect(context).toContain('Режим измерений: brand')
    expect(context).toContain(`Аудитория: ${withGap.snapshot.metadata.labels.audience}`)
  })
})

describe('captureManagedExportSnapshot — immutability', () => {
  it('freezes independent copies so caller mutation after capture cannot change the snapshot', () => {
    const captureInput = input()
    const result = captureManagedExportSnapshot(captureInput, pdfTarget)
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    const before = result.snapshot.serialized

    const mutatedScope = captureInput.market.entity_scope
    mutatedScope.entity_ids.push('brand:MUTATED')
    if (captureInput.market.date_interval) captureInput.market.date_interval.start = '1999-01-01'
    captureInput.marketResponse!.generation.fingerprint = 'mutated'
    captureInput.marketResponse!.charts[0].rows[0].values.value.value = 999_999
    ;(captureInput.structureResponse!.context.measures as { selected_label: string }).selected_label = 'MUTATED'

    expect(result.snapshot.serialized).toBe(before)
    expect(result.snapshot.metadata.date_from).toBe('2026-01-01')
    expect(result.snapshot.metadata.entity_ids).toEqual(['brand:A', 'brand:B'])
    expect(result.snapshot.metadata.labels.measure).toBe('Рейтинг')
    expect(Object.isFrozen(result.snapshot.metadata)).toBe(true)
    expect(Object.isFrozen(result.snapshot.metadata.entity_ids)).toBe(true)
    expect(Object.isFrozen(result.snapshot.positions)).toBe(true)
    expect(Object.isFrozen(result.snapshot.results)).toBe(true)
    expect(Object.isFrozen(result.snapshot.results[marketVolume.id])).toBe(true)
  })

  it('keeps a captured palette after the caller switches palettes', () => {
    const first = capture({ paletteId: 'B' })
    if (!first.ok) throw new Error(`unexpected refusal: ${first.reason}`)
    const second = capture({ paletteId: 'E' })
    if (!second.ok) throw new Error(`unexpected refusal: ${second.reason}`)
    expect(first.snapshot.metadata.palette_id).toBe('B')
    expect(first.snapshot.figureInput.paletteId).toBe('B')
    expect(second.snapshot.metadata.palette_id).toBe('E')
  })

  it('preserves long labels verbatim without truncation', () => {
    const longTitle = 'Распределение по телеканалам — детальный разрез по всем федеральным и региональным каналам за выбранный период'
    const definition = makeDefinition()
    definition.charts = definition.charts.map((entry) => entry.id === marketVolume.id ? { ...entry, title: longTitle } : entry)
    const longBinding: DashboardPackageBinding = { ...binding, snapshot: definition }
    // The same layout requests as before; only the frozen title changed.
    const result = capture({ binding: longBinding })
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    const position = result.snapshot.positions.find((entry) => entry.chartId === marketVolume.id)
    expect(position?.label).toBe(longTitle)
    expect(result.snapshot.metadata.labels.charts.find((entry) => entry.chart_id === marketVolume.id)?.title).toBe(longTitle)
  })
})

describe('captureManagedExportSnapshot — read-only and request-free', () => {
  it('captures synchronously without issuing an analytic request or mutating the input', () => {
    const captureInput = input()
    const snapshotOf = (value: unknown) => JSON.stringify(value, (_key, item: unknown) => item)
    const before = snapshotOf({
      market: captureInput.market,
      structure: captureInput.structure,
      binding: captureInput.binding,
      generation: captureInput.generation,
    })
    const result = captureManagedExportSnapshot(captureInput, pdfTarget)
    expect(result.ok).toBe(true)
    expect(snapshotOf({
      market: captureInput.market,
      structure: captureInput.structure,
      binding: captureInput.binding,
      generation: captureInput.generation,
    })).toBe(before)
    expect(captureInput.marketResponse?.charts.length).toBe(2)
  })

  it('reports the accepted scoped query identity so a later release can revalidate it', () => {
    const { market, structure } = requests()
    const result = capture()
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(result.snapshot.queryIdentity).toEqual({
      actor_id: authority.actorId,
      session_revision: getAuthenticatedSessionAuthority().revision,
      dashboard_id: 'dash-1',
      generation: managedGenerationSignature(generation()),
      market: managedDashboardContextSignature(market),
      structure: managedDashboardContextSignature(structure),
    })
  })

  it('exposes the accepted results keyed by chart id for a headless render adapter', () => {
    const result = capture()
    if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
    expect(Object.keys(result.snapshot.results)).toEqual([
      'annual-brand-volume', 'annual-brand-share', 'duration-mix', 'weekly-weight-scatter',
    ])
    expect(result.snapshot.results[structureDuration.id].chart_id).toBe(structureDuration.id)
  })
})
