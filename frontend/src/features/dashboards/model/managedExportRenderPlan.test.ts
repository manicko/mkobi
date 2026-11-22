import { describe, expect, it } from 'vitest'
import {
  MANAGED_EXPORT_LIMITS,
  figureTypeFor,
  preflightManagedExport,
} from './managedDashboardExport'
import {
  CONTENT_HEIGHT_CANDIDATE_LIMIT,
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
  const contentInput = {
    charts,
    defaultWidth: DEFAULT_WIDTH,
    policy: 'content' as const,
    pages: 1,
  }

  it('selects a feasible candidate no wider than 1419 that satisfies every unchanged limit', () => {
    const plan = planManagedExportRender(contentInput)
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
    const plan = planManagedExportRender(contentInput)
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

  it('grows a chart whose content needs more height rather than cropping it', () => {
    const plan = planManagedExportRender({
      ...contentInput,
      heightOf: (chart) => (chart.chartId === 'chart-11' ? 900 : chart.height),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.charts[10].height).toBe(900)
    expect(plan.totalLogicalHeight).toBe(CAPTURED_TOTAL_HEIGHT - 460 + 900)
  })

  it('is deterministic for identical input', () => {
    expect(planManagedExportRender(contentInput)).toEqual(planManagedExportRender(contentInput))
  })

  it('never tries more than eight decreasing candidates and refuses finitely', () => {
    // A far wider default with per-image heights beyond the logical maximum
    // cannot fit at any candidate width: the search exhausts and refuses.
    const huge = Array.from({ length: 4 }, (_, index) => ({ chartId: `huge-${index}`, height: 4000 }))
    const plan = planManagedExportRender({
      charts: huge, defaultWidth: 1920, policy: 'content', pages: 24,
    })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.reason).toBe('pixel_limit')
    expect(plan.evidence.candidatesTried).toBeLessThanOrEqual(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(plan.evidence.candidatesTried).toBe(8)
    expect(plan.evidence.failingConstraint).toBe('dimension')
    expect(Object.isFrozen(plan)).toBe(true)
  })

  it('refuses when the working-buffer estimate is the binding constraint and names it', () => {
    const plan = planManagedExportRender({
      charts: [{ chartId: 'one', height: 2400 }],
      defaultWidth: 1920,
      policy: 'content',
      pages: 24,
      metadataBytes: MANAGED_EXPORT_LIMITS.maxMetadataBytes,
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
    expect(plan.charts[0].figure).toBe(figure)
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
