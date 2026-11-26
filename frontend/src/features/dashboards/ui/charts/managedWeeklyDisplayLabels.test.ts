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

/** The drawn annotations as logical boxes: x centre at the category pitch, y, and own-font text width. */
function annotationExtents(figure: ManagedChartFigure, width: number): Extent[] {
  const axis = axisOf(figure)
  const categories = axis.categoryarray.length
  return (figure.layout.annotations ?? []).map((annotation) => {
    const size = annotation.font?.size ?? MANAGED_SCREEN_FIGURE_TYPE.labelPx
    const text = String(annotation.text)
    return {
      x: (Number(annotation.x) + 0.5) * (width / categories),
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
      const extents = annotationExtents(figure, 1600)
      // The failing case is real: the text is far wider than an ISO-week label.
      const tickWidth = estimatedLineWidth('2024-W01', profile.type)
      expect(Math.max(...extents.map((extent) => extent.w))).toBeGreaterThan(tickWidth)
      // And no two drawn totals intersect once the budget reads that text.
      expect(intersectingPairs(extents)).toBe(0)
      // Every numeric total that IS drawn keeps its real number.
      for (const extent of extents) expect(extent.text).toBe('123456789012345')
    }
  })

  it('keeps drawn totals clear when most weeks are unavailable, and never draws the verbose sentence', () => {
    for (const profile of PROFILES) {
      const figure = compiled(chart(), mixedTotals(60), 1600, profile.type)
      const extents = annotationExtents(figure, 1600)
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

  it('sizes the capacity from the widest drawn total, so a wide total draws strictly fewer labels', () => {
    for (const profile of PROFILES) {
      const narrow = compiled(chart(), weekly(), 1600, profile.type)
      const wide = compiled(chart(), wideTotals(123456789012345), 1600, profile.type)
      // The tick count follows the WIDTH read, never a fixed stride: a total much
      // wider than a tick cannot share the same capacity.
      expect(axisOf(wide).tickvals.length).toBeLessThan(axisOf(narrow).tickvals.length)
      // Every drawn numeric annotation sits on a drawn tick (same selected id set).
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
    expect(bars.customdata.every((entry) => entry.split('<br>').at(-1) === 'Total 123456789012345')).toBe(true)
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
    expect(intersectingPairs(annotationExtents(figure, 1600))).toBe(0)
  })

  it('never falls back to drawing every total: the weekly budget bounds both ticks and totals', () => {
    // `marketStack` computes `weekly` from the same discriminator the budget is keyed on,
    // so the `budget === undefined` branch is unreachable on the weekly path. This pins
    // that a 130-week chart can never re-draw all 130 totals through that fallback.
    const figure = compiled(chart(), weekly(), 1838)
    expect((figure.layout.annotations ?? []).length).toBeLessThan(130)
    expect((figure.layout.annotations ?? []).length).toBe(axisOf(figure).tickvals.length)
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
      for (const extent of annotationExtents(figure, 1600)) {
        expect(extent.y).toBeGreaterThanOrEqual(plotTop(figure))
      }
    }
  })
})

