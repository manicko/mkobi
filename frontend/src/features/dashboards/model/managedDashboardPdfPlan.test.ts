import { describe, expect, it } from 'vitest'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
} from '../../../shared/types/api.types'
import type { ChartResult } from '../../../shared/types/managedDashboard.types'
import {
  MANAGED_PDF_CHART_GAP_PT,
  MANAGED_PDF_LIMITS,
  MANAGED_PDF_PAGE,
  MANAGED_PDF_TYPE,
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
  type ManagedPdfPagePlan,
  type ManagedPdfPlanInput,
  type ManagedPdfPlanResult,
  type ManagedPdfRefusalCode,
} from './managedDashboardPdfPlan'
import { MANAGED_EXPORT_SNAPSHOT_VERSION, type ManagedExportPosition, type ManagedExportSnapshotV1 } from './managedDashboardExportSnapshot'
import type { ManagedChartPresentationState } from '../ui/charts/managedChartConversion'
import { managedPdfSnapshotContext } from './managedDashboardPdfPlan'

/** Explicit, typed placeholder states; the planner must print one card per position. */
const EMPTY_STATE: ManagedChartPresentationState = { kind: 'empty' }
const NO_PRIOR_STATE: ManagedChartPresentationState = { kind: 'no_prior_data' }

// ---------------------------------------------------------------------------
// Fixture: a V2 binding with the exact declared H2 chart order the design spec
// freezes — eleven positions inside 8 rows: [1,2] [3] [4] [5,6] [7,8] [9] [10] [11].
//
// Layout sections and chart ids are numbered so a test can address a position by
// its `code` (H2-N) without depending on any business identity.
// ---------------------------------------------------------------------------

const ROW_CHART_COUNTS = [2, 1, 1, 2, 2, 1, 1, 1] as const
const POSITION_COUNT = 11

function chart(code: string): PackageChartDefinition {
  return {
    id: `chart-${code}`,
    code,
    title: `Title ${code}`,
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
  }
}

/** The design's frozen rows, as a layout whose sections are exactly those rows. */
function makeDefinition(): DashboardPackageDefinition {
  const charts: PackageChartDefinition[] = []
  const sections: DashboardPackageDefinition['layout']['sections'] = []
  ROW_CHART_COUNTS.forEach((count, row) => {
    const rowCharts = Array.from({ length: count }, (_, index) => chart(`H2-${row + 1}.${index + 1}`))
    charts.push(...rowCharts)
    sections.push({
      id: `row-${row + 1}`,
      chart_ids: rowCharts.map((entry) => entry.id),
      filter_ids: [],
      heading: `0${row + 1} · Row ${row + 1}`,
    })
  })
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
      measures: [{ id: 'RtgPerSum', label: 'Rtg', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
    },
    charts,
    filters: [],
    layout: { top_filter_ids: [], sections, stack_on_narrow_screens: true },
  }
}

const binding: DashboardPackageBinding = {
  package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
  processor_version: 2, fingerprint: 'fp', data_contract_fingerprint: 'contract',
  definition_revision: 1, runtime_ids: {}, snapshot: makeDefinition(),
}

const definition = binding.snapshot

/** Every declared chart in declared order, as 004 freezes them. */
function declaredPositions(): ManagedExportPosition[] {
  const byId = new Map(definition.charts.map((entry) => [entry.id, entry]))
  return definition.layout.sections.flatMap((section) =>
    section.chart_ids.map((chartId) => {
      const source = byId.get(chartId) as PackageChartDefinition
      return {
        chartId: source.id,
        sectionId: section.id,
        label: `Full label for ${source.code} with a long Cyrillic caption: Динамика объёмов размещения`,
        code: source.code,
        kind: 'chart' as const,
        state: { kind: 'ready' },
      }
    }),
  )
}

function resultFor(position: ManagedExportPosition): ChartResult {
  return {
    chart_id: position.chartId,
    status: 'complete',
    scope: {
      audience: 'Adults 18+', category: null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: 2026,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'A' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 1, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
}

/** A coherent 004 snapshot shape over the fixture binding. */
function snapshot(overrides: Partial<ManagedExportSnapshotV1> = {}): ManagedExportSnapshotV1 {
  const positions = declaredPositions()
  const results: Record<string, ChartResult> = {}
  for (const position of positions) results[position.chartId] = resultFor(position)
  return {
    metadata: {
      version: MANAGED_EXPORT_SNAPSHOT_VERSION,
      dimension_mode: 'brand',
      category_ids: [],
      date_from: '2026-01-01',
      date_to: '2026-01-31',
      audience_id: 'Adults 18+',
      rating_type: 'RtgPerSum',
      entity_ids: [],
      structure_year: 2026,
      palette_id: 'D',
      labels: {
        palette: 'D', dimension_mode: 'brand', categories: 'Categories', audience: 'Audience',
        measure: 'Rtg', rating_type: 'Rtg', profile_year: 'Year',
        sections: definition.layout.sections.map((section) => ({ id: section.id, heading: section.heading ?? null })),
        charts: positions.map((position) => ({ chart_id: position.chartId, code: position.code, title: position.label })),
      },
      generation: {
        fingerprint: 'fp', definition_revision: 1, published_revision: 1, reset_epoch: 0,
        schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract',
      },
    },
    serialized: '{}',
    figureInput: { paletteId: 'D', dimensionMode: 'brand' },
    queryIdentity: { actor_id: 'a', session_revision: 0, dashboard_id: 'd', generation: 'g', market: 'm', structure: 's' },
    positions,
    results,
    ...overrides,
  }
}

/**
 * One measured geometry entry.
 *
 * The default mirrors an actual 007 render: a figure rendered at the column it will
 * occupy (1600 px wide) whose own chart text is drawn at 14pt. Placed at that same
 * width it keeps ~14pt, comfortably above the 9pt floor.
 */
function geometry(width = 1600, height = 650, labelPt = 14): ManagedPdfChartGeometry {
  return { width, height, labelPt }
}

function geometriesFor(
  positions: readonly ManagedExportPosition[],
  size: (position: ManagedExportPosition) => ManagedPdfChartGeometry = () => geometry(),
): Record<string, ManagedPdfChartGeometry> {
  const map: Record<string, ManagedPdfChartGeometry> = {}
  for (const position of positions) map[position.chartId] = size(position)
  return map
}

function input(overrides: Partial<ManagedPdfPlanInput> = {}): ManagedPdfPlanInput {
  const frozen = snapshot()
  return { snapshot: frozen, binding, charts: geometriesFor(frozen.positions), ...overrides }
}

function refusalCode(plan: ManagedPdfPlanResult): ManagedPdfRefusalCode {
  if (plan.ok) throw new Error('expected a typed refusal, received a page plan')
  return plan.reason
}

function pagePlan(plan: ManagedPdfPlanResult): ManagedPdfPagePlan {
  if (!plan.ok) throw new Error(`unexpected refusal: ${plan.reason} — ${plan.message}`)
  return plan
}

function chartIdsOn(plan: ManagedPdfPagePlan, pageIndex: number): string[] {
  return plan.pages[pageIndex].blocks.flatMap((block) => (block.kind === 'chart' ? [block.position.code] : []))
}

// ---------------------------------------------------------------------------

describe('managed PDF page planner — frozen A3 landscape baseline', () => {
  it('publishes the frozen page, margin, gap and type constants', () => {
    expect(MANAGED_PDF_PAGE).toEqual({
      widthPt: 1190.55, heightPt: 841.89, orientation: 'landscape', marginPt: 24,
    })
    expect(MANAGED_PDF_PAGE.marginPt).toBe(24)
    expect(MANAGED_PDF_CHART_GAP_PT).toBe(12)
    expect(MANAGED_PDF_TYPE.bodyPt).toBe(12)
    expect(MANAGED_PDF_TYPE.chartLabelPt).toBe(12)
    expect(MANAGED_PDF_TYPE.chartLabelFloorPt).toBe(9)
    expect(MANAGED_PDF_LIMITS.maxPages).toBe(24)
    // The planner's usable content area follows from the frozen page and margin.
    expect(MANAGED_PDF_PAGE.widthPt - 2 * 24).toBeCloseTo(1142.55, 2)
    expect(MANAGED_PDF_PAGE.heightPt - 2 * 24).toBeCloseTo(793.89, 2)
  })
})

describe('managed PDF page planner — declared order and all eleven positions', () => {
  it('keeps every declared row intact and preserves declared order across the pages it needs', () => {
    // A compact dashboard whose figures all fit a shared slot: the planner packs them
    // greedily, two charts per page, preserving row and position order throughout.
    const frozen = snapshot()
    const charts = geometriesFor(frozen.positions, () => geometry(1000, 150))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts })))

    const declaredRows = [
      ['H2-1.1', 'H2-1.2'],
      ['H2-2.1'],
      ['H2-3.1'],
      ['H2-4.1', 'H2-4.2'],
      ['H2-5.1', 'H2-5.2'],
      ['H2-6.1'],
      ['H2-7.1'],
      ['H2-8.1'],
    ]
    // Every declared row appears, in declared order, exactly as one page row each.
    expect(plan.pages.flatMap((page) => page.rows.map((row) => row.chartCodes))).toEqual(declaredRows)
    expect(plan.positions.map((position) => position.code)).toHaveLength(POSITION_COUNT)
    // Every position is rendered exactly once.
    const imageCodes = plan.pages.flatMap((page) =>
      page.blocks.flatMap((block) => (block.kind === 'chart' ? [block.position.code] : [])),
    )
    expect([...imageCodes].sort()).toEqual(plan.positions.map((position) => position.code).sort())
  })

  it('preserves the exact declared layout order and every section heading', () => {
    const frozen = snapshot()
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen })))
    expect(plan.positions.map((position) => position.chartId)).toEqual(
      frozen.positions.map((position) => position.chartId),
    )
    // Every heading appears in declared order; a split pair repeats its heading on the
    // continuation page, so each declared heading appears at least once and in order.
    const headings = plan.pages.flatMap((page) =>
      page.blocks.flatMap((block) => (block.kind === 'heading' ? [block.heading] : [])),
    )
    const declared = definition.layout.sections.map((section) => section.heading as string)
    let cursor = 0
    for (const heading of headings) {
      if (heading === declared[cursor]) cursor += 1
    }
    expect(cursor).toBe(declared.length)
  })

  it('never places more than two charts on one page', () => {
    const plan = pagePlan(planManagedPdfPages(input()))
    for (const page of plan.pages) {
      const charts = page.blocks.filter((block) => block.kind === 'chart')
      expect(charts.length).toBeLessThanOrEqual(2)
    }
  })

  it('is deterministic: two runs over equal input produce identical plans', () => {
    const first = pagePlan(planManagedPdfPages(input()))
    const second = pagePlan(planManagedPdfPages(input()))
    expect(JSON.stringify(second)).toBe(JSON.stringify(first))
    // And the input is never mutated.
    const frozen = input()
    const before = JSON.stringify(frozen)
    planManagedPdfPages(frozen)
    expect(JSON.stringify(frozen)).toBe(before)
  })
})

describe('managed PDF page planner — pair fit and pair splitting', () => {
  it('keeps both charts of a pair on one page when both figures fit together', () => {
    const frozen = snapshot()
    const charts = geometriesFor(frozen.positions, () => geometry(1200, 400))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts })))
    const pairPage = plan.pages.find((page) => page.rows.some((row) => row.chartCodes.length === 2))
    expect(pairPage).toBeDefined()
    if (!pairPage) throw new Error('expected a two-chart page')
    const codes = chartIdsOn(plan, plan.pages.indexOf(pairPage))
    // A full declared pair shares one page row, in declared order.
    const pairs = [['H2-1.1', 'H2-1.2'], ['H2-4.1', 'H2-4.2'], ['H2-5.1', 'H2-5.2']]
    expect(pairs.some((pair) => codes[0] === pair[0] && codes[1] === pair[1])).toBe(true)
  })

  it('splits a pair in declared order onto consecutive pages when both cannot fit', () => {
    // Row-1 figures are wide enough that, sharing one page, their text would fall
    // below the floor; alone on a page each keeps its label, so the pair splits.
    const frozen = snapshot()
    const wide = new Set(['H2-1.1', 'H2-1.2'])
    const charts = geometriesFor(frozen.positions, (position) =>
      wide.has(position.code) ? geometry(1200, 700) : geometry(1200, 300),
    )
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts, maxPages: 24 })))

    const pageWithFirst = plan.pages.findIndex((page) => chartIdsOn(plan, plan.pages.indexOf(page)).includes('H2-1.1'))
    const pageWithSecond = plan.pages.findIndex((page) => chartIdsOn(plan, plan.pages.indexOf(page)).includes('H2-1.2'))
    expect(pageWithFirst).toBeGreaterThanOrEqual(0)
    // The pair split onto consecutive pages and the declared order survives.
    expect(pageWithSecond).toBe(pageWithFirst + 1)
    expect(chartIdsOn(plan, pageWithFirst)).not.toContain('H2-1.2')
    expect(chartIdsOn(plan, pageWithSecond)).toEqual(['H2-1.2'])
  })

  it('serializes a split second chart and keeps the section heading on the continuation page', () => {
    const frozen = snapshot()
    const charts = geometriesFor(frozen.positions, (position) =>
      position.code === 'H2-1.1' || position.code === 'H2-1.2' ? geometry(1200, 700) : geometry(1200, 300),
    )
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts, maxPages: 24 })))
    const second = plan.pages[1]
    expect(second.rows.map((row) => row.chartCodes)).toEqual([['H2-1.2']])
    expect(second.continuedSectionId).toBe('row-1')
    expect(second.blocks.some((block) => block.kind === 'heading' && block.heading === '01 · Row 1')).toBe(true)
  })
})

describe('managed PDF page planner — long context continuation', () => {
  it('reserves caption space before fitting the image and preserves the full label', () => {
    const frozen = snapshot()
    const long =
      'H2-3.1 · comparable-year caption with a very long Cyrillic full label: Динамика объёмов размещения и хронометражей ' +
      'в разрезе наблюдаемой недели, сети каналов и целевой аудитории, включая продолжение подписи'
    const positions = frozen.positions.map((position) =>
      position.code === 'H2-3.1' ? { ...position, label: long } : position,
    )
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: { ...frozen, positions } })))

    const block = plan.pages.flatMap((page) => page.blocks).find(
      (entry) => entry.kind === 'chart' && entry.position.code === 'H2-3.1',
    )
    expect(block).toBeDefined()
    if (!block || block.kind !== 'chart') throw new Error('expected a chart block')
    expect(block.caption).toBe(long)
    // The caption consumes page space: the image is strictly shorter than the whole page.
    expect(block.image.heightPt).toBeLessThan(MANAGED_PDF_PAGE.heightPt - 2 * MANAGED_PDF_PAGE.marginPt)
    // The caption flows on and is not truncated.
    expect(block.captionLines.length).toBeGreaterThan(1)
  })

  it('wraps a long context across more than one line without dropping its text', () => {
    const frozen = snapshot()
    const longHeadline = [
      'Audience Adults 18+. Categories all selected. Measure Rtg. Structure year 2026.',
      'Comparable windows are limited to the observed cutoff for each eligible year.',
      'Palette D is frozen for this export and the generation is published revision 1.',
    ].join(' ')
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, context: longHeadline })))
    const contexts = plan.pages[0].blocks.filter((block) => block.kind === 'context')
    expect(contexts.length).toBeGreaterThan(0)
    const context = contexts[0]
    if (context.kind !== 'context') throw new Error('expected a context block')
    expect(context.lines.join(' ')).toBe(longHeadline)
    expect(context.lines.length).toBeGreaterThan(1)
  })
})

describe('managed PDF page planner — status placeholders', () => {
  it('keeps every non-drawable position as a labelled status card in its declared slot', () => {
    const frozen = snapshot()
    const positions = frozen.positions.map((position, index) =>
      index === 2
        ? { ...position, kind: 'placeholder' as const, state: EMPTY_STATE }
        : index === 4
          ? { ...position, kind: 'placeholder' as const, state: NO_PRIOR_STATE }
          : position,
    )
    const charts = geometriesFor(positions.filter((position) => position.kind === 'chart'))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: { ...frozen, positions }, charts })))

    const statusBlocks = plan.pages.flatMap((page) =>
      page.blocks.filter((block) => block.kind === 'status'),
    )
    expect(statusBlocks).toHaveLength(2)
    const codes = statusBlocks.map((block) => (block.kind === 'status' ? block.position.code : ''))
    expect(codes).toEqual(['H2-2.1', 'H2-4.1'])
    for (const block of statusBlocks) {
      if (block.kind !== 'status') continue
      expect(block.statusText.length).toBeGreaterThan(0)
      expect(block.caption).toBeTruthy()
    }
    // No image block exists for a placeholder.
    const imageCodes = plan.pages.flatMap((page) =>
      page.blocks.flatMap((block) => (block.kind === 'chart' ? [block.position.code] : [])),
    )
    expect(imageCodes).not.toContain('H2-2.1')
    expect(imageCodes).not.toContain('H2-4.1')
    expect(plan.positions).toHaveLength(POSITION_COUNT)
  })

  it('plans an all-empty dashboard as nine status pages and never refuses for missing figures', () => {
    const frozen = snapshot()
    const positions = frozen.positions.map((position) => ({
      ...position,
      kind: 'placeholder' as const,
      state: EMPTY_STATE,
    }))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: { ...frozen, positions }, charts: {} })))
    expect(plan.pages.flatMap((page) => page.blocks).filter((block) => block.kind === 'status')).toHaveLength(11)
  })
})

describe('managed PDF page planner — aspect preservation', () => {
  it('scales an image without aspect distortion inside the page slot', () => {
    const frozen = snapshot()
    const charts = geometriesFor(frozen.positions, () => geometry(1600, 650))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts })))
    for (const page of plan.pages) {
      for (const block of page.blocks) {
        if (block.kind !== 'chart') continue
        expect(block.image.sourceWidth).toBe(1600)
        expect(block.image.sourceHeight).toBe(650)
        expect(block.image.widthPt / block.image.heightPt).toBeCloseTo(1600 / 650, 5)
        expect(block.image.widthPt).toBeLessThanOrEqual(block.image.availableWidthPt)
        expect(block.image.heightPt).toBeLessThanOrEqual(block.image.availableHeightPt)
      }
    }
  })

  it('fits a very wide figure by width and a very tall figure by height', () => {
    const frozen = snapshot()
    const wide = new Set(['H2-2.1'])
    const tall = new Set(['H2-3.1'])
    const charts = geometriesFor(frozen.positions, (position) =>
      wide.has(position.code) ? geometry(1900, 190, 20) : tall.has(position.code) ? geometry(800, 1300, 30) : geometry(1600, 650),
    )
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts, maxPages: 24 })))
    const blocks = plan.pages.flatMap((page) => page.blocks).filter((block) => block.kind === 'chart')
    const wideBlock = blocks.find((block) => block.kind === 'chart' && block.position.code === 'H2-2.1')
    const tallBlock = blocks.find((block) => block.kind === 'chart' && block.position.code === 'H2-3.1')
    if (!wideBlock || wideBlock.kind !== 'chart' || !tallBlock || tallBlock.kind !== 'chart') {
      throw new Error('expected both figures to be planned')
    }
    // A wide figure is limited by width and a tall figure by height, in both cases keeping aspect.
    expect(wideBlock.image.widthPt).toBeCloseTo(wideBlock.image.availableWidthPt, 5)
    expect(tallBlock.image.heightPt).toBeCloseTo(tallBlock.image.availableHeightPt, 5)
    expect(wideBlock.image.widthPt / wideBlock.image.heightPt).toBeCloseTo(1900 / 190, 5)
    expect(tallBlock.image.widthPt / tallBlock.image.heightPt).toBeCloseTo(800 / 1300, 5)
  })
})

describe('managed PDF page planner — post-fit chart label floor', () => {
  it('refuses when a placed figure would render its own text below 9pt', () => {
    const frozen = snapshot()
    // 6400px-wide figures are placed at ~1143pt wide → a 0.18 scale, so 12pt text
    // would read at ~2pt.
    const charts = geometriesFor(frozen.positions, () => geometry(6400, 2600))
    const plan = planManagedPdfPages(input({ snapshot: frozen, charts }))
    expect(refusalCode(plan)).toBe('chart_label_floor')
  })

  it('refuses a figure whose own text is already smaller than the floor at natural size', () => {
    const frozen = snapshot()
    // 5pt labels cannot reach 9pt after any placement smaller than 1.8×.
    const charts = geometriesFor(frozen.positions, () => ({ width: 1600, height: 650, labelPt: 5 }))
    expect(refusalCode(planManagedPdfPages(input({ snapshot: frozen, charts })))).toBe('chart_label_floor')
  })

  it('accepts a figure that keeps at least the 9pt floor after placement', () => {
    const frozen = snapshot()
    // 1600px → ~1143pt is a 0.714 scale, so 14pt labels read at ~10pt.
    const charts = geometriesFor(frozen.positions, () => ({ width: 1600, height: 650, labelPt: 14 }))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts })))
    const blocks = plan.pages.flatMap((page) => page.blocks).filter((block) => block.kind === 'chart')
    expect(blocks.length).toBeGreaterThan(0)
    for (const block of blocks) {
      if (block.kind !== 'chart') continue
      expect(block.image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
    }
  })

  it('accepts exactly at the floor and refuses just below it', () => {
    const frozen = snapshot()
    // Pick a figure width whose placement ratio makes 12pt land exactly on the floor,
    // then carry the same ratio with a label 0.1pt smaller to cross the boundary.
    const width = 1600
    const ratio = (MANAGED_PDF_PAGE.widthPt - 2 * MANAGED_PDF_PAGE.marginPt) / width
    const atFloor = MANAGED_PDF_TYPE.chartLabelFloorPt / ratio
    const accepted = pagePlan(planManagedPdfPages(input({
      snapshot: frozen,
      charts: geometriesFor(frozen.positions, () => ({ width, height: 650, labelPt: atFloor })),
    })))
    const first = accepted.pages.flatMap((page) => page.blocks).find((block) => block.kind === 'chart')
    if (!first || first.kind !== 'chart') throw new Error('expected a chart block')
    expect(first.image.scaledLabelPt).toBeCloseTo(MANAGED_PDF_TYPE.chartLabelFloorPt, 6)

    const refused = planManagedPdfPages(input({
      snapshot: frozen,
      charts: geometriesFor(frozen.positions, () => ({ width, height: 650, labelPt: atFloor - 0.5 })),
    }))
    expect(refusalCode(refused)).toBe('chart_label_floor')
  })
})

describe('managed PDF page planner — page cap and missing geometry', () => {
  it('refuses when the plan would exceed the exact 24-page cap', () => {
    const frozen = snapshot()
    // Every chart alone on a page: a pair gives at least one extra page beyond the minimum.
    const charts = geometriesFor(frozen.positions, () => geometry(1600, 700))
    const plan = planManagedPdfPages(input({ snapshot: frozen, charts, maxPages: 1 }))
    expect(refusalCode(plan)).toBe('page_limit')
  })

  it('accepts a plan whose page count equals the cap and refuses one page more', () => {
    const frozen = snapshot()
    // Tall figures force one row per page (their pairs split), so the plan settles on
    // a fixed page count; the cap accepts exactly that number and refuses one less.
    const charts = geometriesFor(frozen.positions, () => geometry(1000, 700))
    const atCap = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts, maxPages: 24 })))
    expect(atCap.pageCount).toBeGreaterThan(1)
    const exact = pagePlan(planManagedPdfPages(input({ snapshot: frozen, charts, maxPages: atCap.pageCount })))
    expect(exact.pageCount).toBe(atCap.pageCount)
    const overCap = planManagedPdfPages(input({ snapshot: frozen, charts, maxPages: atCap.pageCount - 1 }))
    expect(refusalCode(overCap)).toBe('page_limit')
  })

  it('refuses with a typed reason when a drawable chart has no measured geometry', () => {
    const frozen = snapshot()
    const charts = geometriesFor(frozen.positions)
    delete charts['chart-H2-4.2']
    const plan = planManagedPdfPages(input({ snapshot: frozen, charts }))
    expect(refusalCode(plan)).toBe('missing_geometry')
  })

  it('refuses a non-finite, non-positive or non-integer geometry with a typed reason', () => {
    const frozen = snapshot()
    for (const broken of [{ width: 0, height: 650 }, { width: 1600, height: -1 }, { width: 1600.5, height: 650 }, { width: Number.NaN, height: 650 }]) {
      const charts = geometriesFor(frozen.positions)
      charts['chart-H2-2.1'] = broken
      expect(refusalCode(planManagedPdfPages(input({ snapshot: frozen, charts })))).toBe('invalid_geometry')
    }
  })
})

describe('managed PDF page planner — fixed single positions', () => {
  const singleOnly = () => snapshot().positions.filter((_, index) => index === 2 || index === 3)

  it('keeps a single position on its own row inside the shared defined rows', () => {
    const positions = singleOnly()
    const charts = geometriesFor(positions, () => geometry(1200, 300))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: { ...snapshot(), positions }, charts })))
    expect(plan.pages[0].rows.map((row) => row.chartCodes)).toEqual([['H2-2.1'], ['H2-3.1']])
  })

  it('places two single positions on one page when their rows fit together', () => {
    const positions = singleOnly()
    const charts = geometriesFor(positions, () => geometry(1200, 300))
    const plan = pagePlan(planManagedPdfPages(input({ snapshot: { ...snapshot(), positions }, charts })))
    expect(plan.pageCount).toBe(1)
    expect(plan.pages[0].blocks.filter((block) => block.kind === 'chart')).toHaveLength(2)
    // No split happened, so nothing claims to continue a previous section.
    expect(plan.pages[0].continuedSectionId).toBeNull()
  })
})

describe('managedPdfSnapshotContext — metric coverage on the printed page', () => {
  it('names each chart whose coverage is not complete, by its frozen title', () => {
    const frozen = snapshot()
    const chartId = frozen.metadata.labels.charts[0].chart_id
    const title = frozen.metadata.labels.charts[0].title
    const withCoverage: ManagedExportSnapshotV1 = {
      ...frozen,
      metadata: {
        ...frozen.metadata,
        charts: [
          { chart_id: chartId, state: 'partial', note: 'Partial coverage' },
          { chart_id: frozen.metadata.labels.charts[1].chart_id, state: 'complete', note: 'Complete coverage' },
        ],
      },
    }
    const context = managedPdfSnapshotContext(withCoverage)
    expect(context).toContain(`Покрытие ${title}: Partial coverage`)
    // A complete chart adds no coverage line.
    expect(context).not.toContain(frozen.metadata.labels.charts[1].title)
  })

  it('adds nothing for a legacy artifact that carries no coverage entries', () => {
    const context = managedPdfSnapshotContext(snapshot())
    expect(context).not.toContain('Покрытие')
    expect(context).toContain('Режим измерений: brand')
  })

  it('adds no coverage line for a source-gap chart frozen with a null note', () => {
    const frozen = snapshot()
    const gapChart = frozen.metadata.labels.charts[0]
    // The capture pipeline freezes `state: 'source_gap'` with a null note for a
    // source-blank gap; the PDF derives its line from that note, so the chart
    // remains a machine-readable diagnostic in `results` and prints no line.
    const sourceGap: ManagedExportSnapshotV1 = {
      ...frozen,
      metadata: {
        ...frozen.metadata,
        charts: [{ chart_id: gapChart.chart_id, state: 'source_gap', note: null }],
      },
    }
    const context = managedPdfSnapshotContext(sourceGap)
    expect(context).not.toContain('Покрытие')
    expect(context).not.toContain(gapChart.title)
    // The other Russian context lines survive unchanged.
    expect(context).toContain('Режим измерений: brand')
    expect(context).toContain(`Аудитория: ${frozen.metadata.labels.audience}`)
    expect(context).toContain(`Период: ${frozen.metadata.date_from} — ${frozen.metadata.date_to}`)
  })
})