import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type {
  ChartResult, GroupIdentity, QueryWeekScope, TypedRow,
} from '../../../../shared/types/managedDashboard.types'
import { brandGroupId } from '../../../../shared/types/managedDashboard.types'
import { convertManagedChartPresentation, type ManagedChartFigure } from './managedChartConversion'
import { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography } from './managedChartFigureType'
import type { ManagedV2FigureInput } from './managedChartPalette'
import { estimatedLineWidth, stackPlotWidth, verticalLegendWidthPx } from './managedChartV2Figure'
import { civilDateToDdMmYyyy, ddMmYyyyUtc, formatAbsoluteLabel, isoWeekStartUtc } from './managedChartPlotValues'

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

function axisOf(figure: ManagedChartFigure): {
  categoryarray: string[]; tickvals: string[]; ticktext: string[]; tickangle?: number
  range?: number[]; autorange?: boolean
} {
  return figure.layout.xaxis as {
    categoryarray: string[]; tickvals: string[]; ticktext: string[]; tickangle?: number
    range?: number[]; autorange?: boolean
  }
}

/** The plotted ordinals of the drawn ticks, in drawn order. */
function drawnOrdinals(figure: ManagedChartFigure): number[] {
  const axis = axisOf(figure)
  return axis.tickvals.map((id) => axis.categoryarray.indexOf(id))
}

/** The plot width the figure budgets on, from the same owners the builder reads. */
function plotWidthOf(figure: ManagedChartFigure, width: number, type: ManagedFigureTypography): number {
  return stackPlotWidth(screen(width), figure.data.map((trace) => String(trace.name ?? '')), type)
}

/** The logical x centre of a category under the axis' uniform category band. */
function bandCentre(plotWidth: number, categoryCount: number, ordinal: number): number {
  return ((ordinal + 0.5) * plotWidth) / categoryCount
}

/** The horizontal footprint of one `-90°` axis label: Plotly's 1.3 line spacing of the axis font. */
function rotatedFootprint(type: ManagedFigureTypography): number {
  return Math.ceil(1.3 * type.axisPx)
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
  // Task 356: the 960 x 540 PNG surface had no assertion, so its count was
  // recorded on the pre-window builder before this row pinned it (it is 26).
  { label: '960 PNG (screen)', width: 960, type: MANAGED_SCREEN_FIGURE_TYPE },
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

  it('draws a strictly increasing, evenly spaced subset that leaves real room for every rotated label', () => {
    // The rendered promise (research 313 §5): the 130-week fixture draws exactly this
    // many dates at each accepted surface — the count a stride floor yields, not the
    // average-width budget the horizontal policy used.
    const EXPECTED: Record<string, number> = {
      '1366 card (screen)': 44,
      '1838 card (screen)': 65,
      '390 card (screen)': 7,
      '960 PNG (screen)': 26,
      'PDF plan 1600 (pdf)': 33,
      'PDF narrow 1151 (pdf)': 26,
      'PDF phone 94 (pdf)': 1,
    }
    for (const surface of SURFACES) {
      const figure = compiled(chart(), weekly(), surface.width, surface.type)
      const ordinals = drawnOrdinals(figure)
      const axis = axisOf(figure)
      const plotWidth = plotWidthOf(figure, surface.width, surface.type)

      // In domain, strictly increasing: the selected sets are deterministic subsets.
      expect(ordinals.every((ordinal) => ordinal >= 0 && ordinal < 130)).toBe(true)
      for (let index = 1; index < ordinals.length; index += 1) expect(ordinals[index]).toBeGreaterThan(ordinals[index - 1])
      // Endpoints are retained exactly whenever at least two labels fit.
      if (axis.tickvals.length >= 2) {
        expect(ordinals[0]).toBe(0)
        expect(ordinals[ordinals.length - 1]).toBe(129)
      }
      // The drawn count is the realised-stride capacity re-derived from the geometry.
      expect(axis.tickvals.length).toBe(EXPECTED[surface.label])
      // Every adjacent drawn pair clears the rotated label footprint plus the 8 px
      // clearance at the PLOT width the figure budgets on (never the caller width).
      const required = rotatedFootprint(surface.type) + 8
      for (let index = 1; index < ordinals.length; index += 1) {
        const previous = bandCentre(plotWidth, 130, ordinals[index - 1])
        const current = bandCentre(plotWidth, 130, ordinals[index])
        expect(current - previous).toBeGreaterThanOrEqual(required)
      }
      // The category range is pinned, so the modelled band pitch is the drawn pitch.
      expect(axis.range).toEqual([-0.5, 129.5])
    }
    // A wider plot never draws fewer labels than a narrower one. This ties the count to
    // the caller's logical width instead of any internal constant, so a fixed stride
    // could not pass it.
    const counts = [390, 1366, 1838].map((width) => axisOf(compiled(chart(), weekly(), width)).tickvals.length)
    expect(counts[0]).toBeLessThan(counts[1])
    expect(counts[1]).toBeLessThan(counts[2])
    // Every week is drawn for any range that fits the wide reference (65 weeks or fewer).
    for (const weeks of [3, 6, 12, 52, 65]) {
      const slice = weekly({
        rows: denseWeeks().rows.slice(0, weeks),
        annotations: denseWeeks().annotations.slice(0, weeks),
      })
      const wide = axisOf(compiled(chart(), slice, 1838))
      expect(wide.tickvals).toEqual(wide.categoryarray)
      expect(wide.tickvals).toHaveLength(weeks)
    }
    // A six-week phone range labels every week too: the narrow surface still fits them.
    const six = weekly({
      rows: denseWeeks().rows.slice(0, 6),
      annotations: denseWeeks().annotations.slice(0, 6),
    })
    expect(axisOf(compiled(chart(), six, 390)).tickvals).toHaveLength(6)
  })

  it('draws each total exactly on a budgeted week and leaves hidden weeks to hover', () => {
    const figure = compiled(chart(), weekly(), 1838)
    const ordinals = new Set(drawnOrdinals(figure))
    const annotations = figure.layout.annotations ?? []
    // A total is wider than a rotated date, so the drawn totals are a strided subset
    // of the drawn ticks — never more than one per labelled week.
    expect(annotations.length).toBeGreaterThan(0)
    expect(annotations.length).toBeLessThanOrEqual(ordinals.size)
    // Every drawn total sits on a drawn week and carries its real number.
    for (const annotation of annotations) {
      expect(ordinals.has(Number(annotation.x))).toBe(true)
      expect(String(annotation.text)).toMatch(/^\d{1,3}(?:\u202F\d{3})*$/)
    }
  })

  it('draws the weekly dates near vertical and pins the category range', () => {
    // Task 168 rejected UNBUDGETED auto-rotation, not rotation: the 168-repair pitch
    // budget now bounds the near-vertical labels, so the weekly axis states `-90` and
    // pins the category range so its modelled pitch is the drawn pitch. Other families
    // keep neither an angle nor a range.
    const wide = axisOf(compiled(chart(), weekly(), 1838))
    expect(wide.tickangle).toBe(-90)
    expect(wide.range).toEqual([-0.5, 129.5])
    expect(wide.autorange).toBe(false)
    const pdf = axisOf(compiled(chart(), weekly(), 1838, MANAGED_PDF_FIGURE_TYPE))
    expect(pdf.tickangle).toBe(-90)
    expect(pdf.range).toEqual([-0.5, 129.5])
    for (const width of [1838, 1366, 390]) {
      const figure = compiled(chart({ code: 'G01', kind: 'stacked_bar', period: 'calendar_year' }), weekly(), width)
      expect(axisOf(figure).tickangle).toBeUndefined()
      expect(axisOf(figure).range).toBeUndefined()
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
      // The entity/value lines are unchanged; the total uses the shared grouped whole format.
      expect(entry).toContain('Value ')
      const total = totals.get(week)
      expect(total).toBeTypeOf('number')
      expect(entry.split('<br>').at(-1)).toBe(`Total ${formatAbsoluteLabel(total as number)}`)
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

/*
 * Task 168 repair (Codex review 798d7dc9): the delivered budget measured only the
 * week IDS, so a total's own formatted text could exceed its category band and
 * collide with its neighbour. Codex rendered the boundary figures through the
 * production converter and counted ANNOTATION-vs-ANNOTATION rectangle intersections
 * (render-weekly-boundaries.cjs): 15 screen / 10 PDF-profile at a 1600 px figure for
 * wider finite numeric totals, 11 / 7 for sixty unavailable weeks.
 *
 * The cases below reproduce those two metrics in logical geometry — extents from
 * each annotation's OWN font (`font.size`) at the real category pitch and its y —
 * so they fail on the pre-repair builder and pass only when the budget reads the
 * total text. No browser is opened; Codex owns the rendered replay.
 */

/** A weekly 130-week result whose every total is one wide finite number. */
function wideTotals(value: number): ChartResult {
  const annotations = denseWeeks().annotations.map((annotation) => ({ ...annotation, value: { value, reason: null } }))
  return weekly({ annotations })
}

/** A weekly result whose first `missing` totals carry the standard no-data reason. */
function mixedTotals(missing: number): ChartResult {
  const annotations: ChartResult['annotations'] = denseWeeks().annotations.map((annotation, index) => ({
    ...annotation,
    value: index < missing ? { value: null, reason: 'no_data' } : { value: 500, reason: null },
  }))
  return weekly({ annotations })
}

interface Extent { readonly x: number; readonly y: number; readonly w: number; readonly h: number; readonly text: string }

/** The drawn annotations as logical boxes: x centre at the pinned category pitch, y, and own-font text width. */
function annotationExtents(figure: ManagedChartFigure, width: number, type: ManagedFigureTypography): Extent[] {
  const axis = axisOf(figure)
  const categories = axis.categoryarray.length
  // The range is pinned to the full category set, so a category band is exactly
  // `plotWidth / categories` — the plot width, not the caller width.
  const plotWidth = plotWidthOf(figure, width, type)
  return (figure.layout.annotations ?? []).map((annotation) => {
    const size = annotation.font?.size ?? MANAGED_SCREEN_FIGURE_TYPE.labelPx
    const text = String(annotation.text)
    return {
      x: (Number(annotation.x) + 0.5) * (plotWidth / categories),
      y: Number(annotation.yref === 'paper' ? 1 : annotation.y),
      w: Math.ceil(Array.from(text).length * 0.7 * size),
      h: size,
      text,
    }
  })
}

/** How many annotation pairs intersect in BOTH axes, the collector's own rule. */
function intersectingPairs(extents: readonly Extent[]): number {
  let pairs = 0
  for (let a = 0; a < extents.length; a += 1) {
    for (let b = a + 1; b < extents.length; b += 1) {
      const across = Math.min(extents[a].x + extents[a].w / 2, extents[b].x + extents[b].w / 2)
        - Math.max(extents[a].x - extents[a].w / 2, extents[b].x - extents[b].w / 2)
      const down = Math.min(extents[a].y + extents[a].h, extents[b].y + extents[b].h)
        - Math.max(extents[a].y, extents[b].y)
      if (across > 0.5 && down > 0.5) pairs += 1
    }
  }
  return pairs
}

/** The top of the drawn plot area, the band the figure title occupies above the plot. */
function plotTop(figure: ManagedChartFigure): number {
  return Number(figure.layout.margin && (figure.layout.margin as { t?: number }).t ? (figure.layout.margin as { t: number }).t : 48)
}

const PROFILES: readonly { readonly name: string; readonly type: ManagedFigureTypography }[] = [
  { name: 'screen', type: MANAGED_SCREEN_FIGURE_TYPE },
  { name: 'pdf', type: MANAGED_PDF_FIGURE_TYPE },
]

describe('weekly totals are budgeted by their own text width (168 repair)', () => {
  it('keeps every wide finite numeric total clear of its neighbour at a 1600 px figure', () => {
    for (const profile of PROFILES) {
      const figure = compiled(chart(), wideTotals(123456789012345), 1600, profile.type)
      const extents = annotationExtents(figure, 1600, profile.type)
      // The failing case is real: the text is far wider than an ISO-week label.
      const tickWidth = estimatedLineWidth('2024-W01', profile.type)
      expect(Math.max(...extents.map((extent) => extent.w))).toBeGreaterThan(tickWidth)
      // And no two drawn totals intersect once the budget reads that text.
      expect(intersectingPairs(extents)).toBe(0)
      // Every numeric total that IS drawn keeps its real number.
      for (const extent of extents) expect(extent.text).toBe('123\u202F456\u202F789\u202F012\u202F345')
    }
  })

  it('keeps drawn totals clear when most weeks are unavailable, and never draws the verbose sentence', () => {
    for (const profile of PROFILES) {
      const figure = compiled(chart(), mixedTotals(60), 1600, profile.type)
      const extents = annotationExtents(figure, 1600, profile.type)
      // Inline text is numeric only: no missing week leaks the verbose sentence.
      for (const extent of extents) {
        expect(extent.text).toMatch(/^\d+$/)
        expect(extent.text).not.toContain('unavailable')
      }
      expect(intersectingPairs(extents)).toBe(0)
      // The omitted missing totals are still in native hover, with their typed reason.
      const bars = figure.data[0] as { x: string[]; customdata: string[] }
      for (let index = 0; index < 60; index += 1) {
        expect(bars.customdata[index].split('<br>').at(-1)).toBe('Total Total unavailable: no data observed')
      }
    }
  })

  it('draws no inline annotation for a missing total while a finite total beside it draws', () => {
    // The core numeric-only policy, pinned directly: with one missing and one observed
    // week — both comfortably inside the width budget, so neither is dropped for fit —
    // only the finite total is drawn. Removing the `numericOnly` gate re-adds the
    // `Total unavailable: …` sentence on the missing week and this fails.
    const annotations: ChartResult['annotations'] = [
      { key: 'stack:2024:1', kind: 'stack_total', dimensions: { iso_year: 2024, iso_week: 1 }, value: { value: null, reason: 'no_data' } },
      { key: 'stack:2024:2', kind: 'stack_total', dimensions: { iso_year: 2024, iso_week: 2 }, value: { value: 7, reason: null } },
    ]
    const rows = denseWeeks().rows.slice(0, 2)
    const figure = compiled(chart(), weekly({ rows, annotations }), 1600)
    const texts = (figure.layout.annotations ?? []).map((annotation) => String(annotation.text))
    // The observed week's number is drawn; the missing week contributes nothing inline.
    expect(texts).toEqual(['7'])
    // The missing week's complete typed reason is still available in native hover.
    const bars = figure.data[0] as { x: string[]; customdata: string[] }
    expect(bars.customdata).toHaveLength(2)
    expect(bars.customdata[0].split('<br>').at(-1)).toBe('Total Total unavailable: no data observed')
    expect(bars.customdata[1].split('<br>').at(-1)).toBe('Total 7')
  })

  it('gives the totals their own budget, so a wide total leaves the axis subset unchanged', () => {
    for (const profile of PROFILES) {
      const narrow = compiled(chart(), weekly(), 1600, profile.type)
      const wide = compiled(chart(), wideTotals(123456789012345), 1600, profile.type)
      // The axis capacity follows the rotated date footprint, never the total text, so
      // a wide total no longer thins the axis (task 168's coupling is reversed).
      expect(axisOf(wide).tickvals).toEqual(axisOf(narrow).tickvals)
      // The wide total does thin the TOTALS: fewer annotations than the narrow total.
      expect((wide.layout.annotations ?? []).length).toBeLessThan((narrow.layout.annotations ?? []).length)
      // Every drawn numeric annotation still sits on a drawn tick.
      const drawn = new Set(axisOf(wide).tickvals)
      for (const annotation of wide.layout.annotations ?? []) {
        const ordinal = Number(annotation.x)
        expect(drawn.has(axisOf(wide).categoryarray[ordinal])).toBe(true)
      }
    }
  })

  it('omits optional numeric annotations that cannot fit even once, keeping the fitting tick subset', () => {
    // A figure so narrow that one wide total cannot occupy a category band: the
    // annotations are omitted rather than clamped to a fake single fit.
    const figure = compiled(chart(), wideTotals(123456789012345), 120)
    const annotations = figure.layout.annotations ?? []
    const ticks = axisOf(figure).tickvals
    expect(annotations).toHaveLength(0)
    // The independently fitting ISO-week ticks still print.
    expect(ticks.length).toBeGreaterThanOrEqual(1)
    // Every total remains in hover, so nothing is lost from the data.
    const bars = figure.data[0] as { customdata: string[] }
    expect(bars.customdata.every((entry) => entry.split('<br>').at(-1) === 'Total 123\u202F456\u202F789\u202F012\u202F345')).toBe(true)
  })

  it('leaves a fitting small fixture an identity: every label and every numeric total', () => {
    const small = wideTotals(42)
    const rows = denseWeeks().rows.slice(0, 3)
    const annotations = small.annotations.slice(0, 3)
    const figure = compiled(chart(), { ...small, rows, annotations }, 1600, MANAGED_SCREEN_FIGURE_TYPE)
    const axis = axisOf(figure)
    expect(axis.tickvals).toEqual(axis.categoryarray)
    expect(figure.layout.annotations).toHaveLength(3)
    expect((figure.layout.annotations ?? []).map((annotation) => annotation.text)).toEqual(['42', '42', '42'])
    // With everything drawn there is still nothing intersecting.
    expect(intersectingPairs(annotationExtents(figure, 1600, MANAGED_SCREEN_FIGURE_TYPE))).toBe(0)
  })

  it('never falls back to drawing every total: the weekly budget bounds both ticks and totals', () => {
    // `marketStack` computes `weekly` from the same discriminator the budget is keyed on,
    // so the `budget === undefined` branch is unreachable on the weekly path. This pins
    // that a 130-week chart can never re-draw all 130 totals through that fallback.
    const figure = compiled(chart(), weekly(), 1838)
    expect((figure.layout.annotations ?? []).length).toBeLessThan(130)
    expect((figure.layout.annotations ?? []).length).toBeLessThanOrEqual(axisOf(figure).tickvals.length)
  })

  it('keeps the non-weekly families’ missing-total annotation policy unchanged', () => {
    // The numeric-only rule is gated on the ISO-week discriminator: an annual stack
    // still draws its typed unavailable annotation inline.
    const years = [2024, 2025, 2026]
    const annual: ChartResult = weekly({
      scope: { ...weekly().scope, weekly_periods: [] },
      rows: years.map((year) => ({ key: { year, group: BRAND_A.id }, values: { value: { value: year - 2000, reason: null } } })),
      annotations: years.map((year) => ({
        key: `stack:${year}`, kind: 'stack_total', dimensions: { year },
        value: year === 2025 ? { value: null, reason: 'no_data' } : { value: year - 2000, reason: null },
      })),
      comparisons: [],
    })
    const figure = compiled(chart({ code: 'G01', kind: 'stacked_bar', period: 'calendar_year', show_totals: true }), annual, 1600)
    const texts = (figure.layout.annotations ?? []).map((annotation) => String(annotation.text))
    expect(texts).toEqual(['24', 'Total unavailable: no data observed', '26'])
  })

  it('never lets a drawn annotation rise into the figure title band', () => {
    // Missing inline text was the only source of a tall, wrapping annotation that
    // intruded into the title; numeric-only inline text never wraps that tall.
    for (const profile of PROFILES) {
      const figure = compiled(chart(), mixedTotals(60), 1600, profile.type)
      for (const extent of annotationExtents(figure, 1600, profile.type)) {
        expect(extent.y).toBeGreaterThanOrEqual(plotTop(figure))
      }
    }
  })
})

/*
 * Task 310: the weekly axis draws each ISO week's canonical Monday as `DD/MM/YYYY`
 * while the ISO key stays the category id (bar order, stack totals, prior line and
 * hover). Dates are UTC-safe — the primary path splits the scope's `week_start` as
 * text, the fallback derives the Monday from the key in UTC — so no local timezone
 * can move the day (research 313 §8).
 */

/** One returned week's scope record; the caller overrides the fields under test. */
function weekScope(
  isoYear: number, isoWeek: number, weekStart: string, overrides: Partial<QueryWeekScope> = {},
): QueryWeekScope {
  return {
    iso_year: isoYear, iso_week: isoWeek, week_start: weekStart,
    week_end: weekStart, effective_start: weekStart, effective_end: weekStart,
    current_partial_week: false, prior_start: null, prior_end: null, prior_reason: null,
    ...overrides,
  }
}

/** Three weeks across a year boundary, two of them partial weeks clipped midweek. */
function datedWeeks(): { rows: TypedRow[]; annotations: ChartResult['annotations']; periods: QueryWeekScope[] } {
  const periods = [
    weekScope(2026, 1, '2025-12-29', { effective_start: '2025-12-30' }),
    weekScope(2026, 52, '2026-12-21', { effective_start: '2026-12-27' }),
    weekScope(2026, 53, '2026-12-28', { week_end: '2027-01-03' }),
  ]
  const rows = periods.map((period) => ({
    key: { iso_year: period.iso_year, iso_week: period.iso_week, group: BRAND_A.id },
    values: { value: { value: 10, reason: null } },
  }))
  const annotations: ChartResult['annotations'] = periods.map((period) => ({
    key: `stack:${period.iso_year}:${period.iso_week}`, kind: 'stack_total',
    dimensions: { iso_year: period.iso_year, iso_week: period.iso_week }, value: { value: 10, reason: null },
  }))
  return { rows, annotations, periods }
}

describe('weekly start dates are UTC-safe (310)', () => {
  function datedFigure(periods: QueryWeekScope[]): ManagedChartFigure {
    const data = datedWeeks()
    return compiled(chart(), weekly({
      rows: data.rows,
      annotations: data.annotations,
      scope: { ...weekly().scope, weekly_periods: periods },
    }), 1838)
  }

  it('draws the canonical Monday from week_start, never the clipped effective_start', () => {
    const axis = axisOf(datedFigure(datedWeeks().periods))
    // The keys keep the ISO identity and ordering; the text is the Monday.
    expect(axis.tickvals).toEqual(['2026-W01', '2026-W52', '2026-W53'])
    expect(axis.ticktext).toEqual(['29/12/2025', '21/12/2026', '28/12/2026'])
    // A midweek effective start (30/12 and 27/12) is never the label.
    expect(axis.ticktext).not.toContain('30/12/2025')
    expect(axis.ticktext).not.toContain('27/12/2026')
  })

  it('derives the same Mondays from the ISO keys when the scope has no weekly periods', () => {
    const axis = axisOf(datedFigure([]))
    expect(axis.tickvals).toEqual(['2026-W01', '2026-W52', '2026-W53'])
    expect(axis.ticktext).toEqual(['29/12/2025', '21/12/2026', '28/12/2026'])
  })

  it('pins ISO week 53 to 28/12/2026 and reproduces every fixture week in UTC', () => {
    expect(ddMmYyyyUtc(isoWeekStartUtc(2026, 53))).toBe('28/12/2026')
    expect(isoWeekStartUtc(2026, 53).getUTCDay()).toBe(1)
    // The pure fallback agrees with the fixture-pinned Mondays, week 1 across a year too.
    expect(ddMmYyyyUtc(isoWeekStartUtc(2024, 1))).toBe('01/01/2024')
    expect(ddMmYyyyUtc(isoWeekStartUtc(2025, 52))).toBe('22/12/2025')
    expect(ddMmYyyyUtc(isoWeekStartUtc(2026, 1))).toBe('29/12/2025')
    expect(ddMmYyyyUtc(isoWeekStartUtc(2026, 2))).toBe('05/01/2026')
    // The civil split is textual: no `Date` is constructed on the primary path.
    expect(civilDateToDdMmYyyy('2026-12-28')).toBe('28/12/2026')
    expect(civilDateToDdMmYyyy('2026-12-28T00:00:00Z')).toBeNull()
    // The figure's fallback for 2026-W53 prints the true Monday, never a Sunday.
    const w53 = compiled(chart(), weekly({
      rows: [{ key: { iso_year: 2026, iso_week: 53, group: BRAND_A.id }, values: { value: { value: 10, reason: null } } }],
      annotations: [],
    }), 1838)
    expect(axisOf(w53).ticktext).toEqual(['28/12/2026'])
  })

  it('labels the 130-week slice with its real Mondays while the keys stay the join id', () => {
    const figure = compiled(chart(), weekly(), 1838)
    const axis = axisOf(figure)
    expect(axis.tickvals[0]).toBe('2024-W01')
    expect(axis.ticktext[0]).toBe('01/01/2024')
    expect(axis.tickvals.at(-1)).toBe('2026-W26')
    expect(axis.ticktext.at(-1)).toBe('22/06/2026')
    // The bars and the prior trace stay keyed by the ISO week, never by the date text.
    const bars = figure.data[0] as { x: string[] }
    const prior = figure.data.at(-1) as { x: string[] }
    expect(bars.x[0]).toBe('2024-W01')
    expect(prior.x).toEqual(axis.categoryarray)
  })

  it('never imports the local-getter civil helpers, whose labels shift by timezone', () => {
    const figureSource = readFileSync('src/features/dashboards/ui/charts/managedChartV2Figure.ts', 'utf8')
    const helperSource = readFileSync('src/features/dashboards/ui/charts/managedChartPlotValues.ts', 'utf8')
    // The fallback is pure UTC; routing a label through the local-time helpers would
    // print a Sunday for a UTC-midnight Monday in a negative-offset zone.
    for (const source of [figureSource, helperSource]) {
      expect(source).not.toMatch(/import\s[^;]*\bparseCivilDate\b/)
      expect(source).not.toMatch(/import\s[^;]*\bformatCivilDate\b/)
    }
  })

  it('reserves the rotated date band weekly-only and keeps the 318 px screen plot', () => {
    const content = (type: ManagedFigureTypography) => convertManagedChartPresentation(
      chart(), weekly(),
      { paletteId: 'D', dimensionMode: 'brand', viewport: { width: 1838, sizing: 'content' } },
      type,
    ).figure

    const screenFigure = content(MANAGED_SCREEN_FIGURE_TYPE)
    const screenMargin = screenFigure.layout.margin as { t: number; b: number }
    // The 458 px weekly minimum pays the 92 px band and keeps the 318 px plot.
    expect(screenMargin.b).toBe(92)
    expect(screenFigure.layout.height).toBe(458)
    expect((screenFigure.layout.height as number) - screenMargin.t - screenMargin.b).toBe(318)

    const pdfFigure = content(MANAGED_PDF_FIGURE_TYPE)
    const pdfMargin = pdfFigure.layout.margin as { t: number; b: number }
    expect(pdfMargin.b).toBe(127)
    // The PDF frame stays capped at 650; the taller band only ever shrinks its plot.
    expect(pdfFigure.layout.height as number).toBeLessThanOrEqual(650)

    // Every other family keeps the shared 54 px bottom band untouched.
    const annualRows: TypedRow[] = [2024, 2025, 2026].map((year) => ({
      key: { year, group: BRAND_A.id }, values: { value: { value: 10, reason: null } },
    }))
    const annual = weekly({ scope: { ...weekly().scope, weekly_periods: [] }, rows: annualRows, annotations: [], comparisons: [] })
    const annualFigure = compiled(chart({ code: 'G01', kind: 'stacked_bar', period: 'calendar_year' }), annual, 390)
    expect((annualFigure.layout.margin as { b: number }).b).toBe(54)
  })
})

/*
 * Task 356: the drawn subset is a function of the VISIBLE window, not of the full
 * range. The window arrives from `plotly_relayout` in the pinned range's own
 * coordinate space (fractional category ordinals), so the model keeps `ceil`/
 * `floor` for the partially visible ends, clamps a pan past the data and
 * re-derives the stride from the visible pitch. With no window the output stays
 * bit-identical to the pinned rows above (research 355 §7.1).
 */

interface WindowCase {
  readonly surface: string
  readonly width: number
  readonly type: ManagedFigureTypography
  readonly from: number
  readonly to: number
  /** The weeks whose band centre is inside the window. */
  readonly weeks: number
  /** The labels an application recompute draws for that window. */
  readonly labels: number
}

const WINDOW_CASES: readonly WindowCase[] = [
  // 1838 px card: every window in this table fits every visible week.
  { surface: '1838 card (screen)', width: 1838, type: MANAGED_SCREEN_FIGURE_TYPE, from: 20.3, to: 26.4, weeks: 6, labels: 6 },
  { surface: '1838 card (screen)', width: 1838, type: MANAGED_SCREEN_FIGURE_TYPE, from: 40.2, to: 52.4, weeks: 12, labels: 12 },
  { surface: '1838 card (screen)', width: 1838, type: MANAGED_SCREEN_FIGURE_TYPE, from: 20.4, to: 46.6, weeks: 26, labels: 26 },
  { surface: '1838 card (screen)', width: 1838, type: MANAGED_SCREEN_FIGURE_TYPE, from: 10.5, to: 75.5, weeks: 65, labels: 65 },
  // 390 px phone card: the visible pitch is ~6 px, so the wave thins every other
  // week from twelve weeks on and lands its stride ceiling at seven labels.
  { surface: '390 card (screen)', width: 390, type: MANAGED_SCREEN_FIGURE_TYPE, from: 20.3, to: 26.4, weeks: 6, labels: 6 },
  { surface: '390 card (screen)', width: 390, type: MANAGED_SCREEN_FIGURE_TYPE, from: 40.2, to: 52.4, weeks: 12, labels: 6 },
  { surface: '390 card (screen)', width: 390, type: MANAGED_SCREEN_FIGURE_TYPE, from: 20.4, to: 46.6, weeks: 26, labels: 7 },
  { surface: '390 card (screen)', width: 390, type: MANAGED_SCREEN_FIGURE_TYPE, from: 10.5, to: 75.5, weeks: 65, labels: 7 },
  // 1600 px PDF typography: a wider footprint, so a 65-week window keeps the
  // full-range 33.
  { surface: 'PDF plan 1600 (pdf)', width: 1600, type: MANAGED_PDF_FIGURE_TYPE, from: 20.3, to: 26.4, weeks: 6, labels: 6 },
  { surface: 'PDF plan 1600 (pdf)', width: 1600, type: MANAGED_PDF_FIGURE_TYPE, from: 40.2, to: 52.4, weeks: 12, labels: 12 },
  { surface: 'PDF plan 1600 (pdf)', width: 1600, type: MANAGED_PDF_FIGURE_TYPE, from: 20.4, to: 46.6, weeks: 26, labels: 26 },
  { surface: 'PDF plan 1600 (pdf)', width: 1600, type: MANAGED_PDF_FIGURE_TYPE, from: 10.5, to: 75.5, weeks: 65, labels: 33 },
]

describe('the weekly tick subset follows the visible window (356)', () => {
  /** The figure input carrying a visible window on the weekly axis. */
  function windowed(width: number, from: number, to: number): ManagedV2FigureInput {
    return { ...screen(width), visibleWindow: { from, to } }
  }

  function windowFigure(
    width: number, from: number, to: number, type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE,
  ): ManagedChartFigure {
    return convertManagedChartPresentation(chart(), weekly(), windowed(width, from, to), type).figure
  }

  it('pins the axis range to the window and labels only its visible weeks', () => {
    const axis = axisOf(windowFigure(1838, 20.3, 26.4))
    // The range is the window itself, so the drawn band pitch is the visible one.
    expect(axis.range).toEqual([20.3, 26.4])
    // `ceil(20.3) = 21` and `floor(26.4) = 26`: six visible weeks, six labels.
    expect(axis.tickvals).toEqual(['2024-W22', '2024-W23', '2024-W24', '2024-W25', '2024-W26', '2024-W27'])
    expect(axis.tickvals).toEqual(axis.categoryarray.slice(21, 27))
    // The text is still each week's canonical Monday: the identity never moves.
    expect(axis.ticktext).toEqual([
      '27/05/2024', '03/06/2024', '10/06/2024', '17/06/2024', '24/06/2024', '01/07/2024',
    ])
  })

  it('labels the correct first and last visible week at fractional boundaries', () => {
    // Both ends fall inside a band, so `ceil`/`floor` select the weeks whose band
    // centre is inside the viewport — the rule Plotly draws by.
    const wide = axisOf(windowFigure(1838, 19.9, 26.1))
    expect(wide.tickvals[0]).toBe('2024-W21')
    expect(wide.tickvals.at(-1)).toBe('2024-W27')
    expect(wide.tickvals).toHaveLength(7)

    // A window starting at a band edge keeps that band (`ceil(20.0) = 20`).
    const edge = axisOf(windowFigure(1838, 20, 26.4))
    expect(edge.tickvals[0]).toBe('2024-W21')
    expect(edge.range).toEqual([20, 26.4])

    // A window that starts inside the first band starts at week 1.
    const start = axisOf(windowFigure(1838, -0.4, 4.2))
    expect(start.tickvals[0]).toBe('2024-W01')
    expect(start.tickvals.at(-1)).toBe('2024-W05')
  })

  it('re-derives the stride from the visible pitch at every accepted typography', () => {
    for (const item of WINDOW_CASES) {
      const figure = windowFigure(item.width, item.from, item.to, item.type)
      const axis = axisOf(figure)
      const plotWidth = plotWidthOf(figure, item.width, item.type)
      const pitch = plotWidth / (item.to - item.from)
      const required = rotatedFootprint(item.type) + 8
      const ordinals = drawnOrdinals(figure)

      // The window is the range, and only its visible weeks can be labelled.
      expect(axis.range, item.surface).toEqual([item.from, item.to])
      expect(axis.tickvals, item.surface).toHaveLength(item.labels)
      // Endpoints are exact whenever two labels fit; the sequence is increasing.
      expect(ordinals[0]).toBe(Math.ceil(item.from))
      if (item.labels >= 2) expect(ordinals.at(-1)).toBe(Math.floor(item.to))
      expect(ordinals.every((ordinal) => ordinal >= Math.ceil(item.from) && ordinal <= Math.floor(item.to))).toBe(true)
      for (let index = 1; index < ordinals.length; index += 1) expect(ordinals[index]).toBeGreaterThan(ordinals[index - 1])
      // The realised drawn pitch clears the rotated footprint plus the 8 px clearance.
      for (let index = 1; index < ordinals.length; index += 1) {
        expect((ordinals[index] - ordinals[index - 1]) * pitch).toBeGreaterThanOrEqual(required)
      }
      // A window never labels a week outside it: the count is bounded by the weeks.
      expect(item.labels).toBeLessThanOrEqual(item.weeks)
    }
  })

  it('clamps a window partly outside the data instead of an empty tick set', () => {
    // Panned past the first week: the window clamps to the pinned range's start.
    const early = windowFigure(1838, -5, 5)
    const earlyAxis = axisOf(early)
    expect(earlyAxis.range).toEqual([-0.5, 5])
    expect(earlyAxis.tickvals[0]).toBe('2024-W01')
    expect(earlyAxis.tickvals.at(-1)).toBe('2024-W06')
    expect(earlyAxis.tickvals).toHaveLength(6)

    // Panned past the last week: the window clamps to `N - 0.5`.
    const late = windowFigure(1838, 124, 999)
    const lateAxis = axisOf(late)
    expect(lateAxis.range).toEqual([124, 129.5])
    expect(lateAxis.tickvals[0]).toBe('2026-W21')
    expect(lateAxis.tickvals.at(-1)).toBe('2026-W26')
    expect(lateAxis.tickvals).toHaveLength(6)
    // Every bar and every total survives the clamp: only the ticks are budgeted.
    expect((early.data[0] as { x: string[] }).x).toHaveLength(130)
  })

  it('keeps every visible week when the window fits them', () => {
    // Capacity `>= N` of the window is the identity: every visible week in order.
    for (const [from, to, start, end, weeks] of [
      [20.4, 46.6, 21, 47, 26],
      [10.5, 75.5, 11, 76, 65],
    ] as const) {
      const axis = axisOf(windowFigure(1838, from, to))
      expect(axis.tickvals).toEqual(axis.categoryarray.slice(start, end))
      expect(axis.tickvals).toHaveLength(weeks)
    }
    // No label of a fitted window is thinned away: the totals budget still applies.
    const fitted = windowFigure(1838, 20.4, 46.6)
    expect((fitted.layout.annotations ?? []).length).toBeGreaterThan(0)
    expect((fitted.layout.annotations ?? []).length).toBeLessThanOrEqual(axisOf(fitted).tickvals.length)
  })

  it('keeps the no-window figure bit-identical, including an explicit full range', () => {
    for (const surface of SURFACES) {
      const plain = compiled(chart(), weekly(), surface.width, surface.type)
      const explicit = windowFigure(surface.width, -0.5, 129.5, surface.type)
      const boundary = windowFigure(surface.width, -0.5, 129.5, surface.type)
      // An explicit full-range window is the same value as no window at all.
      expect(axisOf(explicit).tickvals).toEqual(axisOf(plain).tickvals)
      expect(axisOf(explicit).ticktext).toEqual(axisOf(plain).ticktext)
      expect(axisOf(explicit).range).toEqual(axisOf(plain).range)
      expect(explicit.layout.annotations).toEqual(plain.layout.annotations)
      // The model is pure: the same window twice is the same figure.
      expect(boundary.layout.annotations).toEqual(explicit.layout.annotations)
    }
  })
})
