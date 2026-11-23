import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { convertManagedChartPresentation } from '../ui/charts/managedChartConversion'
import { MANAGED_PDF_FIGURE_TYPE } from '../ui/charts/managedChartFigureType'
import {
  CONTENT_HEIGHT_CANDIDATE_LIMIT,
  planManagedExportRender,
  type ManagedRenderPlanInput,
} from './managedExportRenderPlan'
import {
  MANAGED_PDF_TYPE,
  managedFigurePlacedLabelPt,
  planManagedPdfPages,
} from './managedDashboardPdfPlan'
import { captureManagedExportSnapshot, figureTypeFor } from './managedDashboardExport'
import { MANAGED_EXPORT_LIMITS } from './managedExportGeometryPolicy'
import { captureInput, chartResult, marketVolume, structureScatter } from '../../../test/managedExportFixture'

/**
 * Task 165 repair — the four findings the Codex batch review reopened on
 * `b74397e0`:
 *   1. the empty/status-only path bypassed width, page and metadata validation;
 *   2. `planned()` kept the caller's figure by reference, so the frozen plan was
 *      shallow and both objects aliased each other;
 *   3. a content plan could succeed with no readability witness at all;
 *   4. the pure planner imported runtime policy from its consuming command module,
 *      forming an import cycle.
 *
 * Every case here uses the real compiler and the real PDF page planner, never a
 * fake callback, as the review demands.
 */

describe('task 165 repair — validation runs on every path', () => {
  it('refuses an empty document with width 0, 25 pages and oversized metadata', () => {
    // The exact probe shape the review reproduced: `{kind:'planned', width:0, pages:25}`.
    for (const [label, overrides] of [
      ['width 0', { defaultWidth: 0 }],
      ['25 pages', { defaultWidth: 1600, pages: 25 }],
      ['oversized metadata', { defaultWidth: 1600, metadataBytes: 1_000_000 }],
    ] as const) {
      const plan = planManagedExportRender({ charts: [], policy: 'content', pages: 1, ...overrides })
      expect({ label, kind: plan.kind }).toEqual({ label, kind: 'refused' })
    }
  })

  it('names the real constraint for each refused empty document', () => {
    const widthZero = planManagedExportRender({ charts: [], defaultWidth: 0 })
    expect(widthZero.kind).toBe('refused')
    if (widthZero.kind !== 'refused') return
    expect(widthZero.evidence.failingConstraint).toBe('dimension')
    expect(widthZero.reason).toBe('pixel_limit')

    const pages = planManagedExportRender({ charts: [], defaultWidth: 1600, pages: 25 })
    expect(pages.kind).toBe('refused')
    if (pages.kind !== 'refused') return
    expect(pages.evidence.failingConstraint).toBe('pages')
    expect(pages.reason).toBe('page_limit')

    const metadata = planManagedExportRender({ charts: [], defaultWidth: 1600, metadataBytes: 1_000_000 })
    expect(metadata.kind).toBe('refused')
    if (metadata.kind !== 'refused') return
    expect(metadata.evidence.failingConstraint).toBe('metadata')
    expect(metadata.reason).toBe('metadata_limit')
  })

  it('still plans a legitimate empty document without dividing by zero', () => {
    for (const policy of ['fixed', 'content'] as const) {
      const plan = planManagedExportRender({ charts: [], defaultWidth: 1600, policy, pages: 1 })
      expect(plan.kind).toBe('planned')
      if (plan.kind !== 'planned') return
      expect(plan.width).toBe(1600)
      expect(plan.totalLogicalHeight).toBe(0)
      expect(plan.plannedDecodedPixels).toBe(0)
      expect(Number.isFinite(plan.workingBytes)).toBe(true)
      expect(plan.charts).toEqual([])
    }
  })

  it('validates an all-status document through the same gate', () => {
    // Status positions carry no drawable chart, so the planner sees `charts: []`.
    const statusOnly = planManagedExportRender({ charts: [], defaultWidth: 0, policy: 'content', pages: 1 })
    expect(statusOnly.kind).toBe('refused')
    if (statusOnly.kind !== 'refused') return
    expect(statusOnly.evidence.failingConstraint).toBe('dimension')
    // The same document at a valid width admits, with no charts and no division.
    const admitted = planManagedExportRender({ charts: [], defaultWidth: 1600, policy: 'content', pages: 1 })
    expect(admitted.kind).toBe('planned')
  })
})

describe('task 165 repair — the plan never aliases caller geometry', () => {
  /** A nested figure with real data/layout arrays, as the compiler produces. */
  function nestedFigure() {
    return convertManagedChartPresentation(
      marketVolume, chartResult(marketVolume.id), { paletteId: 'D', dimensionMode: 'brand' },
      MANAGED_PDF_FIGURE_TYPE,
    ).figure
  }

  it('deep-freezes planned geometry', () => {
    const figure = nestedFigure()
    const plan = planManagedExportRender({
      charts: [{ chartId: 'x', height: 859, figure }], policy: 'fixed', pages: 1,
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    const planned = plan.charts[0].figure as unknown as typeof figure
    expect(Object.isFrozen(planned)).toBe(true)
    expect(Object.isFrozen(planned.layout)).toBe(true)
    expect(Object.isFrozen(planned.data)).toBe(true)
    expect(Object.isFrozen(planned.data[0])).toBe(true)
    for (const annotation of (planned.layout.annotations as unknown[] | undefined) ?? []) {
      expect(Object.isFrozen(annotation)).toBe(true)
    }
  })

  it('does not mutate the plan when the caller mutates its own input', () => {
    const figure = nestedFigure()
    const input: ManagedRenderPlanInput = {
      charts: [{ chartId: 'x', height: 859, figure }], policy: 'fixed', pages: 1,
    }
    const plan = planManagedExportRender(input)
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    const planned = plan.charts[0].figure as unknown as typeof figure
    const admittedHeight = planned.layout.height
    const admittedData = JSON.stringify(planned.data)
    // The caller keeps owning its object and may still mutate it.
    figure.layout.height = 12
    figure.data.push({ type: 'scatter', x: [1], y: [1] })
    expect(planned.layout.height).toBe(admittedHeight)
    expect(JSON.stringify(planned.data)).toBe(admittedData)
  })

  it('does not mutate caller input when the plan is mutated (and the clone is frozen)', () => {
    const figure = nestedFigure()
    const originalHeight = figure.layout.height
    const plan = planManagedExportRender({
      charts: [{ chartId: 'x', height: 859, figure }], policy: 'fixed', pages: 1,
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    const planned = plan.charts[0].figure as unknown as typeof figure
    expect(() => { planned.layout.height = 7 }).toThrow()
    expect(figure.layout.height).toBe(originalHeight)
  })

  it('never freezes caller-owned inputs as a side effect', () => {
    const figure = nestedFigure()
    const charts = [{ chartId: 'x', height: 859, figure }]
    const input: ManagedRenderPlanInput = { charts, policy: 'fixed', pages: 1 }
    const plan = planManagedExportRender(input)
    expect(plan.kind).toBe('planned')
    // The caller's figure, its nested data and layout, the charts array and the
    // input object all stay mutable.
    expect(Object.isFrozen(figure)).toBe(false)
    expect(Object.isFrozen(figure.layout)).toBe(false)
    expect(Object.isFrozen(figure.data)).toBe(false)
    expect(Object.isFrozen(input)).toBe(false)
    expect(Object.isFrozen(charts)).toBe(false)
  })
})

describe('task 165 repair — content success needs a real witness', () => {
  const charts = [{ chartId: 'a', height: 859 }, { chartId: 'b', height: 460 }]

  it('refuses a content plan that supplies no readability witness', () => {
    const plan = planManagedExportRender({ charts, defaultWidth: 1600, policy: 'content', pages: 1 })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.reason).toBe('render_failed')
    expect(plan.evidence.failingConstraint).toBe('labels_incomplete')
    // It must not claim to have run a check it was not given.
    expect(plan.evidence.predicates).toEqual([])
  })

  it('refuses when the caller returns heights but no verdicts', () => {
    const plan = planManagedExportRender({
      charts,
      defaultWidth: 1600,
      policy: 'content',
      pages: 1,
      recompute: () => ({
        charts: charts.map((chart) => ({ chartId: chart.chartId, height: chart.height })),
        labelsFit: undefined as unknown as boolean,
        pdfFloorOk: true,
      }),
    })
    expect(plan.kind).toBe('refused')
  })

  it('keeps fixed and omitted callers working without a witness', () => {
    expect(planManagedExportRender({ charts, defaultWidth: 1600, policy: 'fixed', pages: 1 }).kind).toBe('planned')
    expect(planManagedExportRender({ charts, defaultWidth: 1600, pages: 1 }).kind).toBe('planned')
  })
})

describe('task 165 repair — the pure planner has no command/UI dependency', () => {
  const here = dirname(fileURLToPath(import.meta.url))

  function importsOf(file: string): string[] {
    const source = readFileSync(resolve(here, file), 'utf8')
    const specifiers: string[] = []
    for (const match of source.matchAll(/from\s+['"]([^'"]+)['"]/g)) {
      specifiers.push(match[1])
    }
    for (const match of source.matchAll(/^\s*import\s+['"]([^'"]+)['"]/gm)) specifiers.push(match[1])
    return specifiers
  }

  it('never imports the command module or the React/Plotly graph', () => {
    const forbidden = [/managedDashboardExport$/, /react/, /plotly/i, /\.tsx$/]
    for (const file of ['managedExportRenderPlan.ts', 'managedExportGeometryPolicy.ts']) {
      for (const specifier of importsOf(file)) {
        for (const pattern of forbidden) {
          expect({ file, specifier, forbidden: pattern.source, matched: pattern.test(specifier) })
            .toEqual({ file, specifier, forbidden: pattern.source, matched: false })
        }
      }
    }
  })

  it('depends on no runtime module outside the shared figure-type leaf', () => {
    // The leaf may reference exactly ONE relative module: the shared
    // `managedChartFigureType` leaf, from which it re-exports the typography
    // constants. Those must stay the same objects (the compiler recognises a
    // profile by identity), and that module is itself dependency-free.
    const source = readFileSync(resolve(here, 'managedExportGeometryPolicy.ts'), 'utf8')
    const relative: string[] = []
    for (const line of source.split('\n')) {
      const match = /^\s*(?:import|export)\s.*from\s+['"](\.[^'"]+)['"]/.exec(line)
      if (match) relative.push(match[1])
    }
    expect([...new Set(relative)]).toEqual(['../ui/charts/managedChartFigureType'])
    expect(source).toMatch(/export \{ MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE \}/)
    // The shared figure-type module has no imports of its own, so the chain is
    // still a leaf edge and never reaches the command/React graph.
    const figureType = readFileSync(resolve(here, '../ui/charts/managedChartFigureType.ts'), 'utf8')
    expect(figureType.split('\n').filter((line) => /^\s*import\s/.test(line))).toEqual([])
  })
  it('the command module imports the planner and never the reverse', () => {
    expect(importsOf('managedDashboardExport.ts').some((s) => s.endsWith('/managedExportRenderPlan'))).toBe(true)
    expect(importsOf('managedExportRenderPlan.ts').some((s) => s.endsWith('/managedDashboardExport'))).toBe(false)
  })
})

describe('task 165 repair — real width-dependent geometry and print fit', () => {
  /** The captured per-chart logical heights, summing to exactly 8451. */
  const CAPTURED_HEIGHTS = [859, 859, 370, 878, 864, 864, 860, 860, 870, 707, 460] as const

  /**
   * A real G11 scatter with many labelled brands: the label layer grows the
   * figure as the plot narrows, which is exactly the width-dependent content
   * height a fixed envelope cannot express.
   */
  function denseScatterResult(count: number) {
    return chartResult(structureScatter.id, {
      profile_scatter: {
        year: 2026,
        x_center: { value: 7.5, reason: null },
        y_center: { value: 100, reason: null },
        points: Array.from({ length: count }, (_, index) => ({
          group: {
            kind: 'brand' as const,
            id: `brand:${index}`,
            value: String(index),
            label: `Синтетический бренд ${index + 1} с длинным названием`,
          },
          observed_weeks: 1 + (index % 14),
          total_rating: 100 + index * 20,
          aww: 40 + ((index * 37) % 120),
        })),
      },
    })
  }

  /** Compile one real chart/result pair at a width, settling the content height. */
  function compiledWith(definition: typeof marketVolume, result: ReturnType<typeof chartResult>, width: number) {
    const first = convertManagedChartPresentation(
      definition, result, { paletteId: 'D', dimensionMode: 'brand', viewport: { width, sizing: 'content' } },
      MANAGED_PDF_FIGURE_TYPE,
    ).figure
    const settled = Math.max(1, Math.round(first.layout.height ?? 0))
    const figure = convertManagedChartPresentation(
      definition, result, { paletteId: 'D', dimensionMode: 'brand', viewport: { width, height: settled } },
      MANAGED_PDF_FIGURE_TYPE,
    ).figure
    return { figure, height: Math.max(1, Math.round(figure.layout.height ?? settled)) }
  }

  it('consumes the compiled content height at each candidate width, not a fixed envelope', () => {
    // A real G11 scatter whose label layer genuinely grows as the plot narrows: at a
    // 600 px width its long names need a taller plot than the 460 px compact default,
    // so the content height is a real function of the figure and the width, not a
    // constant. (Before the task 163 re-repair eight points already grew at 1600 px;
    // the free-column placement now fits them there, so the witness narrows the width
    // where the growth is unambiguous.)
    const scatter = denseScatterResult(8)
    const content = compiledWith(structureScatter, scatter, 600).height
    expect(content).toBeGreaterThan(460)
    // Sixteen such charts exceed the 48M cap only because of their compiled height:
    // 600 x 16 x content x 4 measured against the unchanged job cap.
    const chartCount = 16
    expect(600 * content * chartCount * 4).toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    const seen: { width: number; height: number }[] = []
    const plan = planManagedExportRender({
      charts: Array.from({ length: 16 }, (_, index) => ({
        chartId: `captured-${index}`, height: CAPTURED_HEIGHTS[index],
      })),
      defaultWidth: 600,
      policy: 'content',
      kind: 'pdf',
      pages: 1,
      recompute: (width) => {
        const compiled = Array.from({ length: 16 }, (_, index) => {
          const chart = compiledWith(structureScatter, scatter, width)
          seen.push({ width, height: chart.height })
          return { chartId: `captured-${index}`, height: chart.height, figure: chart.figure }
        })
        return { charts: compiled, labelsFit: true, pdfFloorOk: true }
      },
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    // The search had to narrow because the compiled heights (not the declared ones)
    // exceed the cap at the caller's width.
    expect(new Set(seen.map((entry) => entry.width)).size).toBeGreaterThan(1)
    // Every planned height is the real compiled height at the chosen width,
    // recompiled here — never a declared envelope read back from the plan.
    for (const chart of plan.charts) expect(chart.height).toBe(compiledWith(structureScatter, scatter, plan.width).height)
    expect(plan.totalLogicalHeight).toBe(plan.charts.reduce((total, chart) => total + chart.height, 0))
  })
  it('derives the print-floor witness from the real PDF page planner', () => {
    // The real `planManagedPdfPages` over a real captured snapshot: the placed
    // label size it records is the verdict a content caller consumes.
    const captured = captureManagedExportSnapshot(captureInput(), { kind: 'pdf' })
    if (!('snapshot' in captured)) throw new Error('fixture capture refused')
    const positions = captured.snapshot.positions.filter((position) => position.kind === 'chart')
    expect(positions.length).toBeGreaterThan(0)
    const width = 1600
    const charts: Record<string, { width: number; height: number; typography: typeof MANAGED_PDF_FIGURE_TYPE }> = {}
    for (const position of positions) {
      charts[position.chartId] = { width, height: 650, typography: MANAGED_PDF_FIGURE_TYPE }
    }
    const pagePlan = planManagedPdfPages({
      snapshot: captured.snapshot,
      binding: captureInput().binding,
      charts,
      title: 'Отчёт',
      context: 'Контекст',
    })
    expect(pagePlan.ok).toBe(true)
    if (!pagePlan.ok) return
    const chartBlocks = pagePlan.pages
      .flatMap((page) => page.blocks)
      .filter((block) => block.kind === 'chart')
    expect(chartBlocks.length).toBeGreaterThan(0)
    for (const block of chartBlocks) {
      if (block.kind !== 'chart') continue
      // The planner only emits a chart block after the fitted image keeps the floor.
      expect(block.image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
      // And the recorded label size is exactly the shared helper's value.
      expect(managedFigurePlacedLabelPt(MANAGED_PDF_FIGURE_TYPE, block.image.widthPt / block.image.sourceWidth))
        .toBeCloseTo(block.image.scaledLabelPt, 5)
    }
  })

  it('refuses below the print floor when the source is scaled down past it', () => {
    // `managedFigurePlacedLabelPt` is the exact helper the page planner uses to
    // refuse `chart_label_floor`; a tiny source scaled down fails the floor.
    const wide = managedFigurePlacedLabelPt(MANAGED_PDF_FIGURE_TYPE, Math.min(1, 640 / 1600))
    expect(wide).toBeLessThan(MANAGED_PDF_TYPE.chartLabelFloorPt)
    // A 1600 px source placed at its own width keeps the floor.
    expect(managedFigurePlacedLabelPt(MANAGED_PDF_FIGURE_TYPE, 1))
      .toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
  })
  it('exhausts a finite candidate set with real geometry and refuses', () => {
    // A real G11 scatter with thirty long-named brands cannot place its labels at a
    // narrow width: the compiled figure reports `label_layout_limit`, so the
    // readability witness fails at every candidate and the search terminates
    // finitely after exactly eight decreasing widths (the unchanged bound). The
    // default 1920 px width is NOT hopeless any more — the task 163 re-repair places
    // those thirty labels there — so the witness starts from a genuinely narrow width.
    const hopeless = denseScatterResult(30)
    // Measured: this shape's DISCOVERY pass reports label_layout_limit at 390 px, so
    // the content verdict fails from the first candidate onward.
    const discovery = convertManagedChartPresentation(
      structureScatter, hopeless, { paletteId: 'D', dimensionMode: 'brand', viewport: { width: 390, sizing: 'content' } },
      MANAGED_PDF_FIGURE_TYPE,
    )
    expect(discovery.figure.presentationLimit).toBe('label_layout_limit')
    const seen: number[] = []
    const plan = planManagedExportRender({
      charts: [{ chartId: structureScatter.id, height: 460 }],
      defaultWidth: 390,
      policy: 'content',
      kind: 'pdf',
      pages: 1,
      recompute: (width) => {
        seen.push(width)
        const chart = compiledWith(structureScatter, hopeless, width)
        return {
          charts: [{ chartId: structureScatter.id, height: chart.height, figure: chart.figure }],
          labelsFit: chart.figure.presentationLimit !== 'label_layout_limit',
          pdfFloorOk: true,
        }
      },
    })
    expect(plan.kind).toBe('refused')
    if (plan.kind !== 'refused') return
    expect(plan.evidence.candidatesTried).toBe(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    expect(seen).toHaveLength(CONTENT_HEIGHT_CANDIDATE_LIMIT)
    // Strictly decreasing, so the search cannot loop.
    expect([...seen].sort((a, b) => b - a)).toEqual(seen)
    expect(plan.reason).toBe('render_failed')
    expect(plan.evidence.failingConstraint).toBe('labels_incomplete')
  })
  it('keeps fixed callers byte-identical: no recompilation, no witness required', () => {
    const calls: number[] = []
    const fixed = planManagedExportRender({
      charts: [{ chartId: marketVolume.id, height: 859 }],
      defaultWidth: 1600,
      policy: 'fixed',
      pages: 1,
      recompute: (width) => {
        calls.push(width)
        return { charts: [], labelsFit: true, pdfFloorOk: true }
      },
    })
    expect(fixed.kind).toBe('planned')
    if (fixed.kind !== 'planned') return
    expect(calls).toEqual([])
    expect(fixed.charts[0].height).toBe(859)
    expect(fixed.width).toBe(1600)
    expect(figureTypeFor('pdf')).toEqual(MANAGED_PDF_FIGURE_TYPE)
  })
})
