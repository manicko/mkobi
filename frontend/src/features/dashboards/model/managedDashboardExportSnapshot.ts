/**
 * The single versioned export snapshot projection for the managed V2 dashboard.
 *
 * This module is the ONE place that defines what an export artifact records
 * about the dashboard state it was captured from. The PNG metadata encoder
 * (iTxt chunk `mkobi.export.snapshot.v1`) and the browser PDF encoder
 * (`info.MKOBIExportSnapshotV1`) both import {@link ManagedExportSnapshotV1}
 * and {@link captureManagedExportSnapshot} from here; neither may re-declare
 * the projection.
 *
 * Capture is a synchronous, read-only projection over state the host has
 * already accepted: the trusted binding, the two scoped query responses (whose
 * request identities carry the committed control selection), the active palette
 * and the shared label resolver. It issues no analytic request, touches no
 * visible DOM and never mutates its input. Because it is a plain callable (not a
 * React hook) the whole export chain stays testable without a browser — the
 * Agent-First parity anchor for the export slices.
 *
 * Every contract breach is reported as a typed {@link ManagedExportRefusal}
 * with a specific reason, never as an exception and never as partial output.
 *
 * Deliberately excluded from the serialized metadata: actor identity, session
 * revision, credentials and TanStack cache/query keys. Chart ids are included
 * only for a single-chart PNG, where the artifact is one chart.
 */

import { isAuthenticatedSessionCurrent } from '../../../shared/auth/tokenStore'
import type {
  DashboardPackageBinding,
  PackageChartDefinition,
  PackageLayoutSection,
} from '../../../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
  DashboardQueryGeneration,
  QueryEntityScope,
  QueryOptionControl,
} from '../../../shared/types/managedDashboard.types'
import {
  managedDashboardContextSignature,
  managedGenerationSignature,
  type ManagedV2QueryRequest,
} from '../api/managedDashboardApi'
import {
  classifyManagedChart,
  isManagedChartDrawable,
  type ManagedChartPresentationState,
} from '../ui/charts/managedChartConversion'
import {
  CHART_PALETTES,
  resolveManagedChartPalette,
  type ChartPaletteId,
  type ManagedV2FigureInput,
} from '../ui/charts/managedChartPalette'
import {
  isManagedV2,
  ManagedRequestSlot,
  resolveRequestSlot,
} from './managedDashboardState'

/** The version of the projection; bump only with a shape migration downstream. */
export const MANAGED_EXPORT_SNAPSHOT_VERSION = 1 as const

/** The stable key both artifact encoders address the projection by. */
export const MANAGED_EXPORT_SNAPSHOT_KEY = 'mkobi.export.snapshot.v1' as const

/** Every contract breach an export capture can report. */
export type ManagedExportRefusalReason =
  | 'authority'
  | 'generation_mismatch'
  | 'scope_mismatch'
  | 'missing'
  | 'duplicate'
  | 'unexpected'
  | 'output_limit'
  | 'not_drawable'
  | 'year_unresolved'
  | 'unknown_target'

/** The actionable refusal returned instead of an artifact. */
export interface ManagedExportRefusal {
  ok: false
  reason: ManagedExportRefusalReason
  /** The chart ids the breach concerns, when it concerns charts. */
  chartIds: readonly string[]
  message: string
}

/** One frozen human-label entry for a declared chart position. */
export interface ManagedExportChartLabel {
  chart_id: string
  code: string
  title: string
}

/** One frozen human label for a declared layout section. */
export interface ManagedExportSectionLabel {
  id: string
  heading: string | null
}

/** The frozen human labels rendered in the artifact (never raw ids alone). */
export interface ManagedExportLabels {
  palette: string
  dimension_mode: string
  categories: string
  audience: string
  measure: string
  rating_type: string
  profile_year: string
  sections: readonly ManagedExportSectionLabel[]
  charts: readonly ManagedExportChartLabel[]
}

/**
 * The generation provenance recorded in the projection.
 *
 * The cache-only identity (dashboard id, package key) is intentionally absent;
 * the fingerprint plus revisions identify the coherent generation without
 * leaking a cache key.
 */
export interface ManagedExportGenerationProvenance {
  fingerprint: string
  definition_revision: number
  published_revision: number | null
  reset_epoch: number
  schema_version: number
  version: string
  data_contract_fingerprint: string
}

/** The complete versioned projection shared by the PNG and PDF artifacts. */
export interface ManagedExportSnapshotV1 {
  /** The frozen projection: this object is exactly what both encoders embed. */
  metadata: {
    version: typeof MANAGED_EXPORT_SNAPSHOT_VERSION
    dimension_mode: QueryEntityScope['dimension_mode']
    category_ids: readonly string[]
    date_from: string | null
    date_to: string | null
    audience_id: string | null
    rating_type: string | null
    entity_ids: readonly string[]
    structure_year: number | null
    palette_id: ChartPaletteId
    labels: ManagedExportLabels
    generation: ManagedExportGenerationProvenance
    chart_id?: string
  }
  /** The exact UTF-8 JSON both encoders embed; never re-serialized by them. */
  serialized: string
  /** The frozen figure input every position renders with. */
  figureInput: ManagedV2FigureInput
  /** The accepted scoped query identity a release must revalidate against. */
  queryIdentity: {
    actor_id: string
    session_revision: number
    dashboard_id: string
    generation: string
    market: string
    structure: string
  }
  /** Every declared layout position, in declared order. */
  positions: readonly ManagedExportPosition[]
  /** The accepted result per included chart id, frozen for headless rendering. */
  results: Readonly<Record<string, ChartResult>>
}

/** One position in the exported document or PNG. */
export interface ManagedExportPosition {
  chartId: string
  sectionId: string
  /** The full human label used for the visible caption. */
  label: string
  code: string
  /** `chart` carries a renderable figure; `placeholder` states why it has none. */
  kind: 'chart' | 'placeholder'
  state: ManagedChartPresentationState
}

export interface ManagedExportCaptureSuccess {
  ok: true
  snapshot: ManagedExportSnapshotV1
}

export type ManagedExportCaptureResult = ManagedExportCaptureSuccess | ManagedExportRefusal


/** Everything a caller must hand over; all of it is already-accepted state. */
export interface ManagedExportCaptureInput {
  actorId: string
  sessionRevision: number
  dashboardId: string
  binding: DashboardPackageBinding
  generation: DashboardQueryGeneration
  market: ManagedV2QueryRequest
  structure: ManagedV2QueryRequest
  marketResponse: DashboardPackageQueryResponse | null | undefined
  structureResponse: DashboardPackageQueryResponse | null | undefined
  paletteId: string
  /** The exact option pages the UI currently displays, used for human labels. */
  options: { market: readonly QueryOptionControl[]; structure: readonly QueryOptionControl[] }
}

/** A whole-dashboard PDF or one chart PNG. */
export type ManagedExportCaptureTarget =
  | { kind: 'pdf' }
  | { kind: 'png'; chartId: string }

const REFUSAL_MESSAGES: Record<ManagedExportRefusalReason, string> = {
  authority: 'The signed-in session changed. Refresh the dashboard and try the export again.',
  generation_mismatch: 'The dashboard data changed while preparing the export. Refresh and try again.',
  scope_mismatch: 'The charts were not calculated for the current selection. Refresh and try again.',
  missing: 'Some charts are missing from the current results, so the export was cancelled.',
  duplicate: 'A chart appears more than once in the current results, so the export was cancelled.',
  unexpected: 'The current results include charts outside the requested set, so the export was cancelled.',
  output_limit: 'Some charts exceed the display limit. Refine the selection before exporting.',
  not_drawable: 'This chart has no drawable figure, so it cannot be exported as an image.',
  year_unresolved: 'No structure year is available for the current selection, so the export was cancelled.',
  unknown_target: 'The requested chart is not part of this dashboard layout.',
}

function refuse(reason: ManagedExportRefusalReason, chartIds: readonly string[] = []): ManagedExportRefusal {
  return Object.freeze({
    ok: false as const,
    reason,
    chartIds: Object.freeze([...chartIds]),
    message: REFUSAL_MESSAGES[reason],
  })
}

/** Recursively clone arrays and plain objects, freezing every produced node. */
function deepCopyFreeze(value: unknown): unknown {
  if (Array.isArray(value)) {
    const items: unknown[] = value as unknown[]
    return Object.freeze(items.map((entry) => deepCopyFreeze(entry)))
  }
  if (value !== null && typeof value === 'object') {
    const source: Record<string, unknown> = value as Record<string, unknown>
    const copy: Record<string, unknown> = {}
    for (const [key, entry] of Object.entries(source)) {
      copy[key] = deepCopyFreeze(entry)
    }
    return Object.freeze(copy)
  }
  return value
}

/** A deep frozen copy; array and plain-object leaves are cloned, primitives kept. */
function deepFreeze<T>(value: T): T {
  return deepCopyFreeze(value) as T
}

function sameIds(left: readonly string[], right: readonly string[]): boolean {
  return left.length === right.length && left.every((id, index) => id === right[index])
}

/** A canonical sorted set used for scope identity, never for display. */
function sortedIds(values: readonly string[]): string[] {
  return [...new Set(values)].sort()
}

/** Whether two committed requests describe the same export selection. */
function sameSelection(market: ManagedV2QueryRequest, structure: ManagedV2QueryRequest): boolean {
  const shared = (request: ManagedV2QueryRequest): string => JSON.stringify({
    measure: request.measure,
    audience: request.audience,
    entity_scope: {
      dimension_mode: request.entity_scope.dimension_mode,
      category_ids: sortedIds(request.entity_scope.category_ids),
      entity_ids: sortedIds(request.entity_scope.entity_ids),
    },
  })
  if (shared(market) !== shared(structure)) return false
  const interval = (request: ManagedV2QueryRequest) =>
    request.date_interval ? `${request.date_interval.start}..${request.date_interval.end}` : ''
  return interval(market) === interval(structure)
}

/** Every layout chart id, in declared order, and the section that owns it. */
function declaredPositions(
  binding: DashboardPackageBinding,
): { chart: PackageChartDefinition; section: PackageLayoutSection }[] {
  const charts = new Map(binding.snapshot.charts.map((chart) => [chart.id, chart] as const))
  const positions: { chart: PackageChartDefinition; section: PackageLayoutSection }[] = []
  for (const section of binding.snapshot.layout.sections) {
    for (const chartId of section.chart_ids) {
      const chart = charts.get(chartId)
      if (chart) positions.push({ chart, section })
    }
  }
  return positions
}

/** The response that should carry a given declared chart id. */
function scopeResponseFor(
  chartId: string,
  marketScope: ReadonlySet<string>,
  structureScope: ReadonlySet<string>,
  market: DashboardPackageQueryResponse,
  structure: DashboardPackageQueryResponse,
): DashboardPackageQueryResponse {
  if (structureScope.has(chartId)) return structure
  if (marketScope.has(chartId)) return market
  // Fall back to whichever accepted response actually carries the result.
  return structure.charts.some((chart) => chart.chart_id === chartId) ? structure : market
}

/**
 * The displayed label for a selected value: the exact option label the UI shows,
 * otherwise the control's own label rather than a raw identifier.
 */
function optionLabel(
  pages: readonly DashboardPackageQueryResponse[],
  controlId: string | undefined,
  value: string,
  fallback: string,
): string {
  if (!controlId) return fallback
  for (const page of pages) {
    const found = page.options.find((entry) => entry.control_id === controlId)
      ?.values.find((option) => option.value === value)
    if (found) return found.label
  }
  return fallback
}

function controlIdFor(binding: DashboardPackageBinding, slot: ManagedRequestSlot): string | undefined {
  return binding.snapshot.filters.find((filter) => resolveRequestSlot(filter, true) === slot)?.id
}

/** The declared label of one control, or a neutral fallback. */
function controlLabelFor(binding: DashboardPackageBinding, slot: ManagedRequestSlot, fallback: string): string {
  const filter = binding.snapshot.filters.find((entry) => resolveRequestSlot(entry, true) === slot)
  return filter?.label ?? fallback
}

/** Freeze the palette and every human label from the accepted state. */
function captureLabels(
  binding: DashboardPackageBinding,
  market: DashboardPackageQueryResponse,
  structure: DashboardPackageQueryResponse,
  paletteId: ChartPaletteId,
  requests: { market: ManagedV2QueryRequest; structure: ManagedV2QueryRequest },
  positions: readonly { chart: PackageChartDefinition }[],
): ManagedExportLabels {
  const mode = requests.market.entity_scope.dimension_mode
  const categories = requests.market.entity_scope.category_ids
  const pages = [market, structure]
  const categoryLabel = controlLabelFor(binding, ManagedRequestSlot.CATEGORY, 'Categories')
  const audienceLabel = controlLabelFor(binding, ManagedRequestSlot.AUDIENCE, 'Audience')
  const measure = market.context.measures.selected_label
  const ratingType = market.context.measures.selected_label
    || market.context.measures.catalog.find((entry) => entry.id === requests.market.measure)?.label
    || requests.market.measure || ''
  return deepFreeze({
    palette: CHART_PALETTES[paletteId]?.name ?? paletteId,
    dimension_mode: mode,
    categories: categories.length > 0
      ? categories.map((value) => optionLabel(pages, controlIdFor(binding, ManagedRequestSlot.CATEGORY), value, categoryLabel)).join(', ')
      : categoryLabel,
    audience: requests.market.audience
      ? optionLabel(pages, controlIdFor(binding, ManagedRequestSlot.AUDIENCE), requests.market.audience, audienceLabel)
      : audienceLabel,
    measure,
    rating_type: ratingType,
    profile_year: controlLabelFor(binding, ManagedRequestSlot.PROFILE_YEAR, 'Year'),
    sections: binding.snapshot.layout.sections.map((section) => ({ id: section.id, heading: section.heading ?? null })),
    charts: positions.map(({ chart }) => ({ chart_id: chart.id, code: chart.code, title: chart.title })),
  })
}

function generationProvenance(generation: DashboardQueryGeneration): ManagedExportGenerationProvenance {
  return {
    fingerprint: generation.fingerprint,
    definition_revision: generation.definition_revision,
    published_revision: generation.published_revision,
    reset_epoch: generation.reset_epoch,
    schema_version: generation.schema_version,
    version: generation.version,
    data_contract_fingerprint: generation.data_contract_fingerprint,
  }
}

function scopeFor(request: ManagedV2QueryRequest): Set<string> {
  return new Set(request.chart_ids ?? [])
}

/**
 * Validate authority, generation and scoped request identity all-or-none.
 *
 * Authority is read from the live session seam ({@link isAuthenticatedSessionCurrent}),
 * so a session that was superseded or revoked between accepted data and export is
 * refused here even though the caller still holds the accepted responses.
 */
function validateIdentity(capture: ManagedExportCaptureInput): ManagedExportRefusal | null {
  if (!capture.actorId || !Number.isInteger(capture.sessionRevision) ||
      !isAuthenticatedSessionCurrent(capture.sessionRevision)) {
    return refuse('authority')
  }
  if (!capture.binding.snapshot || !isManagedV2(capture.binding)) return refuse('authority')

  const expected = capture.market.expected_generation
  const generationMatches = (response: DashboardPackageQueryResponse | null | undefined) =>
    !!response &&
    managedGenerationSignature(response.generation) === managedGenerationSignature(capture.generation) &&
    !!expected &&
    response.generation.published_revision === expected.published_revision &&
    response.generation.reset_epoch === expected.reset_epoch &&
    response.generation.definition_revision === expected.definition_revision &&
    response.generation.fingerprint === expected.fingerprint
  if (!capture.marketResponse || !capture.structureResponse ||
      !generationMatches(capture.marketResponse) || !generationMatches(capture.structureResponse)) {
    return refuse('generation_mismatch')
  }

  const echoed = (request: ManagedV2QueryRequest, response: DashboardPackageQueryResponse) => {
    const scope = response.entity_scope
    return !!scope &&
      scope.dimension_mode === request.entity_scope.dimension_mode &&
      sameIds(sortedIds(scope.category_ids), sortedIds(request.entity_scope.category_ids)) &&
      sameIds(sortedIds(scope.entity_ids), sortedIds(request.entity_scope.entity_ids)) &&
      audienceMatches(request, response)
  }
  // Each response must echo exactly the scope its own request asked for, and the
  // two scoped requests must describe one coherent selection.
  if (!echoed(capture.market, capture.marketResponse) || !echoed(capture.structure, capture.structureResponse) ||
      !sameSelection(capture.market, capture.structure)) {
    return refuse('scope_mismatch')
  }
  return null
}

/** The response must have been calculated for the requested audience. */
function audienceMatches(request: ManagedV2QueryRequest, response: DashboardPackageQueryResponse): boolean {
  return request.audience == null || response.charts.every((chart) => chart.scope.audience === request.audience)
}

/** Validate the requested chart set of one scope before capture. */
function validateChartSet(
  request: ManagedV2QueryRequest,
  response: DashboardPackageQueryResponse,
  declared: ReadonlySet<string>,
): ManagedExportRefusal | null {
  const requested = request.chart_ids ?? []
  const seen = new Set<string>()
  for (const chart of response.charts) {
    if (seen.has(chart.chart_id)) return refuse('duplicate', [chart.chart_id])
    if (!requested.includes(chart.chart_id) || !declared.has(chart.chart_id)) {
      return refuse('unexpected', [chart.chart_id])
    }
    seen.add(chart.chart_id)
  }
  const missing = requested.filter((chartId) => !seen.has(chartId))
  if (missing.length > 0) return refuse('missing', missing)
  if (response.output_limit_reached) {
    return refuse('output_limit', response.charts.map((chart) => chart.chart_id))
  }
  return null
}

function positionFor(
  chart: PackageChartDefinition,
  section: PackageLayoutSection,
  result: ChartResult,
): ManagedExportPosition {
  const state = classifyManagedChart(result, chart)
  return deepFreeze({
    chartId: chart.id,
    sectionId: section.id,
    label: chart.title,
    code: chart.code,
    kind: isManagedChartDrawable(state) ? 'chart' as const : 'placeholder' as const,
    state,
  })
}

/**
 * Capture one coherent export snapshot, or a typed refusal.
 *
 * Synchronous and side-effect free: it reads only the supplied accepted state
 * and returns frozen copies, so later mutation of the caller's objects (or a
 * palette change) cannot alter a snapshot already handed to an encoder.
 *
 * A whole-dashboard document requires the exact distinct declared chart set with
 * no `OUTPUT_LIMIT` anywhere. A single-chart image requires only the target's own
 * accepted result and drawability; an unrelated chart's limit does not block it.
 */
export function captureManagedExportSnapshot(
  capture: ManagedExportCaptureInput,
  target: ManagedExportCaptureTarget,
): ManagedExportCaptureResult {
  const identityFailure = validateIdentity(capture)
  if (identityFailure) return identityFailure
  const marketResponse = capture.marketResponse
  const structureResponse = capture.structureResponse
  if (!marketResponse || !structureResponse) return refuse('generation_mismatch')

  const positions = declaredPositions(capture.binding)
  if (positions.length === 0) return refuse('missing')
  if (target.kind === 'png' && !positions.some((entry) => entry.chart.id === target.chartId)) {
    return refuse('unknown_target', [target.chartId])
  }
  const included = target.kind === 'png'
    ? positions.filter((entry) => entry.chart.id === target.chartId)
    : positions

  const declared = new Set(positions.map((entry) => entry.chart.id))
  for (const [request, response] of [
    [capture.market, marketResponse],
    [capture.structure, structureResponse],
  ] as const) {
    const failure = validateChartSet(request, response, declared)
    if (failure) return failure
  }

  // Every included position must have exactly one accepted result among the two
  // scoped responses before anything else is frozen.
  const marketScope = scopeFor(capture.market)
  const structureScope = scopeFor(capture.structure)
  const resultById = new Map<string, ChartResult>()
  for (const { chart } of included) {
    const source = scopeResponseFor(chart.id, marketScope, structureScope, marketResponse, structureResponse)
    const matches = source.charts.filter((entry) => entry.chart_id === chart.id)
    if (matches.length === 0) return refuse('missing', [chart.id])
    if (matches.length > 1) return refuse('duplicate', [chart.id])
    resultById.set(chart.id, matches[0])
  }

  // A whole document cannot lose a declared position to the display limit; a PNG
  // only cares about the limit on its own chart or the scope that carries it.
  const limited = [...resultById.entries()].filter(([, result]) => result.status === 'output_limit')
  if (target.kind === 'pdf' && limited.length > 0) {
    return refuse('output_limit', limited.map(([chartId]) => chartId))
  }

  if (target.kind === 'png') {
    const targetResult = resultById.get(target.chartId)
    const targetChart = positions.find((entry) => entry.chart.id === target.chartId)?.chart
    if (!targetResult || !targetChart) return refuse('unknown_target', [target.chartId])
    const state = classifyManagedChart(targetResult, targetChart)
    if (!isManagedChartDrawable(state)) {
      return refuse(state.kind === 'output_limit' ? 'output_limit' : 'not_drawable', [target.chartId])
    }
  }

  // The structure year is server-resolved evidence from the accepted scope, never
  // derived from the selected control. A market-only PNG does not require it.
  const structureYears = new Set(
    structureResponse.charts
      .map((chart) => chart.scope.profile_year)
      .filter((year): year is number => typeof year === 'number' && Number.isInteger(year)),
  )
  const resolvedYear = structureYears.size === 1 ? [...structureYears][0] : null
  const needsYear = target.kind === 'pdf' || structureScope.has(target.chartId)
  if (needsYear && resolvedYear === null) {
    return refuse('year_unresolved', target.kind === 'png' ? [target.chartId] : [])
  }

  const paletteId = resolveManagedChartPalette(capture.paletteId)
  const frozenPositions = included.map(({ chart, section }) =>
    positionFor(chart, section, resultById.get(chart.id) as ChartResult))
  const results: Record<string, ChartResult> = {}
  for (const position of included) {
    results[position.chart.id] = deepFreeze(resultById.get(position.chart.id) as ChartResult)
  }

  const metadata: ManagedExportSnapshotV1['metadata'] = {
    version: MANAGED_EXPORT_SNAPSHOT_VERSION,
    dimension_mode: capture.market.entity_scope.dimension_mode,
    category_ids: [...capture.market.entity_scope.category_ids],
    date_from: capture.market.date_interval?.start ?? null,
    date_to: capture.market.date_interval?.end ?? null,
    audience_id: capture.market.audience ?? null,
    rating_type: capture.market.measure ?? null,
    entity_ids: [...capture.market.entity_scope.entity_ids],
    structure_year: needsYear ? resolvedYear : null,
    palette_id: paletteId,
    labels: captureLabels(capture.binding, marketResponse, structureResponse, paletteId, {
      market: capture.market, structure: capture.structure,
    }, included),
    generation: generationProvenance(capture.generation),
    ...(target.kind === 'png' ? { chart_id: target.chartId } : {}),
  }
  const frozenMetadata = deepFreeze(metadata)

  const snapshot: ManagedExportSnapshotV1 = Object.freeze({
    metadata: frozenMetadata,
    serialized: JSON.stringify(frozenMetadata),
    figureInput: Object.freeze({ paletteId, dimensionMode: capture.market.entity_scope.dimension_mode }),
    queryIdentity: Object.freeze({
      actor_id: capture.actorId,
      session_revision: capture.sessionRevision,
      dashboard_id: capture.dashboardId,
      generation: managedGenerationSignature(capture.generation),
      market: managedDashboardContextSignature(capture.market),
      structure: managedDashboardContextSignature(capture.structure),
    }),
    positions: Object.freeze(frozenPositions),
    results: deepFreeze(results),
  })
  return Object.freeze({ ok: true as const, snapshot })
}
