import { describe, expect, it } from 'vitest'
import { planManagedExportRender } from './managedExportRenderPlan'
import {
  MANAGED_EXPORT_LIMITS,
  estimateManagedExportWorkingBytes,
} from './managedExportGeometryPolicy'
import { preflightManagedExport } from './managedDashboardExport'

/**
 * Task 165 repair — the pure planner consumes the one shared estimator.
 *
 * The codex/61 recheck measured a 1600 x 1000 one-chart plan reporting
 * 99,115,264 B while the shared model reports 105,508,864 B (a 6,393,600 B gap
 * for that chart). The gap is `P - 4 * width` — the largest-image encoding
 * workspace the private `overhead + images * 5` formula never charged — so the
 * gap is NOT a constant. Every assertion here therefore compares the plan with
 * the estimator over the plan's own real per-chart sizes, never with a literal
 * or with the defective shape.
 */
describe('task 165 repair — the planner shares one estimator', () => {
  /** What the shared estimator prices for exactly these planned charts. */
  function expectedForPlan(charts: readonly { width: number; height: number }[], metadataBytes = 0): number {
    return estimateManagedExportWorkingBytes({
      images: charts.map((chart) => ({ width: chart.width, height: chart.height })),
      metadataBytes,
      encodedBytesRetained: 0,
    })
  }

  it('reports for a one-chart plan exactly what the shared estimator reports for it', () => {
    const plan = planManagedExportRender({
      charts: [{ chartId: 'g01', height: 1000 }],
      defaultWidth: 1600,
      policy: 'fixed',
      pages: 1,
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    const legacy = estimateManagedExportWorkingBytes({
      width: plan.charts[0].width, height: plan.charts[0].height, imageCount: 1,
      metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0,
    })
    expect(plan.workingBytes).toBe(legacy)
    expect(plan.workingBytes).toBe(expectedForPlan(plan.charts))
    // For any chart taller than one pixel the recheck's defect under-priced the
    // job (it charged the encoding workspace over the document, minus one image
    // width): the corrected plan is strictly above it.
    const defect = 4 * plan.width + MANAGED_EXPORT_LIMITS.maxPdfBytes
      + 5 * plan.charts[0].width * plan.charts[0].height * MANAGED_EXPORT_LIMITS.imageScale ** 2
    expect(plan.workingBytes).toBeGreaterThan(defect)
  })

  it('prices heterogeneous heights per image, not as max-height x count', () => {
    // Content mode settles three genuinely different heights at the chosen width.
    const heights: Readonly<Record<string, number>> = { a: 400, b: 800, c: 200 }
    const plan = planManagedExportRender({
      charts: Object.keys(heights).map((chartId) => ({ chartId, height: 100 })),
      defaultWidth: 1600,
      policy: 'content',
      pages: 1,
      recompute: () => ({
        charts: Object.keys(heights).map((chartId) => ({ chartId, height: heights[chartId] })),
        labelsFit: true,
        pdfFloorOk: true,
      }),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.charts.map((chart) => chart.height).sort((left, right) => left - right)).toEqual([200, 400, 800])
    expect(plan.workingBytes).toBe(expectedForPlan(plan.charts))
    // The `tallest x count` surrogate the recheck rejected must be measurably larger.
    const tallest = Math.max(...plan.charts.map((chart) => chart.height))
    const surrogate = estimateManagedExportWorkingBytes({
      width: plan.width, height: tallest, imageCount: plan.charts.length,
      metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0,
    })
    expect(surrogate).toBeGreaterThan(plan.workingBytes)
  })

  it('gives an empty document the same fixed overhead at any width', () => {
    const at1600 = planManagedExportRender({ charts: [], defaultWidth: 1600, policy: 'fixed', pages: 1 })
    const at1800 = planManagedExportRender({ charts: [], defaultWidth: 1800, policy: 'fixed', pages: 1 })
    expect(at1600.kind).toBe('planned')
    expect(at1800.kind).toBe('planned')
    if (at1600.kind !== 'planned' || at1800.kind !== 'planned') return
    expect(at1600.workingBytes).toBe(expectedForPlan([]))
    expect(at1800.workingBytes).toBe(at1600.workingBytes)
  })

  it('carries the corrected estimate into the refusal evidence of a resource refusal', () => {
    // Seven legally-sized charts whose cumulative pixels breach the 48M job cap
    // (7 x 1600 x 1200 x 4 = 53,760,000): the refusal must still report the
    // corrected working-buffer figure for that exact attempt, so the plan and the
    // estimator never disagree on the job they just refused.
    const heights = [1200, 1200, 1200, 1200, 1200, 1200, 1200] as const
    const plan = planManagedExportRender({
      charts: heights.map((height, index) => ({ chartId: `chart-${index}`, height })),
      defaultWidth: 1600,
      policy: 'fixed',
      pages: 1,
    })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.evidence.failingConstraint).toBe('job_pixels')
    expect(plan.evidence.workingBytes)
      .toBe(expectedForPlan(heights.map((height) => ({ width: 1600, height }))))
  })

  it('keeps a planned chart inside the shared estimator admission row it now shares', () => {
    // The same estimator decides `preflightManagedExport`; a plan that admits
    // must therefore preflight its own single-image budget for any one chart.
    const plan = planManagedExportRender({
      charts: [{ chartId: 'g11', height: 2400 }],
      defaultWidth: 1600,
      policy: 'fixed',
      pages: 24,
      metadataBytes: MANAGED_EXPORT_LIMITS.maxMetadataBytes,
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    for (const chart of plan.charts) {
      expect(preflightManagedExport({
        width: chart.width, height: chart.height, imageCount: 1,
        metadataBytes: plan.metadataBytes, pageCount: plan.pages, encodedBytesRetained: 0,
      })).toBeNull()
    }
  })
})
