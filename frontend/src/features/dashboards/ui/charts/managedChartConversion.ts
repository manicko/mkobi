/**
 * Capability-driven conversion from an accepted managed {@link ChartResult} to
 * typed Plotly traces.
 *
 * Dispatch is on the frozen `PackageChartDefinition` capabilities only — the
 * chart kind, orientation, period and label mode declared by the activated
 * package snapshot — never on a chart code, local id or title. The eleven
 * resource forms share four structural row key shapes:
 *
 * - `{ year, group }`            calendar-year absolute / share / grouped bars
 * - `{ iso_year, iso_week, group }` weekly bars with a prior-year total line
 * - `{ group, segment }`         profile absolute stacks and percentage mixes
 *
 * A nullable {@link TypedValue} becomes a real gap (`null`) carrying its reason,
 * never a coerced `0`; a real `0` is preserved verbatim. Nothing here recomputes
 * an analytical value: segment totals, share fractions, annotations and the
 * prior-year weekly total all arrive from the server. A share fraction is
 * multiplied by 100 for display only.
 *
 * Traces and layout are typed with plotly.js' bundled declarations (`Data` / `Layout` /
 * `Config`) and rendered through the existing `PlotlyChart` wrapper.
 */

import type { Config, Data, Layout } from 'plotly.js'
import type {
  OrientationEnum,
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type {
  ChartAnnotation,
  ChartResult,
  ComparisonLine,
  GroupIdentity,
  ScatterPoint,
  ScatterSummary,
  TypedRow,
  TypedValue,
} from '../../../../shared/types/managedDashboard.types'
import { POOLED_OTHERS_GROUP_ID } from '../../../../shared/types/managedDashboard.types'
import {
  PackageChartKind,
  DashboardQueryAnnotationKind,
  DashboardQueryRowStatus,
  DashboardQueryValueReason,
} from '../../../../shared/types/enums'
import {
  COMPARISON_LINE_COLOR, UNAVAILABLE_REASON_TEXT, amountAxisTicks, chartCutoffLabel, escapeHtml,
  formatAbsoluteLabel, formatDurationAverage, formatPercent, latestShownYear, numericValue,
  percentAxisTicks, toPercent,
} from './managedChartPlotValues'
import { MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography } from './managedChartFigureType'
import type { ManagedV2FigureInput } from './managedChartPalette'
import { comparableWindowNotes, convertManagedV2Figure, profileScatterAxes } from './managedChartV2Figure'

export { COMPARISON_LINE_COLOR, UNAVAILABLE_REASON_TEXT, escapeHtml, formatDurationAverage, formatPercent, toPercent }

/** The fixed render height the managed host gives every chart card body. */
export const MANAGED_CHART_HEIGHT = 320

/**
 * The default color palette.
 *
 * Enough distinct, accessible hues for the realistic display-group and segment
 * counts; beyond the palette a deterministic golden-angle hue keeps two
 * different identities different colors.
 */
export const GROUP_COLOR_PALETTE: readonly string[] = [
  '#1f77b4',
  '#ff7f0e',
  '#2ca02c',
  '#d62728',
  '#9467bd',
  '#8c564b',
  '#e377c2',
  '#bcbd22',
  '#17becf',
  '#aec7e8',
  '#ffbb78',
  '#98df8a',
  '#ff9896',
]

/** The color of the directed prior-to-current scatter arrows. */
export const SCATTER_ARROW_COLOR = '#6b6b6b'

/** A figure ready to hand to {@link PlotlyChart}. */
export interface ManagedChartFigure {
  data: Data[]
  layout: Partial<Layout>
  config: Partial<Config>
  /**
   * A presentation-only note the adapter reads back (task 163): set when a
   * bounded label layout could not place every full identity, or (task 160) when
   * a complete legend cannot be reserved within the technical ceiling. It never
   * carries data and is never serialized into an export snapshot.
   */
  presentationLimit?: 'label_layout_limit' | 'legend_overflow_limit'
  /**
   * The measured legend limitation behind {@link presentationLimit} (task 160).
   *
   * It carries the legend policy and the real shortfall in logical pixels, so a
   * consumer reports a technical bound instead of a silent clamp. No entry is
   * hidden: `entries` stays the full trace count.
   */
  legendLimit?: {
    readonly kind: 'legend_overflow_limit'
    readonly legend: 'right' | 'top'
    readonly requiredPx: number
    readonly ceilingPx: number
    readonly entries: number
    readonly lines: number
  }
}

/**
 * The visible presentation state of a chart result.
 *
 * A client-side classification derived purely from the accepted server result —
 * it invents no value and claims no completeness. Each ``kind`` maps to a
 * distinct message so empty, missing-prior/current data, a zero denominator, a
 * missing ISO week, an undefined AWW and an OUTPUT_LIMIT refusal never collapse
 * into one indistinguishable placeholder.
 */
export type ManagedChartPresentationState =
  | { kind: 'ready' }
  | { kind: 'empty' }
  | { kind: 'no_current_data' }
  | { kind: 'no_prior_data' }
  | { kind: 'zero_denominator' }
  | { kind: 'missing_iso_week' }
  | { kind: 'no_defined_aww' }
  | { kind: 'profile_centres_only' }
  | { kind: 'profile_empty_market' }
  | { kind: 'profile_year_unresolved' }
  | { kind: 'profile_range_unavailable' }
  // A bounded label layout could not fit every full identity (task 163). It is a
  // presentation limit of the figure, never a data/output limit or missing data.
  | { kind: 'label_layout_limit' }
  /* A complete legend cannot be reserved within the technical ceiling (task 160). */
  | { kind: 'legend_overflow_limit' }
  | { kind: 'unavailable'; reason: DashboardQueryValueReason | null }
  /**
   * A refused chart. `trueRowCount` is the exact grouped-row count the payload
   * reports (the quantity the per-chart cap bounds — not a series count) and
   * `outputLimit` the effective limit the service computed. Both may be absent
   * in an older payload. The card's status area builds the one refusal sentence
   * from the result's own values; this state states nothing in the body.
   */
  | { kind: 'output_limit'; trueRowCount: number | null; outputLimit?: number | null }

/** A figure plus the explicit visible state it presents. */
export interface ManagedChartPresentation {
  state: ManagedChartPresentationState
  figure: ManagedChartFigure
  /** Plain text rendered outside the plot so long labels can wrap naturally. */
  notes: string[]
  /**
   * Short on-chart cutoff caption for chart families without a in-plot year
   * label, computed from the accepted chart observed range. ``null`` when the
   * chart is not in a drawable computed state, has no computed cutoff, or
   * already carries its cutoff in the year axis/trace label.
   */
  cutoffCaption: string | null
}

/** Whether this chart family carries its year label inside the plot. */
function hasInPlotYearLabel(chart: PackageChartDefinition): boolean {
  return chart.kind !== PackageChartKind.SCATTER
    && (chart.period === 'calendar_year' || chart.period === 'comparable_ytd')
}

/** The cutoff caption for a drawable chart without an in-plot year label. */
function chartCutoffCaption(
  chart: PackageChartDefinition,
  result: ChartResult,
  state: ManagedChartPresentationState,
): string | null {
  if (state.kind !== 'ready'
    && state.kind !== 'label_layout_limit'
    && state.kind !== 'legend_overflow_limit') {
    return null
  }
  if (hasInPlotYearLabel(chart)) return null
  return chartCutoffLabel(result.observed_range, latestShownYear(chart, result))
}

/** The unavailable reason of a gap, or `null` when the value is present. */
function gapReason(value: TypedValue | undefined): string | null {
  if (!value || value.value !== null) return null
  return value.reason
}

/**
 * Stable, collision-free colors keyed on group identity `id`.
 *
 * Distinct ids receive distinct colors regardless of their display labels, so a
 * selected real brand literally named `OTHERS` (`brand:OTHERS`) never shares the
 * pooled group's color (`others`). The mapping depends on the id set, not on
 * label text or arrival order beyond a deterministic sort.
 */
export function buildGroupColorMap(ids: readonly string[]): Map<string, string> {
  const unique = [...new Set(ids)].sort()
  const colors = new Map<string, string>()
  unique.forEach((id, index) => {
    colors.set(
      id,
      index < GROUP_COLOR_PALETTE.length
        ? GROUP_COLOR_PALETTE[index]
        : `hsl(${(index * 137.508) % 360} 65% 50%)`,
    )
  })
  return colors
}

/** The color for one id within a known id set. */
export function stableGroupColor(id: string, ids: readonly string[]): string {
  return buildGroupColorMap(ids).get(id) ?? GROUP_COLOR_PALETTE[0]
}

/** The display label of a group, falling back to the pooled label. */
function groupLabel(group: GroupIdentity | undefined, id: string): string {
  if (group) return group.label
  return id === POOLED_OTHERS_GROUP_ID ? 'OTHERS' : id
}

/** Every distinct group id in returned row order, pooled `others` last. */
function orderedGroupIds(result: ChartResult): string[] {
  const ids: string[] = []
  const seen = new Set<string>()
  for (const group of result.groups) {
    if (!seen.has(group.id)) {
      seen.add(group.id)
      ids.push(group.id)
    }
  }
  // A group present on rows but absent from the declared set is still shown.
  for (const row of result.rows) {
    const id = String(row.key.group ?? '')
    if (id && !seen.has(id)) {
      seen.add(id)
      ids.push(id)
    }
  }
  return ids
}

/** A group identity lookup by id. */
function groupsById(result: ChartResult): Map<string, GroupIdentity> {
  return new Map(result.groups.map((group) => [group.id, group] as const))
}

/** Distinct year labels in returned row order. */
function orderedYears(rows: readonly TypedRow[]): string[] {
  const years: string[] = []
  const seen = new Set<string>()
  for (const row of rows) {
    const year = String(row.key.year ?? '')
    if (year && !seen.has(year)) {
      seen.add(year)
      years.push(year)
    }
  }
  return years
}

/** Distinct ISO week categories in returned order, keyed `ISO-Www`. */
function orderedWeeks(rows: readonly TypedRow[]): { label: string; year: number; week: number }[] {
  const weeks: { label: string; year: number; week: number }[] = []
  const seen = new Set<string>()
  for (const row of rows) {
    const year = Number(row.key.iso_year)
    const week = Number(row.key.iso_week)
    if (!Number.isFinite(year) || !Number.isFinite(week)) continue
    const label = `${year}-W${String(week).padStart(2, '0')}`
    if (!seen.has(label)) {
      seen.add(label)
      weeks.push({ label, year, week })
    }
  }
  return weeks
}

/** Distinct segment labels in returned row order. */
function orderedSegments(rows: readonly TypedRow[]): string[] {
  const segments: string[] = []
  const seen = new Set<string>()
  for (const row of rows) {
    const segment = String(row.key.segment ?? '')
    if (segment && !seen.has(segment)) {
      seen.add(segment)
      segments.push(segment)
    }
  }
  return segments
}

/** The row sharing one (year, group), (week, group) or (group, segment) key. */
function findRow(
  rows: readonly TypedRow[],
  match: (row: TypedRow) => boolean,
): TypedRow | undefined {
  return rows.find(match)
}

/** The comparison whose key equals the given displayed row key. */
function comparisonFor(
  comparisons: readonly ComparisonLine[],
  row: TypedRow,
): ComparisonLine | undefined {
  return comparisons.find((comparison) => sameKey(comparison.key, row.key))
}

/** Structural equality of two row keys over their scalar fields. */
function sameKey(
  a: Record<string, string | number | null>,
  b: Record<string, string | number | null>,
): boolean {
  const aKeys = Object.keys(a)
  const bKeys = Object.keys(b)
  if (aKeys.length !== bKeys.length) return false
  return aKeys.every((key) => a[key] === b[key])
}

/** The absolute value axis formatting: shared grouped whole tick labels. */
function absoluteValueAxis(orientation: OrientationEnum, values: readonly number[]): Partial<Layout> {
  const ticks = amountAxisTicks(values, true)
  const axis = ticks === null ? {} : { ...ticks }
  return orientation === 'h' ? { xaxis: axis } : { yaxis: axis }
}

/** The percent value axis formatting for a 100-percent stack. */
function percentValueAxis(orientation: OrientationEnum): Partial<Layout> {
  const axis = { ...percentAxisTicks(), range: [0, 100] as [number, number] }
  return orientation === 'h' ? { xaxis: axis } : { yaxis: axis }
}

/** The finite numbers of one Plotly coordinate array. */
function traceNumbers(coordinates: unknown): number[] {
  return Array.isArray(coordinates)
    ? coordinates.filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
    : []
}

/** The category axis for a chart whose value axis runs the other way. */
function categoryAxis(orientation: OrientationEnum): Partial<Layout> {
  const axis = { type: 'category' as const, automargin: true }
  return orientation === 'h' ? { yaxis: axis } : { xaxis: axis }
}

/** A readable legend that survives long segment labels. */
function managedLegend(): Partial<Layout>['legend'] {
  return {
    orientation: 'h',
    yanchor: 'bottom',
    y: 1.02,
    xanchor: 'left',
    x: 0,
    font: { size: 11 },
  }
}

/** The card's one number formatter: every displayed count is grouped here. */
function formatCount(value: number): string {
  return value.toLocaleString('en-US')
}

/**
 * The refusal sentence for a chart the output budget refused.
 *
 * The count is the exact grouped-row count the payload reports (`true_row_count`)
 * and the limit the effective `output_limit` the service computed, so neither
 * number is a frontend literal. When the payload carries no count the sentence
 * omits it rather than inventing one, and it never falls back to a hardcoded
 * limit when the payload carries none. The card's status area is its only
 * renderer: the chart body states nothing, so one refusal is one sentence.
 */
export function managedOutputLimitSentence(
  trueRowCount: number | null | undefined,
  outputLimit: number | null | undefined,
): string {
  const limit = typeof outputLimit === 'number' && Number.isFinite(outputLimit) ? outputLimit : null
  const count = typeof trueRowCount === 'number' && Number.isFinite(trueRowCount) ? trueRowCount : null
  const tail = 'Narrow the filters and try again.'
  if (limit !== null && count !== null) {
    return `This chart requires ${formatCount(count)} data points, exceeding the limit of ${formatCount(limit)}. ${tail}`
  }
  if (limit !== null) {
    return `This chart exceeds the limit of ${formatCount(limit)} data points. ${tail}`
  }
  if (count !== null) {
    return `This chart requires ${formatCount(count)} data points, exceeding the display limit. ${tail}`
  }
  return `This chart exceeds the display limit. ${tail}`
}

/**
 * The state text shown for a chart that carries no renderable marks.
 *
 * An `output_limit` chart is the one state that states nothing here: its refusal
 * sentence is rendered once, by the card's status area, and the body must not
 * repeat it as a caption or a figure annotation.
 */
export function stateMessage(state: ManagedChartPresentationState): string {
  switch (state.kind) {
    case 'ready':
      return ''
    case 'empty':
      return 'No data available for this chart'
    case 'no_current_data':
      return 'No current-period data for this chart'
    case 'no_prior_data':
      return 'No prior-period data for this chart'
    case 'zero_denominator':
      return 'Unavailable: the denominator is zero'
    case 'missing_iso_week':
      return 'Unavailable: the comparison ISO week is missing'
    case 'no_defined_aww':
      return 'Unavailable: no defined average weekly weight'
    case 'profile_centres_only':
      return 'No visible points for this selection. The axes show the eligible market centres.'
    case 'profile_empty_market':
      return 'No eligible market observations in the structure year'
    case 'profile_year_unresolved':
      return 'No structure year is available in this selection'
    case 'profile_range_unavailable':
      return 'Unavailable: the scatter values exceed the supported display range'
    case 'legend_overflow_limit':
      return 'The complete legend cannot fit at this size. Nothing is hidden; widen the chart to read every entry.'
    case 'label_layout_limit':
      return 'All point labels cannot be placed without overlap at this size. Every identity is still available on hover; widen the chart to read them.'
    case 'unavailable':
      return state.reason
        ? `Unavailable: ${UNAVAILABLE_REASON_TEXT[state.reason]}`
        : 'Unavailable'
    case 'output_limit':
      // The card's status area states the one refusal sentence; the body adds
      // no second copy, neither as a caption nor as a figure annotation.
      return ''
  }
}

/** The unavailable reason a value carries, or null when the value is present. */
function valueReason(value: TypedValue | undefined): DashboardQueryValueReason | null {
  if (!value || value.value !== null) return null
  return value.reason
}

/**
 * Classify the visible state of one chart result.
 *
 * The classification never fabricates a value: it chooses the explicit state a
 * user must see, driven by the server status and the reasons on the marks the
 * chart would otherwise draw.
 */
export function classifyManagedChart(result: ChartResult, v2Chart?: PackageChartDefinition): ManagedChartPresentationState {
  if (result.status === DashboardQueryRowStatus.OUTPUT_LIMIT) {
    return {
      kind: 'output_limit',
      trueRowCount: result.true_row_count ?? null,
      outputLimit: result.output_limit ?? null,
    }
  }
  if (result.status === DashboardQueryRowStatus.UNAVAILABLE) {
    return { kind: 'unavailable', reason: result.unavailable_reason }
  }
  if (v2Chart?.kind === PackageChartKind.SCATTER) {
    const scatter = result.profile_scatter
    if (!scatter && result.scope.profile_year === null) return { kind: 'profile_year_unresolved' }
    if (!scatter || numericValue(scatter.x_center) === null || numericValue(scatter.y_center) === null) {
      return { kind: 'profile_empty_market' }
    }
    if (!profileScatterAxes(scatter)) return { kind: 'profile_range_unavailable' }
    return { kind: scatter.points.length > 0 ? 'ready' : 'profile_centres_only' }
  }
  if (result.status === DashboardQueryRowStatus.EMPTY) {
    return { kind: 'empty' }
  }
  // A complete result with at least one renderable numerical mark is ready.
  const allValues = v2Chart ? v2MarkValues(result, v2Chart) : collectValues(result)
  if (allValues.some((value) => value.value !== null)) {
    return { kind: 'ready' }
  }
  // No numerical mark at all: surface the dominant reason, if any.
  const reason = allValues.map((value) => valueReason(value)).find((value) => value !== null)
  return reason ? reasonState(reason) : { kind: 'empty' }
}

function v2MarkValues(result: ChartResult, chart: PackageChartDefinition): TypedValue[] {
  const key = chart.kind === PackageChartKind.SHARE_BAR ? 'share' : 'value'
  const values = result.rows.flatMap((row) => row.values[key] ?? [])
  if (chart.period === 'iso_week_previous_year') {
    for (const comparison of result.comparisons) {
      if (comparison.values.prior) values.push(comparison.values.prior)
    }
  }
  return values
}

/** A status without plotted data can still draw both native market axes. */
/**
 * Whether a presentation state draws its marks.
 *
 * label_layout_limit is drawable: the bounded label placer could not fit
 * every full name, but the markers, their coordinates, hover and the axes are
 * all present, so hiding the chart would hide real entities — exactly what
 * task 163 forbids. The limit is surfaced as a notice of the presentation
 * state (and as figure.presentationLimit), never as an unavailable chart.
 */
export function isManagedChartDrawable(state: ManagedChartPresentationState): boolean {
  return state.kind === 'ready' || state.kind === 'profile_centres_only'
    || state.kind === 'label_layout_limit'
    // The legend overflow is a presentation limitation, not an unavailable chart.
    || state.kind === 'legend_overflow_limit'
}

/** Map one server unavailable reason to the explicit visible state it implies. */
function reasonState(reason: DashboardQueryValueReason): ManagedChartPresentationState {
  switch (reason) {
    case DashboardQueryValueReason.NO_CURRENT_DATA:
      return { kind: 'no_current_data' }
    case DashboardQueryValueReason.NO_PRIOR_DATA:
      return { kind: 'no_prior_data' }
    case DashboardQueryValueReason.ZERO_DENOMINATOR:
      return { kind: 'zero_denominator' }
    case DashboardQueryValueReason.MISSING_ISO_WEEK:
      return { kind: 'missing_iso_week' }
    case DashboardQueryValueReason.NO_DEFINED_AWW:
      return { kind: 'no_defined_aww' }
    default:
      return { kind: 'unavailable', reason }
  }
}

/** Every per-mark value the chart would otherwise draw. */
function collectValues(result: ChartResult): TypedValue[] {
  const values: TypedValue[] = []
  for (const point of result.scatter_points) {
    values.push(point.x, point.y)
  }
  for (const row of result.rows) {
    for (const value of Object.values(row.values)) {
      values.push(value)
    }
  }
  for (const comparison of result.comparisons) {
    for (const value of Object.values(comparison.values)) {
      values.push(value)
    }
  }
  return values
}

/** A figure with no traces but an explicit, state-specific message. */
function stateFigure(
  chart: PackageChartDefinition,
  state: ManagedChartPresentationState,
): ManagedChartFigure {
  const text = stateMessage(state)
  const annotations: Partial<Layout>['annotations'] =
    text.length > 0
      ? [
          {
            text,
            showarrow: false,
            xref: 'paper',
            yref: 'paper',
            x: 0.5,
            y: 0.5,
          },
        ]
      : []
  return {
    data: [],
    layout: {
      title: { text: chart.title },
      height: MANAGED_CHART_HEIGHT,
      showlegend: false,
      annotations,
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/**
 * Annual absolute stacks (G01) and annual grouped bars (G03).
 *
 * Stacks use one trace per group over years; grouped comparisons use one trace
 * per year over shared group categories. Nullable values retain their reasons.
 */
function annualBars(
  chart: PackageChartDefinition,
  result: ChartResult,
): ManagedChartFigure {
  const groups = groupsById(result)
  const ids = orderedGroupIds(result)
  const colors = buildGroupColorMap(ids)
  const years = orderedYears(result.rows)
  const stacked = chart.kind === PackageChartKind.STACKED_BAR
  const grouped = chart.kind === PackageChartKind.GROUPED_BAR
  const labels = ids.map((id) => groupLabel(groups.get(id), id))
  const series = grouped ? years : ids
  const categories = grouped ? ids : years
  const axisValues: number[] = []
  const latestYear = latestShownYear(chart, result)
  const cutoff = chartCutoffLabel(result.observed_range, latestYear)
  const yearLabel = (year: string): string =>
    cutoff !== null && latestYear !== null && year === String(latestYear) ? cutoff : year

  const data: Data[] = series.map((seriesId) => {
    const yValues: (number | null)[] = []
    const reasons: string[] = []
    const text: string[] = []
    for (const category of categories) {
      const year = grouped ? seriesId : category
      const id = grouped ? category : seriesId
      const row = findRow(result.rows, (candidate) => String(candidate.key.year) === year && String(candidate.key.group) === id)
      const value = numericValue(row?.values.value)
      if (value !== null) axisValues.push(value)
      yValues.push(value)
      reasons.push(gapReason(row?.values.value) ?? formatHoverValue(row?.values.value))
      text.push(segmentLabel(chart, row))
    }
    const trace: Partial<Data> = {
      type: 'bar',
      name: grouped ? yearLabel(seriesId) : groupLabel(groups.get(seriesId), seriesId),
      x: grouped ? ids : years,
      y: yValues,
      marker: { color: grouped ? ids.map((id) => colors.get(id) ?? GROUP_COLOR_PALETTE[0]) : colors.get(seriesId) },
      customdata: reasons,
      text,
      textposition: 'inside',
      ...(grouped ? {
        hovertext: ids.map((id, index) => `${escapeHtml(labels[index])}${groups.get(id)?.kind === 'others' ? ' (pooled)' : ''}`),
        hovertemplate: '%{hovertext}<br>%{customdata}<extra>%{fullData.name}</extra>',
      } : { hovertemplate: '%{x}<br>%{customdata}<extra>%{fullData.name}</extra>' }),
    }
    return trace
  })
  for (const annotation of result.annotations) {
    if (annotation.kind !== DashboardQueryAnnotationKind.STACK_TOTAL) continue
    const total = numericValue(annotation.value)
    if (total !== null) axisValues.push(total)
  }

  return {
    data,
    layout: {
      title: { text: chart.title },
      height: MANAGED_CHART_HEIGHT,
      barmode: stacked ? 'stack' : 'group',
      showlegend: true,
      legend: managedLegend(),
      ...categoryAxis('v'),
      ...absoluteValueAxis('v', axisValues),
      xaxis: {
        type: 'category', automargin: true, categoryorder: 'array', categoryarray: categories,
        ...(!grouped && cutoff !== null ? {
          tickmode: 'array' as const,
          tickvals: years,
          ticktext: years.map(yearLabel),
        } : {}),
      },
      ...(stacked && chart.show_totals ? {
        annotations: stackTotalAnnotations(result, (dimensions) => {
          const index = typeof dimensions.year === 'number' ? years.indexOf(String(dimensions.year)) : -1
          return index < 0 ? null : index
        }),
        margin: { t: 80, r: 20, b: 40, l: 40 },
      } : {}),
      ...(grouped ? { xaxis: {
        type: 'category', automargin: true,
        categoryorder: 'array', categoryarray: ids,
        tickmode: 'array', tickvals: ids, ticktext: labels.map(escapeHtml),
      } } : {}),
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/** Format a present value for hover text with the shared policy; a gap is never a number. */
function formatHoverValue(value: TypedValue | undefined): string {
  const numeric = numericValue(value)
  return numeric === null ? '' : formatAbsoluteLabel(numeric)
}

/** Format a declared segment label from its supplied value or share. */
function segmentLabel(chart: PackageChartDefinition, row: TypedRow | undefined): string {
  if (chart.segment_labels === 'absolute') {
    const value = numericValue(row?.values.value)
    return value === null ? '' : formatAbsoluteLabel(value)
  }
  const share = numericValue(row?.values.share)
  return share === null ? '' : formatPercent(share)
}

/** Use category serial positions; numeric year strings otherwise stretch Plotly's axis. */
function stackTotalAnnotations(
  result: ChartResult,
  categoryFor: (dimensions: ChartAnnotation['dimensions']) => number | null,
): NonNullable<Partial<Layout>['annotations']> {
  return result.annotations.flatMap((annotation) => {
    if (annotation.kind !== DashboardQueryAnnotationKind.STACK_TOTAL) return []
    const category = categoryFor(annotation.dimensions)
    if (category === null) return []
    const value = numericValue(annotation.value)
    return [{
      x: category, xref: 'x' as const,
      y: value ?? 1, yref: value === null ? 'paper' as const : 'y' as const,
      text: value === null
        ? `Total unavailable: ${UNAVAILABLE_REASON_TEXT[valueReason(annotation.value) ?? DashboardQueryValueReason.NO_DATA]}`
        : formatAbsoluteLabel(value),
      hovertext: value === null ? undefined : formatAbsoluteLabel(value),
      showarrow: false, yanchor: 'bottom' as const, yshift: 6,
      font: { size: 11 },
    }]
  })
}

/**
 * Annual share bars (G02).
 *
 * Each year is a 100-percent stack of the returned share fractions — scaled to
 * percent for the axis only, never re-normalized.
 */
function annualShareBars(
  chart: PackageChartDefinition,
  result: ChartResult,
): ManagedChartFigure {
  const groups = groupsById(result)
  const ids = orderedGroupIds(result)
  const colors = buildGroupColorMap(ids)
  const years = orderedYears(result.rows)
  const latestYear = latestShownYear(chart, result)
  const cutoff = chartCutoffLabel(result.observed_range, latestYear)
  const yearLabel = (year: string): string =>
    cutoff !== null && latestYear !== null && year === String(latestYear) ? cutoff : year

  const data: Data[] = ids.map((id) => {
    const yValues: (number | null)[] = []
    const hover: string[] = []
    const text: string[] = []
    for (const year of years) {
      const row = findRow(result.rows, (candidate) => String(candidate.key.year) === year && String(candidate.key.group) === id)
      const share = numericValue(row?.values.share)
      yValues.push(share === null ? null : toPercent(share))
      hover.push(share === null ? (gapReason(row?.values.share) ?? '') : formatPercent(share))
      text.push(segmentLabel(chart, row))
    }
    const trace: Partial<Data> = {
      type: 'bar',
      name: groupLabel(groups.get(id), id),
      x: years,
      y: yValues,
      marker: { color: colors.get(id) },
      customdata: hover,
      text, textposition: 'inside',
      hovertemplate: `%{x}<br>%{customdata}<extra>%{fullData.name}</extra>`,
    }
    return trace
  })

  return {
    data,
    layout: {
      title: { text: chart.title },
      height: MANAGED_CHART_HEIGHT,
      barmode: 'stack',
      showlegend: true,
      legend: managedLegend(),
      ...categoryAxis('v'),
      ...percentValueAxis('v'),
      ...(cutoff !== null ? {
        xaxis: {
          type: 'category' as const, automargin: true,
          tickmode: 'array' as const, tickvals: years, ticktext: years.map(yearLabel),
        },
      } : {}),
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/**
 * Weekly stacked bars with a gray prior-ISO-year total line (G04).
 *
 * The prior total is the server-supplied comparison value (one value per ISO
 * week, shared by the week's group rows); an unavailable comparison is a gap
 * with its reason, and the line never connects across missing weeks.
 */
function weeklyBarsWithPriorLine(
  chart: PackageChartDefinition,
  result: ChartResult,
): ManagedChartFigure {
  const groups = groupsById(result)
  const ids = orderedGroupIds(result)
  const colors = buildGroupColorMap(ids)
  const weeks = orderedWeeks(result.rows)
  const axisValues: number[] = []

  const barTraces: Data[] = ids.map((id) => {
    const yValues: (number | null)[] = []
    const hover: string[] = []
    const text: string[] = []
    for (const week of weeks) {
      const row = findRow(
        result.rows,
        (candidate) =>
          String(candidate.key.iso_year) === String(week.year) &&
          String(candidate.key.iso_week) === String(week.week) &&
          String(candidate.key.group) === id,
      )
      const value = numericValue(row?.values.value)
      if (value !== null) axisValues.push(value)
      yValues.push(value)
      hover.push(value === null ? (gapReason(row?.values.value) ?? '') : formatAbsoluteLabel(value))
      text.push(segmentLabel(chart, row))
    }
    const trace: Partial<Data> = {
      type: 'bar',
      name: groupLabel(groups.get(id), id),
      x: weeks.map((week) => week.label),
      y: yValues,
      marker: { color: colors.get(id) },
      customdata: hover,
      text, textposition: 'inside',
      hovertemplate: `%{x}<br>%{customdata}<extra>%{fullData.name}</extra>`,
    }
    return trace
  })

  const priorY: (number | null)[] = []
  const priorHover: string[] = []
  for (const week of weeks) {
    const row = findRow(
      result.rows,
      (candidate) =>
        String(candidate.key.iso_year) === String(week.year) &&
        String(candidate.key.iso_week) === String(week.week),
    )
    const comparison = row ? comparisonFor(result.comparisons, row) : undefined
    const prior = numericValue(comparison?.values.prior)
    if (prior !== null) axisValues.push(prior)
    priorY.push(prior)
    priorHover.push(
      prior === null ? (gapReason(comparison?.values.prior) ?? 'no_prior_data') : formatAbsoluteLabel(prior),
    )
  }
  const priorTrace: Partial<Data> = {
    type: 'scatter',
    mode: 'lines',
    name: 'Prior ISO year total',
    x: weeks.map((week) => week.label),
    y: priorY,
    connectgaps: false,
    line: { color: COMPARISON_LINE_COLOR, width: 2 },
    customdata: priorHover,
    hovertemplate: `%{x}<br>%{customdata}<extra>%{fullData.name}</extra>`,
  }
  for (const annotation of result.annotations) {
    if (annotation.kind !== DashboardQueryAnnotationKind.STACK_TOTAL) continue
    const total = numericValue(annotation.value)
    if (total !== null) axisValues.push(total)
  }

  return {
    data: [...barTraces, priorTrace],
    layout: {
      title: { text: chart.title },
      height: MANAGED_CHART_HEIGHT,
      barmode: 'stack',
      showlegend: true,
      legend: managedLegend(),
      ...categoryAxis('v'),
      ...absoluteValueAxis('v', axisValues),
      xaxis: { type: 'category', automargin: true, categoryorder: 'array', categoryarray: weeks.map((week) => week.label) },
      ...(chart.show_totals ? {
        annotations: stackTotalAnnotations(result, (dimensions) => {
          const index = weeks.findIndex((candidate) => candidate.year === dimensions.iso_year && candidate.week === dimensions.iso_week)
          return index < 0 ? null : index
        }),
        margin: { t: 80, r: 20, b: 40, l: 40 },
      } : {}),
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/** Distinct group ids in returned order for a profile (segment-keyed) chart. */
function orderedProfileGroupIds(result: ChartResult): string[] {
  const ids: string[] = []
  const seen = new Set<string>()
  for (const group of result.groups) {
    if (!seen.has(group.id)) {
      seen.add(group.id)
      ids.push(group.id)
    }
  }
  for (const row of result.rows) {
    const id = String(row.key.group ?? '')
    if (id && !seen.has(id)) {
      seen.add(id)
      ids.push(id)
    }
  }
  // The pooled others group sorts last, matching the server's row order.
  return ids.sort((a, b) => {
    const aOthers = a === POOLED_OTHERS_GROUP_ID ? 1 : 0
    const bOthers = b === POOLED_OTHERS_GROUP_ID ? 1 : 0
    return aOthers - bOthers || a.localeCompare(b)
  })
}

/** The duration-average annotations indexed by group id. */
function annotationsByGroup(annotations: readonly ChartAnnotation[]): Map<string, TypedValue> {
  return new Map(annotations.flatMap((annotation) =>
    annotation.kind === DashboardQueryAnnotationKind.DURATION_AVERAGE && typeof annotation.dimensions.group === 'string'
      ? [[annotation.dimensions.group, annotation.value] as const] : []))
}

/**
 * Profile charts (G05-G10): one stack per display group over the returned
 * canonical segment labels.
 *
 * The declared kind decides the axis: a `stacked_bar` (G05) is an absolute
 * horizontal duration stack whose segments carry the within-group percent as
 * text, while a `share_bar` (G06-G10) is a 100-percent mix whose returned share
 * fractions are scaled to percent for the axis only.
 */
function profileStack(
  chart: PackageChartDefinition,
  result: ChartResult,
): ManagedChartFigure {
  const groups = groupsById(result)
  const groupIds = orderedProfileGroupIds(result)
  const segments = orderedSegments(result.rows)
  const horizontal = chart.orientation === 'h'
  const percent = chart.kind === PackageChartKind.SHARE_BAR
  const averages = annotationsByGroup(result.annotations)
  const segmentColors = buildGroupColorMap(segments)
  const axisValues: number[] = []

  const groupLabelFor = (id: string): string => {
    const base = groupLabel(groups.get(id), id)
    const average = chart.show_duration_average ? averages.get(id) : undefined
    const seconds = numericValue(average)
    return seconds === null ? base : `${base} (${formatDurationAverage(seconds)})`
  }

  const data: Data[] = segments.map((segment) => {
    const values: (number | null)[] = []
    const text: string[] = []
    const hover: string[] = []
    for (const id of groupIds) {
      const row = findRow(
        result.rows,
        (candidate) => String(candidate.key.group) === id && String(candidate.key.segment) === segment,
      )
      if (percent) {
        const share = numericValue(row?.values.share)
        values.push(share === null ? null : toPercent(share))
        text.push(segmentLabel(chart, row))
        hover.push(share === null ? (gapReason(row?.values.share) ?? '') : formatPercent(share))
      } else {
        const value = numericValue(row?.values.value)
        if (value !== null) axisValues.push(value)
        values.push(value)
        text.push(segmentLabel(chart, row))
        hover.push(value === null ? (gapReason(row?.values.value) ?? '') : formatAbsoluteLabel(value))
      }
    }
    const trace: Partial<Data> = {
      type: 'bar',
      name: segment,
      orientation: horizontal ? 'h' : 'v',
      x: horizontal ? values : groupIds.map(groupLabelFor),
      y: horizontal ? groupIds.map(groupLabelFor) : values,
      marker: { color: segmentColors.get(segment) },
      customdata: hover,
      hovertemplate: `%{customdata}<extra>%{fullData.name}</extra>`,
    }
    // G05 carries the distinct within-group percent as on-segment text.
    trace.text = text
    trace.textposition = 'inside'
    return trace
  })

  return {
    data,
    layout: {
      title: { text: chart.title },
      height: MANAGED_CHART_HEIGHT,
      barmode: 'stack',
      showlegend: true,
      legend: managedLegend(),
      ...categoryAxis(chart.orientation),
      ...(percent ? percentValueAxis(chart.orientation) : absoluteValueAxis(chart.orientation, axisValues)),
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/** The current and prior ISO years implied by a scatter result's scope. */
interface ScatterYearRoles {
  currentYear: number | null
  priorYear: number | null
}

/**
 * Resolve the current/prior ISO years from the server scope.
 *
 * The current year is the accepted ``QueryScope.iso_year``; the prior year is
 * exactly one before it. When the scope declares no current year, no historical
 * year is relabelled as current — both roles stay ``null`` and the points are
 * drawn as distinct (unlabelled-role) years.
 */
function scatterYearRoles(result: ChartResult): ScatterYearRoles {
  const currentYear = result.scope.iso_year
  if (currentYear === null || !Number.isFinite(currentYear)) {
    return { currentYear: null, priorYear: null }
  }
  return { currentYear, priorYear: currentYear - 1 }
}

/** The scatter point for one group in one ISO year, if returned. */
function scatterPointFor(
  points: readonly ScatterPoint[],
  groupId: string,
  isoYear: number,
): ScatterPoint | undefined {
  return points.find(
    (point) => point.group.id === groupId && point.iso_year === isoYear,
  )
}

/** A summary line for one year-specific box, or an explicit unavailable text. */
function summaryLine(label: string, meanAww: TypedValue, meanActive: TypedValue): string {
  const aww = numericValue(meanAww)
  const active = numericValue(meanActive)
  const awwText = aww === null ? UNAVAILABLE_REASON_TEXT[valueReason(meanAww) ?? DashboardQueryValueReason.NO_DEFINED_AWW] : formatAbsoluteLabel(aww)
  const activeText = active === null ? 'unavailable' : formatAbsoluteLabel(active)
  return `${label}: mean AWW${aww === null ? '<br>' : ' '}${awwText}<br>mean active weeks ${activeText}`
}

/**
 * The weekly-weight scatter (G11).
 *
 * Prior and current points sit at the supplied active-week / AWW coordinates,
 * each year a distinct trace so the legend distinguishes them; a group keeps one
 * consistent color across both years (keyed on group identity id). A directed
 * prior-to-current arrow is drawn only when BOTH endpoints are numerical — an
 * endpoint with an undefined AWW or no qualifying weeks yields no arrow. A
 * group whose current AWW is unavailable has no numerical point: its reason and
 * known active-week count are shown as text outside the numerical marks. Two
 * year-specific summary boxes carry the supplied mean AWW and mean active weeks.
 * There is deliberately no focal highlight.
 *
 * The scope may also declare no current year (a historical-only read); an absent
 * current year never relabels the historical data as current.
 */
function scatterFigure(
  chart: PackageChartDefinition,
  result: ChartResult,
): ManagedChartFigure {
  const { currentYear, priorYear } = scatterYearRoles(result)
  const groupIds = result.groups.map((group) => group.id)
  const colors = buildGroupColorMap(groupIds)
  const groups = groupsById(result)
  const summaries = [...result.scatter_summaries].sort((left, right) => right.iso_year - left.iso_year)

  const currentPoints: number[] = []
  const currentX: number[] = []
  const currentHover: string[] = []
  const currentNames: string[] = []
  const currentColors: string[] = []
  const priorPoints: number[] = []
  const priorX: number[] = []
  const priorHover: string[] = []
  const priorNames: string[] = []
  const priorColors: string[] = []
  const arrows: Partial<Layout>['annotations'] = []

  for (const id of groupIds) {
    const color = colors.get(id) ?? GROUP_COLOR_PALETTE[0]
    const label = groupLabel(groups.get(id), id)

    if (currentYear !== null) {
      const point = scatterPointFor(result.scatter_points, id, currentYear)
      const x = numericValue(point?.x)
      const y = numericValue(point?.y)
      if (x !== null && y !== null) {
        currentX.push(x)
        currentPoints.push(y)
        currentHover.push(hoverLine(label, x, y))
        currentNames.push(`${label} (${currentYear})`)
        currentColors.push(color)
      }
    }

    if (priorYear !== null) {
      const point = scatterPointFor(result.scatter_points, id, priorYear)
      const x = numericValue(point?.x)
      const y = numericValue(point?.y)
      if (x !== null && y !== null) {
        priorX.push(x)
        priorPoints.push(y)
        priorHover.push(hoverLine(label, x, y))
        priorNames.push(`${label} (${priorYear})`)
        priorColors.push(color)
      }
    }

    // A directed arrow only when both endpoints are numerical.
    if (currentYear !== null && priorYear !== null) {
      const currentPoint = scatterPointFor(result.scatter_points, id, currentYear)
      const priorPoint = scatterPointFor(result.scatter_points, id, priorYear)
      const cx = numericValue(currentPoint?.x)
      const cy = numericValue(currentPoint?.y)
      const px = numericValue(priorPoint?.x)
      const py = numericValue(priorPoint?.y)
      if (cx !== null && cy !== null && px !== null && py !== null) {
        arrows.push({
          x: cx,
          y: cy,
          ax: px,
          ay: py,
          xref: 'x',
          yref: 'y',
          axref: 'x',
          ayref: 'y',
          showarrow: true,
          arrowhead: 2,
          arrowsize: 1,
          arrowwidth: 1.5,
          arrowcolor: SCATTER_ARROW_COLOR,
          text: '',
          hovertext: `${label}: ${priorYear} → ${currentYear}`,
        })
      }
    }
  }

  const data: Data[] = []
  if (priorYear !== null && priorPoints.length > 0) {
    data.push(
      scatterTrace(String(priorYear), priorNames, priorX, priorPoints, priorHover, priorColors, 'circle-open'),
    )
  }
  if (currentYear !== null && currentPoints.length > 0) {
    data.push(
      scatterTrace(String(currentYear), currentNames, currentX, currentPoints, currentHover, currentColors, 'circle'),
    )
  }
  // No current year declared: draw every distinct year as its own open-circle
  // trace without inventing a "current" role.
  if (currentYear === null) {
    data.push(...yearAgnosticScatter(result, groupIds, colors, groups))
  }

  const annotations: Partial<Layout>['annotations'] = [...arrows]
  const summaryBoxes = summaries.map((summary, index) => summaryBox(summary, summaries.length - index))
  annotations.push(...summaryBoxes)
  const scatterX = data.flatMap((trace) => traceNumbers((trace as unknown as { x?: unknown }).x))
  const scatterY = data.flatMap((trace) => traceNumbers((trace as unknown as { y?: unknown }).y))
  const xTicks = amountAxisTicks(scatterX, true)
  const yTicks = amountAxisTicks(scatterY, false)

  return {
    data,
    layout: {
      title: { text: chart.title, y: 0.98, yanchor: 'top' },
      height: MANAGED_CHART_HEIGHT + summaries.length * 64 + 40,
      margin: { t: summaries.length * 64 + 64, r: 20, b: 80, l: 55 },
      showlegend: true,
      legend: managedLegend(),
      annotations,
      xaxis: { title: { text: 'Active weeks' }, rangemode: 'tozero', ...(xTicks ?? {}) },
      yaxis: { title: { text: 'Average weekly weight' }, ...(yTicks ?? {}) },
      hovermode: 'closest',
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/** One year-agnostic scatter trace, used when no current year is declared. */
function yearAgnosticScatter(
  result: ChartResult,
  groupIds: readonly string[],
  colors: Map<string, string>,
  groups: Map<string, GroupIdentity>,
): Data[] {
  const years = [...new Set(result.scatter_points.map((point) => point.iso_year))].sort(
    (a, b) => a - b,
  )
  const traces: Data[] = []
  for (const year of years) {
    const names: string[] = []
    const x: number[] = []
    const y: number[] = []
    const hover: string[] = []
    const traceColors: string[] = []
    for (const id of groupIds) {
      const point = scatterPointFor(result.scatter_points, id, year)
      const px = numericValue(point?.x)
      const py = numericValue(point?.y)
      if (px === null || py === null) continue
      const label = groupLabel(groups.get(id), id)
      names.push(`${label} (${year})`)
      x.push(px)
      y.push(py)
      hover.push(hoverLine(label, px, py))
      traceColors.push(colors.get(id) ?? GROUP_COLOR_PALETTE[0])
    }
    if (x.length > 0) {
      traces.push(scatterTrace(String(year), names, x, y, hover, traceColors, 'circle'))
    }
  }
  return traces
}

/** One scatter marker trace carrying a per-point name so years stay distinct. */
function scatterTrace(
  year: string,
  names: readonly string[],
  x: readonly number[],
  y: readonly number[],
  hover: readonly string[],
  colors: readonly string[],
  symbol: 'circle' | 'circle-open',
): Data {
  return {
    type: 'scatter',
    name: year,
    mode: 'markers',
    x: [...x],
    y: [...y],
    text: [...names],
    customdata: [...hover],
    hovertemplate: '%{customdata}<extra></extra>',
    marker: { color: [...colors], symbol, size: 10 },
    showlegend: true,
  }
}

/** The escaped hover line for one numerical scatter point. */
function hoverLine(label: string, x: number, y: number): string {
  return `${escapeHtml(label)} — ${formatAbsoluteLabel(x)} active weeks, AWW ${formatAbsoluteLabel(y)}`
}

/** Plain text for a point whose numerical AWW is unavailable. */
function unavailableNote(
  label: string,
  year: number,
  point: ScatterPoint | undefined,
): string {
  const active = numericValue(point?.active_weeks)
  const reason =
    UNAVAILABLE_REASON_TEXT[valueReason(point?.y) ?? DashboardQueryValueReason.NO_DEFINED_AWW]
  const activeReason = valueReason(point?.active_weeks)
  const activeText = active === null
    ? `active weeks unavailable${activeReason ? ` (${UNAVAILABLE_REASON_TEXT[activeReason]})` : ''}`
    : `active weeks ${formatAbsoluteLabel(active)}`
  return `${label} (${year}): ${reason}; ${activeText}`
}

/** Describe unavailable scatter points without inventing numerical marks. */
function scatterUnavailableNotes(result: ChartResult): string[] {
  const { currentYear, priorYear } = scatterYearRoles(result)
  if (currentYear === null || priorYear === null) return []
  const notes: string[] = []
  for (const group of result.groups) {
    const current = scatterPointFor(result.scatter_points, group.id, currentYear)
    const prior = scatterPointFor(result.scatter_points, group.id, priorYear)
    const currentAvailable = numericValue(current?.x) !== null && numericValue(current?.y) !== null
    if (!currentAvailable) notes.push(unavailableNote(group.label, currentYear, current))
    if ((prior || currentAvailable) && (numericValue(prior?.x) === null || numericValue(prior?.y) === null)) {
      notes.push(unavailableNote(group.label, priorYear, prior))
    }
  }
  return notes
}

/** One year-specific summary box from the supplied means. */
function summaryBox(summary: ScatterSummary, slot: number): NonNullable<Partial<Layout>['annotations']>[number] {
  return {
    text: summaryLine(`${summary.iso_year}`, summary.mean_aww, summary.mean_active_weeks),
    showarrow: false,
    xref: 'paper',
    yref: 'paper',
    x: 0,
    y: 1,
    yshift: slot * 64 + 24,
    xanchor: 'left',
    yanchor: 'top',
    align: 'left',
    bordercolor: '#c4c4c4',
    borderwidth: 1,
    borderpad: 4,
    bgcolor: '#f7f7f7',
    font: { size: 11 },
  }
}

/**
 * Convert one accepted chart result into a typed Plotly presentation.
 *
 * The dispatch is exhaustive over the five declared capabilities. A result that
 * cannot render a numerical mark yields a state-specific figure (never a
 * fabricated value): ``OUTPUT_LIMIT`` shows the true row count and carries no
 * payload, and each other gap state carries its own reasoned message.
 */
export function convertManagedChartPresentation(
  chart: PackageChartDefinition,
  result: ChartResult,
  v2?: ManagedV2FigureInput,
  v2FigureType?: ManagedFigureTypography,
  options: { omitTitle?: boolean; labelLimit?: number } = {},
): ManagedChartPresentation {
  if (v2) {
    const state = classifyManagedChart(result, chart)
    const figure = isManagedChartDrawable(state)
      ? convertManagedV2Figure(chart, result, v2, v2FigureType ?? MANAGED_SCREEN_FIGURE_TYPE, options)
      : stateFigure(chart, state)
    // A bounded label layout that could not place every identity is reported here,
    // beside the figure, without changing the data state or inventing a row count.
    const reported: ManagedChartPresentationState = figure.presentationLimit === 'legend_overflow_limit'
      ? { kind: 'legend_overflow_limit' }
      : figure.presentationLimit === 'label_layout_limit'
        ? { kind: 'label_layout_limit' }
        : state
    return {
      state: reported,
      figure,
      notes: state.kind === 'output_limit' ? [] : comparableWindowNotes(result),
      cutoffCaption: chartCutoffCaption(chart, result, reported),
    }
  }
  const state = classifyManagedChart(result)
  const notes = chart.kind === PackageChartKind.SCATTER && state.kind !== 'output_limit'
    ? scatterUnavailableNotes(result) : []
  const cutoffCaption = chartCutoffCaption(chart, result, state)
  if (state.kind !== 'ready') {
    return { state, figure: stateFigure(chart, state), notes, cutoffCaption }
  }
  if (chart.kind === PackageChartKind.SCATTER) {
    return { state, figure: scatterFigure(chart, result), notes, cutoffCaption }
  }
  if (chart.period === 'profile_year') {
    return { state, figure: profileStack(chart, result), notes, cutoffCaption }
  }
  if (chart.period === 'iso_week_previous_year') {
    return { state, figure: weeklyBarsWithPriorLine(chart, result), notes, cutoffCaption }
  }
  if (chart.kind === PackageChartKind.SHARE_BAR) {
    return { state, figure: annualShareBars(chart, result), notes, cutoffCaption }
  }
  return { state, figure: annualBars(chart, result), notes, cutoffCaption }
}

/**
 * Convert one accepted chart result into a typed Plotly figure.
 *
 * A thin view over {@link convertManagedChartPresentation} that returns the
 * figure alone, so callers that do not need the explicit state keep the C1
 * signature.
 */
export function convertManagedChart(
  chart: PackageChartDefinition,
  result: ChartResult,
  v2?: ManagedV2FigureInput,
): ManagedChartFigure {
  return convertManagedChartPresentation(chart, result, v2).figure
}
