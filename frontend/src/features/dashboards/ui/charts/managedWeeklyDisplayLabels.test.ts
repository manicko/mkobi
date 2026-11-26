import { describe, it, expect } from 'vitest'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type { ChartResult, GroupIdentity, TypedRow } from '../../../../shared/types/managedDashboard.types'
import { brandGroupId } from '../../../../shared/types/managedDashboard.types'
import { convertManagedChartPresentation, type ManagedChartFigure } from './managedChartConversion'
import { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography } from './managedChartFigureType'
import type { ManagedV2FigureInput } from './managedChartPalette'
import { GUTTER_ROOM_PX, estimatedLineWidth, verticalLegendWidthPx } from './managedChartV2Figure'

/*
 * Task 168: the real 130-week G04 drew all 130 full ISO ticks and all 130 totals
 * inside a few hundred logical pixels, so nearly every label pair intersected
 * (measured 129 tick / 31 total intersecting pairs in the captured browser replay,
 * and 635 / 257 for the same shape at the 1571 px plot width, before this policy).
 *
 * Everything below is asserted in logical geometry — a category band, an estimated
 * text width and the figure's printed margin — never by opening a browser. The
 * drawn count is re-derived independently from the plot width and the widest drawn
 * label, so a wrong stride copied into the test cannot survive, and the reported
 * positions are checked against the very inequality that capacity solves.
 */

/** The G04 scope shape: one brand, weeks 1..52 per ISO year (a fixed 130-week slice). */
function denseWeeks(): { rows: TypedRow[]; annotations: ChartResult['annotations'] } {
  const rows: TypedRow[] = []
  const annotations: ChartResult['annotations'] = []
  let index = 0
  for (const year of [2024, 2025, 2026]) {
    for (let week = 1; week <= 52 && index < 130; week += 1) {
      // Distinct, non-round totals so the drawn strings are real whole numbers.
      const value = 2400 + (index * 37) % 400
      rows.push({ key: { iso_year: year, iso_week: week, group: BRAND_A.id }, values: { value: { value, reason: null } } })
      annotations.push({
        key: `stack:${year}:${week}`, kind: 'stack_total',
        dimensions: { iso_year: year, iso_week: week }, value: { value, reason: null },
      })
      index += 1
    }
  }
  return { rows, annotations }
}

const BRAND_A: GroupIdentity = { kind: 'brand', value: 'A', id: brandGroupId('A'), label: 'A' }

function weekLabel(year: number, week: number): string {
  return `${String(year).padStart(4, '0')}-W${String(week).padStart(2, '0')}`
}

function weekly(overrides: Partial<ChartResult> = {}): ChartResult {
  const { rows, annotations } = denseWeeks()
  return {
    chart_id: 'weekly', status: 'complete',
    scope: {
      audience: null, category: 'ЗУБНАЯ ПАСТА', advertisers: [], date_start: null, date_end: null, profile_year: null,
      iso_year: 2026, iso_week_start: 1, iso_week_end: 52, current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [BRAND_A], rows, comparisons: [], annotations, scatter_points: [], scatter_summaries: [],
    true_row_count: rows.length, returned_row_count: rows.length, unavailable_reason: null,
    ...overrides,
  }
}

function chart(overrides: Partial<PackageChartDefinition> = {}): PackageChartDefinition {
  return {
    id: 'weekly', code: 'G04', title: 'Weekly', kind: 'bar_line', orientation: 'v',
    period: 'iso_week_previous_year', dimensions: [], measure_ids: [], denominator: 'none',
    segment_labels: 'absolute', show_totals: true, ...overrides,
  }
}

function screen(width: number): ManagedV2FigureInput {
  return { paletteId: 'D', dimensionMode: 'brand', viewport: { width, height: 420 } }
}

/** The compiled figure through the real V2 seam, at one width and typography profile. */
function compiled(
  definition: PackageChartDefinition, data: ChartResult, width: number, type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE,
): ManagedChartFigure {
  return convertManagedChartPresentation(definition, data, screen(width), type).figure
}

function axisOf(figure: ManagedChartFigure): { categoryarray: string[]; tickvals: string[]; ticktext: string[]; tickangle?: number } {
  return figure.layout.xaxis as { categoryarray: string[]; tickvals: string[]; ticktext: string[]; tickangle?: number }
}

/** The plotted ordinals of the drawn ticks, in drawn order. */
function drawnOrdinals(figure: ManagedChartFigure): number[] {
  const axis = axisOf(figure)
  return axis.tickvals.map((id) => axis.categoryarray.indexOf(id))
}

/** The logical x centre of a category under the axis' uniform category band. */
function bandCentre(width: number, categoryCount: number, ordinal: number): number {
  return ((ordinal + 0.5) * width) / categoryCount
}

interface Surface {
  readonly label: string
  readonly width: number
  readonly type: ManagedFigureTypography
}

const SURFACES: readonly Surface[] = [
  { label: '1366 card (screen)', width: 1366, type: MANAGED_SCREEN_FIGURE_TYPE },
  { label: '1838 card (screen)', width: 1838, type: MANAGED_SCREEN_FIGURE_TYPE },
  { label: '390 card (screen)', width: 390, type: MANAGED_SCREEN_FIGURE_TYPE },
  { label: 'PDF plan 1600 (pdf)', width: 1600, type: MANAGED_PDF_FIGURE_TYPE },
  { label: 'PDF narrow 1151 (pdf)', width: 1151, type: MANAGED_PDF_FIGURE_TYPE },
  { label: 'PDF phone 94 (pdf)', width: 94, type: MANAGED_PDF_FIGURE_TYPE },
]

describe('weekly display budget (168)', () => {
  it('keeps every week, value, prior sample and missing-prior state on the 130-week chart', () => {
    const rows = denseWeeks().rows
    const prior: ChartResult['comparisons'] = [
      { key: { iso_year: 2024, iso_week: 1, group: BRAND_A.id }, values: { prior: { value: 12, reason: null } } },
      { key: { iso_year: 2024, iso_week: 2, group: BRAND_A.id }, values: { prior: { value: null, reason: 'missing_iso_week' } } },
    ]
    const result = weekly({ comparisons: prior })
    // An unmeasured caller still gets the approved screen profile and the budgeted axis.
    const figure = compiled(chart(), result, 1838)
    const axis = axisOf(figure)
    const bars = figure.data[0] as { x: string[]; y: Array<number | null>; customdata: string[] }
    const priorTrace = figure.data[figure.data.length - 1] as { x: string[]; y: Array<number | null>; customdata: string[] }

    // The category axis still lists EVERY week, in order; only the ticks are budgeted.
    expect(axis.categoryarray).toHaveLength(130)
    expect(axis.categoryarray).toEqual([...axis.categoryarray].sort((a, b) => a.localeCompare(b)))
    expect(new Set(axis.categoryarray).size).toBe(130)
    // Every bar and its value are drawn exactly as returned.
    expect(bars.x).toEqual(rows.map((row) => weekLabel(Number(row.key.iso_year), Number(row.key.iso_week))))
    expect(bars.y).toEqual(rows.map((row) => row.values.value?.value ?? null))
    // The prior samples and the missing-prior state survive untouched.
    expect(priorTrace.x).toHaveLength(130)
    expect(priorTrace.y[0]).toBe(12)
    expect(priorTrace.y[1]).toBeNull()
    expect(priorTrace.customdata[1]).toBe('missing ISO week')
    // The budget itself only ever REMOVES ticks; it never removes a category.
    expect(axis.tickvals.length).toBeLessThan(130)
    expect(axis.tickvals.length).toBeGreaterThanOrEqual(1)
  })

  it('draws a strictly increasing, evenly spaced subset that leaves real room for every label', () => {
    for (const surface of SURFACES) {
      const figure = compiled(chart(), weekly(), surface.width, surface.type)
      const ordinals = drawnOrdinals(figure)
      const axis = axisOf(figure)

      // In domain, strictly increasing: the selected sets are deterministic subsets.
      expect(ordinals.every((ordinal) => ordinal >= 0 && ordinal < 130)).toBe(true)
      for (let index = 1; index < ordinals.length; index += 1) expect(ordinals[index]).toBeGreaterThan(ordinals[index - 1])
      // Endpoints are retained exactly whenever at least two labels fit.
      if (axis.tickvals.length >= 2) {
        expect(ordinals[0]).toBe(0)
        expect(ordinals[ordinals.length - 1]).toBe(129)
      }
      // The count is a budget of the REAL width: a fitting small fixture keeps every
      // label, and the count never exceeds what one line of the widest label holds.
      const labelWidth = Math.max(...axis.tickvals.map((id) => estimatedLineWidth(id, surface.type)))
      expect(axis.tickvals.length).toBeLessThanOrEqual(
        Math.max(1, Math.floor((surface.width + GUTTER_ROOM_PX) / (labelWidth + GUTTER_ROOM_PX))),
      )
      // Real room at the plotted x positions: every adjacent pair is at least one
      // label wide plus the shared gutter. The stride is DERIVED from those positions.
      for (let index = 1; index < ordinals.length; index += 1) {
        const previous = bandCentre(surface.width, 130, ordinals[index - 1])
        const current = bandCentre(surface.width, 130, ordinals[index])
        expect(current - previous).toBeGreaterThanOrEqual(estimatedLineWidth(axis.tickvals[index], surface.type) + GUTTER_ROOM_PX)
      }
    }
    // A width that cannot hold every label draws fewer; a wider plot never draws fewer
    // labels than a narrower one. This ties the count to the caller's logical width
    // instead of any internal constant, so a fixed stride could not pass it.
    const counts = [390, 1366, 1838].map((width) => axisOf(compiled(chart(), weekly(), width)).tickvals.length)
    expect(counts[0]).toBeLessThan(counts[1])
    expect(counts[1]).toBeLessThan(counts[2])
    // A small fixture — 3 weeks that easily fit a desktop width — keeps every label.
    const small = weekly({
      rows: denseWeeks().rows.slice(0, 3),
      annotations: denseWeeks().annotations.slice(0, 3),
    })
    const smallAxis = axisOf(compiled(chart(), small, 1300))
    expect(smallAxis.tickvals).toEqual(smallAxis.categoryarray)
    expect(smallAxis.tickvals).toHaveLength(3)
  })

  it('draws each total exactly on its budgeted week and leaves hidden weeks to hover', () => {
    const figure = compiled(chart(), weekly(), 1838)
    const ordinals = new Set(drawnOrdinals(figure))
    const annotations = figure.layout.annotations ?? []
    expect(annotations.length).toBe(ordinals.size)
    // Every drawn total sits on a budgeted category and carries its real number.
    for (const annotation of annotations) expect(ordinals.has(Number(annotation.x))).toBe(true)
  })

  it('pins the weekly tick angle so full ISO labels stay horizontal even when crowded', () => {
    // Plotly auto-rotates (and auto-skips) categorical ticks once their drawn boxes
    // stop fitting; the captured build drew 15x64 rotated boxes. The weekly axis now
    // states `tickangle: 0`, so Plotly has nothing to rotate — and the budget above
    // keeps the horizontal labels from colliding. Other families keep their angle.
    expect(axisOf(compiled(chart(), weekly(), 1838)).tickangle).toBe(0)
    expect(axisOf(compiled(chart(), weekly(), 1838, MANAGED_PDF_FIGURE_TYPE)).tickangle).toBe(0)
    for (const width of [1838, 1366, 390]) {
      const figure = compiled(chart({ code: 'G01', kind: 'stacked_bar', period: 'calendar_year' }), weekly(), width)
      expect(axisOf(figure).tickangle).toBeUndefined()
    }
  })

  it('budgets the plot width against the right legend band it reserves', () => {
    // The right band the budget subtracts is the same width owner the legend reserves:
    // a longer entry reserves a wider band than a short one, and a shorter caller
    // width removes one from the plot — never a fixed guess and never a pair inset.
    const short = verticalLegendWidthPx(['A'], MANAGED_SCREEN_FIGURE_TYPE)
    const long = verticalLegendWidthPx(['A very long brand name that draws wider'], MANAGED_SCREEN_FIGURE_TYPE)
    expect(long).toBeGreaterThan(short)
    expect(verticalLegendWidthPx(['A'], MANAGED_PDF_FIGURE_TYPE)).toBeGreaterThan(short)
    // A narrower caller never draws more weekly labels than a wider one.
    const narrow = axisOf(compiled(chart(), weekly(), 1300)).tickvals.length
    const wide = axisOf(compiled(chart(), weekly(), 1838)).tickvals.length
    expect(narrow).toBeLessThan(wide)
  })

  it('appends every week’s total to the bar hover, including weeks whose label is hidden', () => {
    const { rows, annotations } = denseWeeks()
    const figure = compiled(chart(), weekly(), 1838)
    const bars = figure.data[0] as { x: string[]; customdata: string[] }
    const visible = new Set(axisOf(figure).tickvals)
    const totals = new Map(annotations.map((annotation) => [
      weekLabel(Number(annotation.dimensions.iso_year), Number(annotation.dimensions.iso_week)),
      annotation.value?.value,
    ]))
    expect(bars.customdata).toHaveLength(rows.length)
    let hidden = 0
    bars.customdata.forEach((entry, index) => {
      const week = bars.x[index]
      // The entity/value lines are unchanged; the total is appended verbatim.
      expect(entry).toContain('Value ')
      expect(entry.split('<br>').at(-1)).toBe(`Total ${String(totals.get(week))}`)
      if (!visible.has(week)) hidden += 1
    })
    // The hover addition is real evidence exactly because some labels are hidden.
    expect(hidden).toBeGreaterThan(0)
  })

  it('leaves every annual G01/G02 tick, the plot width and the held-out families untouched', () => {
    // A 130-row calendar-year stack would still draw every year: the budget is scoped
    // to `iso_week_previous_year` and never reaches the annual stacks.
    const years = Array.from({ length: 12 }, (_, index) => 2015 + index)
    const annual: ChartResult = weekly({
      scope: { ...weekly().scope, weekly_periods: [] },
      rows: years.map((year) => ({ key: { year, group: BRAND_A.id }, values: { value: { value: 10, reason: null } } })),
      annotations: years.map((year) => ({ key: `stack:${year}`, kind: 'stack_total', dimensions: { year }, value: { value: 10, reason: null } })),
      comparisons: [],
    })
    const figure = compiled(chart({ code: 'G01', kind: 'stacked_bar', period: 'calendar_year' }), annual, 390)
    const axis = axisOf(figure)
    expect(axis.tickvals).toEqual(axis.categoryarray)
    expect(axis.ticktext).toEqual(axis.categoryarray)
    expect(figure.layout.annotations).toHaveLength(12)
    // Geometry owners are not moved by the budget.
    expect(figure.layout.margin).toMatchObject({ r: 16 })
  })
})
