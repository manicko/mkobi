/**
 * Behaviour contract for the V2 dashboard PDF action (task 011, plan 26 §DV2-4C).
 *
 * The action is a thin layer over 005's callable `exportManagedDashboardPdf`:
 * the header only mounts a button. This suite therefore proves the hook, the
 * page-plan adapter and the shared production command set against injected
 * ports:
 *
 * - a coherent all-eleven capture hands 005 exactly the declared positions at
 *   the encoder's own viewport,
 * - an incomplete, limited or missing envelope is refused before 005 runs and
 *   never downloads,
 * - a stale completion after unmount is a typed refusal without a download,
 * - the PNG/PDF mutual exclusion is 005's single reservation, surfaced in both
 *   directions and never re-implemented,
 * - the artifact URL is released exactly once on success, refusal and unmount,
 * - the dashboard and chart actions share one command set, so one reservation
 *   governs both.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import type { DashboardPackageBinding, PackageChartDefinition } from '../../../../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
} from '../../../../shared/types/managedDashboard.types'
import type { ManagedV2QueryRequest } from '../../api/managedDashboardApi'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
} from '../../../../shared/auth/tokenStore'
import type { ManagedChartPresentationState } from '../charts/managedChartConversion'
import {
  MANAGED_EXPORT_LIMITS,
  createManagedExportCommands,
  type ManagedExportArtifactResult,
  type ManagedExportCaptureInput,
  type ManagedExportCommandResult,
  type ManagedExportCommands,
  type ManagedExportControlInput,
  type ManagedExportJobRefusal,
  type ManagedExportPorts,
  type ManagedExportSnapshotV1,
} from '../../model/managedDashboardExport'
import { MANAGED_EXPORT_SNAPSHOT_VERSION, type ManagedExportPosition } from '../../model/managedDashboardExportSnapshot'
import type { ManagedPdfPlanResult } from '../../model/managedDashboardPdfPlan'
import { MANAGED_V2_FIGURE_TYPE, convertManagedV2Figure } from '../charts/managedChartV2Figure'
import { MANAGED_PDF_TYPE } from '../../model/managedDashboardPdfPlan'
import { MANAGED_PDF_VIEWPORT } from './managedDashboardPdf'
import {
  MANAGED_CSS_PX_TO_PT,
  MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX,
  MANAGED_DASHBOARD_PDF_FIGURE_TYPE,
  MANAGED_DASHBOARD_PDF_VIEWPORT,
  managedDashboardPdfGeometry,
  planManagedDashboardPdf,
} from './managedDashboardPdfPlan'
import { MANAGED_PDF_FIGURE_TYPE } from '../charts/managedChartFigureType'
import { MANAGED_CHART_PNG_VIEWPORT, createManagedChartPngCommands } from './useManagedChartPngAction'
import {
  MANAGED_DASHBOARD_PDF_ACTION_LABEL,
  managedDashboardPdfBlock,
  useManagedDashboardPdfAction,
  type ManagedDashboardPdfActionPorts,
} from './useManagedDashboardPdfAction'

// ---------------------------------------------------------------------------
// Fixtures: the frozen rows [1,2] [3] [4] [5,6] [7,8] [9] [10] [11].
// ---------------------------------------------------------------------------

const ROW_CHART_COUNTS = [2, 1, 1, 2, 2, 1, 1, 1] as const

const HEADINGS = ['01 · Рынок и динамика', '02 · Хронометражи'] as const

const TITLES = [
  'Динамика объемов', 'Динамика доли', 'YTD объемы', 'Недельная динамика',
  'Хронометражи', 'Тип ролика', 'Распространение', 'Прайм-тайм',
  'Позиция в рекламном блоке', 'Распределение по телеканалам', 'Недельные веса YTD vs YA',
] as const

function chartAt(index: number): PackageChartDefinition {
  return {
    id: `chart-${index + 1}`,
    code: `G${String(index + 1).padStart(2, '0')}`,
    title: TITLES[index],
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
  }
}

/** The trusted binding: eleven charts over the eight declared rows. */
function bindingOf(): DashboardPackageBinding {
  const charts: PackageChartDefinition[] = []
  const sections: DashboardPackageBinding['snapshot']['layout']['sections'] = []
  let next = 0
  ROW_CHART_COUNTS.forEach((count, row) => {
    const rowCharts = Array.from({ length: count }, () => chartAt(next++))
    charts.push(...rowCharts)
    sections.push({
      id: `row-${row + 1}`,
      chart_ids: rowCharts.map((entry) => entry.id),
      filter_ids: [],
      ...(row === 0 ? { heading: HEADINGS[0] } : row === 3 ? { heading: HEADINGS[1] } : {}),
    })
  })
  return {
    package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
    processor_version: 2, fingerprint: 'fp', data_contract_fingerprint: 'contract',
    definition_revision: 1, runtime_ids: {},
    snapshot: {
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
        measures: [{ id: 'RtgPerSum', label: 'Rtg', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
      },
      charts,
      filters: [],
      layout: { top_filter_ids: [], sections, stack_on_narrow_screens: true },
    },
  }
}

const BINDING = bindingOf()

/** The eleven declared positions, in declared order, as 004 freezes them. */
function positionsOf(): ManagedExportPosition[] {
  const byId = new Map(BINDING.snapshot.charts.map((entry) => [entry.id, entry] as const))
  return BINDING.snapshot.layout.sections.flatMap((section) =>
    section.chart_ids.map((chartId) => {
      const source = byId.get(chartId) as PackageChartDefinition
      return {
        chartId, sectionId: section.id, label: source.title, code: source.code,
        kind: 'chart' as const, state: { kind: 'ready' } as const,
      }
    }),
  )
}

function resultOf(chartId: string): ChartResult {
  return {
    chart_id: chartId,
    status: 'complete',
    scope: {
      audience: 'Взрослые 18+', category: null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: 2026,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд А' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 1, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
}

/**
 * One coherent all-eleven snapshot.
 *
 * `drop` removes a declared position (an incomplete envelope); `nonDrawable`
 * replaces a position with a labelled status card; `limited` marks one as over
 * its display limit.
 */
function snapshotOf(
  options: { drop?: readonly string[]; nonDrawable?: readonly string[]; limited?: readonly string[] } = {},
): ManagedExportSnapshotV1 {
  const dropped = new Set(options.drop ?? [])
  const nonDrawable = new Set(options.nonDrawable ?? [])
  const limited = new Set(options.limited ?? [])
  const positions: ManagedExportPosition[] = []
  const results: Record<string, ChartResult> = {}
  for (const position of positionsOf()) {
    if (dropped.has(position.chartId)) continue
    const result = resultOf(position.chartId)
    if (limited.has(position.chartId)) {
      results[position.chartId] = { ...result, status: 'output_limit' }
      positions.push({ ...position, kind: 'placeholder', state: { kind: 'output_limit', trueRowCount: 1 } })
      continue
    }
    if (nonDrawable.has(position.chartId)) {
      const state: ManagedChartPresentationState = { kind: 'empty' }
      results[position.chartId] = { ...result, status: 'empty', groups: [], rows: [], true_row_count: 0, returned_row_count: 0 }
      positions.push({ ...position, kind: 'placeholder', state })
      continue
    }
    results[position.chartId] = result
    positions.push(position)
  }
  return {
    metadata: {
      version: MANAGED_EXPORT_SNAPSHOT_VERSION, dimension_mode: 'brand', category_ids: [], date_from: '2026-01-01', date_to: '2026-01-31',
      audience_id: 'Взрослые 18+', rating_type: 'RtgPerSum', entity_ids: [], structure_year: 2026, palette_id: 'D',
      labels: {
        palette: 'Палитра D', dimension_mode: 'brand', categories: 'Категории', audience: 'Аудитория',
        measure: 'Рейтинг', rating_type: 'Рейтинг', profile_year: 'Год',
        sections: BINDING.snapshot.layout.sections.map((section) => ({ id: section.id, heading: section.heading ?? null })),
        charts: positions.map((position) => ({ chart_id: position.chartId, code: position.code, title: position.label })),
      },
      generation: {
        fingerprint: 'fp', definition_revision: 1, published_revision: 1, reset_epoch: 0,
        schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract',
      },
    },
    serialized: '{"version":1,"label":"Рынок и динамика"}',
    figureInput: { paletteId: 'D', dimensionMode: 'brand' },
    queryIdentity: { actor_id: 'a', session_revision: 0, dashboard_id: 'd', generation: 'g', market: 'm', structure: 's' },
    positions,
    results,
  }
}

const SERIALIZED = snapshotOf().serialized

// ---------------------------------------------------------------------------
// Injected command + browser ports
// ---------------------------------------------------------------------------

const ARTIFACT: ManagedExportArtifactResult = {
  ok: true,
  artifact: {
    blob: new Blob([new Uint8Array([1, 2, 3])], { type: 'application/pdf' }),
    mimeType: 'application/pdf',
    filename: 'mkobi-theiss.pdf',
    url: 'blob:mkobi/pdf-artifact',
    snapshot: { serialized: SERIALIZED } as ManagedExportArtifactResult['artifact']['snapshot'],
  },
}

function artifact(): ManagedExportArtifactResult {
  return ARTIFACT
}

/** 005's own refusal; the hook must never rewrite its message. */
function refusal(reason: ManagedExportJobRefusal['reason'], message?: string): ManagedExportJobRefusal {
  return {
    ok: false,
    reason,
    chartIds: [],
    message: message ?? (reason === 'busy'
      ? 'Another export is already being prepared. Wait for it to finish and try again.'
      : `Refused: ${reason}`),
  }
}

const CAPTURE_GENERATION = {
  dashboard_id: 'dash-1',
  package_key: 'theiss',
  schema_version: 1,
  version: '2.0.0',
  definition_revision: 1,
  data_contract_fingerprint: 'contract',
  fingerprint: 'fp',
  published_revision: 1,
  reset_epoch: 0,
}

interface CaptureFaults {
  missingChartId?: string
  duplicateChartId?: string
  limitedChartId?: string
}

function coherentCaptureInput(faults: CaptureFaults = {}): ManagedExportCaptureInput {
  const chartIds = BINDING.snapshot.charts.map((chart) => chart.id)
  const marketIds = chartIds.slice(0, 6)
  const structureIds = chartIds.slice(6)
  const expected = {
    published_revision: 1,
    reset_epoch: 0,
    definition_revision: 1,
    fingerprint: 'fp',
  }
  const entityScope = { dimension_mode: 'brand' as const, category_ids: [], entity_ids: [] }
  const base = {
    measure: 'RtgPerSum',
    audience: 'Взрослые 18+',
    date_interval: { start: '2026-01-01', end: '2026-01-31' },
    entity_scope: entityScope,
    options: [],
    expected_generation: expected,
  }
  const marketRequest: ManagedV2QueryRequest = { ...base, chart_ids: marketIds }
  const structureRequest: ManagedV2QueryRequest = {
    ...base, chart_ids: structureIds, all_profile_years: true,
  }
  const chartsFor = (ids: readonly string[]): ChartResult[] =>
    ids.flatMap((id) => {
      if (faults.missingChartId === id) return []
      const result = resultOf(id)
      const entry = faults.limitedChartId === id
        ? { ...result, status: 'output_limit' as const, unavailable_reason: 'output_limit' as const, true_row_count: 2, returned_row_count: 0, rows: [] }
        : result
      const duplicate = faults.duplicateChartId === id
      return duplicate ? [entry, { ...entry }] : [entry]
    })
  const responseFor = (charts: ChartResult[]): DashboardPackageQueryResponse => ({
    generation: CAPTURE_GENERATION,
    context: {
      measures: {
        selected: 'RtgPerSum', selected_label: 'Rtg', family: 'ordinary', standardized: false, catalog: [],
      },
      controls: [],
      business_timezone: 'Europe/Podgorica',
      reference_date: '2026-01-31',
    },
    charts,
    options: [],
    coverage: {
      coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31',
      observed_date_count: 31, observed_gaps: false,
    },
    total_returned_rows: charts.reduce((sum, chart) => sum + chart.returned_row_count, 0),
    output_limit_reached: false,
    entity_scope: entityScope,
  })
  return {
    actorId: 'a',
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    dashboardId: 'dash-1',
    binding: BINDING,
    generation: CAPTURE_GENERATION,
    market: marketRequest,
    structure: structureRequest,
    marketResponse: responseFor(chartsFor(marketIds)),
    structureResponse: responseFor(chartsFor(structureIds)),
    paletteId: 'D',
  }
}

function captureInput(): ManagedExportCaptureInput {
  return coherentCaptureInput()
}

beforeEach(() => {
  beginAuthenticatedSession()
})

interface CommandHarness {
  commands: ManagedExportCommands
  exportManagedDashboardPdf: ReturnType<typeof vi.fn>
  exportManagedChartPng: ReturnType<typeof vi.fn>
  capture: ReturnType<typeof vi.fn>
  releaseArtifactUrl: ReturnType<typeof vi.fn>
  isBusy: ReturnType<typeof vi.fn>
}

/**
 * A command surface whose `capture` returns the supplied snapshot.
 *
 * `capture` overrides let one test simulate 004 refusing the envelope.
 */
function commandHarness(
  outcome: () => Promise<ManagedExportCommandResult>,
  capture: () => ReturnType<ManagedExportCommands['capture']> = () => ({ ok: true, snapshot: snapshotOf() }),
): CommandHarness {
  const exportManagedDashboardPdf = vi.fn((input: ManagedExportControlInput) => { void input; return outcome() })
  const exportManagedChartPng = vi.fn(() => Promise.resolve(artifact() as ManagedExportCommandResult))
  const captured = vi.fn((input: ManagedExportCaptureInput, target: { kind: 'pdf' } | { kind: 'png'; chartId: string }) => {
    void input
    void target
    return capture()
  })
  const releaseArtifactUrl = vi.fn((url: string) => url)
  const isBusy = vi.fn(() => false)
  return {
    commands: {
      exportManagedDashboardPdf, exportManagedChartPng, capture: captured, isBusy, releaseArtifactUrl,
    },
    exportManagedDashboardPdf,
    exportManagedChartPng,
    capture: captured,
    releaseArtifactUrl,
    isBusy,
  }
}

interface AnchorStub {
  href: string
  download: string
  click: ReturnType<typeof vi.fn>
  remove: ReturnType<typeof vi.fn>
}

interface PortsHarness {
  ports: ManagedDashboardPdfActionPorts
  downloads: { url: string; filename: string }[]
  releaseUrl: ReturnType<typeof vi.fn>
  anchor: AnchorStub
  appendChild: ReturnType<typeof vi.fn>
}

function portsHarness(options: { createObjectURL?: () => string } = {}): PortsHarness {
  const downloads: { url: string; filename: string }[] = []
  const releaseUrl = vi.fn((url: string) => url)
  const anchor: AnchorStub = {
    href: '',
    download: '',
    click: vi.fn(function (this: AnchorStub) {
      downloads.push({ url: this.href, filename: this.download })
    }),
    remove: vi.fn(),
  }
  const appendChild = vi.fn()
  return {
    ports: {
      createObjectURL: vi.fn(options.createObjectURL ?? ((): string => 'blob:mkobi/object-url')),
      revokeObjectURL: releaseUrl,
      document: {
        createElement: () => anchor as unknown as HTMLAnchorElement,
        body: { appendChild },
      },
    },
    downloads,
    releaseUrl,
    anchor,
    appendChild,
  }
}

function renderAction(input: {
  binding?: DashboardPackageBinding | null
  capture?: ManagedExportCaptureInput | null
  commands: CommandHarness
  ports?: PortsHarness
  planFor?: (binding: DashboardPackageBinding, snapshot: ManagedExportSnapshotV1) => ManagedPdfPlanResult
}) {
  const ports = input.ports ?? portsHarness()
  const binding = input.binding === undefined ? BINDING : input.binding
  const capture = input.capture === undefined ? captureInput() : input.capture
  const hook = renderHook(() => useManagedDashboardPdfAction({
    binding,
    capture,
    commands: input.commands.commands,
    ports: ports.ports,
    ...(input.planFor ? { planFor: input.planFor } : {}),
  }))
  return { ...hook, ports }
}


function commandInput(commands: CommandHarness, index = 0): ManagedExportControlInput {
  return commands.exportManagedDashboardPdf.mock.calls[index][0] as ManagedExportControlInput
}

// ---------------------------------------------------------------------------
// 005 fakes: the real reservation, no writers
// ---------------------------------------------------------------------------

/** A fake PDF blob with the required signature, so 005's byte check passes. */
function pdfBlob(): Blob {
  return new Blob(['%PDF-1.7\n'], { type: 'application/pdf' })
}

const RENDERED_PNG =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

/** A real 005 command set over ports that never touch Plotly or pdfmake. */
function instrumentedPorts(overrides: Partial<ManagedExportPorts> = {}): ManagedExportPorts {
  return {
    capture: () => ({ ok: true, snapshot: snapshotOf() }),
    render: () => Promise.resolve(RENDERED_PNG),
    encode: () => Promise.resolve(pdfBlob()),
    authority: () => ({ revision: 0, revoked: false }),
    now: () => 0,
    setTimeout: () => 0,
    clearTimeout: () => undefined,
    createArtifactUrl: () => 'blob:shared/reservation',
    revokeArtifactUrl: () => undefined,
    ...overrides,
  }
}

// ---------------------------------------------------------------------------

describe('managed dashboard PDF — viewport unification with the encoder', () => {
  it('renders every PDF figure at the exact logical size the encoder assumes', () => {
    // Single imported constant, never a literal: a divergence here would let the
    // encoder's 9pt label check disagree with the image it measures.
    expect(MANAGED_DASHBOARD_PDF_VIEWPORT).toBe(MANAGED_PDF_VIEWPORT)
    expect(MANAGED_DASHBOARD_PDF_VIEWPORT).toEqual({ width: 1600, height: 650 })
  })

  it('keeps the dashboard viewport within 005\'s per-image and per-job pixel limits', () => {
    const perImage = MANAGED_DASHBOARD_PDF_VIEWPORT.width * MANAGED_DASHBOARD_PDF_VIEWPORT.height *
      MANAGED_EXPORT_LIMITS.imageScale ** 2
    expect(perImage).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerImage)
    // All eleven images must fit the per-job decoded-pixel cap.
    expect(perImage * 11).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // The dashboard figure and a card PNG are deliberately different sizes.
    expect(MANAGED_DASHBOARD_PDF_VIEWPORT).not.toEqual(MANAGED_CHART_PNG_VIEWPORT)
  })
})

describe('managed dashboard PDF — page plan', () => {
  it('feeds 009 the smallest text size the PDF figures actually draw', () => {
    // Build the real PDF figure for every declared position and read the smallest
    // text size out of the produced layout. That number must be the PDF profile's
    // smallest size and exactly what the planner is told — never the screen size.
    const frozen = snapshotOf()
    const sizes = frozen.positions.map((position) => {
      const definition = BINDING.snapshot.charts.find((chart) => chart.id === position.chartId) as PackageChartDefinition
      const figure = convertManagedV2Figure(
        definition, frozen.results[position.chartId], frozen.figureInput, MANAGED_DASHBOARD_PDF_FIGURE_TYPE,
      )
      return smallestTextSize(figure.layout)
    })
    expect(sizes).toHaveLength(11)
    // A PDF figure carries only the PDF profile's two sizes.
    expect(sizes.every((size) =>
      size === MANAGED_DASHBOARD_PDF_FIGURE_TYPE.labelPx || size === MANAGED_DASHBOARD_PDF_FIGURE_TYPE.axisPx)).toBe(true)
    const smallest = Math.min(...sizes)
    expect(smallest).toBe(MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX)
    // The screen profile the live chart and the PNG draw is a different size.
    expect(smallest).not.toBe(Math.min(MANAGED_V2_FIGURE_TYPE.labelPx, MANAGED_V2_FIGURE_TYPE.axisPx))

    const geometry = managedDashboardPdfGeometry(frozen)
    expect(Object.keys(geometry)).toHaveLength(11)
    for (const entry of Object.values(geometry)) {
      expect(entry.width).toBe(MANAGED_DASHBOARD_PDF_VIEWPORT.width)
      expect(entry.height).toBe(MANAGED_DASHBOARD_PDF_VIEWPORT.height)
      // 009 is told exactly the measured pixels, in points, plus the profile.
      expect((entry.labelPt ?? 0) / MANAGED_CSS_PX_TO_PT).toBe(smallest)
      expect(entry.typography).toBe(MANAGED_DASHBOARD_PDF_FIGURE_TYPE)
    }
  })

  it('keeps the determined label size single-sourced from the PDF profile', () => {
    expect(MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX).toBe(
      Math.min(MANAGED_DASHBOARD_PDF_FIGURE_TYPE.axisPx, MANAGED_DASHBOARD_PDF_FIGURE_TYPE.labelPx),
    )
    expect(MANAGED_DASHBOARD_PDF_FIGURE_TYPE).toBe(MANAGED_PDF_FIGURE_TYPE)
    expect(MANAGED_CSS_PX_TO_PT).toBe(0.75)
    expect(MANAGED_DASHBOARD_PDF_VIEWPORT).toBe(MANAGED_PDF_VIEWPORT)
  })

  it('plans the default coherent all-eleven snapshot at its real placement', () => {
    const plan = planManagedDashboardPdf(BINDING, snapshotOf())
    expect(plan.ok).toBe(true)
    if (!plan.ok) return
    // 5 pages at best (two charts per page) and never past 009's 24-page cap.
    expect(plan.pageCount).toBeGreaterThanOrEqual(5)
    expect(plan.pageCount).toBeLessThanOrEqual(24)
    const placed = new Map<string, number>()
    for (const page of plan.pages) {
      for (const block of page.blocks) {
        if (block.kind !== 'chart') continue
        placed.set(block.position.chartId, block.image.scaledLabelPt)
        expect(block.image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
      }
    }
    expect(placed.size).toBe(11)
    // Each chart occupies its own page at this fixture's real placement, so the
    // exact count is asserted rather than a range: 11 is inside 009's 24 cap.
    expect(plan.pages.length).toBe(11)
    expect(plan.pages.every((page) => page.blocks.filter((block) => block.kind === 'chart').length === 1)).toBe(true)
    // Every placed label is the same deterministic 9.10 pt.
    for (const scaled of placed.values()) expect(scaled).toBeCloseTo(9.1047, 3)
  })
})

/**
 * The smallest text size found anywhere in a figure layout.
 *
 * Only font holders are inspected (`font`, `textfont`, `tickfont` and their
 * nested `size`), never `marker.size` or `linewidth.width`, which are not text.
 */
function smallestTextSize(layout: unknown): number {
  let smallest = Number.POSITIVE_INFINITY
  const visit = (node: unknown): void => {
    if (Array.isArray(node)) { for (const entry of node) visit(entry); return }
    if (node === null || typeof node !== 'object') return
    for (const [key, value] of Object.entries(node as Record<string, unknown>)) {
      if (/^(font|textfont|tickfont|insidetextfont|outsidetextfont|titlefont)$/.test(key) &&
        typeof value === 'object' && value !== null && typeof (value as { size?: unknown }).size === 'number') {
        smallest = Math.min(smallest, (value as { size: number }).size)
      }
      visit(value)
    }
  }
  visit(layout)
  return smallest
}

describe('managed dashboard PDF — admission', () => {
  it('offers the action for one coherent all-eleven capture, on the real planner', () => {
    // No `planFor` double: the default production path must admit, and the
    // cheap render-time inspection must not freeze or plan.
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderAction({ commands })
    expect(hook.current.blocked).toBeNull()
    expect(hook.current.available).toBe(true)
    expect(commands.capture).not.toHaveBeenCalled()
    expect(commands.exportManagedDashboardPdf).not.toHaveBeenCalled()
  })

  it('refuses an incomplete set before the command, even when every remaining position is drawable', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook, ports } = renderAction({
      commands, capture: coherentCaptureInput({ missingChartId: 'chart-7' }),
    })
    expect(hook.current.available).toBe(false)
    expect(hook.current.blocked).toMatchObject({ reason: 'incomplete', chartIds: ['chart-7'] })
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.capture).not.toHaveBeenCalled()
    expect(commands.exportManagedDashboardPdf).not.toHaveBeenCalled()
    expect(ports.downloads).toHaveLength(0)
  })

  it('refuses a duplicate position', () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderAction({
      commands, capture: coherentCaptureInput({ duplicateChartId: 'chart-7' }),
    })
    expect(hook.current.available).toBe(false)
    expect(hook.current.blocked).toMatchObject({ reason: 'duplicate', chartIds: ['chart-7'] })
  })

  it('refuses a limited envelope, naming the chart that is over its display limit', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook, ports } = renderAction({
      commands, capture: coherentCaptureInput({ limitedChartId: 'chart-9' }),
    })
    expect(hook.current.available).toBe(false)
    expect(hook.current.blocked).toEqual(expect.objectContaining({ reason: 'output_limit', chartIds: ['chart-9'] }))
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.exportManagedDashboardPdf).not.toHaveBeenCalled()
    expect(ports.downloads).toHaveLength(0)
  })

  it('reports the declared-empty layout block from the cheap inspection', () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const emptyBinding = {
      ...BINDING,
      snapshot: { ...BINDING.snapshot, charts: [] },
    }
    const { result: hook } = renderAction({ commands, binding: emptyBinding })
    expect(hook.current.available).toBe(false)
    expect(hook.current.blocked?.reason).toBe('layout')
  })

  it('surfaces 004\'s own projection refusal on press instead of starting a command', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()), () => ({ ok: false as const, reason: 'output_limit' as const, chartIds: [], message: 'Over its display limit.' }))
    const { result: hook } = renderAction({ commands })
    expect(hook.current.available).toBe(true)
    expect(hook.current.blocked).toBeNull()
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.capture).toHaveBeenCalledTimes(1)
    expect(hook.current.blocked?.reason).toBe('output_limit')
    expect(hook.current.available).toBe(false)
    expect(commands.exportManagedDashboardPdf).not.toHaveBeenCalled()
  })

  it('offers no action at all without a binding or an accepted capture', () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    expect(renderAction({ commands, capture: null }).result.current.available).toBe(false)
    expect(renderAction({ commands, binding: null }).result.current.available).toBe(false)
    expect(renderAction({ commands, capture: null }).result.current.blocked).toBeNull()
  })

  it('accepts the checker as a pure callable for headless callers', () => {
    expect(managedDashboardPdfBlock(BINDING, snapshotOf())).toBeNull()
    expect(managedDashboardPdfBlock(BINDING, snapshotOf({ drop: ['chart-1'] }))?.reason).toBe('incomplete')
  })

  it('never freezes or plans during render or on capture identity change', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const plan = vi.fn(planManagedDashboardPdf)
    const ports = portsHarness()
    const { result, rerender } = renderHook(
      ({ capture }: { capture: ManagedExportCaptureInput }) => useManagedDashboardPdfAction({
        binding: BINDING, capture, commands: commands.commands, ports: ports.ports, planFor: plan,
      }),
      { initialProps: { capture: captureInput() } },
    )
    expect(commands.capture).not.toHaveBeenCalled()
    expect(plan).not.toHaveBeenCalled()
    expect(result.current.available).toBe(true)
    rerender({ capture: captureInput() })
    expect(commands.capture).not.toHaveBeenCalled()
    expect(plan).not.toHaveBeenCalled()
    await act(async () => { await result.current.exportPdf() })
    expect(commands.capture).toHaveBeenCalledTimes(1)
    expect(plan).toHaveBeenCalledTimes(1)
    expect(commands.exportManagedDashboardPdf).toHaveBeenCalledTimes(1)
  })

  it('never reports a readability block for the default coherent snapshot', async () => {
    // The default path must succeed: no readability block, one command, one download.
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook, ports } = renderAction({ commands })
    expect(hook.current.blocked).toBeNull()
    expect(hook.current.available).toBe(true)
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.exportManagedDashboardPdf).toHaveBeenCalledTimes(1)
    expect(hook.current.refusal).toBeNull()
    expect(ports.downloads).toHaveLength(1)
  })

  it('computes a readability refusal on press, shows it as blocked and issues no command', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const plan = vi.fn(() => ({
      ok: false as const, reason: 'chart_label_floor' as const, chartCodes: ['G01'], message: 'A chart is too small.',
    }))
    const { result: hook, ports } = renderAction({ commands, planFor: plan })
    expect(hook.current.available).toBe(true)
    expect(hook.current.blocked).toBeNull()
    expect(plan).not.toHaveBeenCalled()
    await act(async () => { await hook.current.exportPdf() })
    expect(plan).toHaveBeenCalledTimes(1)
    expect(hook.current.available).toBe(false)
    expect(hook.current.blocked?.reason).toBe('readability')
    expect(commands.exportManagedDashboardPdf).not.toHaveBeenCalled()
    expect(ports.downloads).toHaveLength(0)
  })
})

describe('managed dashboard PDF — one command per press', () => {
  it('issues exactly one PDF command with the planned page count and the unified viewport', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderAction({ commands })
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.exportManagedDashboardPdf).toHaveBeenCalledTimes(1)
    const input = commandInput(commands)
    expect(input.viewport).toEqual({ width: 1600, height: 650 })
    expect(input.chartId).toBeUndefined()
    expect(input.filename).toBeUndefined()
    expect(input.signal).toBeInstanceOf(AbortSignal)
    // The real planner's page count is handed to 005 as its budget.
    expect(input.budget?.pageCount).toBe(11)
  })

  it('does not issue a second command while one is pending', async () => {
    let settle!: (value: ManagedExportCommandResult) => void
    const commands = commandHarness(() => new Promise<ManagedExportCommandResult>((resolve) => { settle = resolve }))
    const { result: hook } = renderAction({ commands })
    let first!: Promise<void>
    act(() => { first = hook.current.exportPdf() })
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.exportManagedDashboardPdf).toHaveBeenCalledTimes(1)
    await act(async () => { settle(artifact()); await first })
  })

  it('surfaces 005\'s busy refusal above the press instead of re-implementing it', async () => {
    const commands = commandHarness(() => Promise.resolve(refusal('busy')))
    const { result: hook, ports } = renderAction({ commands })
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.exportManagedDashboardPdf).toHaveBeenCalledTimes(1)
    expect(hook.current.refusal).toMatchObject({ ok: false, reason: 'busy' })
    expect(hook.current.message).toContain('already being prepared')
    expect(ports.downloads).toHaveLength(0)
    expect(commands.releaseArtifactUrl).not.toHaveBeenCalled()
  })
})

describe('managed dashboard PDF — download and URL lifetime', () => {
  it('downloads the released PDF and releases both URLs exactly once', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook, ports } = renderAction({ commands })
    await act(async () => { await hook.current.exportPdf() })

    expect(ports.downloads).toEqual([{ url: 'blob:mkobi/object-url', filename: 'mkobi-theiss.pdf' }])
    expect(commands.releaseArtifactUrl).toHaveBeenCalledTimes(1)
    expect(commands.releaseArtifactUrl).toHaveBeenCalledWith('blob:mkobi/pdf-artifact')
    expect(ports.releaseUrl).toHaveBeenCalledTimes(1)
    expect(ports.releaseUrl).toHaveBeenCalledWith('blob:mkobi/object-url')
    expect(ports.anchor.remove).toHaveBeenCalledTimes(1)
    expect(hook.current.refusal).toBeNull()
  })

  it('surfaces a stale refusal, skips the download and releases nothing', async () => {
    const commands = commandHarness(() => Promise.resolve(refusal('generation_mismatch')))
    const { result: hook, ports } = renderAction({ commands })
    await act(async () => { await hook.current.exportPdf() })
    expect(hook.current.refusal).toMatchObject({ ok: false, reason: 'generation_mismatch' })
    expect(hook.current.message).toBeTruthy()
    expect(ports.downloads).toHaveLength(0)
    expect(ports.ports.createObjectURL).not.toHaveBeenCalled()
    expect(commands.releaseArtifactUrl).not.toHaveBeenCalled()
  })

  it('releases both URLs when the download click throws', async () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const ports = portsHarness()
    ports.anchor.click.mockImplementation(() => { throw new Error('download blocked') })
    const { result: hook } = renderAction({ commands, ports })
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.releaseArtifactUrl).toHaveBeenCalledTimes(1)
    expect(ports.releaseUrl).toHaveBeenCalledTimes(1)
    expect(ports.anchor.remove).toHaveBeenCalledTimes(1)
    expect(hook.current.refusal).toMatchObject({ ok: false, reason: 'internal' })
  })

  it('aborts on unmount, never downloads the stale completion, and releases its URL once', async () => {
    let settle!: (value: ManagedExportCommandResult) => void
    const commands = commandHarness(() => new Promise<ManagedExportCommandResult>((resolve) => { settle = resolve }))
    const { result: hook, unmount, ports } = renderAction({ commands })
    let pending!: Promise<void>
    act(() => { pending = hook.current.exportPdf() })
    const signal = commandInput(commands).signal
    expect(signal.aborted).toBe(false)
    unmount()
    expect(signal.aborted).toBe(true)

    await act(async () => { settle(artifact()); await pending })
    expect(ports.downloads).toHaveLength(0)
    expect(ports.ports.createObjectURL).not.toHaveBeenCalled()
    expect(commands.releaseArtifactUrl).toHaveBeenCalledTimes(1)
    expect(commands.releaseArtifactUrl).toHaveBeenCalledWith('blob:mkobi/pdf-artifact')
    expect(ports.releaseUrl).not.toHaveBeenCalled()
  })

  it('makes no analytical request: the action only calls the injected command', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const commands = commandHarness(() => Promise.resolve(artifact()))
    const { result: hook } = renderAction({ commands })
    await act(async () => { await hook.current.exportPdf() })
    expect(commands.exportManagedDashboardPdf).toHaveBeenCalledTimes(1)
    expect(fetchSpy).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
  })
})

describe('managed dashboard PDF — PNG/PDF mutual exclusion through 005', () => {
  it('refuses a PNG in the same tick a dashboard PDF is admitted', async () => {
    // Admission is synchronous inside 005, so the PNG sees the slot held even
    // though the PDF job has not started awaiting anything yet.
    const commands = createManagedExportCommands(instrumentedPorts())
    const pdf = commands.exportManagedDashboardPdf({
      capture: captureInput(), viewport: { ...MANAGED_PDF_VIEWPORT }, signal: new AbortController().signal,
    })
    expect(commands.isBusy()).toBe(true)
    const png = await commands.exportManagedChartPng({
      capture: captureInput(), viewport: { ...MANAGED_CHART_PNG_VIEWPORT }, chartId: 'chart-1',
      signal: new AbortController().signal,
    })
    expect(png).toMatchObject({ ok: false, reason: 'busy' })
    void pdf
  })

  it('refuses a dashboard PDF in the same tick a chart PNG is admitted', async () => {
    const commands = createManagedExportCommands(instrumentedPorts())
    const png = commands.exportManagedChartPng({
      capture: captureInput(), viewport: { ...MANAGED_CHART_PNG_VIEWPORT }, chartId: 'chart-1',
      signal: new AbortController().signal,
    })
    expect(commands.isBusy()).toBe(true)
    const pdf = await commands.exportManagedDashboardPdf({
      capture: captureInput(), viewport: { ...MANAGED_PDF_VIEWPORT }, signal: new AbortController().signal,
    })
    expect(pdf).toMatchObject({ ok: false, reason: 'busy' })
    void png
  })

  it('reports the shared reservation as busy to the PDF action while a PNG runs', () => {
    const commands = commandHarness(() => Promise.resolve(artifact()))
    commands.isBusy.mockReturnValue(true)
    const { result: hook } = renderAction({ commands })
    expect(hook.current.busy).toBe(true)
    expect(hook.current.available).toBe(false)
  })
})

describe('managed dashboard PDF — shared production command set', () => {
  it('exposes one command set that governs both the dashboard PDF and the chart PNG', () => {
    const ports = vi.fn(() => instrumentedPorts())
    const commands = createManagedChartPngCommands({ ports })
    expect(typeof commands.exportManagedDashboardPdf).toBe('function')
    expect(typeof commands.exportManagedChartPng).toBe('function')
    expect(commands.isBusy()).toBe(false)
    // 005 built the set over exactly the injected port set.
    expect(ports).toHaveBeenCalledTimes(1)
  })

  it('builds a fresh reservation per factory call rather than sharing one', () => {
    const ports = vi.fn(() => instrumentedPorts())
    const first = createManagedChartPngCommands({ ports })
    const second = createManagedChartPngCommands({ ports })
    expect(ports).toHaveBeenCalledTimes(2)
    expect(first).not.toBe(second)
  })

  it('exposes a labelled header action name', () => {
    expect(MANAGED_DASHBOARD_PDF_ACTION_LABEL).toMatch(/PDF/i)
  })
})
