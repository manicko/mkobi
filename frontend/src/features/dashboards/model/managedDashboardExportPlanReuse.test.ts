import { describe, expect, it } from 'vitest'
import { convertManagedChartPresentation } from '../ui/charts/managedChartConversion'
import { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE } from '../ui/charts/managedChartFigureType'
import { MANAGED_EXPORT_LIMITS, managedExportViewportOf } from './managedDashboardExport'
import { planManagedExportRender, type ManagedRenderPlanInput } from './managedExportRenderPlan'
import { chartResult, structureScatter } from '../../../test/managedExportFixture'

/**
 * Task 164: one planned geometry feeds admission, render requests and PDF
 * placement, and a title has exactly one owner per output.
 */
describe('export plan reuse (task 164)', () => {
  const charts: ManagedRenderPlanInput['charts'] = [
    { chartId: 'g01', height: 859 },
    { chartId: 'g05', height: 859 },
    { chartId: 'g11', height: 460 },
  ]

  it('derives one logical viewport that every planned chart shares', () => {
    const plan = planManagedExportRender({ charts, defaultWidth: 1600, policy: 'fixed', pages: 1 })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    const viewport = managedExportViewportOf(plan)
    // The callable boundary takes one logical viewport: the plan's width and its
    // tallest chart, never a re-derived constant.
    expect(viewport).toEqual({ width: plan.width, height: Math.max(...charts.map((chart) => chart.height)) })
  })

  it('keeps the content opt-in explicit and the omitted policy fixed', () => {
    const fixed = planManagedExportRender({ charts, defaultWidth: 1600, pages: 1 })
    const explicitFixed = planManagedExportRender({ charts, defaultWidth: 1600, policy: 'fixed', pages: 1 })
    const content = planManagedExportRender({ charts, defaultWidth: 1600, policy: 'content', pages: 1 })
    expect(fixed).toEqual(explicitFixed)
    expect(content.kind).toBe('planned')
    if (content.kind !== 'planned' || fixed.kind !== 'planned') return
    expect(fixed.policy).toBe('fixed')
    expect(content.policy).toBe('content')
    expect(content.width).toBe(1600)
    expect(content.width).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxLogicalWidthPx)
  })

  it('grows the plan when a chart needs more height than the envelope', () => {
    const plan = planManagedExportRender({
      charts,
      defaultWidth: 1600,
      policy: 'content',
      pages: 1,
      recompute: () => ({
        charts: charts.map((chart) => ({ chartId: chart.chartId, height: chart.chartId === 'g11' ? 960 : chart.height })),
        labelsFit: true, pdfFloorOk: true,
      }),
    })
    expect(plan.kind).toBe('planned')
    if (plan.kind !== 'planned') return
    expect(plan.charts.find((chart) => chart.chartId === 'g11')?.height).toBe(960)
    expect(plan.totalLogicalHeight).toBe(859 + 859 + 960)
  })
})

describe('title ownership per output (task 164)', () => {
  const chart = {
    id: 'annual-brand-volume', code: 'G01', title: 'Динамика объемов', kind: 'stacked_bar',
    period: 'calendar_year', denominator: 'none', orientation: 'v', segment_labels: 'absolute',
  }
  const result = chartResult('annual-brand-volume')

  it('keeps the raster title for a standalone PNG', () => {
    const figure = convertManagedChartPresentation(chart as never, result, { paletteId: 'D', dimensionMode: 'brand' }, MANAGED_SCREEN_FIGURE_TYPE).figure
    expect(figure.layout.title).toMatchObject({ text: chart.title })
  })

  it('suppresses the raster title for the dashboard PDF, whose page caption owns it', () => {
    const figure = convertManagedChartPresentation(chart as never, result, { paletteId: 'D', dimensionMode: 'brand' }, MANAGED_PDF_FIGURE_TYPE, { omitTitle: true }).figure
    // The page caption already prints the title; the image must not repeat it.
    expect(figure.layout.title).toBeUndefined()
  })
})

describe('scatter caption copy source (task 161 V1/V2/V3)', () => {
  /** The prototype's strings, supplied the way the presentation resource supplies them. */
  const captions = { x: 'Количество недель в эфире', unit: 'AWW', separator: ' / ' }

  it('reads the label from context.selected_label on the screen path', () => {
    const scatter = {
      year: 2026, x_center: { value: 7.5, reason: null }, y_center: { value: 100, reason: null },
      points: [{ group: { kind: 'brand' as const, id: 'brand:A', value: 'A', label: 'A' }, observed_weeks: 7, total_rating: 700, aww: 100 }],
    }
    const figure = convertManagedChartPresentation(
      structureScatter,
      { ...chartResult('weekly-weight-scatter'), profile_scatter: scatter },
      { paletteId: 'D', dimensionMode: 'brand', measureLabel: 'TRPs', captions },
      MANAGED_SCREEN_FIGURE_TYPE,
    ).figure
    const texts = (figure.layout.annotations ?? []).map((annotation) => annotation.text)
    // The screen passes the label from `context.selected_label`; the ID never appears.
    expect(texts).toContain('AWW / TRPs')
    expect(texts).toContain(captions.x)
    expect(texts).not.toContain('AWW / rating')
  })

  it('falls back safely when the resource omits the caption block', () => {
    const scatter = {
      year: 2026, x_center: { value: 7.5, reason: null }, y_center: { value: 100, reason: null },
      points: [{ group: { kind: 'brand' as const, id: 'brand:A', value: 'A', label: 'A' }, observed_weeks: 7, total_rating: 700, aww: 100 }],
    }
    const figure = convertManagedChartPresentation(
      structureScatter,
      { ...chartResult('weekly-weight-scatter'), profile_scatter: scatter },
      { paletteId: 'D', dimensionMode: 'brand', measureLabel: null },
      MANAGED_SCREEN_FIGURE_TYPE,
    ).figure
    const texts = (figure.layout.annotations ?? []).map((annotation) => annotation.text)
    expect(texts).toContain('AWW')
    expect(texts.join(' ')).not.toMatch(/undefined|null/)
  })
})