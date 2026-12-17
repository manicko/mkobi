import type { BarData, Data, Layout, ScatterData } from 'plotly.js'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import { DashboardQueryAnnotationKind, PackageChartKind } from '../../../../shared/types/enums'
import type {
  ChartResult, GroupIdentity, ProfileScatter, QueryWeekScope, TypedRow, TypedValue,
} from '../../../../shared/types/managedDashboard.types'
import type { ManagedChartFigure } from './managedChartConversion'
import {
  MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography,
} from './managedChartFigureType'
import {
  CHART_PALETTES, assignEntitySeriesStyles, assignSegmentSeriesStyles, entitySeriesStyle, resolveManagedChartPalette, segmentSeriesStyle, yearSeriesStyle,
  type ManagedV2FigureInput, type ManagedVisibleWindow, type SeriesStyle,
} from './managedChartPalette'
import {
  COMPARISON_LINE_COLOR, UNAVAILABLE_REASON_TEXT, amountAxisTicks, chartCutoffLabel,
  civilDateToDdMmYyyy, ddMmYyyyUtc, escapeHtml, formatAbsoluteLabel, formatDurationAverage,
  formatPercent, isoWeekStartUtc, latestShownYear, numericAxisTicks, numericValue,
  percentAxisTicks, toPercent,
} from './managedChartPlotValues'
import {
  placeScatterLabels,
  type PlacedScatterLabel,
  type ScatterLabelPlacement,
  type ScatterLabelPlot,
} from './managedScatterLabels'

type Axis = NonNullable<Layout['xaxis']>
type Annotation = NonNullable<Partial<Layout>['annotations']>[number]
type RowKey = TypedRow['key']
// plotly.js 4 removed the aggregate `PlotData` helper and declares each trace
// type separately; this figure builds only bar and scatter traces, so the loose
// "partial trace" base is their union. It also types `textposition` as a scalar
// although Plotly accepts one value per point, and omits the reversed
// `markers+text` mode spelling, both of which Plotly renders. Trace types stay
// literal so the union is discriminated.
type PlotTrace = (
  | (Omit<Partial<BarData>, 'textposition'> & {
      type: 'bar'
      offsetgroup?: string
      textposition?: BarData['textposition'] | readonly BarData['textposition'][]
    })
  | (Omit<Partial<ScatterData>, 'mode'> & {
      type: 'scatter'
      mode?: ScatterData['mode'] | 'markers+text'
    })
)

/**
 * The V2 figure's screen typography: the approved 12 px axis/legend and 11 px
 * bar-label design, used by the live chart and by the per-chart PNG.
 *
 * The dashboard PDF does not use it: it compiles the same figure with
 * {@link MANAGED_PDF_FIGURE_TYPE} so its printed text keeps the 9 pt floor.
 */
export const MANAGED_V2_FIGURE_TYPE = MANAGED_SCREEN_FIGURE_TYPE

/** The fonts, legends and the bar-label hiding floor derived from one profile. */
interface FigureTheme {
  plotFont: { size: number; color: string }
  uniformLabels: { uniformtext: { minsize: number; mode: 'hide' } }
  rightLegend: typeof RIGHT_LEGEND
  topLegend: typeof TOP_LEGEND
}

const PLOT_TEXT_COLOR = '#344255'
const RIGHT_LEGEND = { orientation: 'v', x: 1.02, xanchor: 'left', y: 1, yanchor: 'top', traceorder: 'normal' } as const
const TOP_LEGEND = { orientation: 'h', x: 0, xanchor: 'left', y: 1.02, yanchor: 'bottom', traceorder: 'normal' } as const

const THEMES: ReadonlyMap<ManagedFigureTypography, FigureTheme> = new Map([
  [MANAGED_SCREEN_FIGURE_TYPE, themeFor(MANAGED_SCREEN_FIGURE_TYPE)],
  [MANAGED_PDF_FIGURE_TYPE, themeFor(MANAGED_PDF_FIGURE_TYPE)],
])

/** Every text attribute the figure draws for one typography profile. */
function themeFor(type: ManagedFigureTypography): FigureTheme {
  return {
    plotFont: { size: type.axisPx, color: PLOT_TEXT_COLOR },
    // Plotly hides a bar label it cannot draw at `minsize`; the font is one pixel larger.
    uniformLabels: { uniformtext: { minsize: type.labelPx - 1, mode: 'hide' } },
    rightLegend: RIGHT_LEGEND,
    topLegend: TOP_LEGEND,
  }
}

/**
 * The compiled figure theme of one typography profile.
 *
 * A profile the module did not compile is refused rather than silently dressed
 * in the screen sizes: the PDF floor is checked against a measured number, so a
 * figure drawn at any other size would make that measurement wrong.
 */
function themeOf(type: ManagedFigureTypography): FigureTheme {
  const theme = THEMES.get(type)
  if (!theme) throw new Error('The managed chart figure supports only its declared typography profiles.')
  return theme
}

const hiddenValueAxis = { visible: false, showgrid: false, zeroline: false } as const

/** The shared categorical-axis line length for every caller and profile (task 038's approved wrap). */
const DEFAULT_LABEL_WIDTH = 25

/**
 * The caller's logical viewport as a figure frame, or `null`.
 *
 * A `fixed` viewport is an exact frame: its width and (required) height are both
 * pinned. A `content` viewport is a size request: only the width is authoritative
 * and `height` is `null`, so each figure keeps its own computed content height.
 * A content request MAY carry a frame: its height is then the ceiling the
 * discovery must not exceed, so a host never grows past the frame it declared
 * while still being free to settle smaller as the width grows. A non-positive or
 * non-finite width, or a `fixed` viewport without a valid height, is ignored
 * entirely — the figure stays exactly as it was.
 */
function validViewport(
  input: ManagedV2FigureInput,
): { width: number; height: number | null; ceiling: number | null } | null {
  const viewport = input.viewport
  if (!viewport) return null
  const { width, height, sizing } = viewport
  if (!Number.isFinite(width) || width <= 0) return null
  if (sizing === 'content') {
    const ceiling = height !== undefined && Number.isFinite(height) && height > 0 ? Math.round(height) : null
    return { width: Math.round(width), height: null, ceiling }
  }
  if (height === undefined || !Number.isFinite(height) || height <= 0) return null
  return { width: Math.round(width), height: Math.round(height), ceiling: null }
}

/**
 * The frame dimensions a caller's viewport pins, never an inferred default.
 *
 * The width is honoured in both modes. The height is pinned only for a `fixed`
 * viewport; a `content` viewport instead settles the layout's own computed
 * content height against the frame the caller declared, if any, so the content
 * height survives the spread and its growth still reaches the frame.
 */
function viewportFrame(input: ManagedV2FigureInput, content: Partial<Layout>): { width?: number; height?: number } {
  const viewport = validViewport(input)
  if (viewport === null) return {}
  return { ...settledContentFrame(input, content), ...(viewport.height === null ? {} : { height: viewport.height }) }
}

/**
 * The frame a content discovery settles into, never above its declared ceiling.
 *
 * A content request discovers the height its content needs at the measured width.
 * When the caller declared a frame (a measured host height, or a caller's own
 * measured figure), the settled height is that content requirement clipped to the
 * frame: the trivial content height may shrink below the frame as the width grows,
 * while a real legend/label growth still takes the frame up. The width itself is
 * never re-discovered — it stays exactly the measured one.
 */
function settledContentFrame(input: ManagedV2FigureInput, content: Partial<Layout>): Partial<Layout> {
  const viewport = validViewport(input)
  if (viewport === null) return {}
  if (viewport.ceiling === null) return { width: viewport.width }
  const needed = content.height
  const height = typeof needed === 'number' && Number.isFinite(needed) && needed > 0
    ? Math.round(Math.min(viewport.ceiling, needed))
    : viewport.ceiling
  return { width: viewport.width, height }
}

/** The figure builder shared by the screen, the PNG and the PDF paths. */
function figure(
  chart: PackageChartDefinition,
  data: PlotTrace[],
  layout: Partial<Layout>,
  type: ManagedFigureTypography,
  input?: ManagedV2FigureInput,
  options: { omitTitle?: boolean } = {},
): ManagedChartFigure {
  const theme = themeOf(type)
  return {
    // The two omitted spellings are valid Plotly attributes, so the public contract is unchanged.
    data: data as Data[],
    layout: {
      // A title has one owner per output: the PDF page caption suppresses the
      // in-image copy, so no redundant title band is reserved.
      ...(options.omitTitle ? {} : { title: { text: escapeHtml(chart.title) } }),
      font: { ...theme.plotFont }, paper_bgcolor: '#ffffff', plot_bgcolor: '#ffffff',
      ...theme.uniformLabels,
      ...layout,
      // The caller's viewport is authoritative for the WIDTH it measured. Its
      // height is pinned only when the caller authored an exact frame (task 162
      // repair); a content request keeps the computed content height, settled
      // against the frame it declared, if any (task 162 recheck).
      ...(input ? viewportFrame(input, layout) : {}),
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

function rowDimension(key: RowKey, field: string): string | null {
  const value = key[field]
  return value == null ? null : String(value)
}

function traceNumericValues(trace: unknown, field: 'x' | 'y'): number[] {
  const coordinates = (trace as Record<string, unknown> | undefined)?.[field]
  return Array.isArray(coordinates)
    ? coordinates.filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
    : []
}

function weekId(year: RowKey[string] | undefined, week: RowKey[string] | undefined): string | null {
  return year == null || week == null ? null : `${String(year).padStart(4, '0')}-W${String(week).padStart(2, '0')}`
}

/**
 * The ordered ISO week keys a weekly accepted result plots: the axis' categories.
 *
 * The weekly axis joins its categories on these keys, so the ordered list is the
 * accepted week domain. A caller compares it to decide whether a reported
 * visible window still belongs to the same plotted weeks: a replacement whose
 * week count is unchanged keeps every ordinal valid while plotting other weeks,
 * so the count alone cannot identify the domain (task 478).
 */
export function weeklyPlotKeys(result: Pick<ChartResult, 'rows' | 'scope'>): string[] {
  const observed = result.rows.flatMap(({ key }) => weekId(key.iso_year, key.iso_week) ?? [])
  const periods = result.scope.weekly_periods.flatMap((period) => weekId(period.iso_year, period.iso_week) ?? [])
  return [...new Set([...periods, ...observed])].sort((a, b) => a.localeCompare(b))
}

/** Each returned ISO week's canonical Monday, keyed by the ISO week id the axis joins on. */
function weekStartsByKey(periods: readonly QueryWeekScope[]): Map<string, string> {
  const weekStarts = new Map<string, string>()
  for (const period of periods) {
    const id = weekId(period.iso_year, period.iso_week)
    if (id !== null) weekStarts.set(id, period.week_start)
  }
  return weekStarts
}

/**
 * One ISO week's start date as `DD/MM/YYYY`.
 *
 * The scope's `week_start` is the canonical Monday, so it is used verbatim — a
 * midweek `effective_start` is never a label source. A week missing from the
 * scope falls back to a pure UTC derivation from the ISO key, so a legacy
 * payload still prints its true Monday without the local-getter civil helpers.
 * The ISO key itself stays the category id (order, join, hover): this map only
 * supplies the drawn text.
 */
function weeklyDateLabel(isoKey: string, weekStarts: ReadonlyMap<string, string>): string {
  const weekStart = weekStarts.get(isoKey)
  const civil = weekStart === undefined ? null : civilDateToDdMmYyyy(weekStart)
  if (civil !== null) return civil
  const [isoYear, isoWeek] = isoKey.split('-W')
  return ddMmYyyyUtc(isoWeekStartUtc(Number(isoYear), Number(isoWeek)))
}

function rowsBySeries(rows: readonly TypedRow[], idFor: (key: RowKey) => string | null): Map<string, TypedRow[]> {
  const series = new Map<string, TypedRow[]>()
  for (const row of rows) {
    const id = idFor(row.key)
    if (id === null) continue
    const bucket = series.get(id)
    if (bucket) bucket.push(row)
    else series.set(id, [row])
  }
  return series
}

/** The category ids one categorical axis labels, and the text drawn for each. */
interface GroupTickLabels {
  readonly ids: readonly string[]
  readonly labels: readonly string[]
}

/**
 * The categorical axis over a complete category list, drawing the ticks it is given.
 *
 * `categoryarray` is always EVERY id, so no bar, prior point or stacked segment ever
 * loses its position; `ticks` only decides which of them the axis labels. Omitted,
 * every category is ticked — the behaviour of every caller that has no density
 * budget (task 168).
 */
function categoricalAxis(
  ids: readonly string[],
  labels = ids,
  type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE,
  width = DEFAULT_LABEL_WIDTH,
  ticks: GroupTickLabels = { ids, labels },
): Partial<Axis> {
  return {
    type: 'category', categoryorder: 'array', categoryarray: [...ids],
    tickmode: 'array', tickvals: [...ticks.ids],
    ticktext: ticks.labels.map((label) => wrapPlotlyLabel(label, width)),
    automargin: true, showgrid: false, zeroline: false, tickfont: { ...themeOf(type).plotFont },
  }
}

/** The G05 duration group axis: a narrower line so the tick column can fit a phone. */
const G05_LINE_LENGTH = 18

/**
 * The average advance of one wrapped character, as a fraction of the axis font
 * size. A conservative rank for the figure's sans-serif stack (Cyrillic and
 * Latin); the figure layer has no font engine, so this is an estimate.
 */
const AVERAGE_CHARACTER_EM = 0.7

/** The breathing room a reserved gutter keeps beyond the estimated text width, in logical pixels. */
export const GUTTER_ROOM_PX = 16

/**
 * The logical width of one wrapped text line, estimated from its characters and a
 * font size in logical pixels — never a fabricated measurement. The one estimator
 * {@link estimatedLineWidth} and the text budget both read, so a total can be
 * measured at its own annotation size without inventing a second font model.
 */
function estimatedTextWidth(line: string, fontPx: number): number {
  const longest = line.split('<br>').reduce((widest, part) => (Array.from(part).length > Array.from(widest).length ? part : widest), '')
  return Math.ceil(Array.from(longest).length * AVERAGE_CHARACTER_EM * fontPx)
}

/**
 * The logical width of one wrapped tick line, estimated from its text and the
 * axis font size only — never a fabricated measurement.
 */
export function estimatedLineWidth(line: string, type: ManagedFigureTypography): number {
  return estimatedTextWidth(line, themeOf(type).plotFont.size)
}

/** Wrap long labels without dropping any source characters. */
function wrapPlotlyLabel(label: string, width: number): string {
  const characters = Array.from(label)
  const lines: string[] = []
  for (let start = 0; start < characters.length;) {
    let end = Math.min(start + width, characters.length)
    if (end < characters.length) {
      const whitespace = characters.slice(start, end).lastIndexOf(' ')
      if (whitespace > 0) end = start + whitespace + 1
    }
    lines.push(escapeHtml(characters.slice(start, end).join('')))
    start = end
  }
  return lines.join('<br>')
}

function entityLabel(group: GroupIdentity): string {
  return group.kind === 'others' ? 'Others' : group.label
}

/**
 * The legend/hover name of one stack segment.
 *
 * A duration profile plots seconds, so its segment names carry the unit. This is
 * the single rule for that name: the figure draws it and the paired frame
 * reserves its band from it, so the drawn legend and the reserved band cannot
 * disagree (task 160 validator P-11).
 */
export function segmentLegendName(segmentField: string, segment: string): string {
  return segmentField === 'duration_seconds' ? `${segment} s` : segment
}

function entityHoverLabel(group: GroupIdentity | undefined, id: string): string {
  return group?.kind === 'others' ? 'Others (pooled)' : group?.label ?? id
}

/**
 * Plotly 3.5.1's pinned ordinary legend-entry geometry, in logical pixels.
 *
 * Read from the installed package (`components/legend/draw.js:771,829` and
 * `constants/alignment.js:34`):
 *
 *     entryHeight = max(fontPx x LINE_SPACING x lineCount, MIN_ENTRY_PX) + ENTRY_ROOM_PX
 *
 * The `+3` and the minimum are charged PER ENTRY (including each wrapped line of
 * one entry), never once per legend. A pre-repair estimate of `1.9 em` per line
 * and a flat 80 px container base invented both terms, which over-reserved a
 * dense legend far past what Plotly draws (task 160 recheck).
 */
const LEGEND_LINE_SPACING = 1.3
const LEGEND_ENTRY_MIN_PX = 16
const LEGEND_ENTRY_ROOM_PX = 3

/**
 * The only container padding a legend pays, charged ONCE per legend and not
 * per group: Plotly's `itemGap` (5 px, `components/legend/constants.js`) above
 * the first row and below the last (`endPad = 2 x itemGap`, `draw.js:877,912`).
 * The figure sets `traceorder: 'normal'`, so `tracegroupgap` is never added, and
 * it never sets `legend.title`, so the title band is zero.
 */
const LEGEND_CONTAINER_PADDING_PX = 2 * 5

/**
 * The justified safety allowance added once, beyond the pinned geometry.
 *
 * One ordinary entry is exactly `max(12 x 1.3, 16) + 3 = 19` px on the screen
 * profile and `17 x 1.3 + 3 = 25.1` px on the PDF profile. The allowance covers
 * the container's `Math.ceil` (`draw.js:1043`) and the border box Plotly reports
 * at zero borderwidth; it never substitutes for a per-entry height, a font size
 * or the entry set. It is verified against the real rendered legend boxes by
 * Codex (§8 of the 160 research note).
 */
const LEGEND_SAFETY_ALLOWANCE_PX = 8

/** The one geometry every legend owner reserves: the entry heights, then the padding once. */
interface LegendGeometry {
  /** The complete reservation, in logical pixels. */
  readonly needPx: number
  /** The number of legend entries. */
  readonly entries: number
  /** The number of rendered lines those entries wrap to. */
  readonly lines: number
}

/**
 * How a legend lays its entries out: a vertical column of rows, or a horizontal
 * band of wrapped rows.
 */
export type LegendOrientation = 'vertical' | 'horizontal'

/**
 * The reservation an entry list needs, in logical pixels.
 *
 * The ONE formula every legend consumer reads ({@link rightLegendHeight},
 * {@link topLegendMargin}, {@link horizontalLegendBand},
 * {@link legendReservationExceedsCeiling}, {@link legendOverflowLimit}) — no
 * consumer carries its own copy of it.
 *
 * - vertical: every entry takes `max(font x 1.3 x lineCount, 16) + 3` and they
 *   stack without gaps, exactly as `draw.js:902-906` advances `_height`.
 * - horizontal: a row's height is its tallest entry (`draw.js:1023`) and a new
 *   row starts only once the next entry cannot fit on the line, so a multi-line
 *   entry starts a row of its own (`draw.js:920-1033`). The band is therefore
 *   the sum of those row heights; the figure draws each wrapped row as its own
 *   legend entry, so the same per-entry sum describes the band it renders.
 * - either way the container padding is added once and the allowance once.
 */
export function legendGeometry(
  lines: readonly number[], type: ManagedFigureTypography, orientation: LegendOrientation = 'vertical',
): LegendGeometry {
  const fontPx = themeOf(type).plotFont.size
  const entryHeight = (lineCount: number) =>
    Math.max(fontPx * LEGEND_LINE_SPACING * Math.max(1, lineCount), LEGEND_ENTRY_MIN_PX) + LEGEND_ENTRY_ROOM_PX
  // A vertical column stacks every entry; a wrapped horizontal band starts a new
  // row per multi-line entry, so both sum the same per-entry heights.
  const rows = orientation === 'vertical' ? lines : lines.map((lineCount) => Math.max(1, lineCount))
  return {
    needPx: Math.ceil(rows.reduce((sum, lineCount) => sum + entryHeight(lineCount), 0)
      + LEGEND_CONTAINER_PADDING_PX + LEGEND_SAFETY_ALLOWANCE_PX),
    entries: lines.length,
    lines: lines.reduce((sum, lineCount) => sum + Math.max(1, lineCount), 0),
  }
}

/** Which legend a chart reserves: a vertical right column or a horizontal top band. */
export type LegendPolicy = 'right' | 'top'

const LEGEND_ORIENTATION: Readonly<Record<LegendPolicy, LegendOrientation>> = { right: 'vertical', top: 'horizontal' }

/**
 * The explicit typed limitation of a legend that cannot be reserved whole at the
 * technical ceiling. It is a presentation limit only — no entry is hidden.
 */
export interface LegendOverflow {
  readonly kind: 'legend_overflow_limit'
  readonly legend: LegendPolicy
  /** The reservation the complete legend asks for, in logical pixels. */
  readonly requiredPx: number
  /** The documented technical ceiling it exceeds, in logical pixels. */
  readonly ceilingPx: number
  /** The number of legend entries (never reduced by the limitation). */
  readonly entries: number
  /** The number of rendered legend lines those entries wrap to. */
  readonly lines: number
}

/** The rendered line count of every legend entry, the input of {@link legendGeometry}. */
function legendLineCounts(traces: readonly { readonly name?: string }[]): number[] {
  return traces.map((trace) => (trace.name ?? '').split('<br>').length)
}

/**
 * The documented technical ceiling for a reserved legend height.
 *
 * A dense response that would need more is a technical limit of the figure, not
 * a product population cap: the height grows to the ceiling and stops there.
 */
export const MAX_LEGEND_HEIGHT_PX = 1200

/**
 * The minimum right-legend height, in logical pixels.
 *
 * Content-aware: {@link legendGeometry} reserves every entry's real rendered
 * height (each `<br>` wrap included) plus the container padding once. The
 * reservation only ever grows, never hides an entry or shrinks a font, and stops
 * at the documented ceiling. It is independent of the plot geometry by design, so
 * the plot keeps its own height and the figure grows.
 */
function rightLegendHeight(
  traces: readonly PlotTrace[], minimum: number, type: ManagedFigureTypography,
): number {
  return Math.min(MAX_LEGEND_HEIGHT_PX, Math.max(minimum, legendGeometry(legendLineCounts(traces), type).needPx))
}

/**
 * The top margin for a horizontal legend above the plot, in logical pixels.
 *
 * A horizontal legend wraps entry by entry across the plot width, so the band is
 * the same {@link legendGeometry} applied to the entries the figure draws. It is
 * grow-only (`max` with the chart's own minimum band) and stops at the same
 * documented ceiling, so the legend never competes with the modebar and no entry
 * is hidden. The caller adds the same growth to the figure height, so the plot
 * keeps its drawing area instead of being squeezed.
 *
 * `orientation` is the orientation of the legend being reserved: the figure's
 * shared policy is given the names it already wrapped, while the overflow report
 * is told which legend it measures.
 *
 * Exported so the paired frame reserves its shared top band from the very same
 * policy, never a second copy of the arithmetic (task 160 recheck).
 */
export function topLegendMargin(
  traces: readonly { readonly name?: string }[], minimum: number, type: ManagedFigureTypography,
  orientation: LegendOrientation = 'horizontal',
): number {
  return Math.min(MAX_LEGEND_HEIGHT_PX, Math.max(minimum, legendGeometry(legendLineCounts(traces), type, orientation).needPx))
}

/**
 * The reserved top band a horizontal stack needs for the legend it actually draws.
 *
 * This is the complete policy for such a band, in one place. `profileStack`
 * renders from it, and the paired frame reserves its shared band through it, so
 * neither can drift from the other (task 160 validator P-11).
 *
 * With a usable width, the band is what Plotly 3.5.1 really draws at that width:
 * each entry advances by its symbol gap plus its estimated text width
 * ({@link estimatedLineWidth}) and its neighbours by `itemGap` 5
 * (`components/legend/draw.js:505-515,875-877,993-1032`); a new row starts only
 * when the next entry no longer fits, and a row is as tall as its TALLEST entry.
 * The band is that sum over rows, plus the container padding and allowance once,
 * under the chart's own `max(76, 50 + n x 6)` floor. The 94 px it replaced stacked
 * three one-line entries vertically that Plotly drew as one 36 px row.
 *
 * Without a width a caller keeps the conservative vertical estimate: a narrow card
 * can make every entry take its own row, so nothing can be under-reserved for a
 * caller whose card was never measured.
 */
export function horizontalLegendBand(
  names: readonly string[], type: ManagedFigureTypography, usableWidth?: number | null,
): number {
  return Math.min(MAX_LEGEND_HEIGHT_PX, horizontalLegendRequirement(names, type, usableWidth).rawPx)
}

/**
 * The packed legend requirement at one usable width, before the ceiling clamp
 * (task 160g).
 *
 * `rawPx` is what the legend really needs when its entries are packed into the
 * paper width: the sum of the row heights Plotly draws. `reservedPx` is the same
 * number clamped to the technical ceiling, i.e. exactly what
 * {@link horizontalLegendBand} reserves. One calculation therefore feeds BOTH the
 * reservation and the overflow verdict, so a legend that packs into 530 px can no
 * longer be refused by a vertical estimate of 1538 px for the entries it never
 * stacks that way.
 *
 * Without a usable width the conservative vertical estimate remains the raw
 * requirement: nothing can be under-reserved for an unmeasured caller.
 */
export function horizontalLegendRequirement(
  names: readonly string[], type: ManagedFigureTypography, usableWidth?: number | null,
): { readonly rawPx: number; readonly reservedPx: number } {
  const traces = names.map((name) => ({ name: wrapPlotlyLabel(name, DEFAULT_LABEL_WIDTH) }))
  const floor = Math.max(76, 50 + traces.length * 6)
  const rawPx = usableWidth === undefined || usableWidth === null || !Number.isFinite(usableWidth) || usableWidth <= 0
    ? topLegendMargin(traces, floor, type, 'vertical')
    : Math.max(floor, packedLegendBand(packedLegendRows(traces, usableWidth, type), type))
  return { rawPx, reservedPx: Math.min(MAX_LEGEND_HEIGHT_PX, rawPx) }
}

/**
 * The line counts of a horizontal legend packed at one usable width.
 *
 * Entries are placed in drawn order; an entry whose advance would overflow the
 * available width starts a new row, and each row reports the line count of its
 * tallest entry — the `_height += maxItemHeightInRow` step of
 * `components/legend/draw.js:1015-1031`.
 */
function packedLegendRows(
  traces: readonly { readonly name?: string }[], usableWidth: number, type: ManagedFigureTypography,
): number[] {
  const rows: number[] = []
  let rowWidth = 0
  let rowLines = 0
  for (const trace of traces) {
    const name = trace.name ?? ''
    const advance = legendEntryAdvancePx(name, type)
    if (rowLines > 0 && rowWidth + advance + LEGEND_ITEM_GAP_PX > usableWidth) {
      rows.push(rowLines)
      rowWidth = 0
      rowLines = 0
    }
    rowWidth += advance + LEGEND_ITEM_GAP_PX
    rowLines = Math.max(rowLines, Math.max(1, name.split('<br>').length))
  }
  if (rowLines > 0) rows.push(rowLines)
  return rows
}

/** Plotly's legend `itemGap` between two entries of one row (`components/legend/constants.js`). */
const LEGEND_ITEM_GAP_PX = 5

/** The symbol and indent a horizontal legend draws before an entry's text (`draw.js:505-515`). */
const LEGEND_ENTRY_SYMBOL_PX = 30

/** The band of already-packed rows: each row's tallest entry, then the container once. */
function packedLegendBand(rows: readonly number[], type: ManagedFigureTypography): number {
  const fontPx = themeOf(type).plotFont.size
  const entryHeight = (lineCount: number) =>
    Math.max(fontPx * LEGEND_LINE_SPACING * Math.max(1, lineCount), LEGEND_ENTRY_MIN_PX) + LEGEND_ENTRY_ROOM_PX
  return Math.ceil(rows.reduce((sum, lineCount) => sum + entryHeight(lineCount), 0)
    + LEGEND_CONTAINER_PADDING_PX + LEGEND_SAFETY_ALLOWANCE_PX)
}

/** One entry's drawn advance: its symbol, then the estimated width of its longest line. */
function legendEntryAdvancePx(name: string, type: ManagedFigureTypography): number {
  return LEGEND_ENTRY_SYMBOL_PX + estimatedLineWidth(name, type)
}

/**
 * The logical width a vertical right legend really draws, in logical pixels.
 *
 * The width counterpart of {@link horizontalLegendBand}: a vertical column advances
 * every entry by the same {@link legendEntryAdvancePx} (symbol plus estimated text),
 * so its width is the widest entry, never below Plotly's own minimum entry box, plus
 * the container padding once — the same constants the height owner uses. It reads
 * the tick font (`themeOf(type).plotFont`), which is the legend font the figure sets.
 *
 * Measured against the real replay's right band at 1920 (247 px) and 1366 (237 px).
 * Exported so a plot-width budget and its test share this one owner instead of
 * copying an arithmetic (task 168).
 */
export function verticalLegendWidthPx(names: readonly string[], type: ManagedFigureTypography): number {
  const widest = names.reduce((most, name) => Math.max(most, legendEntryAdvancePx(name, type)), 0)
  return Math.ceil(Math.max(widest, LEGEND_ENTRY_MIN_PX) + LEGEND_CONTAINER_PADDING_PX)
}

/**
 * Whether a legend's unreserved need exceeds the technical ceiling.
 *
 * The ceiling is a documented technical bound, never a product population cap.
 * When it is reached the figure must not silently short-reserve the legend: the
 * caller propagates an explicit typed limitation instead (task 160 repair). The
 * need is measured with the same per-entry geometry the reservations use. A
 * `minimum` band at the ceiling is a declared layout, not an overflow.
 */
export function legendReservationExceedsCeiling(
  traces: readonly PlotTrace[],
  minimum: number,
  type: ManagedFigureTypography,
  policy: LegendPolicy = 'right',
  orientation: LegendOrientation = LEGEND_ORIENTATION[policy],
): boolean {
  return legendNeed(traces, minimum, type, orientation) > MAX_LEGEND_HEIGHT_PX
}

/** The reservation a complete legend asks for, in logical pixels, before the ceiling. */
function legendNeed(
  traces: readonly PlotTrace[], minimum: number, type: ManagedFigureTypography, orientation: LegendOrientation,
): number {
  return Math.max(minimum, legendGeometry(legendLineCounts(traces), type, orientation).needPx)
}

/**
 * The explicit typed limitation for a legend that cannot be reserved in full.
 *
 * It carries the policy and the measured need, so a consumer reports the real
 * shortfall instead of a clamp. It is a presentation limitation only: no data is
 * dropped and no legend entry is hidden.
 */
function legendOverflowLimit(
  traces: readonly PlotTrace[], minimum: number, type: ManagedFigureTypography, policy: LegendPolicy,
  orientation: LegendOrientation = LEGEND_ORIENTATION[policy],
  packedNeedPx?: number,
): LegendOverflow {
  const geometry = legendGeometry(legendLineCounts(traces), type, orientation)
  return {
    kind: 'legend_overflow_limit',
    legend: policy,
    // A horizontal legend reports the RAW packed requirement it was refused for,
    // never the vertical estimate of the entries it packs into rows (task 160g).
    requiredPx: packedNeedPx ?? Math.max(minimum, geometry.needPx),
    ceilingPx: MAX_LEGEND_HEIGHT_PX,
    entries: geometry.entries,
    lines: geometry.lines,
  }
}

/**
 * Attach the typed limitation when the complete legend cannot be reserved.
 *
 * The figure itself is unchanged: every trace and the clamped reservation stay as
 * built, so nothing is hidden, and only the explicit state reports the bound.
 */
function withLegendLimit(
  compiled: ManagedChartFigure,
  traces: readonly PlotTrace[],
  minimum: number,
  type: ManagedFigureTypography,
  policy: LegendPolicy,
  orientation: LegendOrientation = LEGEND_ORIENTATION[policy],
  packedNeedPx?: number,
): ManagedChartFigure {
  // When a packed requirement is supplied, it is the whole verdict: the legend is
  // refused iff that same number exceeds the ceiling, and it is reported verbatim.
  const exceeds = packedNeedPx === undefined
    ? legendReservationExceedsCeiling(traces, minimum, type, policy, orientation)
    : packedNeedPx > MAX_LEGEND_HEIGHT_PX
  if (!exceeds) return compiled
  return {
    ...compiled,
    presentationLimit: 'legend_overflow_limit',
    legendLimit: legendOverflowLimit(traces, minimum, type, policy, orientation, packedNeedPx),
  }
}

/** A value's display text by unit; an unavailable value keeps its typed reason. */
function valueText(typed: TypedValue | undefined, unit: 'absolute' | 'percent' = 'absolute'): string {
  const value = numericValue(typed)
  if (value !== null) return unit === 'percent' ? formatPercent(value) : formatAbsoluteLabel(value)
  return typed?.reason ? UNAVAILABLE_REASON_TEXT[typed.reason] : 'no data observed'
}

function insideTextColor(hex: string): string {
  const channels = [1, 3, 5].map((offset) => {
    const value = Number.parseInt(hex.slice(offset, offset + 2), 16) / 255
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
  })
  const luminance = 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
  return luminance >= 0.21 ? '#1b2634' : '#ffffff'
}

interface BarSeries {
  name: string
  style: SeriesStyle
  rows: readonly TypedRow[]
  category: (key: RowKey) => string | null
  label: (category: string) => string
  shareWidth?: boolean
  shareLabel?: boolean
  horizontal?: boolean
  verticalText?: boolean
  legendRank?: number
  offsetGroup?: string
  /**
   * The chart's week totals by category id, appended to native hover as
   * `Total <formatted>`. Weekly charts only: every week keeps its total in hover
   * even when its annotation is withheld for density (task 168).
   */
  totals?: ReadonlyMap<string, string>
}

function barTrace(series: BarSeries, type: ManagedFigureTypography): PlotTrace {
  const categories: string[] = []
  const values: Array<number | null> = []
  const text: string[] = []
  const customdata: string[] = []
  for (const row of series.rows) {
    const category = series.category(row.key)
    if (category === null) continue
    const absolute = row.values.value
    const share = row.values.share
    const width = numericValue(series.shareWidth ? share : absolute)
    const visible = numericValue(series.shareLabel ? share : absolute)
    const total = series.totals?.get(category)
    categories.push(category)
    values.push(width !== null && series.shareWidth ? toPercent(width) : width)
    text.push(visible === null ? '' : series.shareLabel ? formatPercent(visible) : formatAbsoluteLabel(visible))
    customdata.push([
      escapeHtml(series.label(category)),
      `Value ${valueText(absolute)}`,
      ...(share ? [`Share ${valueText(share, 'percent')}`] : []),
      ...(total === undefined ? [] : [`Total ${total}`]),
    ].join('<br>'))
  }

  const color = insideTextColor(series.style.color)
  return {
    type: 'bar', name: series.name, orientation: series.horizontal ? 'h' : 'v',
    x: series.horizontal ? values : categories, y: series.horizontal ? categories : values,
    // Design fills are opaque catalogue colours: a bar carries its semantic
    // colour and nothing else, so the per-variant hatch pattern is never applied.
    marker: { color: series.style.color },
    text, textposition: 'inside', insidetextanchor: series.offsetGroup ? 'start' : 'middle',
    textangle: series.verticalText ? -90 : 0, textfont: { size: type.labelPx, color },
    constraintext: 'inside', customdata, hovertemplate: '%{customdata}<extra>%{fullData.name}</extra>',
    legendrank: series.legendRank, offsetgroup: series.offsetGroup,
  }
}

/** One stack total's drawn text: its whole number, or the typed unavailable reason. */
function totalLabel(value: TypedValue | undefined): string {
  const total = numericValue(value)
  return total === null ? `Total unavailable: ${valueText(value)}` : formatAbsoluteLabel(total)
}

/**
 * Every week's total as its hover text.
 *
 * The hover keeps the COMPLETE typed reason for a missing total
 * (`Total unavailable: <reason>`), while the drawn inline annotation stays numeric
 * only (see {@link stackTotals}); a finite total is its whole number. Both read the
 * one `numericValue`/`valueText` pair, so a hover line and a drawn label can never
 * disagree. Exported so a test can assert the hover set against the drawn set.
 */
export function weekTotals(
  result: ChartResult, categoryFor: (key: RowKey) => string | null,
): Map<string, string> {
  const totals = new Map<string, string>()
  for (const annotation of result.annotations) {
    if (annotation.kind !== DashboardQueryAnnotationKind.STACK_TOTAL) continue
    const category = categoryFor(annotation.dimensions)
    if (category === null || totals.has(category)) continue
    totals.set(category, totalLabel(annotation.value))
  }
  return totals
}

/**
 * The total annotations for the weeks in `visible`, positioned by their ordinal in the
 * complete category list.
 *
 * `visible` omitted draws every annotated week (annual stacks); a weekly caller passes
 * its budgeted tick set so the drawn totals are exactly the labelled weeks (task 168).
 *
 * `numericOnly` is the weekly inline policy: a total with no finite value gets NO
 * inline annotation — its complete reason lives in native hover
 * ({@link weekTotals}) and in the coverage/unavailable notices, never as a verbose
 * sentence over the plot that could also reach the title. Every other chart family
 * keeps its current unavailable annotation. A missing total is never drawn as zero.
 */
function stackTotals(
  result: ChartResult, categories: readonly string[], categoryFor: (key: RowKey) => string | null,
  type: ManagedFigureTypography, visible?: ReadonlySet<string>, numericOnly = false,
): Annotation[] {
  const ordinals = new Map(categories.map((id, index) => [id, index]))
  return result.annotations.flatMap((annotation) => {
    if (annotation.kind !== DashboardQueryAnnotationKind.STACK_TOTAL) return []
    const category = categoryFor(annotation.dimensions)
    const x = category === null ? undefined : ordinals.get(category)
    const value = numericValue(annotation.value)
    if (x === undefined || (category !== null && visible !== undefined && !visible.has(category))) return []
    if (numericOnly && value === null) return []
    return [{
      x, xref: 'x', y: value ?? 1, yref: value === null ? 'paper' : 'y',
      text: totalLabel(annotation.value),
      hovertext: valueText(annotation.value), showarrow: false, yanchor: 'bottom', yshift: 5, font: { size: type.labelPx },
    }]
  })
}

/**
 * The top and bottom bands a whole-figure legend chart draws its plot inside.
 *
 * A right legend occupies the whole figure, so the legend envelope
 * ({@link legendGeometry}.`needPx`) is CONTENT: the chart's own `t` and `b`
 * bands are added once on top of it. Using the envelope as the whole height left
 * the plot at `height - t - b`, smaller than the legend it must show, and the
 * last entries were clipped (task 160 recheck: 580 px of entries in a 486 px
 * plot). Both whole-figure branches (`marketStack`, vertical `profileStack`)
 * read these same values as their margins, so the arithmetic has one owner.
 *
 * The chart's own MINIMUM is a property of the whole figure, not content: it is
 * taken with the composed height (`max(minimum, envelope + bands)`), so a
 * reference-shaped chart whose legend needs nothing keeps its baseline height
 * instead of growing by the bands alone (task 160 d2fb5359).
 */
const VERTICAL_LEGEND_TOP_BAND_PX = 48
const VERTICAL_LEGEND_BOTTOM_BAND_PX = 54

/** The figure height a whole-figure right legend needs: on top of the whole-figure minimum. */
function verticalLegendFigureHeight(
  minimumPx: number, envelopePx: number, bottomBandPx = VERTICAL_LEGEND_BOTTOM_BAND_PX,
): number {
  return Math.max(minimumPx, envelopePx + VERTICAL_LEGEND_TOP_BAND_PX + bottomBandPx)
}

/**
 * The whole-figure right-legend stack shared by the annual G01/G02 and weekly G04 charts.
 *
 * Every category, bar, prior point and snapshot value is drawn exactly as returned.
 * Only the weekly chart carries a display budget: when its full ISO-week ticks cannot
 * fit one line the axis labels — and the totals drawn beside them — become one evenly
 * spread, deterministic subset, and every week's total moves into native hover so no
 * number is lost. The annual stacks keep every label (task 168).
 */
function marketStack(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput, type: ManagedFigureTypography,
  options: { omitTitle?: boolean } = {},
): ManagedChartFigure {
  const theme = themeOf(type)
  const weekly = chart.period === 'iso_week_previous_year'
  const share = chart.kind === PackageChartKind.SHARE_BAR
  const categoryFor = (key: RowKey) => weekly ? weekId(key.iso_year, key.iso_week) : rowDimension(key, 'year')
  const weekStarts = weekly ? weekStartsByKey(result.scope.weekly_periods) : new Map<string, string>()
  const categories = weekly
    ? weeklyPlotKeys(result)
    : [...new Set(result.rows.flatMap(({ key }) => categoryFor(key) ?? []))].sort((a, b) => Number(a) - Number(b))
  const latestYear = weekly ? null : latestShownYear(chart, result)
  const cutoff = weekly ? null : chartCutoffLabel(result.observed_range, latestYear)
  const yearLabel = (year: string): string =>
    cutoff !== null && latestYear !== null && year === String(latestYear) ? cutoff : year
  const totals = weekly ? weekTotals(result, categoryFor) : undefined
  const rows = rowsBySeries(result.rows, (key) => rowDimension(key, 'group'))
  // Presence is only where a group actually draws a segment, so an empty period
  // never invents adjacency between the brands on either side of it (task 302).
  const presence = new Map<string, Set<string>>()
  for (const { key } of result.rows) {
    const group = rowDimension(key, 'group')
    const category = categoryFor(key)
    if (group === null || category === null) continue
    const bucket = presence.get(group)
    if (bucket) bucket.add(category)
    else presence.set(group, new Set([category]))
  }
  const renderedGroups = result.groups.filter((group) => rows.has(group.id))
  const styles = assignEntitySeriesStyles(input, renderedGroups, presence)
  const bars = result.groups.flatMap((group, index) => {
    const seriesRows = rows.get(group.id)
    return seriesRows ? [barTrace({
      name: wrapPlotlyLabel(entityLabel(group), DEFAULT_LABEL_WIDTH), style: styles.get(group.id) ?? entitySeriesStyle(input, group), rows: seriesRows,
      category: categoryFor, label: (category) => `${category} · ${entityHoverLabel(group, group.id)}`, shareWidth: share, shareLabel: share,
      verticalText: weekly, legendRank: result.groups.length - index, totals,
    }, type)] : []
  })

  const traces = [...bars]
  if (weekly) {
    const prior = new Map<string, TypedValue>()
    for (const comparison of result.comparisons) {
      const id = weekId(comparison.key.iso_year, comparison.key.iso_week)
      if (id !== null && comparison.values.prior && !prior.has(id)) prior.set(id, comparison.values.prior)
    }
    traces.push({
      type: 'scatter', mode: 'lines', name: 'Prior ISO year total', legendrank: result.groups.length + 1,
      x: categories, y: categories.map((id) => numericValue(prior.get(id))), connectgaps: false,
      line: { color: COMPARISON_LINE_COLOR, width: 2 },
      customdata: categories.map((id) => valueText(prior.get(id))),
      hovertemplate: '%{x}<br>%{customdata}<extra>%{fullData.name}</extra>',
    })
  }

  // Only the weekly chart budgets its ticks and totals; the annual stacks label every
  // year. The two weekly budgets are independent (task 310): the axis capacity comes
  // from the rotated date footprint, and the totals keep their own width budget at the
  // annotation font. A wide total no longer narrows the axis — it only thins the drawn
  // totals (task 168's coupling is deliberately reversed, research 313 §4.4).
  const numericTotals = weekly
    ? result.annotations.flatMap((annotation) => annotation.kind === DashboardQueryAnnotationKind.STACK_TOTAL
      ? (() => { const value = numericValue(annotation.value); return value === null ? [] : [formatAbsoluteLabel(value)] })()
      : [])
    : []
  const budget = weekly
    ? weeklyLabelBudget(
      categories, type, stackPlotWidth(input, traces.map((trace) => trace.name ?? ''), type), numericTotals,
      input.visibleWindow,
    )
    : undefined
  // The axis pin: the clamped visible window (which is the whole range when the
  // caller supplied none), so the modelled band pitch is the drawn pitch.
  const pinnedRange: [number, number] = budget === undefined
    ? [-0.5, categories.length - 0.5]
    : [budget.range[0], budget.range[1]]
  // Not even one complete numeric total fits a category band: omit the optional
  // annotations for this frame (every total stays in native hover) instead of clamping
  // a zero fit to one. The axis keeps its own independently budgeted ticks.
  const drawTotals = chart.show_totals && (budget === undefined || budget.annotationCapacity >= 1)
  // The weekly legend minimum keeps the plot at 318 px once the 92 px rotated-date
  // band is charged (458 - 48 - 92); the PDF frame stays capped at 650 and accepts its
  // own smaller plot (research 313 §9). The shared bottom band stays 54 for every
  // other family, so only this weekly margin moves.
  const legendMinimum = weekly ? 458 : 350
  const bottomBand = weekly ? weeklyAxisBottomBandPx(type) : VERTICAL_LEGEND_BOTTOM_BAND_PX
  const tickLabels: GroupTickLabels | undefined = weekly
    ? (budget === undefined
      ? undefined
      : { ids: budget.ticks.ids, labels: budget.ticks.ids.map((id) => weeklyDateLabel(id, weekStarts)) })
    : (cutoff !== null ? { ids: categories, labels: categories.map(yearLabel) } : undefined)
  return withLegendLimit(figure(chart, traces, {
    // The right legend occupies the whole figure: its envelope, then its bands
    // once, and never below the whole-figure minimum the chart declares.
    height: verticalLegendFigureHeight(legendMinimum, rightLegendHeight(traces, 0, type), bottomBand),
    barmode: 'stack', bargap: weekly ? 0.06 : 0.2,
    showlegend: true, legend: { ...theme.rightLegend, font: { ...theme.plotFont } },
    // A weekly axis draws only its budgeted weeks as `DD/MM/YYYY` dates, near vertical
    // (`tickangle: -90`). Task 168 rejected UNBUDGETED auto-rotation, not rotation
    // itself: the pitch budget above now supplies the bound, so a fixed near-vertical
    // angle is the same policy completed — never "fix" the angle back to 0. The
    // category range is pinned because Plotly's autorange pads this axis (~10 % tighter
    // drawn bands) and insets the bars by several categories; the pin makes the
    // budget's visible pitch the drawn pitch (research 313 §6.1). When the host has
    // zoomed, the pin IS the visible window, so a recompile keeps both the zoom and its
    // re-derived subset instead of snapping back to the full range (task 356).
    xaxis: {
      ...categoricalAxis(categories, undefined, type, DEFAULT_LABEL_WIDTH, tickLabels),
      ...(weekly ? { tickangle: -90, range: pinnedRange, autorange: false } : {}),
    },
    yaxis: { ...hiddenValueAxis, ...(share ? { range: [0, 100] } : {}) },
    annotations: drawTotals
      ? stackTotals(result, categories, categoryFor, type, budget === undefined ? undefined : new Set(budget.totalIds), weekly)
      : [],
    margin: { t: VERTICAL_LEGEND_TOP_BAND_PX, r: 16, b: bottomBand, l: STACK_LEFT_BAND_PX },
  }, type, input, options), traces, legendMinimum, type, 'right')
}
function comparableBars(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput, type: ManagedFigureTypography,
  options: { omitTitle?: boolean } = {},
): ManagedChartFigure {
  const theme = themeOf(type)
  const groups = new Map(result.groups.map((group) => [group.id, group]))
  const ids = [...groups.keys()]
  const byYear = rowsBySeries(result.rows, (key) => rowDimension(key, 'year'))
  const years = [...byYear.keys()].sort((a, b) => Number(a) - Number(b))
  const latestYear = latestShownYear(chart, result)
  const cutoff = chartCutoffLabel(result.observed_range, latestYear)
  const yearLabel = (year: string): string =>
    cutoff !== null && latestYear !== null && year === String(latestYear) ? cutoff : year
  const traces = years.map((year, index) => barTrace({
    name: yearLabel(year), style: yearSeriesStyle(input.paletteId, Number(year)), rows: byYear.get(year) ?? [],
    category: (key) => rowDimension(key, 'group'), label: (id) => entityHoverLabel(groups.get(id), id),
    verticalText: true, legendRank: index, offsetGroup: year,
  }, type))
  // The declared 370 px figure already contains the 76 px top band once, and the
  // band's own growth carries the legend above the plot: the band is never added
  // a second time (task 160 d2fb5359).
  const topBand = topLegendMargin(traces, 76, type)
  return withLegendLimit(figure(chart, traces, {
    height: 370 + (topBand - 76),
    barmode: 'group', showlegend: true, legend: { ...theme.topLegend, font: { ...theme.plotFont } },
    xaxis: categoricalAxis(ids, result.groups.map(entityLabel), type), yaxis: { ...hiddenValueAxis },
    margin: { t: topBand, r: 22, b: 58, l: 20 },
  }, type, input, options), traces, 76, type, 'top')
}

export function comparableWindowNotes(result: ChartResult): string[] {
  return (result.comparable_ytd?.windows ?? []).flatMap((window) => {
    if (window.observed_start === window.start && window.observed_end === window.end) return []
    return [`${window.year} observed ${window.observed_start} to ${window.observed_end}. Requested ${window.start} to ${window.end}.`]
  })
}

function durationRail(result: Pick<ChartResult, 'annotations'>, ids: readonly string[], type: ManagedFigureTypography): Annotation[] {
  const ordinals = new Map(ids.map((id, index) => [id, index]))
  return result.annotations.flatMap((annotation) => {
    if (annotation.kind !== DashboardQueryAnnotationKind.DURATION_AVERAGE) return []
    const id = rowDimension(annotation.dimensions, 'group')
    const y = id === null ? undefined : ordinals.get(id)
    if (y === undefined) return []
    const seconds = numericValue(annotation.value)
    const text = seconds === null ? 'Av unavailable' : formatDurationAverage(seconds)
    return [{ x: 1.025, xref: 'paper', y, yref: 'y', text, xanchor: 'left', showarrow: false,
      hovertext: seconds === null ? valueText(annotation.value) : formatDurationAverage(seconds), font: { size: type.labelPx } }]
  })
}

/**
 * The G05 Av rail is a paper annotation placed `0.025 x plot width` past the
 * plot's right edge (`x: 1.025`, `xref: 'paper'`), plus Plotly's 1 px
 * `borderpad` (`annotations/attributes.js`). The reserved right band must hold
 * that paper offset AND the complete formatted text, or the tail is clipped at
 * the plot-side clip rectangle (the reopened `aff7b7af` defect).
 */
const AVERAGE_RAIL_PAPER_OFFSET = 0.025
const ANNOTATION_BORDER_PAD_PX = 1

/** The documented minimum right band the Av rail keeps, in logical pixels. */
const AVERAGE_RAIL_MIN_BAND_PX = 96

/** The logical width a G05 figure assumes when the caller supplied no measured viewport. */
const AVERAGE_RAIL_DEFAULT_WIDTH_PX = 960

/** The left gutter the whole-figure stack charts reserve, in logical pixels. */
const STACK_LEFT_BAND_PX = 20

/**
 * The horizontal room a near-vertical weekly label keeps between its neighbours,
 * in logical pixels. It is the smallest documented clearance that still holds the
 * wide-reference promise (research 313 §4.2).
 */
const ROTATED_TICK_CLEARANCE_PX = 8

/**
 * The horizontal footprint of one `-90°` tick label, in logical pixels.
 *
 * Plotly lays an axis label box out at its own `LINE_SPACING` (1.3) of the axis
 * font size, so a vertical label's horizontal extent is that box height, not its
 * text width — the one Plotly constant this estimate shares with the legend.
 */
function rotatedLabelFootprintPx(type: ManagedFigureTypography): number {
  return Math.ceil(type.axisPx * LEGEND_LINE_SPACING)
}

/** The widest date the weekly axis draws: `DD/MM/YYYY` is always ten characters. */
const WEEKLY_DATE_LABEL = '01/01/2024'

/** Plotly's tick length (5 px) plus its label padding (3 px) below the axis line. */
const ROTATED_TICK_MARGIN_PX = 8

/**
 * The bottom band a weekly axis needs for its rotated dates, in logical pixels:
 * the label's long axis at the axis font plus Plotly's own tick geometry.
 *
 * Weekly-only. The shared {@link VERTICAL_LEGEND_BOTTOM_BAND_PX} stays for the
 * annual stacks and both profile families, whose axes keep horizontal labels.
 */
function weeklyAxisBottomBandPx(type: ManagedFigureTypography): number {
  return estimatedLineWidth(WEEKLY_DATE_LABEL, type) + ROTATED_TICK_MARGIN_PX
}

/**
 * The weekly axis' two independent display budgets.
 *
 * The axis labels are drawn near-vertical as `DD/MM/YYYY` dates, so their
 * horizontal footprint is the rotated text height, not the text width; the totals
 * stay horizontal at the annotation font. Conflating the two let a wide total thin
 * the axis (task 168), so each budget is sized on its own geometry.
 */
interface WeeklyLabelBudget {
  /** The ISO week ids the axis labels, in drawn order. Never the drawn date text. */
  readonly ticks: GroupTickLabels
  /** How many evenly spaced rotated labels the plot width holds. */
  readonly capacity: number
  /**
   * The category range the axis pins, in fractional ordinals: the visible window
   * clamped to `[-0.5, N - 0.5]`, or the whole range when the caller supplied none.
   */
  readonly range: readonly [number, number]
  /** The width one complete numeric total annotation needs at the annotation font. */
  readonly totalWidth: number
  /**
   * How many complete numeric total annotations one line holds. `0` means not even
   * one fits — the frame omits optional totals instead of clamping a zero to one.
   */
  readonly annotationCapacity: number
  /** The drawn ticks that also draw their total annotation. */
  readonly totalIds: readonly string[]
}

/** The widest estimated text width among `lines` at one font size, in logical pixels. */
function widestLinePx(lines: readonly string[], fontPx: number): number {
  return lines.reduce((widest, line) => Math.max(widest, estimatedTextWidth(line, fontPx)), 0)
}

/**
 * The width the whole-figure stack charts draw in, in logical pixels: the caller's
 * measured width minus the left gutter and the right legend band
 * ({@link verticalLegendWidthPx}). An unmeasured caller takes the same default width
 * `profileStack` assumes. It reads no pair-frame inset — a stack is not a pair.
 * Exported so the weekly pitch budget's test derives the very plot width the figure
 * draws in, never a literal (research 313 §4.2).
 */
export function stackPlotWidth(input: ManagedV2FigureInput, names: readonly string[], type: ManagedFigureTypography): number {
  const width = validViewport(input)?.width ?? AVERAGE_RAIL_DEFAULT_WIDTH_PX
  return Math.max(0, width - STACK_LEFT_BAND_PX - verticalLegendWidthPx(names, type))
}

/**
 * The smallest drawn pitch between adjacent labelled ticks, in logical pixels —
 * the realised stride after the ordinals are rounded, never the average.
 */
function realisedDrawnPitchPx(ordinals: readonly number[], pitch: number, stride: number): number {
  if (ordinals.length < 2) return stride * pitch
  let smallest = Number.POSITIVE_INFINITY
  for (let index = 1; index < ordinals.length; index += 1) {
    smallest = Math.min(smallest, ordinals[index] - ordinals[index - 1])
  }
  return smallest * pitch
}

/**
 * A fractional category ordinal clamped into the pinned range `[-0.5, count - 0.5]`.
 *
 * A pan can put either end outside the drawn data; clamping keeps the visible
 * span inside the axis so a window never resolves to an empty tick set.
 */
function clampOrdinal(value: number, count: number): number {
  return Math.min(Math.max(value, -0.5), count - 0.5)
}

/**
 * The weekly axis' display budgets: the axis capacity from the rotated label
 * geometry and the drawn totals from their own text width (research 313 §4.4).
 *
 * The axis draws a deterministic, evenly spaced subset of the ISO week ids. One
 * `-90°` date occupies `footprint = ceil(1.3 x axisPx)` horizontal pixels plus the
 * documented clearance, so a band of `plotWidth / visible` holds one label every
 * `stride = max(1, ceil((footprint + clearance) / pitch))` categories, where the
 * pitch is the VISIBLE band pitch (`plotWidth / (to - from)`). `capacity` is
 * `min(visible, floor((visible - 1) / stride) + 1)`. The average-width form the
 * horizontal policy used over-packs once the ordinals round — 66 labels overlap at
 * a 1610 px plot — so capacity is derived from the stride floor. The chosen
 * ordinals stay `round(k x (visible-1) / (n-1))` from the first visible ordinal, so
 * both window endpoints are exact for `n >= 2` and the sequence is strictly
 * increasing. A capacity that holds every visible id returns them unchanged — the
 * identity a fitting small fixture relies on.
 *
 * `window` is the host's visible category window in the pinned range's own
 * coordinates (a `plotly_relayout` x range), clamped here to `[-0.5, N - 0.5]`. Its
 * fractional ends follow Plotly's own draw rule: `ceil(from)` is the first and
 * `floor(to)` the last week whose band centre is inside the viewport. Without a
 * window the range is `[-0.5, N - 0.5]` and every value below is bit-identical to
 * the pre-window budget, including the totals stride.
 *
 * The totals keep their own width budget at the annotation font. A total is wider
 * than a rotated label, so only every `totalStride`-th drawn tick also draws its
 * total, where `totalStride` divides the totals' width by the realised drawn
 * pitch. `annotationCapacity` is `0` when even one complete total cannot fit a
 * category band, and every omitted total stays in native hover.
 */
export function weeklyLabelBudget(
  ids: readonly string[], type: ManagedFigureTypography, plotWidth: number,
  totalTexts: readonly string[] = [], window?: ManagedVisibleWindow,
): WeeklyLabelBudget {
  const count = ids.length
  const from = count === 0 ? -0.5 : clampOrdinal(window?.from ?? -0.5, count)
  const to = count === 0 ? -0.5 : clampOrdinal(window?.to ?? count - 0.5, count)
  const span = to - from
  const pitch = count === 0 || span <= 0 ? 0 : plotWidth / span
  const stride = pitch > 0
    ? Math.max(1, Math.ceil((rotatedLabelFootprintPx(type) + ROTATED_TICK_CLEARANCE_PX) / pitch))
    : Math.max(1, count)
  const first = count === 0 ? 0 : Math.min(Math.max(Math.ceil(from), 0), count - 1)
  const last = count === 0 ? -1 : Math.min(Math.max(Math.floor(to), 0), count - 1)
  const visible = Math.max(0, last - first + 1)
  const capacity = visible === 0 ? 0 : Math.min(visible, Math.floor((visible - 1) / stride) + 1)
  const ordinals = capacity === 0
    ? []
    : capacity < 2
      ? [first]
      : Array.from({ length: capacity }, (_, index) => first + Math.round((index * (visible - 1)) / (capacity - 1)))
  const chosen = ordinals.map((ordinal) => ids[ordinal])
  const totalWidth = widestLinePx(totalTexts, type.labelPx)
  const annotationCapacity = totalTexts.length === 0
    ? 1
    : Math.max(0, Math.floor((plotWidth + GUTTER_ROOM_PX) / (totalWidth + GUTTER_ROOM_PX)))
  const drawnPitch = realisedDrawnPitchPx(ordinals, pitch, stride)
  const totalStride = totalWidth > 0 && drawnPitch > 0
    ? Math.max(1, Math.ceil((totalWidth + GUTTER_ROOM_PX) / drawnPitch))
    : 1
  const totalIds = chosen.filter((_, index) => index % totalStride === 0)
  return { ticks: { ids: chosen, labels: chosen }, capacity, range: [from, to], totalWidth, annotationCapacity, totalIds }
}

/**
 * The right band the Av rail's complete text needs, in logical pixels.
 *
 * Sized from the FORMATTED text at the call site (Cyrillic-aware character
 * count), never a fixture length: a shorter integer label (task 167) narrows
 * the band automatically and a longer value widens it. `plotWidth` is the plot
 * width the paper fraction multiplies, so the invariant holds exactly:
 * `band >= 0.025 x plotWidth + text + 2 x borderpad`.
 *
 * Exported so a test reads this one owner instead of re-deriving its arithmetic.
 */
export function averageRailBandPx(
  width: number, leftGutter: number, text: string, type: ManagedFigureTypography,
): number {
  const plotWidth = Math.max(0, width - leftGutter - AVERAGE_RAIL_MIN_BAND_PX)
  const textPx = Math.ceil(Array.from(text).length * AVERAGE_CHARACTER_EM * type.labelPx)
  return Math.max(AVERAGE_RAIL_MIN_BAND_PX, Math.ceil(
    AVERAGE_RAIL_PAPER_OFFSET * plotWidth + textPx + 2 * ANNOTATION_BORDER_PAD_PX + GUTTER_ROOM_PX,
  ))
}

/** The widest of a chart's own rail texts, the one the shared band must hold. */
function widestRailText(annotations: readonly Annotation[]): string {
  return annotations.reduce((widest, annotation) => String(annotation.text).length > widest.length
    ? String(annotation.text) : widest, '')
}

/**
 * Whether a chart really draws the Av rail.
 *
 * The rail exists only when the chart declares it AND the result carries duration
 * annotations to format; a declared chart without them draws nothing. Exported so
 * a paired section and the view can agree with `profileStack` on this one rule
 * instead of restating it (task 160 R4).
 */
export function drawsDurationRail(
  chart: Pick<PackageChartDefinition, 'show_duration_average'>,
  result: { readonly annotations?: ChartResult['annotations'] },
): boolean {
  if (chart.show_duration_average !== true) return false
  return Object.values(result.annotations ?? {}).some((annotation) =>
    annotation.kind === DashboardQueryAnnotationKind.DURATION_AVERAGE)
}

/**
 * The widest Av rail text a paired section draws, from its shared results.
 *
 * A paired member reserves a right band for the legend's paper width, and that
 * band must hold the rail of ANY member of the section: a member without the rail
 * itself still sits beside one that draws it. The text is read from the same
 * `duration_average` annotations the figures render (task 167 formats them), so
 * no fixture length or copied constant can disagree with what is drawn.
 */
export function sectionRailText(
  results: readonly Pick<ChartResult, 'annotations'>[], type: ManagedFigureTypography,
): string {
  return results.reduce((widest, result) => {
    const ids = result.annotations.map((annotation) => rowDimension(annotation.dimensions, 'group') ?? '')
    const text = widestRailText(durationRail(result, ids, type))
    return text.length > widest.length ? text : widest
  }, '')
}

/**
 * The widest in-bar label string the figure's bar traces draw.
 *
 * The row-band inequality needs the drawn box of the label Plotly measures, and
 * the figure already computed every string in its trace `text`: this reads the
 * widest of them, so no fixture literal or source-share guess can disagree with
 * what is drawn.
 */
function widestBarLabel(traces: readonly PlotTrace[]): string {
  return traces.reduce((widest, trace) => {
    const text = trace.text
    const labels = Array.isArray(text) ? text : text === undefined || text === null ? [] : [text]
    return labels.reduce((most, label) => (Array.from(String(label)).length > Array.from(most).length ? String(label) : most), widest)
  }, '')
}

/**
 * The one geometry policy for a horizontal chart's group labels (task 160).
 *
 * A paired share/stack pair must line up: both members wrap the group names
 * with the same rule, reserve the same left gutter from the widest wrapped line
 * plus the documented breathing room (never below the shared 20 px floor), and
 * place rows on the same pitch. The G05 duration column wraps narrower, so it
 * narrows through the same formula rather than a second rule.
 */

/** The smallest row pitch any horizontal chart keeps, in logical pixels. */
const MIN_ROW_PITCH_PX = 24

/** The breathing room between one group label's full block and its neighbour, in logical pixels. */
const GROUP_ROW_GAP_PX = 4

/**
 * The narrowest line a group label may be wrapped to, in characters.
 *
 * Only reached when the measured card width is so small that the label share
 * cannot hold even one ordinary word; below it a row keeps a legal line rather
 * than splitting a name character by character.
 */
const MIN_GROUP_LINE_CHARS = 4

/**
 * The share of one card's real width a category band holds its own tick label.
 *
 * plotly.js sizes a category band from the label it draws (`ax.d2p` divides the
 * plot span by the band size, `axes.js`), so a legend-free horizontal chart pays
 * this share horizontally. A vertical chart's band is the width-per-category,
 * which no label spends.
 */
const CATEGORY_LABEL_BAND_SHARE_HORIZONTAL = 0.5

/**
 * The share of a card's real width the group labels may reserve, at most.
 *
 * A horizontal stack draws its bars right of the label gutter, so a single
 * label column never spends more than this share of the card: at 1920 the
 * category band's 0.5 share would leave the plot visibly half the card. A
 * single exported chart (this figure) and a paired frame (`resolvePairFrame`)
 * read the SAME value, so both choose the same wrap for the same width.
 */
export const MAX_LABEL_SHARE_OF_SLOT = 0.25

/** The reserved left gutter: the widest wrapped group line, plus breathing room. */
function horizontalLabelGutter(ticktext: readonly string[], type: ManagedFigureTypography): number {
  return ticktext.reduce((widest, line) => Math.max(widest, estimatedLineWidth(line, type) + GUTTER_ROOM_PX), 20)
}

/**
 * The one line advance of a wrapped group label, in logical pixels.
 *
 * Plotly advances each text line by `fontPx x LINE_SPACING`
 * (`components/legend/draw.js:771`, `alignment.js:34`), and the first line's own
 * font box is already inside that advance. A plain text row therefore costs ONE
 * advance, never the advance plus a second line box: the real three-line 12 px
 * tick Codex measured as a 46.2 px box is `3 x ceil(12 x 1.3) = 48`, and the
 * pre-repair `+ 0.7 em` per line counted that box twice (task 160 recheck).
 */
function groupLabelLineHeight(type: ManagedFigureTypography): number {
  return Math.ceil(type.axisPx * LEGEND_LINE_SPACING)
}

/** Plotly's own per-side padding inside a bar before an in-bar label fits (`traces/bar/constants.js:5`). */
const BAR_TEXT_PAD_PX = 3

/** Plotly's coerced default `bargap` for a gapped categorical bar chart (`traces/bar/layout_defaults.js:58`). */
const USUAL_BAR_GAP = 0.2

/** The compact gap a dense horizontal figure takes when the usual gap cannot hold its labels. */
const COMPACT_BAR_GAP = 0.05

/**
 * The row pitch a set of wrapped group labels needs, in logical pixels.
 *
 * plotly.js sizes a category band from the label it draws and centres the tick on
 * it, so a SINGLE-LINE label already fits its band and keeps the smallest legal
 * pitch ({@link MIN_ROW_PITCH_PX}). A label that wraps into several rows renders
 * taller than that band, and a fixed pitch then overlaps every neighbour (task
 * 160 recheck: 29 adjacent overlaps at 390, each label over 46 px tall) — so such
 * a chart takes one real line advance per rendered label line plus the small
 * inter-row gap, from the real wrapped text and the selected typography, never a
 * constant and never a doubled line box.
 *
 * That tick pitch is a FLOOR, not the whole answer: an in-bar label shares the
 * same row (`traces/bar/plot.js:611-612`, `:780-783`, `:806-808`) and is hidden by
 * `uniformtext` when the row cannot hold it (`uniform_text.js:49`). {@link rowBand}
 * raises the floor to the band the drawn bar label needs; the gap is chosen with
 * it, so the two are one decision.
 *
 * Exported so the paired frame derives its shared pitch from this same rule.
 */
export function groupRowPitch(labels: readonly string[], type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE): number {
  return rowBand(labels, type, MIN_ROW_PITCH_PX, null).pitch
}

/** The row pitch and the bar gap one horizontal figure draws, decided together. */
export interface RowBand {
  /** The category band each row is drawn on, in logical pixels. */
  readonly pitch: number
  /** The `bargap` the figure must emit explicitly, so Plotly cannot coerce its own default. */
  readonly barGap: number
}

/**
 * Plotly hides an in-bar label when the row cannot hold it at the `uniformtext`
 * floor: `rowInnerBand - 2 x TEXTPAD >= t_y x minsize / labelPx`
 * (`traces/bar/plot.js:611-612`, `:780-783`, `:806-808`, `uniform_text.js:49`),
 * where `t_y` is the text box HEIGHT, not its width. A single-line label's height
 * is one line advance, the same `groupLabelLineHeight` the group-label rows use
 * (Codex measured `33%` as 39.92 x 21 px at the 17 px profile: the height is 21,
 * the width 39.92, so a character-width metric over-estimates by nearly 2x).
 * `minsize` is `labelPx - 1` (task 160 d2fb5359/e).
 *
 * The gap is the usual 0.2 while the real per-row allocation of the COMPOSED
 * figure already satisfies the inequality; otherwise the row takes the compact
 * positive 0.05 and its own band.
 *
 * `allocation(rowBandPx)` is the room the figure will actually give each row at
 * that pitch ({@link allocatedRowBand}), so a sparse three-row figure whose
 * minimum height already provides ample rows keeps the usual gap instead of
 * taking 0.05 from a nominal 24 px floor (task 160 c7097885). A caller with no
 * figure to compose (the pair frame's pure pitch owner) defaults to the identity.
 */
function rowBand(
  labels: readonly string[],
  type: ManagedFigureTypography,
  floorPx: number,
  widestLabelText: string | null,
  allocation: (rowBandPx: number) => number = (rowBandPx) => rowBandPx,
): RowBand {
  const tallest = labels.reduce((most, label) => Math.max(most, label.split('<br>').length), 1)
  const tickPitch = Math.max(MIN_ROW_PITCH_PX, tallest <= 1
    ? MIN_ROW_PITCH_PX : tallest * groupLabelLineHeight(type) + GROUP_ROW_GAP_PX)
  // The drawn box height: one line advance per line the label wraps into.
  const textHeight = widestLabelText === null
    ? 0 : Math.max(1, widestLabelText.split('<br>').length) * groupLabelLineHeight(type)
  const required = textHeight * ((type.labelPx - 1) / type.labelPx) + 2 * BAR_TEXT_PAD_PX
  const pitch = Math.max(tickPitch, floorPx)
  if (allocation(pitch) * (1 - USUAL_BAR_GAP) >= required) return { pitch, barGap: USUAL_BAR_GAP }
  return { pitch: Math.max(pitch, Math.ceil(required / (1 - COMPACT_BAR_GAP))), barGap: COMPACT_BAR_GAP }
}

/**
 * The height of a horizontal structure plot: the shared top band, the figure's
 * real bottom band and one row per group.
 *
 * The bottom band is {@link VERTICAL_LEGEND_BOTTOM_BAND_PX}, exactly the `margin.b`
 * the same figure draws, so each band is charged once. An implicit 64 px used to
 * stand there while the margin carried 54, so 10 px of every horizontal figure went
 * uncharged (task 160 c7097885).
 */
function horizontalPlotHeight(rows: number, topMargin: number, rowPitch = MIN_ROW_PITCH_PX): number {
  return Math.max(360, topMargin + VERTICAL_LEGEND_BOTTOM_BAND_PX + rows * rowPitch)
}

/**
 * The row space the composed horizontal figure will really give each row.
 *
 * `horizontalPlotHeight` keeps its own minimum, so a sparse figure allocates more
 * than `rows x pitch`; the gap decision must read that real allocation, not the
 * nominal pitch (task 160 c7097885).
 */
function allocatedRowBand(rows: number, topMargin: number, pitch: number): number {
  return (horizontalPlotHeight(rows, topMargin, pitch) - topMargin - VERTICAL_LEGEND_BOTTOM_BAND_PX)
    / Math.max(1, rows)
}

/**
 * The line length group labels wrap to.
 *
 * A paired frame supplies the one shared length both members use. Without one
 * (the export path compiles no pair frame), the length comes from the REAL
 * logical width and the selected typography: the label column is ONE left band
 * shared by every row, so its allowed width never depends on how many rows are
 * drawn. It is the smaller of the category band's share of the card and the
 * pair frame's own `MAX_LABEL_SHARE_OF_SLOT` budget — the value the paired
 * charts already prove leaves a usable bar area — minus the gutter's breathing
 * room, at the average character advance. A chart with no measured width keeps
 * the declared wrap of its own type (G05's narrower column, else the shared
 * default); a fixed length is only a fallback where no width is known.
 */
function groupLabelWrapLength(
  input: ManagedV2FigureInput, type: ManagedFigureTypography, duration: boolean,
): number {
  const shared = pairWrapLength(input)
  if (shared !== undefined) return shared
  const width = validViewport(input)?.width
  if (width === undefined) return duration ? G05_LINE_LENGTH : DEFAULT_LABEL_WIDTH
  const tickPx = themeOf(type).plotFont.size
  const band = Math.min(width * CATEGORY_LABEL_BAND_SHARE_HORIZONTAL, width * MAX_LABEL_SHARE_OF_SLOT)
  const textPx = Math.max(1, band - GUTTER_ROOM_PX)
  return Math.max(MIN_GROUP_LINE_CHARS, Math.floor(textPx / (AVERAGE_CHARACTER_EM * tickPx)))
}

/** The shared top band when the chart belongs to a paired frame, else its own. */
function pairTopBand(input: ManagedV2FigureInput, own: number): number {
  return input.pairFrame?.topBand ?? own
}

/** The shared wrap length a paired frame supplies, if any. */
function pairWrapLength(input: ManagedV2FigureInput): number | undefined {
  return input.pairFrame?.wrapLength
}

/**
 * The insets a paired frame supplies for the legend's paper width, if any.
 *
 * A paired figure's horizontal legend sits above the plot and therefore packs
 * across the plot's own width, not the card's: the shared group gutter (already
 * fixed by the frame) and the member's right band are outside it. The frame
 * carries the section's shared Av rail text so a member that draws no rail still
 * reserves the one beside it. An absent inset keeps the whole measured width —
 * the standalone and export path compiles no pair frame (task 160 4d8ce734).
 */
function pairLegendInset(
  input: ManagedV2FigureInput,
): NonNullable<NonNullable<ManagedV2FigureInput['pairFrame']>['legendInset']> | undefined {
  return input.pairFrame?.legendInset
}

function profileStack(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput, type: ManagedFigureTypography,
  options: { omitTitle?: boolean } = {},
): ManagedChartFigure {
  const theme = themeOf(type)
  const groups = new Map(result.groups.map((group) => [group.id, group]))
  const ids = [...groups.keys()]
  const bySegment = rowsBySeries(result.rows, (key) => rowDimension(key, 'segment'))
  const field = chart.segment_field ?? ''
  const duration = field === 'duration_seconds'
  const horizontal = chart.orientation === 'h'
  const share = chart.kind === PackageChartKind.SHARE_BAR
  const segments = result.segment_order ?? [...bySegment.keys()].sort((a, b) => field === 'duration_seconds'
    ? Number(a) - Number(b) || a.localeCompare(b) : a.localeCompare(b))
  // The walk list has exactly one definition: the declared `segment_order`
  // filtered to segments that draw a row, otherwise the sorted rendered keys.
  // Catalogue pins are reserved first and absolute (register row `P15`), so an
  // unlisted label moves instead of a canonical one.
  const renderedSegments = segments.filter((segment) => bySegment.has(segment))
  const styles = assignSegmentSeriesStyles(input, field, renderedSegments)
  const traces = segments.flatMap((segment, index) => {
    const rows = bySegment.get(segment)
    if (!rows) return []
    const segmentLabel = segmentLegendName(field, segment)
    return [barTrace({
      name: wrapPlotlyLabel(segmentLabel, DEFAULT_LABEL_WIDTH),
      // `renderedSegments` is exactly the traced set, so the map always has this
      // label; the `??` stays as a defensive single-label resolver (never a
      // second colour source) for a caller that traces outside the walk list.
      style: styles.get(segment) ?? segmentSeriesStyle(input.paletteId, field, segment), rows,
      category: (key) => rowDimension(key, 'group'), label: (id) => `${entityHoverLabel(groups.get(id), id)} · ${segmentLabel}`,
      horizontal, shareWidth: share, shareLabel: true, legendRank: horizontal ? index : segments.length - index,
    }, type)]
  })

  // A paired frame supplies one wrap length and one gutter for both charts, so
  // their group rows align; otherwise the chart derives both from its own real
  // width and the selected typography (the fixed lengths remain only for a caller
  // that has no measured width).
  const wrapLength = groupLabelWrapLength(input, type, duration)
  const namesAxis = categoricalAxis(
    ids, result.groups.map(entityLabel), type, wrapLength,
  )
  const axisValues = traces.flatMap((trace) => traceNumericValues(trace, horizontal ? 'x' : 'y'))
  const valueAxis: Partial<Axis> = share
    ? { ...percentAxisTicks(), range: [0, 100], showgrid: false, zeroline: false }
    : { ...(amountAxisTicks(axisValues, true) ?? {}), showgrid: false, zeroline: false }
  const leftMargin = horizontal ? (input.pairFrame?.labelGutter ?? horizontalLabelGutter((namesAxis.ticktext ?? []) as readonly string[], type)) : 20
  const annotations = chart.show_duration_average ? durationRail(result, ids, type) : []
  // The Av rail's complete formatted text and its paper offset are reserved in the
  // right band at the figure's real width; `96` stays the floor for a short label.
  // A paired section hands over its shared rail TEXT, but the band is always the
  // member's own band at its own gutter: handing over a band computed at another
  // gutter would let the rail overflow this member's plot.
  //
  // A paired section hands its shared text to the member that DRAWS the rail only
  // (`managedDashboardPairFrames::pairMemberRailText`), the same condition the
  // pair resolves each paper width with, so `railText` and `rightBand` below
  // always describe the same member. An inset that carries an EMPTY text must
  // therefore stay empty: `averageRailBandPx` floors at 96, and falling back to
  // the figure's own text would only mask that with an arbitrary band. The
  // `widestRailText` fallback belongs to a caller with no pair frame at all.
  const inset = pairLegendInset(input)
  const railText = inset === undefined ? widestRailText(annotations) : inset.railText
  const railBand = averageRailBandPx(
    validViewport(input)?.width ?? AVERAGE_RAIL_DEFAULT_WIDTH_PX, leftMargin, railText, type,
  )
  // A horizontal legend sits above the plot and packs entry by entry, so its real
  // usable width is the PLOT's: the measured card minus the left gutter and the
  // member's own right/Av band, both from the existing inset owners — never the
  // whole card, which ignored the rail altogether. A paired frame fixes the
  // gutter for both members and shares the section's rail text, so each member
  // packs its own legend in its own paper width and the pair band is the max of
  // those packings (task 160 4d8ce734). A caller with no frame (the export path)
  // keeps the measured card width, unchanged.
  const measuredWidth = validViewport(input)?.width ?? null
  // On the PAIR path the reserved band follows the rail the member DRAWS, which
  // `drawsDurationRail` decides from the same flag the pair's `ownPaperWidth` uses,
  // plus the duration annotations that make a rail drawable. A paired member that
  // declares the flag but carries no rail keeps the pair's narrow `20` band
  // instead of reserving the 96 px rail floor for a paper the pair packed at `20`
  // (task 160 R4). A caller without a pair frame keeps the band its margins have
  // always drawn, so the export geometry is untouched.
  const rightBand = inset === undefined
    ? (chart.show_duration_average ? railBand : 20)
    : (drawsDurationRail(chart, result) ? railBand : 20)
  const usableWidth = measuredWidth === null
    ? null
    : Math.max(0, measuredWidth - leftMargin - rightBand)
  // One packed requirement for the whole verdict: its clamped value IS the
  // reservation and its raw value is what the ceiling decides on (task 160g).
  const legendNeed = horizontal
    ? horizontalLegendRequirement(
      renderedSegments.map((segment) => segmentLegendName(field, segment)),
      type, usableWidth,
    )
    : null
  const legendBand = legendNeed === null ? null : legendNeed.reservedPx
  const topMargin = legendBand ?? 48
  const topBand = pairTopBand(input, topMargin)
  // The row band holds BOTH inputs: the wrapped tick label AND the drawn in-bar
  // label with Plotly's own padding. The gap is decided with the band (one policy,
  // `rowBand`) against the row space the COMPOSED figure really allocates, so the
  // compact positive gap is taken only where the usual one cannot hold the figure's
  // own percentage strings and a sparse figure keeps the usual gap. A paired frame
  // supplies one pitch for both members so corresponding rows sit on one baseline.
  const band = horizontal
    ? rowBand(
      (namesAxis.ticktext ?? []) as readonly string[], type, input.pairFrame?.rowPitch ?? 0, widestBarLabel(traces),
      (rowBandPx) => allocatedRowBand(ids.length, topBand, rowBandPx),
    )
    : null
  // A vertical profile stack's right legend occupies the whole figure, so the
  // reservation is its legend ENVELOPE plus the chart's own bands, added once,
  // and never below the 400 px whole-figure minimum.
  const verticalLegend = rightLegendHeight(traces, 0, type)
  const compiled = figure(chart, traces, {
    // The shared top band is already inside this height once, so it is never
    // added a second time (task 160 d2fb5359: the duplicate `+ (topBand - 48)`).
    height: band === null
      ? verticalLegendFigureHeight(400, verticalLegend)
      : horizontalPlotHeight(ids.length, topBand, band.pitch),
    ...(band === null ? {} : { bargap: band.barGap }),
    barmode: 'stack', showlegend: true, legend: { ...(horizontal ? theme.topLegend : theme.rightLegend), font: { ...theme.plotFont } },
    xaxis: horizontal ? valueAxis : namesAxis,
    yaxis: horizontal ? { ...namesAxis, autorange: 'reversed' } : { ...valueAxis, visible: false },
    annotations,
    margin: {
      // The shared top band is reserved exactly once, never added to the chart's own.
      t: topBand, r: rightBand, b: VERTICAL_LEGEND_BOTTOM_BAND_PX,
      l: leftMargin,
    },
  }, type, input, options)
  // At the technical ceiling the legend is reported as an explicit typed limit,
  // never silently clipped or scrolled. The verdict reads the SAME packed band the
  // reservation used (the packed horizontal result), so a legend that really packs
  // into its paper width is never refused by the obsolete vertical estimate — that
  // estimate survives only as `horizontalLegendBand`'s unknown-width fallback.
  // A packed requirement decides the ceiling only where the legend really packed
  // into a measured paper width. Without one, `horizontalLegendBand` kept the
  // conservative vertical estimate (the unknown-width fallback) and the verdict
  // must keep scoring it exactly as before.
  return horizontal
    ? withLegendLimit(compiled, traces, pairTopBand(input, topMargin), type, 'top', 'horizontal',
      usableWidth === null ? undefined : legendNeed?.rawPx)
    : withLegendLimit(compiled, traces, 400, type, 'right')
}

// Plotly clamps linear ranges outside this finite safe interval internally.
const PLOTLY_LINEAR_LIMIT = Number.MAX_VALUE * 1e-4

function paddedRange(center: number, values: readonly number[]): [number, number] | null {
  let minimum = center
  let maximum = center
  for (const value of values) {
    minimum = Math.min(minimum, value)
    maximum = Math.max(maximum, value)
  }
  const extent = Math.max(1, Math.abs(minimum), Math.abs(maximum))
  const pad = maximum === minimum ? extent * 0.1
    : Math.max((maximum - minimum) * 0.1, extent * Number.EPSILON * 8)
  const start = minimum - pad
  const end = maximum + pad
  return start >= -PLOTLY_LINEAR_LIMIT && end <= PLOTLY_LINEAR_LIMIT && start < center && center < end
    ? [start, end] : null
}

/**
 * A free axis carries no title: its caption is drawn outside the plot instead.
 *
 * `anchor: 'free'` plus `position` keep the axis line (the mean crossing) and
 * its tick marks at the supplied fraction. The numbers are NOT drawn here: a
 * label on the mean line sits in the middle of the data plot, where the wrapped
 * point labels run. They are drawn by the edge rails instead ({@link railAxis}).
 */
function freeAxis(range: [number, number], position: number, type: ManagedFigureTypography): Partial<Axis> {
  return {
    type: 'linear', domain: [0, 1], range, autorange: false, anchor: 'free', position,
    showline: true, showgrid: false, zeroline: false, fixedrange: true, visible: true,
    linecolor: '#526373', linewidth: 1, tickfont: { ...themeOf(type).plotFont }, automargin: true,
    showticklabels: false, ticks: 'outside',
  }
}

/**
 * A numeric tick rail: the numbers of a free axis, drawn at the plot's edge.
 *
 * `overlaying` makes the rail a secondary axis of the free one, so it shares
 * that subplot and its plot clip. `anchor` is the OPPOSITE axis id — `y` for an
 * x rail, `x` for a y rail — and that is what resolves the line to the plot
 * edge; a `free` anchor would drop the rail back onto the mean-crossing line.
 * The rail declares explicit `tickmode: 'array'` ticks from the shared
 * formatter, because Plotly's automatic numeric text is neither whole nor
 * grouped with U+202F; no `matches` is set and the explicit `range` stays the
 * single source of the numeric scale.
 */
function railAxis(
  range: [number, number],
  side: 'bottom' | 'left',
  overlaying: 'x' | 'y',
  anchor: 'x' | 'y',
  type: ManagedFigureTypography,
): Partial<Axis> {
  return {
    type: 'linear', overlaying, anchor, side, position: 0, domain: [0, 1], range,
    autorange: false, fixedrange: true, showline: false, showgrid: false, zeroline: false,
    ticks: '', showticklabels: true, automargin: true, tickfont: { ...themeOf(type).plotFont },
    ...numericAxisTicks(range[0], range[1], formatAbsoluteLabel),
  }
}

/**
 * The G11 captions, drawn in the reserved margin bands outside the data plot.
 *
 * The copy is owned by the product presentation resource and reaches the figure
 * through {@link ManagedV2FigureInput.captions}; these constants are the safe
 * fallback for a caller that supplies none (a legacy or headless path). The
 * left caption names the plotted weekly unit and appends the selected measure's
 * display label, separated by the reference's `' / '` (prototype
 * `chartScatter`: `AWW / TRPs`), so the same figure is truthful for every measure.
 */
const FALLBACK_SCATTER_CAPTIONS = Object.freeze({
  x: 'Количество недель в эфире',
  unit: 'AWW',
  separator: ' / ',
} satisfies NonNullable<ManagedV2FigureInput['captions']>)

type ScatterCaptions = NonNullable<ManagedV2FigureInput['captions']>

/** The resource copy, or the fallback per field when the resource omits a key. */
function scatterCopy(copy: ManagedV2FigureInput['captions']): ScatterCaptions {
  return {
    x: copy?.x || FALLBACK_SCATTER_CAPTIONS.x,
    unit: copy?.unit || FALLBACK_SCATTER_CAPTIONS.unit,
    separator: copy?.separator || FALLBACK_SCATTER_CAPTIONS.separator,
  }
}

/** The left caption text: the unit, plus the selected measure when known. */
function scatterYCaption(measureLabel: string | null | undefined, copy: ScatterCaptions): string {
  const label = measureLabel?.trim()
  return label ? `${copy.unit}${copy.separator}${label}` : copy.unit
}

/**
 * The two picture-edge caption bands, in logical pixels.
 *
 * Plotly pushes margins for legends, never for annotations, so the bands that
 * hold the captions must be reserved explicitly. The layout height grows by the
 * same amount the bands add, which keeps the plot draw area at
 * `420 - 48 - 48` pixels: `460 - 64 - 72`.
 *
 * The left band holds the rotated Y caption beside the exterior tick rail; the
 * rail's own `automargin` pushes the plot right by the numbers' width, so the
 * reserved band only has to cover the rotated text itself.
 */
const SCATTER_BASE_TOP_PX = 48
const SCATTER_BASE_BOTTOM_PX = 48
const SCATTER_TOP_BAND_PX = 64
const SCATTER_BOTTOM_BAND_PX = 72
const SCATTER_LEFT_BAND_PX = 96
const SCATTER_HEIGHT_PX = 420 + (SCATTER_TOP_BAND_PX - SCATTER_BASE_TOP_PX) + (SCATTER_BOTTOM_BAND_PX - SCATTER_BASE_BOTTOM_PX)

/** The distance the x caption keeps below the plot bottom, inside the reserved bottom band. */
const SCATTER_CAPTION_GAP_PX = 40

/**
 * The smallest gap kept between the rotated y caption and the native tick rail's text.
 *
 * Plotly's `automargin` places the rail's right-aligned numbers hard against the plot's
 * left edge, so the caption block must end strictly left of where the digits can start.
 */
const SCATTER_TICK_RAIL_CLEARANCE_PX = 8

/** The clearance a figure's margin keeps beyond the estimated tick text width. */
const RAIL_TEXT_PAD_PX = 4

/**
 * How far left of the plot's left edge the rotated y caption is anchored.
 *
 * The caption is rotated −90°, so its painted WIDTH is one text line box
 * (`ceil(labelPx × 1.35)`); `xanchor: 'left'` anchors that box's left edge at the
 * plot edge plus `xshift`. The pre-fix anchor was a flat −12 px, which painted the
 * caption over the rail's own digits: with a 23 px line box at the PDF profile it
 * covered `x ∈ [61, 84]` while the `100` tick reached to `x ≈ 68` — the collision
 * Codex measured in the real SVG at 1920 and 390 and on PDF page 6.
 *
 * The caption is anchored to the band's OUTER edge instead, leaving the whole inner
 * part of the band to the rail: `−(band − lineBox − clearance)`. When the rail's own
 * digits are wider than that leaves, the shift moves further out (never past the band's
 * outer edge), so the two boxes can never meet. Only the anchor moves; the angle, the
 * centre and the text are unchanged.
 */
function scatterCaptionShiftPx(type: ManagedFigureTypography, tickPx: number, tickText: string): number {
  const lineBoxPx = Math.ceil(type.labelPx * 1.35)
  const tickWidthPx = Math.ceil(Array.from(tickText).length * AVERAGE_CHARACTER_EM * tickPx)
  const reservedPx = lineBoxPx + tickWidthPx + RAIL_TEXT_PAD_PX + SCATTER_TICK_RAIL_CLEARANCE_PX
  return -Math.min(SCATTER_LEFT_BAND_PX, Math.max(SCATTER_LEFT_BAND_PX - lineBoxPx - SCATTER_TICK_RAIL_CLEARANCE_PX, reservedPx))
}

/**
 * The longest text the native y rail draws for its padded range.
 *
 * The rail draws explicit ticks from the shared formatter; a wide range keeps
 * its widest grouped text so the caption clearance reserves the real label.
 * A degenerate range falls back to its formatted endpoints.
 */
function widestRailTickText(range: readonly [number, number]): string {
  const ticks = numericAxisTicks(range[0], range[1], formatAbsoluteLabel)
  const labels = ticks.ticktext.length > 0
    ? ticks.ticktext
    : [formatAbsoluteLabel(Math.ceil(range[0])), formatAbsoluteLabel(Math.floor(range[1]))]
  return labels.reduce((widest, text) => (text.length > widest.length ? text : widest), '')
}

/**
 * The paper `y` that centres the rotated y caption on the plot.
 *
 * Paper `y` 0 is the plot bottom and 1 its top, so 0.5 is the vertical midpoint:
 * with `yanchor: 'middle'` the caption is centred in the left band against the
 * actual plot rectangle, at any height and in both typography profiles.
 */
const SCATTER_CAPTION_CENTRE_Y = 0.5

/** The line length a translated measure name wraps to when it cannot fit the band. */
const SCATTER_CAPTION_MIN_LINE_CHARS = 24

/**
 * The shortest line a too-long measure caption wraps to.
 *
 * Sized from the band itself, so a roomy band (a measured viewport, a tall
 * figure) keeps a long translated name on one line while a narrow one wraps it.
 */
function scatterCaptionLineChars(frame: PaperFrame, fontPx: number): number {
  return Math.max(SCATTER_CAPTION_MIN_LINE_CHARS, Math.floor((frame.height * 0.9) / (AVERAGE_CHARACTER_EM * fontPx)))
}

/**
 * The G11 captions as paper-coordinate annotations.
 *
 * Paper coordinates span the plotting area only, so each caption is pinned to a
 * plot edge and pushed into the band reserved for it. The week caption sits
 * centred just below the plot bottom. The rotated measure caption is vertically
 * centred in the left band: paper `y` 0.5 with `yanchor: 'middle'` puts its
 * centre on the plot's own midpoint, never the upper-left corner. Neither
 * caption depends on the data domains, so a point label cannot land on them.
 *
 * The rotated caption is anchored to the OUTER part of the band, clear of the native
 * y rail's digits ({@link scatterCaptionShiftPx}): the pre-fix flat −12 px painted it
 * over the rail's `100` tick.
 */
function scatterCaptions(
  type: ManagedFigureTypography,
  measureLabel: string | null | undefined,
  copy: ScatterCaptions,
  frame: PaperFrame,
  railRange: readonly [number, number],
  railTickPx: number,
): Annotation[] {
  const font = { size: type.labelPx }
  const yText = scatterYCaption(measureLabel, copy)
  // The rotated caption runs along the band, so its length is its rendered
  // height. Only a name that genuinely does not fit is wrapped, and the wrap must
  // actually reduce the overflow; otherwise the full name stays one line.
  const rotatedHeight = Math.ceil(Array.from(yText).length * AVERAGE_CHARACTER_EM * type.labelPx)
  const wrapped = wrapPlotlyLabel(yText, scatterCaptionLineChars(frame, type.labelPx))
  const wrappedHeight = Math.ceil(Math.max(...wrapped.split('<br>').map((line) => Array.from(line).length))
    * AVERAGE_CHARACTER_EM * type.labelPx)
  const wraps = rotatedHeight > frame.height && wrappedHeight < rotatedHeight
  return [
    {
      text: copy.x, xref: 'paper', yref: 'paper', x: 0.5, y: 0,
      xanchor: 'center', yanchor: 'top', yshift: -SCATTER_CAPTION_GAP_PX, showarrow: false, font,
    },
    {
      // A full translated name longer than the band wraps in place, so the band
      // itself never overflows; a name that fits stays one wrap-free line.
      text: wraps ? wrapped : yText,
      xref: 'paper', yref: 'paper', x: 0, y: SCATTER_CAPTION_CENTRE_Y,
      // plotly.js 4 types `textangle` as `number | 'auto'`; the legacy `'-90'`
      // string is kept verbatim so the annotation payload is unchanged.
      xanchor: 'left', yanchor: 'middle', textangle: '-90' as unknown as number,
      xshift: scatterCaptionShiftPx(type, railTickPx, widestRailTickText(railRange)),
      showarrow: false, font,
      // The reserved band is the caption's width limit; it only matters when wrapped.
      ...(wraps ? { width: frame.height } : {}),
    },
  ]
}

/**
 * The paper frame of a figure, from its declared margins.
 *
 * Annotations and the paper-coordinate captions live inside the plotting
 * rectangle, which a measured viewport (task 162) or a taller G11 layout moves;
 * deriving the bands from the figure's own margins keeps the caption centred on
 * the rectangle that is actually drawn.
 */
interface PaperFrame {
  readonly left: number
  readonly top: number
  readonly width: number
  readonly height: number
}

function paperFrame(layout: Partial<Layout>): PaperFrame {
  const margin = (layout.margin ?? {}) as { t?: number; r?: number; b?: number; l?: number }
  const left = margin.l ?? 0
  const top = margin.t ?? 0
  return {
    left, top,
    width: Math.max(1, (layout.width ?? MANAGED_SCATTER_DEFAULT_WIDTH_PX) - left - (margin.r ?? 0)),
    height: Math.max(1, (layout.height ?? SCATTER_HEIGHT_PX) - top - (margin.b ?? 0)),
  }
}

/**
 * The padded domains and the native free axes that draw them.
 *
 * Both are produced together because the axes' free positions are fractions of
 * the opposite domain, and the point labels must be placed against the **same**
 * padded ranges the axes draw. Computing them once here is what keeps the drawn
 * axes, the centre intersection and the label placement in one consistent frame.
 */
interface ProfileScatterGeometry {
  xDomain: readonly [number, number]
  yDomain: readonly [number, number]
  axes: Pick<Partial<Layout>, 'xaxis' | 'yaxis' | 'xaxis2' | 'yaxis2'>
}

function profileScatterGeometry(
  scatter: ProfileScatter,
  type: ManagedFigureTypography,
): ProfileScatterGeometry | null {
  const xCenter = numericValue(scatter.x_center)
  const yCenter = numericValue(scatter.y_center)
  if (xCenter === null || yCenter === null) return null
  const x = paddedRange(xCenter, scatter.points.map((point) => point.observed_weeks))
  const y = paddedRange(yCenter, scatter.points.map((point) => point.aww))
  if (!x || !y) return null
  // Both domains span the unit paper interval, so each position is the opposite centre's fraction of its range.
  return {
    xDomain: x,
    yDomain: y,
    axes: {
      xaxis: freeAxis(x, (yCenter - y[0]) / (y[1] - y[0]), type),
      yaxis: freeAxis(y, (xCenter - x[0]) / (x[1] - x[0]), type),
      // The numbers live on the outer rails so they never cross the in-plot point labels.
      xaxis2: railAxis(x, 'bottom', 'x', 'y', type),
      yaxis2: railAxis(y, 'left', 'y', 'x', type),
    },
  }
}

/**
 * Build native axes from supplied centres and padded display ranges.
 *
 * The axes carry the mean-crossing free axes and the two numeric tick rails;
 * the return type only widened to name the rails, so the `profile_range_unavailable`
 * guard that tests the result for null is unaffected.
 */
export function profileScatterAxes(
  scatter: ProfileScatter,
  type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE,
): Pick<Partial<Layout>, 'xaxis' | 'yaxis' | 'xaxis2' | 'yaxis2'> | null {
  return profileScatterGeometry(scatter, type)?.axes ?? null
}

/**
 * The G11 point-label line length: narrower than the 25 of the long legends,
 * because a point label is centred on its marker and every extra character
 * costs half a line on both sides of it.
 */
const G11_LINE_LENGTH = 20

/**
 * The G11 marker diameter, in logical pixels.
 *
 * One value for every point and both typography profiles: the approved design
 * draws visibly larger circles so a real point reads at a glance, and the size
 * is a function of nothing but this constant.
 */
const G11_MARKER_SIZE = 16


/** Where along one padded domain a value sits, as a 0..1 fraction (a degenerate domain reads as centred). */
function domainFraction(value: number, [start, end]: readonly [number, number]): number {
  return end === start ? 0.5 : (value - start) / (end - start)
}

/**
 * The invisible trace that registers the two rail subplots.
 *
 * Plotly builds its cartesian axis list from the traces, not from the layout, so
 * a rail axis that no trace references is dropped and draws no numeric labels at
 * all. A zero-width fully transparent line across each padded domain registers
 * `x2`/`y2` and draws nothing visible. `hoverinfo: 'skip'` and
 * `showlegend: false` keep it out of hover and the legend; both axes are
 * `autorange: false` with explicit ranges, so it cannot move any scale.
 */
/**
 * The G11 measurement frame: where each point sits inside the plot rectangle,
 * and the rectangle itself, in logical pixels.
 *
 * The rectangle is the declared figure minus the four margin bands the figure
 * draws with. When the caller supplied a measured viewport (task 162) it is the
 * host's real content width and height; otherwise the figure's declared
 * defaults stand, so a legacy caller still gets a valid placement.
 */
interface ScatterPlotFrame {
  readonly plot: ScatterLabelPlot
  readonly x: (value: number, domain: readonly [number, number]) => number
  readonly y: (value: number, domain: readonly [number, number]) => number
}

const SCATTER_RIGHT_BAND_PX = 40

/** The logical width a G11 figure assumes when the caller supplied no viewport. */
const MANAGED_SCATTER_DEFAULT_WIDTH_PX = 960

/**
 * The technical ceiling for G11 label growth, in logical pixels.
 *
 * A dense real response fits well below this; the bound exists so an
 * unplaceable layout fails finitely and is reported instead of looping.
 */
const G11_MIN_GROWTH_CEILING_PX = 2400

function scatterPlotFrame(input: ManagedV2FigureInput, plotHeight: number): ScatterPlotFrame {
  const viewport = validViewport(input)
  const width = viewport?.width ?? MANAGED_SCATTER_DEFAULT_WIDTH_PX
  // The height passed in is the PLOT height (the figure minus its four bands), the
  // unit the placement helper works in, so the axes, the placement and the
  // annotations share one geometry. The drawable area never collapses below one
  // pixel whatever height the caller pinned (task 163 repair).
  const plot: ScatterLabelPlot = {
    x: SCATTER_LEFT_BAND_PX,
    y: SCATTER_TOP_BAND_PX,
    width: Math.max(1, width - SCATTER_LEFT_BAND_PX - SCATTER_RIGHT_BAND_PX),
    height: Math.max(1, plotHeight),
  }
  // Plotly paints the paper the right way up; the placement helper works in the
  // same screen frame, so the padded domain end maps to the plot's top edge.
  const x = (value: number, domain: readonly [number, number]) =>
    plot.x + domainFraction(value, domain) * plot.width
  const y = (value: number, domain: readonly [number, number]) =>
    plot.y + (1 - domainFraction(value, domain)) * plot.height
  return { plot, x, y }
}

function scatterRailTrace(geometry: ProfileScatterGeometry): PlotTrace {
  return {
    type: 'scatter', mode: 'lines',
    x: [geometry.xDomain[0], geometry.xDomain[1]],
    y: [geometry.yDomain[0], geometry.yDomain[1]],
    xaxis: 'x2', yaxis: 'y2',
    line: { width: 0, color: 'rgba(0,0,0,0)' },
    hoverinfo: 'skip',
    showlegend: false,
  } as unknown as PlotTrace
}

function profileScatterFigure(
  chart: PackageChartDefinition, scatter: ProfileScatter, input: ManagedV2FigureInput, type: ManagedFigureTypography,
  options: { omitTitle?: boolean; labelLimit?: number } = {},
): ManagedChartFigure {
  const points = scatter.points
  // The bounded-population export limits how many identities are LABELLED while
  // every point keeps its marker and hover (task 250): the slice is from the
  // chart's own canonical order, so a label's list position still indexes the
  // original point it describes.
  const labelPointsSource = options.labelLimit === undefined
    ? points
    : points.slice(0, Math.max(0, Math.min(points.length, Math.floor(options.labelLimit))))
  // One marker policy for every real point: the identity now lives in the label and the
  // native hover, not in a per-point colour or symbol (the approved G11 override).
  const markerColor = CHART_PALETTES[resolveManagedChartPalette(input.paletteId)].brand[0]
  // One geometry for the axes and the placement, so labels are placed in the frame the axes draw.
  const geometry = profileScatterGeometry(scatter, type)
  // The starting PLOT height: a fixed frame's own height minus its bands, or the
  // declared default plot for a content request (which discovers its height).
  const startPlotHeight = Math.max(
    1, (validViewport(input)?.height ?? SCATTER_HEIGHT_PX) - SCATTER_TOP_BAND_PX - SCATTER_BOTTOM_BAND_PX,
  )
  // The label strip, in the STARTING frame. The helper re-anchors the bottom strip to
  // every candidate it tries, so the caption band follows the plot it draws.
  const startFrame = geometry === null ? null : scatterPlotFrame(input, startPlotHeight)
  const labelPoints = startFrame === null || geometry === null ? [] : labelPointsSource.map((point, index) => ({
    // The point's list position is its stable key: two points may share a group id in
    // malformed data, and each must keep its own label.
    key: String(index),
    label: wrapPlotlyLabel(point.group.label, G11_LINE_LENGTH),
    x: startFrame.x(point.observed_weeks, geometry.xDomain),
    y: startFrame.y(point.aww, geometry.yDomain),
    observedWeeks: point.observed_weeks,
    aww: point.aww,
  }))
  // ONE bounded search. Every height candidate re-projects the original analytic
  // points into that exact band before searching, so no attempt reuses geometry solved
  // in another frame and there is no second growth pass (task 163 re-repair).
  const placement: ScatterLabelPlacement | null = geometry === null || startFrame === null ? null : placeScatterLabels({
    points: labelPoints,
    plot: startFrame.plot,
    markerSize: G11_MARKER_SIZE,
    typography: { axisPx: type.axisPx, labelPx: type.labelPx },
    reserved: [
      { x: 0, y: startFrame.plot.y + startFrame.plot.height, width: startFrame.plot.x + startFrame.plot.width, height: SCATTER_BOTTOM_BAND_PX },
      { x: 0, y: 0, width: startFrame.plot.x, height: startFrame.plot.y + startFrame.plot.height },
    ],
    maxHeight: plotCeiling(input, startPlotHeight),
    project: (point, height) => {
      const frame = scatterPlotFrame(input, height)
      return { x: frame.x(point.observedWeeks, geometry.xDomain), y: frame.y(point.aww, geometry.yDomain) }
    },
  })
  // The drawn frame is exactly the accepted plot height, so the rectangles, the
  // paper-frame captions and the leader shapes all belong to the figure drawn.
  const finalPlotHeight = placement?.kind === 'placed' ? placement.height : startPlotHeight
  const frame: ScatterPlotFrame | null = geometry === null ? null : scatterPlotFrame(input, finalPlotHeight)
  const labels = placement?.kind === 'placed' ? placement.labels : []
  // A point keeps its coordinates, order, customdata and native hover byte-for-byte;
  // its label is drawn as a separate annotation layer so it can be displaced without
  // touching the data, and coincident points stay coincident with distinct identities.
  const data: PlotTrace[] = points.length > 0 ? [{
    type: 'scatter', mode: 'markers', x: points.map((point) => point.observed_weeks),
    y: points.map((point) => point.aww),
    marker: { size: G11_MARKER_SIZE, color: markerColor, symbol: 'circle', line: { color: '#ffffff', width: 1 } },
    customdata: points.map((point) => [escapeHtml(point.group.label),
      `Weeks ${formatAbsoluteLabel(point.observed_weeks)}`,
      `Total rating ${formatAbsoluteLabel(point.total_rating)}`,
      `AWW ${formatAbsoluteLabel(point.aww)}`].join('<br>')),
    hovertemplate: '%{customdata}<extra></extra>',
  }, ...(geometry === null ? [] : [scatterRailTrace(geometry)])] : []

  // One declared geometry: the FINAL discovered height. A placement limit still
  // declares the unchanged whole-figure cap, never the cap plus the bands (task 163
  // re-repair: the pre-fix limit branch drew a 2536 px figure past the 2400 px bound).
  const declared = figure(chart, data, {
    ...geometry?.axes, height: placement?.kind === 'placed' ? placement.height + SCATTER_TOP_BAND_PX + SCATTER_BOTTOM_BAND_PX : figureCeiling(input, startPlotHeight),
    showlegend: false, dragmode: false,
    margin: { t: SCATTER_TOP_BAND_PX, r: SCATTER_RIGHT_BAND_PX, b: SCATTER_BOTTOM_BAND_PX, l: SCATTER_LEFT_BAND_PX },
  }, type, input, options)
  const annotations: Partial<Layout>['annotations'] = [
    // The rail's own numbers bound how far the caption may extend towards the plot
    // edge, so the caption is anchored from the rail's range and tick font.
    ...scatterCaptions(
      type, input.measureLabel, scatterCopy(input.captions), paperFrame(declared.layout),
      geometry?.yDomain ?? [0, 1],
      (declared.layout.yaxis2)?.tickfont?.size ?? type.axisPx,
    ),
    ...labels.map((label) => labelAnnotation(label, scatter, frame!, type)),
  ]
  // The displaced labels' neutral leaders are paper-referenced line shapes with both
  // endpoints in the drawn frame; Plotly renders them from `layout.shapes`.
  const shapes: NonNullable<Layout['shapes']> = labels
    .filter((label) => label.displaced && label.leader !== null)
    .map((label) => leaderShape(label, frame!))
  const compiled = { ...declared, layout: { ...declared.layout, annotations, ...(shapes.length > 0 ? { shapes } : {}) } }
  // The bounded search could not place every identity: report it as a typed
  // presentation limit; the markers, their hover and every coordinate stay.
  return placement !== null && placement.kind === 'presentation_limit'
    ? { ...compiled, presentationLimit: 'label_layout_limit' }
    : compiled
}

/**
 * The tallest PLOT the G11 placement may grow to.
 *
 * The export bound (`G11_MIN_GROWTH_CEILING_PX`) is a whole-FIGURE height, so the
 * plot ceiling is that bound minus the two text bands the figure reserves above and
 * below the plot: 2400 − 64 − 72 = 2264 px. The pre-fix code used the figure bound
 * as a plot-height floor, so a limit branch drew a 2536 px figure past the 2400 px
 * bound (task 163 re-repair). A host that declares its own frame caps the figure at
 * that frame; either way the plot never grows past `bound − bands`.
 */
function plotCeiling(input: ManagedV2FigureInput, startPlotHeight: number): number {
  const declared = validViewport(input)?.ceiling ?? 0
  const figureBound = declared > 0 ? Math.min(declared, G11_MIN_GROWTH_CEILING_PX) : G11_MIN_GROWTH_CEILING_PX
  return Math.max(startPlotHeight, figureBound - SCATTER_TOP_BAND_PX - SCATTER_BOTTOM_BAND_PX)
}

/** The declared whole-figure height, the value a limit branch draws inside the bound. */
function figureCeiling(input: ManagedV2FigureInput, startPlotHeight: number): number {
  return Math.min(
    G11_MIN_GROWTH_CEILING_PX,
    Math.max(startPlotHeight + SCATTER_TOP_BAND_PX + SCATTER_BOTTOM_BAND_PX, validViewport(input)?.height ?? Number.POSITIVE_INFINITY),
  )
}

/** The one text annotation for a placed label, in the plot's pixel frame. */
function labelAnnotation(
  label: PlacedScatterLabel, scatter: ProfileScatter, frame: ScatterPlotFrame, type: ManagedFigureTypography,
): NonNullable<Partial<Layout>['annotations']>[number] {
  const source = scatter.points[Number(label.key)]
  return {
    text: wrapPlotlyLabel(source?.group.label ?? '', G11_LINE_LENGTH),
    xref: 'paper', yref: 'paper',
    x: (label.rect.x + label.rect.width / 2 - frame.plot.x) / frame.plot.width,
    y: 1 - (label.rect.y + label.rect.height / 2 - frame.plot.y) / frame.plot.height,
    xanchor: 'center', yanchor: 'middle', showarrow: false,
    font: { size: type.labelPx }, align: 'center',
  }
}

/**
 * The short neutral leader from a displaced label back to its marker.
 *
 * A Plotly line SHAPE, not an arrow annotation: both endpoints are absolute paper
 * fractions of the plot drawn in `frame`, so the segment is visible and sits exactly
 * between the marker centre and the label edge (task 163 re-repair). The pre-fix
 * arrow annotation put paper fractions in `ax/ay` while Plotly read them as pixels
 * (no `axref/ayref`), so a desktop report drew zero leader paths.
 */
function leaderShape(
  label: PlacedScatterLabel, frame: ScatterPlotFrame,
): NonNullable<Layout['shapes']>[number] {
  // The marker sits at the label's centre minus its display offset.
  const markerX = label.rect.x + label.rect.width / 2 - label.offset.dx
  const markerY = label.rect.y + label.rect.height / 2 - label.offset.dy
  // The far end is the label edge nearest the marker, both already in pixels.
  const endX = markerX + label.leader!.to.dx
  const endY = markerY + label.leader!.to.dy
  return {
    type: 'line', xref: 'paper', yref: 'paper',
    x0: (markerX - frame.plot.x) / frame.plot.width,
    x1: (endX - frame.plot.x) / frame.plot.width,
    y0: 1 - (markerY - frame.plot.y) / frame.plot.height,
    y1: 1 - (endY - frame.plot.y) / frame.plot.height,
    line: { color: PLOT_TEXT_COLOR, width: 1 },
    opacity: 0.5,
    layer: 'below',
  }
}


/**
 * Compile one chart to a figure at the given typography.
 *
 * The screen chart and the per-chart PNG use the default (approved 11–12 px)
 * profile; the dashboard PDF passes {@link MANAGED_PDF_FIGURE_TYPE} so the same
 * chart data, palette and snapshot are drawn at a size that keeps the printed
 * 9 pt floor. Only the four text sizes differ between the two figures.
 */
export function convertManagedV2Figure(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput,
  type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE,
  options: { omitTitle?: boolean; labelLimit?: number } = {},
): ManagedChartFigure {
  if (chart.kind === PackageChartKind.SCATTER && result.profile_scatter) {
    return profileScatterFigure(chart, result.profile_scatter, input, type, options)
  }
  if (chart.period === 'profile_year') return profileStack(chart, result, input, type, options)
  if (chart.period === 'comparable_ytd') return comparableBars(chart, result, input, type, options)
  return marketStack(chart, result, input, type, options)
}
