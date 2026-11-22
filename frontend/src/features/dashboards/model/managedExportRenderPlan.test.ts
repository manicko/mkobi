import { describe, expect, it } from 'vitest'
import { figureTypeFor, preflightManagedExport } from './managedDashboardExport'
import { MANAGED_EXPORT_LIMITS } from './managedExportGeometryPolicy'
import {
  CONTENT_HEIGHT_CANDIDATE_LIMIT,
  // (contentWidthCandidates is exercised through the planner below.)
  firstContentWidth,
  planManagedExportRender,
} from './managedExportRenderPlan'

/**
 * The pure render plan, tested without React, Plotly or any port.
 *
 * The 8451-height document is the captured screen total from the design audit:
 * 859 + 859 + 370 + 878 + 864 + 864 + 860 + 860 + 870 + 707 + 460. At the
 * dashboard's 1600 px width and scale 2 that is 54_086_400 decoded pixels,
 * above the unchanged 48_000_000 job cap, so a fixed-height job cannot admit it.
 */

/** The captured per-chart logical heights, summing to exactly 8451. */
const CAPTURED_HEIGHTS = [859, 859, 370, 878, 864, 864, 860, 860, 870, 707, 460] as const

const CAPTURED_TOTAL_HEIGHT = CAPTURED_HEIGHTS.reduce((total, height) => total + height, 0)

/** One drawable chart in the plan's own vocabulary. */
const charts = CAPTURED_HEIGHTS.map((height, index) => ({ chartId: `chart-${index + 1}`, height }))

const DEFAULT_WIDTH = 1600

describe('planManagedExportRender — the measured naive plan', () => {
  it('confirms the 8451-height document is exactly the captured total', () => {
    expect(CAPTURED_TOTAL_HEIGHT).toBe(8451)
  })

  it('refuses the fixed plan at 1600 under the unchanged 48,000,000 job cap', () => {
    const plan = planManagedExportRender({
      charts,
      defaultWidth: DEFAULT_WIDTH,
      policy: 'fixed',
      pages: 1,
    })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.reason).toBe('pixel_limit')
    // The measured premise, not a rounded claim: 1600 x 8451 x 2 squared.
    expect(plan.evidence.cumulativeDecodedPixels).toBe(1600 * 8451 * 4)
    expect(plan.evidence.cumulativeDecodedPixels).toBe(54_086_400)
    expect(plan.evidence.cumulativeDecodedPixels).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(plan.evidence.failingConstraint).toBe('job_pixels')
    expect(plan.evidence.totalLogicalHeight).toBe(8451)
  })

  it('derives the first content candidate as floor(48M / (4 x 8451)) = 1419', () => {
    expect(firstContentWidth(CAPTURED_TOTAL_HEIGHT)).toBe(1419)
    expect(Math.floor(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob / (MANAGED_EXPORT_LIMITS.imageScale ** 2 * 8451))).toBe(1419)
  })
})

describe('planManagedExportRender — content mode', () => {
  /**
   * A resource-only content plan, as a legacy caller supplied it before the repair.
   *
   * Task 165 repair: this shape is now refused — a content success must carry a
   * readability witness. It is kept to prove that refusal, never as a plan.
   */
  const contentInput = {
    charts,
    defaultWidth: DEFAULT_WIDTH,
    policy: 'content' as const,
    pages: 1,
  }

  /** The repaired content plan: a genuine readability witness at every width. */
  const witnessed = () => ({
    charts: charts.map((chart) => ({ chartId: chart.chartId, height: chart.height })),
    labelsFit: true,
    pdfFloorOk: true,
  })
  const witnessedInput = { ...contentInput, recompute: witnessed }

  it('selects a feasible candidate no wider than 1419 that satisfies every unchanged limit', () => {
    const plan = planManagedExportRender(witnessedInput)
    if (plan.kind !== 'planned') throw new Error('unexpected refusal: ' + JSON.stringify(plan.evidence))
    expect(plan.kind).toBe('planned')
    expect(plan.width).toBeLessThanOrEqual(1419)
    expect(plan.width).toBeLessThan(DEFAULT_WIDTH)
    // Every existing admission rule passes for the chosen geometry.
    // The plan's cumulative decoded pixels and every per-chart dimension pass the
    // same admission rules the job applies before any render.
    expect(plan.plannedDecodedPixels).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    for (const chart of plan.charts) {
      expect(preflightManagedExport({
        width: chart.width, height: chart.height, imageCount: 1,
        metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0,
      })).toBeNull()
    }
    // The plan reports the real totals, so a caller never re-derives them.
    expect(plan.plannedDecodedPixels).toBe(plan.width * plan.totalLogicalHeight * MANAGED_EXPORT_LIMITS.imageScale ** 2)
    // The plan's working estimate prices each chart's own height, so it never
    // pretends the summed height is one image.
    expect(plan.workingBytes).toBeGreaterThan(0)
    expect(plan.workingBytes).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes)
  })

  it('reports per-chart figures, dimensions, typography and the scale actually used', () => {
    const plan = planManagedExportRender(witnessedInput)
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.scale).toBe(2)
    expect(plan.typography).toEqual(figureTypeFor('pdf'))
    expect(plan.charts).toHaveLength(charts.length)
    for (const [index, chart] of plan.charts.entries()) {
      expect(chart.chartId).toBe(charts[index].chartId)
      // The planned height is the content requirement at the chosen width >= the
      // starting height; nothing is ever cropped.
      expect(chart.height).toBeGreaterThanOrEqual(CAPTURED_HEIGHTS[index])
      expect(chart.width).toBe(plan.width)
      expect(chart.figure).toBeNull()
    }
    expect(Object.isFrozen(plan)).toBe(true)
    expect(Object.isFrozen(plan.charts)).toBe(true)
  })

  it('grows a chart whose recompiled content needs more height rather than cropping it', () => {
    const plan = planManagedExportRender({
      ...contentInput,
      recompute: (width) => recomputeAt(width, { extraHeight: { 'chart-11': 440 } }),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // Independently recompute from the same rule: the height is the captured
    // height plus the width-dependent growth, never a value read back from the plan.
    const expected = independentHeights(plan.width, { extraHeight: { 'chart-11': 440 } })
    expect(plan.charts.map((chart) => chart.height)).toEqual(expected)
    expect(plan.charts[10].height).toBe(460 + 440 + growth(plan.width))
    expect(plan.totalLogicalHeight).toBe(expected.reduce((total, height) => total + height, 0))
  })

  it('recompiles at every candidate width, so the chosen geometry is the widest that passes', () => {
    const seen: number[] = []
    // A legend-dominated chart: at 1600 it is 2800 tall, and each narrower width
    // adds growth, so only the smaller candidates can fit.
    const tallContent = { tallest: 2300 }
    const plan = planManagedExportRender({
      ...contentInput,
      recompute: (width) => { seen.push(width); return recomputeAt(width, tallContent) },
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // Every candidate was recompiled at its own width, in decreasing order.
    expect(seen[0]).toBe(DEFAULT_WIDTH)
    expect([...seen].sort((a, b) => b - a)).toEqual(seen)
    expect(seen).toContain(plan.width)
    // The chosen width independently satisfies the cap with the recompiled heights.
    const heights = independentHeights(plan.width, tallContent)
    expect(plan.width * heights.reduce((total, height) => total + height, 0) * 4)
      .toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // Every wider candidate from the same search exceeds it: the 8th is the
    // first feasible one, so nothing wider fits.
    for (const wider of seen.filter((width) => width > plan.width)) {
      const totals = independentHeights(wider, tallContent)
      expect(wider * totals.reduce((total, height) => total + height, 0) * 4)
        .toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    }
  })

  it('rejects a candidate whose labels do not fit or whose printed text misses 9 pt', () => {
    const labelsFailBelow = 1400
    const floorFailsBelow = 1300
    const plan = planManagedExportRender({
      ...contentInput,
      recompute: (width) => ({
        charts: charts.map((chart) => ({ chartId: chart.chartId, height: chart.height })),
        labelsFit: width >= labelsFailBelow,
        pdfFloorOk: width >= floorFailsBelow,
      }),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // The labels predicate is the stricter one, so the chosen width clears it.
    expect(plan.width).toBeLessThanOrEqual(1419)
    expect(plan.width).toBeGreaterThanOrEqual(labelsFailBelow)
  })

  it('reports which readability predicates it was given, and refuses with them', () => {
    const labelsFail = planManagedExportRender({
      ...contentInput,
      recompute: () => ({
        charts: charts.map((chart) => ({ chartId: chart.chartId, height: chart.height })),
        labelsFit: false, pdfFloorOk: true,
      }),
    })
    expect(labelsFail.kind).toBe('refused')
    if (labelsFail.kind !== 'refused') return
    expect(labelsFail.evidence.failingConstraint).toBe('labels_incomplete')
    expect(labelsFail.evidence.predicates).toEqual(['labels_incomplete', 'pdf_floor'])
    expect(labelsFail.reason).toBe('render_failed')
    // A caller with no recompute reports no readability predicate at all.
    const resourceOnly = planManagedExportRender({
      ...contentInput, charts: [{ chartId: 'x', height: 4000 }],
    })
    expect(resourceOnly.kind).toBe('refused')
    if (resourceOnly.kind !== 'refused') return
    expect(resourceOnly.evidence.predicates).toEqual([])
  })

  it('never calls the content callbacks in fixed or omitted mode', () => {
    const calls: number[] = []
    const recompute = (width: number) => { calls.push(width); return recomputeAt(width, {}) }
    // A small document fits at its explicit width; the callbacks must stay unused.
    const small = [{ chartId: 'one', height: 540 }]
    const fixed = planManagedExportRender({ charts: small, defaultWidth: 1600, policy: 'fixed', pages: 1, recompute })
    const omitted = planManagedExportRender({ charts: small, defaultWidth: 1600, pages: 1, recompute })
    expect(fixed.kind).toBe('planned')
    expect(omitted).toEqual(fixed)
    expect(calls).toEqual([])
  })

  it('is deterministic for identical input', () => {
    expect(planManagedExportRender(witnessedInput)).toEqual(planManagedExportRender(witnessedInput))
  })

  it('never tries more than eight decreasing candidates and refuses finitely', () => {
    // A far wider default with per-image heights beyond the logical maximum
    // cannot fit at any candidate width: the search exhausts and refuses.
    const huge = Array.from({ length: 4 }, (_, index) => ({ chartId: `huge-${index}`, height: 4000 }))
    const plan = planManagedExportRender({
      charts: huge,
      defaultWidth: 1920,
      policy: 'content',
      pages: 24,
      // Task 165 repair: a content caller must supply a readability witness, so the
      // resource refusal is measured with one that always passes.
      recompute: () => ({
        charts: huge.map((chart) => ({ chartId: chart.chartId, height: chart.height })),
        labelsFit: true, pdfFloorOk: true,
      }),
    })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.reason).toBe('pixel_limit')
    expect(plan.evidence.candidatesTried).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(plan.evidence.candidatesTried).toBe(8)
    expect(plan.evidence.failingConstraint).toBe('dimension')
    expect(Object.isFrozen(plan)).toBe(true)
  })

  it('accounts the working buffer for a maximum-metadata document and names it when it binds', () => {
    const plan = planManagedExportRender({
      charts: [{ chartId: 'one', height: 2400 }],
      defaultWidth: 1920,
      policy: 'content',
      pages: 24,
      metadataBytes: MANAGED_EXPORT_LIMITS.maxMetadataBytes,
      recompute: () => ({ charts: [{ chartId: 'one', height: 2400 }], labelsFit: true, pdfFloorOk: true }),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.workingBytes).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes)
  })
})

describe('planManagedExportRender — fixed mode compatibility', () => {
  it('reproduces today\'s explicit dimensions exactly for an omitted policy', () => {
    // An omitted policy is fixed, and an omitted width is the shared 1920 default.
    const omitted = planManagedExportRender({ charts: [{ chartId: 'one', height: 540 }], pages: 1 })
    const fixed = planManagedExportRender({
      charts: [{ chartId: 'one', height: 540 }], defaultWidth: MANAGED_EXPORT_LIMITS.maxLogicalWidthPx, policy: 'fixed', pages: 1,
    })
    expect(omitted).toEqual(fixed)
    expect(fixed.kind).toBe('planned')
    if (fixed.kind !== 'planned') return
    // Fixed mode never rewrites the caller's width.
    expect(fixed.width).toBe(MANAGED_EXPORT_LIMITS.maxLogicalWidthPx)
    expect(fixed.charts[0].width).toBe(MANAGED_EXPORT_LIMITS.maxLogicalWidthPx)
    expect(fixed.plannedDecodedPixels).toBe(1920 * 540 * 4)
  })

  it('uses the supplied figures untouched in fixed mode', () => {
    const figure = { data: [], layout: {}, config: {} }
    const plan = planManagedExportRender({
      charts: [{ chartId: 'one', height: 540, figure }],
      policy: 'fixed',
      pages: 1,
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // Task 165 repair: the plan deep-detaches its geometry, so the planned figure is\n    // an equal, frozen copy — never the caller's object by reference.\n    expect(plan.charts[0].figure).toEqual(figure)\n    expect(plan.charts[0].figure).not.toBe(figure)\n    expect(Object.isFrozen(plan.charts[0].figure)).toBe(true)\n    expect(Object.isFrozen(figure)).toBe(false)
  })

  it('handles an empty document without dividing by zero', () => {
    const plan = planManagedExportRender({ charts: [], defaultWidth: DEFAULT_WIDTH, policy: 'content', pages: 1 })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.width).toBe(DEFAULT_WIDTH)
    expect(plan.totalLogicalHeight).toBe(0)
  })

  it('refuses an invalid width before planning any figure', () => {
    const plan = planManagedExportRender({ charts, defaultWidth: 0, policy: 'fixed', pages: 1 })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.reason).toBe('pixel_limit')
    expect(plan.evidence.failingConstraint).toBe('dimension')
  })
})

/**
 * The caller-side content rule these tests feed the plan, written independently
 * of the planner: a narrower width wraps legend/label text into more lines, so
 * each chart needs more height.
 */
function growth(width: number): number {
  return Math.max(0, Math.ceil((1600 - width) / 20))
}

interface ContentRule {
  /** A chart whose height is dominated by its own legend. */
  readonly tallest?: number
  /** Per-chart extra height on top of the captured height. */
  readonly extraHeight?: Readonly<Record<string, number>>
}

function independentHeights(width: number, rule: ContentRule): number[] {
  return CAPTURED_HEIGHTS.map((height, index) => {
    const chartId = `chart-${index + 1}`
    const base = rule.tallest !== undefined ? rule.tallest : height + (rule.extraHeight?.[chartId] ?? 0)
    return base + growth(width)
  })
}

/** One candidate's recompiled geometry, using the independent rule. */
function recomputeAt(width: number, rule: ContentRule) {
  const heights = independentHeights(width, rule)
  return {
    charts: charts.map((chart, index) => ({ chartId: chart.chartId, height: heights[index] })),
    labelsFit: true,
    pdfFloorOk: true,
  }
}