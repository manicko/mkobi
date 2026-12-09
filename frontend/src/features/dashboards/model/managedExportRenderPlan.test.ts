import { describe, expect, it } from 'vitest'
import { classifyManagedChart, convertManagedChartPresentation, isManagedChartDrawable } from '../ui/charts/managedChartConversion'
import { MANAGED_PDF_FIGURE_TYPE } from '../ui/charts/managedChartFigureType'
import type { ManagedV2FigureInput } from '../ui/charts/managedChartPalette'
import { captureManagedExportSnapshot, figureTypeFor, preflightManagedExport } from './managedDashboardExport'
import type { ManagedExportCaptureInput, ManagedExportSnapshotV1 } from './managedDashboardExportSnapshot'
import { managedPdfSnapshotContext, planManagedPdfPages } from './managedDashboardPdfPlan'
import { MANAGED_EXPORT_LIMITS } from './managedExportGeometryPolicy'
import {
  CONTENT_HEIGHT_CANDIDATE_LIMIT,
  contentWidthCandidates,
  firstContentWidth,
  planManagedExportRender,
} from './managedExportRenderPlan'
import {
  realDenseCapture,
  recordedDecoded,
  recordedFloor,
  recordedTotal,
} from '../../../test/managedExportRealFixture'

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
    // Task 165 `repair_4d8ce734`: the width search plans the heights it COMPILES, not
    // the caller's declared frame. Here the frame fits at its own width but the
    // recompiled content is taller, so the search still accepts the width and the plan
    // carries the compiled height — nothing is cropped back to the declared value.
    const plan = planManagedExportRender({
      charts: [{ chartId: 'one', height: 2100 }],
      defaultWidth: DEFAULT_WIDTH,
      policy: 'content',
      pages: 1,
      recompute: (width) => ({
        charts: [{ chartId: 'one', height: 2350 + growth(width) }],
        labelsFit: true,
        pdfFloorOk: true,
      }),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // The accepted width is the caller's own: its compiled height still fits, but the
    // plan must never plan the declared frame instead of the compiled one.
    expect(plan.width).toBe(DEFAULT_WIDTH)
    const grown = 2350 + growth(plan.width)
    expect(plan.charts[0].height).toBe(grown)
    // The compiled frame is a quarter taller than the declared one: the plan carries
    // it, not the declared height, and its total prices the compiled geometry.
    expect(plan.charts[0].height).toBeGreaterThan(2100)
    expect(plan.totalLogicalHeight).toBe(grown)
    expect(plan.plannedDecodedPixels).toBe(plan.width * grown * MANAGED_EXPORT_LIMITS.imageScale ** 2)
    expect(plan.plannedDecodedPixels).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
  })

  it('recompiles every attempted width from its own heights, so the chosen geometry is the widest that passes', () => {
    const seen: number[] = []
    // A single tall chart: at the caller's width its declared frame is 1600 px and it
    // fits, and every narrower width recompiles taller, so the accepted width is only
    // provable from the heights actually compiled.
    const plan = planManagedExportRender({
      charts: [{ chartId: 'one', height: 1600 }],
      defaultWidth: DEFAULT_WIDTH,
      policy: 'content',
      pages: 1,
      recompute: (width) => {
        seen.push(width)
        return {
          charts: [{ chartId: 'one', height: 1600 + growth(width) }],
          labelsFit: true,
          pdfFloorOk: true,
        }
      },
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // The caller's width was compiled first and exactly once.
    expect(seen[0]).toBe(DEFAULT_WIDTH)
    expect(seen.filter((width) => width === DEFAULT_WIDTH)).toHaveLength(1)
    expect(seen).toContain(plan.width)
    expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    // The chosen width satisfies the cap with its OWN recompiled heights.
    const chosen = plan.width * (1600 + growth(plan.width)) * 4
    expect(chosen).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(chosen).toBe(plan.plannedDecodedPixels)
    // Every measured width that is WIDER than the chosen one was rejected on its own
    // geometry: a feasible wider width the search already measured is never skipped.
    for (const wider of seen.filter((width) => width > plan.width)) {
      expect(wider * (1600 + growth(wider)) * 4).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    }
    // A compiled height that waits until the end IS what stops the walk: the 1600
    // frame fits at every width, so no width in the ladder fails for it.
    expect(seen.every((width) => width <= DEFAULT_WIDTH)).toBe(true)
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
    expect(labelsFail.reason).toBe('readability_limit')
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

  it('never tries more than eight unique widths and refuses finitely', () => {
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
      charts: [{ chartId: 'one', height: 1030 }],
      defaultWidth: 1920,
      policy: 'content',
      pages: 24,
      metadataBytes: MANAGED_EXPORT_LIMITS.maxMetadataBytes,
      recompute: () => ({ charts: [{ chartId: 'one', height: 1030 }], labelsFit: true, pdfFloorOk: true }),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.workingBytes).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes)
    // The metadata is part of the priced document, not ignored.
    expect(plan.metadataBytes).toBe(MANAGED_EXPORT_LIMITS.maxMetadataBytes)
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
    // Task 165 repair: the plan deep-detaches its geometry, so the planned figure is
    // an equal, frozen copy — never the caller's object by reference.
    expect(plan.charts[0].figure).toEqual(figure)
    expect(plan.charts[0].figure).not.toBe(figure)
    expect(Object.isFrozen(plan.charts[0].figure)).toBe(true)
    expect(Object.isFrozen(figure)).toBe(false)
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

/**
 * The recorded compiled geometry of the REAL headed eleven-family PDF document
 * (task 165 `repair_4d8ce734`).
 *
 * The export seam compiles every family at the candidate width and pins the settled
 * `layout.height`; the recording lives in `src/test/managedExportRealFixture.ts`
 * (`recordedTotal` / `recordedFloor`), measured at every 1 px width from 1600 down to
 * 1240 together with the real page planner's verdict. It is a recorded COMPILER
 * OUTPUT, not a rule restated here: the "the recorded content geometry is the real
 * compiler output" case at the bottom of this file re-measures the real compiler and
 * the real page planner and fails if the recording drifts, so a stale recording
 * cannot make this suite pass.
 *
 * The recording is what makes the defect visible: a width can total MORE than the
 * height of the narrower width below it, and the feasible width beside the 1276
 * stroke is 1275 (9360 px) rather than the taller 9599 px frame.
 */
const RECORDED_CHARTS = Array.from({ length: 11 }, (_, index) => ({ chartId: `family-${index + 1}`, height: 650 }))

/**
 * One recorded attempt, reported the way the export seam reports it.
 *
 * The recording is the document's SUMMED geometry; it is split across the eleven
 * families by a fixed rule so the plan's own per-chart accounting reproduces the
 * measured total exactly. No per-chart height is asserted against a constant.
 */
function recordedRecompute(width: number) {
  const total = recordedTotal(width)
  const base = Math.floor(total / RECORDED_CHARTS.length)
  const remainder = total - base * RECORDED_CHARTS.length
  return {
    charts: RECORDED_CHARTS.map((chart, index) => ({
      chartId: chart.chartId,
      height: base + (index < remainder ? 1 : 0),
    })),
    labelsFit: true,
    pdfFloorOk: recordedFloor(width),
  }
}

type PlanInput = Parameters<typeof planManagedExportRender>[0]

/**
 * Run one content plan over the recorded geometry and report every width it
 * recompiled, in call order.
 *
 * Every content case asserts this list instead of assuming a strictly decreasing
 * order: the bracket refinement may backtrack upward inside the caller's ceiling.
 */
function recordedPlan(overrides: Partial<Omit<PlanInput, 'charts' | 'recompute'>> = {}) {
  const seen: number[] = []
  const plan = planManagedExportRender({
    charts: RECORDED_CHARTS,
    defaultWidth: 1600,
    policy: 'content',
    pages: 12,
    ...overrides,
    recompute: (width) => { seen.push(width); return recordedRecompute(width) },
  })
  return { plan, seen }
}

/**
 * The pre-repair candidate list for a starting height: the resource estimate of the
 * FIRST compiled height, then the halving widths derived from it (the exported
 * {@link contentWidthCandidates} rule the old search followed).
 */
function estimateBaseline(startingHeight: number, expected: readonly number[]): number[] {
  const candidates = contentWidthCandidates(DEFAULT_WIDTH, startingHeight)
  expect(candidates).toEqual(expected)
  return candidates
}

describe('planManagedExportRender — the observed 1600 start refines into the nearby feasible bracket', () => {
  it('confirms the recorded premise: 1600 and 1304 both exceed the unchanged job cap', () => {
    expect(recordedTotal(1600)).toBe(9211)
    expect(recordedDecoded(1600)).toBe(58_950_400)
    expect(recordedDecoded(1600)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // The old search's next candidate: the derived floor(cap / (4 x 9211)) = 1302
    // clamped below the starting width, then halved to 651 without re-deriving.
    expect(recordedTotal(1304)).toBe(9360)
    expect(recordedDecoded(1304)).toBe(48_821_760)
    expect(recordedDecoded(1304)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(recordedTotal(1300)).toBe(9599)
    expect(recordedTotal(1282)).toBe(9360)
    expect(recordedDecoded(1282)).toBe(47_998_080)
  })

  it('refines the 1600 failure into the feasible band besides 1304 instead of halving to 652', () => {
    const { plan, seen } = recordedPlan()
    // Deterministic: the caller's width, its own resource estimate, then the upward
    // bisection of the bracket the passing 1282 opens (1292, 1287, 1284, 1283 - every
    // one a real recompilation, each narrower than the caller's width).
    expect(seen).toEqual([1600, 1302, 1282, 1292, 1287, 1284, 1283])
    // The old frozen list halved away from the failure: no attempt is anywhere near
    // 652, and every attempt stays inside the caller's ceiling.
    expect(seen).not.toContain(652)
    expect(seen.every((width) => width <= 1600)).toBe(true)
    expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // 1302 is the estimate of the caller's own height and still FAILS at 48.7 M; 1282
    // is the widest width the search then MEASURED as feasible — 47,998,080 decoded,
    // under the unchanged cap — whereas 1300 is a taller 9599 px stroke, 1304 spends
    // 48,821,760 and 1283 spends 48,035,520, all over it. Nothing near the halved 652
    // is ever attempted.
    expect(plan.width).toBe(1282)
    expect(plan.plannedDecodedPixels).toBe(47_998_080)
    expect(plan.plannedDecodedPixels).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(recordedDecoded(plan.width)).toBeLessThan(recordedDecoded(1304))
    expect(recordedDecoded(1304)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(plan.totalLogicalHeight).toBe(9360)
    // Every unchanged bound still holds at the chosen geometry.
    for (const chart of plan.charts) {
      expect(chart.width).toBe(plan.width)
      expect(chart.height).toBeGreaterThan(0)
      expect(chart.width * chart.height * MANAGED_EXPORT_LIMITS.imageScale ** 2)
        .toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerImage)
    }
    expect(plan.scale).toBe(2)
    expect(plan.workingBytes).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes)
  })

  it('still succeeds at once from the 1280 start the public command already accepted', () => {
    const { plan, seen } = recordedPlan({ defaultWidth: 1280 })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.width).toBe(1280)
    expect(plan.plannedDecodedPixels).toBe(47_923_200)
    expect(plan.plannedDecodedPixels).toBeLessThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // The caller's width passes and nothing above it can be wider: the accepted width
    // is the ceiling itself, so the search spends exactly one compile.
    expect(seen).toEqual([1280])
    expect(plan.width).toBe(1280)
    expect(seen.every((width) => width <= 1280)).toBe(true)
  })

  it('never compiles a width twice and counts the starting width once', () => {
    const { seen } = recordedPlan()
    expect(new Set(seen).size).toBe(seen.length)
    expect(seen.filter((width) => width === 1600)).toHaveLength(1)
    expect(seen[0]).toBe(1600)
  })

  it('lands on the feasible side of a recorded discontinuity where a smaller width is TALLER', () => {
    // The recorded geometry wraps one band per parity stroke: the width 1276 totals
    // 9599 px while its narrower neighbour 1275 totals 9360 px, and 1275 fits the cap
    // while 1276 does not. The conclusion depends on measuring that neighbour.
    expect(recordedTotal(1276)).toBe(9599)
    expect(recordedTotal(1275)).toBe(9360)
    expect(recordedDecoded(1276)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(recordedDecoded(1275)).toBe(47_736_000)
    expect(recordedDecoded(1275)).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)

    // Measured: the 1269 frame fits (47,511,360) even though the wider 1276 stroke
    // above it does not, so the discontinuity decides which of the walked widths may
    // be accepted.
    expect(recordedDecoded(1269)).toBe(47_511_360)
    expect(recordedTotal(1276)).toBe(9599)
    expect(recordedDecoded(1276)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)

    const { plan, seen } = recordedPlan({ defaultWidth: 1276 })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // 1276's own resource estimate (1250) sits below the readable floor, so the observed
    // transition bracket compiles 1263 first; the backtrack then climbs the bracket to
    // the widest measured pass on the feasible side of the 1276 stroke.
    expect(seen).toEqual([1276, 1250, 1263, 1269, 1272, 1274, 1275])
    expect(new Set(seen).size).toBe(seen.length)
    expect(seen.every((width) => width <= 1276)).toBe(true)
    expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    // The accepted frame is the widest measured width on the feasible side.
    expect(plan.width).toBe(1275)
    expect(plan.plannedDecodedPixels).toBe(47_736_000)
    expect(plan.totalLogicalHeight).toBe(9360)
  })

  it('derives the step from the failure heights instead of a frozen first height', () => {
    // Measured: the 1360 stroke totals 9599 px. Its own estimate is 1250 px, whereas
    // the OLD list's frozen estimate from the FIRST height (1302 px) skips the entire
    // feasible band the failure actually sits above.
    expect(recordedTotal(1360)).toBe(9599)
    expect(firstContentWidth(recordedTotal(1360), 1360)).toBe(1250)
    const frozen = estimateBaseline(recordedTotal(DEFAULT_WIDTH), [1302, 651, 434, 325, 260, 217, 186, 162])
    expect(frozen).not.toContain(1250)

    const { plan, seen } = recordedPlan({ defaultWidth: 1360 })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // The FIRST step after the failure is the estimate of the failure's own height...
    expect(seen.slice(0, 2)).toEqual([1360, 1250])
    // ...and the backtrack then climbs to the widest feasible width in the bracket.
    expect(plan.width).toBe(1282)
    expect(plan.plannedDecodedPixels).toBe(47_998_080)
    expect(new Set(seen).size).toBe(seen.length)
    expect(seen.every((width) => width <= 1360)).toBe(true)
    expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
  })

  it('backtracks upward inside the ceiling for every recorded start', () => {
    // The old strictly-decreasing order is superseded: once a width passes, the search
    // probes UPWARD through the bracket it bounds. What stays invariant is the ceiling,
    // the uniqueness of every compiled width and the eight-attempt budget.
    for (const defaultWidth of [1600, 1440, 1363, 1360, 1320, 1304, 1300, 1296, 1292, 1290, 1288, 1287, 1284, 1280, 1276, 1264]) {
      const { plan, seen } = recordedPlan({ defaultWidth })
      expect(plan.kind).toBe('planned')
      if (plan.kind !== 'planned') return
      expect(new Set(seen).size).toBe(seen.length)
      expect(seen[0]).toBe(defaultWidth)
      // A widening step is possible, but never past the caller's starting width.
      expect(seen.every((width) => width <= defaultWidth)).toBe(true)
      expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
      // The accepted width is always one the search really compiled and measured.
      expect(seen).toContain(plan.width)
      expect(recordedDecoded(plan.width)).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    }
  })

  it('backtracks upward from the low estimate toward the widest feasible width', () => {
    // Measured: the 1360 stroke totals 9599 px, so its own resource estimate is 1250 —
    // far below the widest frame the data supports. The 1282 and 1275 frames both fit
    // (47,998,080 and 47,736,000 decoded) and the page planner places them.
    expect(recordedTotal(1360)).toBe(9599)
    expect(firstContentWidth(recordedTotal(1360), 1360)).toBe(1250)
    expect(recordedDecoded(1282)).toBe(47_998_080)
    expect(recordedDecoded(1275)).toBe(47_736_000)
    expect(recordedFloor(1282)).toBe(true)
    expect(recordedFloor(1275)).toBe(true)

    const { plan, seen } = recordedPlan({ defaultWidth: 1360 })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // The descent reaches the estimate (1250, below the readable floor); the observed
    // transition then compiles 1305 and 1282 passes, and the search BACKTRACKS upward,
    // bisecting the bracket between that pass and the failing 1305.
    expect(seen).toEqual([1360, 1250, 1305, 1282, 1293, 1287, 1284, 1283])
    // A widening step is a real recompilation: it rises after a pass, and it never
    // exceeds the caller's starting width.
    const rises = seen.filter((width, index) => index > 0 && width > seen[index - 1])
    expect(rises.length).toBeGreaterThan(0)
    expect(seen.every((width) => width <= 1360)).toBe(true)
    expect(new Set(seen).size).toBe(seen.length)
    expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    // The accepted frame is the widest feasible width this document supports, not the
    // estimate the descent happened to land on.
    expect(plan.width).toBe(1282)
    expect(plan.plannedDecodedPixels).toBe(47_998_080)
    expect(plan.width).toBeGreaterThan(firstContentWidth(recordedTotal(1360), 1360))
  })

  it('finds the widest feasible width from every start that misses it on the descent', () => {
    // Measured: these starts step to an estimate of 1250 (or accept 1282 from 1600)
    // while the document is feasible up to 1282. The backtrack must recover 1282.
    for (const defaultWidth of [1600, 1440, 1360, 1300, 1304, 1292]) {
      const { plan, seen } = recordedPlan({ defaultWidth })
      expect(plan.kind).toBe('planned')
      if (plan.kind !== 'planned') return
      expect(seen[0]).toBe(defaultWidth)
      expect(seen.every((width) => width <= defaultWidth)).toBe(true)
      expect(new Set(seen).size).toBe(seen.length)
      expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
      expect({ start: defaultWidth, width: plan.width }).toEqual({ start: defaultWidth, width: 1282 })
    }
    // A start BELOW 1282 cannot reach it: the caller's ceiling is a hard bound.
    const below = recordedPlan({ defaultWidth: 1264 })
    expect(below.plan.kind).toBe('planned')
    if (below.plan.kind !== 'planned') return
    expect(below.seen.every((width) => width <= 1264)).toBe(true)
    expect(below.plan.width).toBe(1263)
  })

  it('accepts only a measured pass and is deterministic when the budget cannot resolve the bracket', () => {
    // F2, the disclosed limitation, pinned on the REAL recording rather than as prose.
    //
    // ACCEPTANCE RULE: the accepted plan is the widest width the search MEASURED as
    // passing. It equals the widest feasible width whenever the eight-attempt budget can
    // resolve the bracket around it; when the bracket is too wide for the remaining
    // attempts the search stops on a measured pass instead of claiming an unmeasured
    // width. Both halves are asserted below.

    // (a) The budget bounds the search: from a start whose whole band fails readability
    // every attempt is a real compile and the budget is spent exactly, with no pass.
    const hopeless = recordedPlan({ defaultWidth: 1253 })
    expect(hopeless.plan.kind).toBe('refused')
    expect(hopeless.seen).toHaveLength(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(new Set(hopeless.seen).size).toBe(CONTENT_HEIGHT_CANDIDATE_LIMIT)

    // (b) A start whose bracket is wider than the remaining budget still accepts only a
    // width it measured. From 1360 the descent's estimate 1250 is below the readable
    // floor; the observed transition compiles 1305 (failing) and 1282 (passing) and opens
    // (1282, 1305]. That 23-wide bracket cannot be bisected to every integer in the four
    // remaining attempts, so the accepted width is a measured pass — deterministically
    // the same one each run.
    const first = recordedPlan({ defaultWidth: 1360 })
    const second = recordedPlan({ defaultWidth: 1360 })
    expect(second.seen).toEqual(first.seen)
    expect(first.plan.kind).toBe('planned')
    if (first.plan.kind !== 'planned') return
    expect(new Set(first.seen).size).toBe(first.seen.length)
    expect(first.seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(first.seen.every((width) => width <= 1360)).toBe(true)
    // The accepted width is one the search really compiled and measured as passing.
    expect(first.seen).toContain(first.plan.width)
    expect(recordedDecoded(first.plan.width)).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // On this document the bracket happens to be resolved fully: the accepted width IS
    // the widest feasible width (1282). That is the guarantee when the budget suffices...
    expect(first.plan.width).toBe(1282)
    // ...and it is a MEASURED outcome, not an assumption: 1283 above it was compiled and
    // is over the cap, which is exactly why the bracket cannot rise past 1282.
    expect(recordedDecoded(1283)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(first.seen).toContain(1283)
  })

  it('refuses finitely with zero renders when eight genuine attempts cannot fit', () => {
    // The real document below 1254 reports the PDF 9 pt floor failure, so every
    // attempt in that band is rejected on readability, not resources.
    const { plan, seen } = recordedPlan({ defaultWidth: 1253 })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.reason).toBe('readability_limit')
    expect(plan.evidence.failingConstraint).toBe('pdf_floor')
    expect(plan.evidence.candidatesTried).toBe(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(seen).toHaveLength(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(new Set(seen).size).toBe(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    // The refusal reports the readability predicates it really ran.
    expect(plan.evidence.predicates).toEqual(['labels_incomplete', 'pdf_floor'])
    expect(Object.isFrozen(plan)).toBe(true)
    expect(Object.isFrozen(plan.evidence)).toBe(true)
  })

  it('keeps the planned geometry immutable', () => {
    const { plan } = recordedPlan()
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(Object.isFrozen(plan)).toBe(true)
    expect(Object.isFrozen(plan.charts)).toBe(true)
    expect(Object.isFrozen(plan.charts[0])).toBe(true)
    expect(() => { (plan as { width: number }).width = 1 }).toThrow()
    expect(() => { (plan.charts[0] as { height: number }).height = 1 }).toThrow()
  })
})

/**
 * The pre-first-pass transition (task 165 `repair_68142d3b`, Codex review 68142d3b).
 *
 * The delivered descent steps every failure to its OWN resource estimate and the
 * delivered backtrack climbs up from a PASS. Neither refines the interval a descent
 * OPENS when it crosses out of a resource failure into a readability failure: from 1600
 * the estimate lands on 1200 (still over the 48,000,000 job cap), whose own estimate is
 * 1090 — a width that is CHEAP enough but whose printed text misses the 9 pt floor. The
 * pre-repair planner then kept stepping down to 1000 and walked single pixels (999, 998,
 * 997, 996) without ever compiling the readable 1100..1199 band, and refused.
 *
 * The rule under test is the OBSERVED bracket, never a fixture width: after a resource
 * failure at W the descent probes an estimate E < W; when E fails readability the
 * readable candidate lies in the interval (E, W) the two measurements just bounded, and
 * its midpoint is compiled next. Here that midpoint is (1090 + 1200) / 2 = 1145, and the
 * same planner started at 1150 admits at 47,840,000 decoded pixels.
 *
 * This is a BOUNDED heuristic: it resolves the transitions it compiles, not every
 * disconnected feasible island and never the global optimum.
 */
const BRACKET_HEIGHT_RULE = {
  /** At or above this width one chart is this tall... */
  wide: { minWidth: 1400, height: 1000 },
  /** ...between this band and `wide`... */
  middle: { minWidth: 1200, height: 1100 },
  /** ...between this band and `middle` (the readable floor)... */
  inner: { minWidth: 1100, height: 1040 },
  /** ...and below the floor band, taller AND unreadable. */
  below: { height: 1200 },
} as const
const BRACKET_READABLE_FLOOR = BRACKET_HEIGHT_RULE.inner.minWidth
const BRACKET_CHARTS = Array.from({ length: 10 }, (_, index) => ({ chartId: `bracket-${index}`, height: BRACKET_HEIGHT_RULE.wide.height }))

function bracketHeight(width: number): number {
  if (width >= BRACKET_HEIGHT_RULE.wide.minWidth) return BRACKET_HEIGHT_RULE.wide.height
  if (width >= BRACKET_HEIGHT_RULE.middle.minWidth) return BRACKET_HEIGHT_RULE.middle.height
  if (width >= BRACKET_HEIGHT_RULE.inner.minWidth) return BRACKET_HEIGHT_RULE.inner.height
  return BRACKET_HEIGHT_RULE.below.height
}

/** What the OBSERVED document costs at a width, independently of the plan. */
function bracketDecoded(width: number): number {
  return width * bracketHeight(width) * BRACKET_CHARTS.length * MANAGED_EXPORT_LIMITS.imageScale ** 2
}

/** The widest readable width this synthetic document admits, derived from the rule. */
function bracketWidestFeasible(): number {
  let widest = 0
  for (let width = BRACKET_READABLE_FLOOR; width <= DEFAULT_WIDTH; width += 1) {
    if (bracketDecoded(width) <= MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob) widest = width
  }
  return widest
}

function bracketRecompute(width: number) {
  const height = bracketHeight(width)
  return {
    charts: BRACKET_CHARTS.map((chart) => ({ chartId: chart.chartId, height })),
    labelsFit: true,
    pdfFloorOk: width >= BRACKET_READABLE_FLOOR,
  }
}

function bracketPlan(overrides: Partial<Omit<PlanInput, 'charts' | 'recompute'>> = {}) {
  const seen: number[] = []
  const plan = planManagedExportRender({
    charts: BRACKET_CHARTS,
    defaultWidth: DEFAULT_WIDTH,
    policy: 'content',
    pages: 1,
    ...overrides,
    recompute: (width) => { seen.push(width); return bracketRecompute(width) },
  })
  return { plan, seen }
}

describe('planManagedExportRender — the pre-pass failure bracket is refined (task 165 repair_68142d3b)', () => {
  it('refines the observed resource-to-readability transition before descending further', () => {
    const widestFeasible = bracketWidestFeasible()
    expect(widestFeasible).toBeGreaterThanOrEqual(BRACKET_READABLE_FLOOR)
    expect(bracketDecoded(widestFeasible)).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(bracketDecoded(widestFeasible + 1)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)

    const { plan, seen } = bracketPlan()
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.width).toBeLessThanOrEqual(widestFeasible)
    expect(plan.width).toBeGreaterThanOrEqual(BRACKET_READABLE_FLOOR)
    expect(bracketDecoded(plan.width)).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // The plan reports the geometry it measured, not a formula.
    expect(plan.totalLogicalHeight).toBe(bracketHeight(plan.width) * BRACKET_CHARTS.length)
    expect(plan.plannedDecodedPixels).toBe(bracketDecoded(plan.width))

    // The observed transition: a RESOURCE failure directly above a READABILITY failure.
    const stepTo = seen[1]
    const transition = seen[2]
    expect(bracketDecoded(stepTo)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(stepTo).toBeGreaterThan(BRACKET_READABLE_FLOOR)
    expect(transition).toBeLessThan(BRACKET_READABLE_FLOOR)
    expect(transition).toBeGreaterThanOrEqual(1)
    expect(transition).toBeLessThan(stepTo)
    // The transition's midpoint is compiled NEXT: the readable midpoint of the interval the
    // two measurements bounded, neither of the two ends, never a fixture literal.
    const midpoint = Math.floor((transition + stepTo) / 2)
    expect(midpoint).toBeGreaterThanOrEqual(BRACKET_READABLE_FLOOR)
    expect(midpoint).toBeLessThan(stepTo)
    expect(seen[3]).toBe(midpoint)
    // The pre-repair sequence walked the unreadable widths down one pixel at a time.
    expect(seen).toContain(plan.width)
    expect(new Set(seen).size).toBe(seen.length)
    expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(seen.every((width) => width <= DEFAULT_WIDTH)).toBe(true)
  })

  it('admits the same document at once when the caller starts inside the bracket', () => {
    const widestFeasible = bracketWidestFeasible()
    const initial = Math.max(BRACKET_READABLE_FLOOR, widestFeasible - (widestFeasible - BRACKET_READABLE_FLOOR) / 2 | 0)
    const { plan, seen } = bracketPlan({ defaultWidth: initial })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // A feasible start whose OWN estimate also passes is accepted on the first compile.
    expect(plan.width).toBe(initial)
    expect(plan.plannedDecodedPixels).toBe(bracketDecoded(initial))
    expect(plan.plannedDecodedPixels).toBeLessThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(seen).toEqual([initial])
  })

  it('never compiles the transition width twice and keeps the eight-attempt budget', () => {
    const { plan, seen } = bracketPlan()
    expect(plan.kind).toBe('planned')
    expect(seen[0]).toBe(DEFAULT_WIDTH)
    expect(seen.filter((width) => width === DEFAULT_WIDTH)).toHaveLength(1)
    expect(new Set(seen).size).toBe(seen.length)
    expect(seen.length).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
  })

  it('still refuses finitely when the whole ladder is unreadable', () => {
    // Every width below the readable floor: the transition is refined, finds no readable
    // midpoint, and the descent continues to the unchanged eight-attempt refusal.
    const { plan, seen } = bracketPlan({ defaultWidth: BRACKET_READABLE_FLOOR - 1 })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.reason).toBe('readability_limit')
    expect(plan.evidence.failingConstraint).toBe('pdf_floor')
    expect(plan.evidence.candidatesTried).toBe(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(seen).toHaveLength(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(new Set(seen).size).toBe(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(seen.every((width) => width < BRACKET_READABLE_FLOOR)).toBe(true)
  })
})

/*
 * The recording above is only trustworthy while it still equals what the REAL compiler
 * produces. These two cases re-run the export seam's own rule — compile every family at
 * the candidate width in a `content` viewport, pin the settled height, read the pinned
 * height — and the real `planManagedPdfPages` over the captured real document at every
 * 1 px width the search explores. A compiler or page-planner change that moves the
 * geometry fails here rather than silently weakening every case in this file.
 *
 * The sweep recompiles eleven figures at 361 widths with the real compiler, so it gets
 * its own generous budget instead of the suite default.
 */

function compiled(input: ManagedExportCaptureInput): {
  snapshot: ManagedExportSnapshotV1
  binding: ManagedExportCaptureInput['binding']
  positions: ManagedExportSnapshotV1['positions']
  input: ManagedExportCaptureInput
} {
  const captured = captureManagedExportSnapshot(input, { kind: 'pdf' })
  if (!('snapshot' in captured)) throw new Error('the real fixture capture refused')
  const snapshot = captured.snapshot
  return {
    snapshot,
    binding: input.binding,
    positions: snapshot.positions.filter(
      (position) => position.kind === 'chart' && snapshot.results[position.chartId] !== undefined,
    ),
    input,
  }
}

/** The pinned per-family geometry the export seam reports for one width. */
function geometryAt(
  context: ReturnType<typeof compiled>,
  width: number,
): { chartId: string; width: number; height: number }[] {
  const { snapshot, binding } = context
  const presentation: ManagedV2FigureInput = {
    paletteId: snapshot.metadata.palette_id,
    dimensionMode: snapshot.metadata.dimension_mode,
    measureLabel: snapshot.metadata.labels?.measure ?? null,
  }
  return context.positions.map((position) => {
    const result = snapshot.results[position.chartId]
    const definition = binding.snapshot.charts.find((chart) => chart.id === position.chartId)
    if (!result || !definition) throw new Error(`the real fixture has no ${position.chartId}`)
    if (!isManagedChartDrawable(classifyManagedChart(result, definition))) {
      throw new Error(`the real fixture's ${position.chartId} is not drawable`)
    }
    const discovery = convertManagedChartPresentation(
      definition, result, { ...presentation, viewport: { width, sizing: 'content' } },
      MANAGED_PDF_FIGURE_TYPE, { omitTitle: true },
    ).figure
    const settled = Math.max(1, Math.round(discovery?.layout.height ?? 650))
    const pinned = convertManagedChartPresentation(
      definition, result, { ...presentation, viewport: { width, height: settled } },
      MANAGED_PDF_FIGURE_TYPE, { omitTitle: true },
    ).figure
    return { chartId: position.chartId, width, height: Math.max(1, Math.round(pinned?.layout.height ?? settled)) }
  })
}

describe('the recorded content geometry is the real compiler output', () => {
  const context = compiled(realDenseCapture())

  it('reproduces the measured summed height and page verdict at every width', { timeout: 120_000 }, () => {
    const mismatchedTotals: string[] = []
    const mismatchedFloors: string[] = []
    for (let width = 1600; width >= 1240; width -= 1) {
      const charts = geometryAt(context, width)
      const total = charts.reduce((sum, chart) => sum + chart.height, 0)
      if (total !== recordedTotal(width)) mismatchedTotals.push(`${width}: compiled ${total}, recorded ${recordedTotal(width)}`)
      const plan = planManagedPdfPages({
        snapshot: context.snapshot,
        binding: context.binding,
        charts: Object.fromEntries(charts.map((chart) => [chart.chartId, {
          width: chart.width, height: chart.height,
          // The natural printed size the encoder executes for the PDF profile.
          labelPt: 12.75,
        }])),
        title: 'x',
        context: managedPdfSnapshotContext(context.snapshot),
      })
      if (plan.ok !== recordedFloor(width)) mismatchedFloors.push(`${width}: page plan ${plan.ok ? 'accepted' : plan.reason}`)
    }
    expect(mismatchedTotals).toEqual([])
    expect(mismatchedFloors).toEqual([])
  })

  it('records the discontinuity that defeats a strictly decreasing search', () => {
    // Re-measured from compiled geometry: a wrapping stroke is TALLER than the width
    // beside it, and only the neighbour fits the unchanged job cap.
    expect(recordedTotal(1275)).toBeLessThan(recordedTotal(1276))
    expect(recordedTotal(1277)).toBeLessThan(recordedTotal(1276))
    expect(recordedDecoded(1275)).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    expect(recordedDecoded(1276)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // The same cadence above the band: 1300 is a stroke, 1301 is not.
    expect(recordedTotal(1300)).toBeGreaterThan(recordedTotal(1301))
    expect(recordedDecoded(1300)).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    // The two starting points the review measured stay exactly as recorded.
    expect(recordedDecoded(1600)).toBe(58_950_400)
    expect(recordedDecoded(1280)).toBe(47_923_200)
    expect(recordedFloor(1253)).toBe(false)
    expect(recordedFloor(1254)).toBe(true)
  })
})
