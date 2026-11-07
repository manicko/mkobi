import type { Data, Layout, PlotData } from 'plotly.js'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import { DashboardQueryAnnotationKind, PackageChartKind } from '../../../../shared/types/enums'
import type {
  ChartResult, GroupIdentity, ProfileScatter, TypedRow, TypedValue,
} from '../../../../shared/types/managedDashboard.types'
import type { ManagedChartFigure } from './managedChartConversion'
import {
  entitySeriesStyle, segmentSeriesStyle, yearSeriesStyle,
  type ManagedV2FigureInput, type SeriesStyle,
} from './managedChartPalette'
import {
  COMPARISON_LINE_COLOR, UNAVAILABLE_REASON_TEXT, escapeHtml, formatAbsoluteLabel,
  formatDurationAverage, formatPercent, numericValue, toPercent,
} from './managedChartPlotValues'

type Axis = NonNullable<Layout['xaxis']>
type Annotation = NonNullable<Partial<Layout>['annotations']>[number]
type RowKey = TypedRow['key']
// @types/plotly.js omits the bar `offsetgroup` attribute and the reversed `markers+text` mode
// spelling, both of which Plotly renders. Trace types stay literal so the union is discriminated.
type PlotTrace = (
  | (Omit<Partial<PlotData>, 'type' | 'mode'> & { type: 'bar'; offsetgroup?: string })
  | (Omit<Partial<PlotData>, 'type' | 'mode'> & { type: 'scatter'; mode?: PlotData['mode'] | 'markers+text' })
)

/**
 * The V2 figure's own text sizes, in logical CSS pixels.
 *
 * Every text size the figure draws is derived from this object, so the PDF
 * action (011) can measure the figure's smallest readable text from one source
 * instead of carrying a copy of the number: `axisPx` is the axis/tick/legend
 * and title font, `labelPx` the in-plot data-label and bar-annotation font, and
 * the bar-label hiding floor is `labelPx - 1`.
 *
 * Both sizes are 17 rather than the 11/12 the figure drew before the PDF
 * integration. That is a deliberate size for the printed page, not a semantic
 * change: the dashboard PDF places a 1600 × 650 figure into an A3 slot at
 * ×0.714, so 11 px (8.25 pt) reads at 5.89 pt and 12 px (9 pt) at 6.43 pt —
 * both below 009's 9 pt readability floor, while the axis/legend font and the
 * in-plot labels are equally real page text. 17 px is the smallest integer size
 * that clears the floor after placement (9.10 pt), so the figure grows no more
 * than it must to stay readable in the PDF.
 */
export const MANAGED_V2_FIGURE_TYPE = { axisPx: 17, labelPx: 17 } as const

const plotFont = { size: MANAGED_V2_FIGURE_TYPE.axisPx, color: '#344255' }
const rightLegend = { orientation: 'v', x: 1.02, xanchor: 'left', y: 1, yanchor: 'top', traceorder: 'normal' } as const
const topLegend = { orientation: 'h', x: 0, xanchor: 'left', y: 1.02, yanchor: 'bottom', traceorder: 'normal' } as const
const hiddenValueAxis = { visible: false, showgrid: false, zeroline: false } as const

function figure(chart: PackageChartDefinition, data: PlotTrace[], layout: Partial<Layout>): ManagedChartFigure {
  const uniformLabels = { uniformtext: { minsize: MANAGED_V2_FIGURE_TYPE.labelPx - 1, mode: 'hide' } } as const
  return {
    // The two omitted spellings are valid Plotly attributes, so the public contract is unchanged.
    data: data as Data[],
    layout: {
      title: { text: escapeHtml(chart.title) }, font: { ...plotFont }, paper_bgcolor: '#ffffff', plot_bgcolor: '#ffffff',
      ...uniformLabels, ...layout,
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

function rowDimension(key: RowKey, field: string): string | null {
  const value = key[field]
  return value == null ? null : String(value)
}

function weekId(year: RowKey[string] | undefined, week: RowKey[string] | undefined): string | null {
  return year == null || week == null ? null : `${String(year).padStart(4, '0')}-W${String(week).padStart(2, '0')}`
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

function categoricalAxis(ids: readonly string[], labels = ids): Partial<Axis> {
  return {
    type: 'category', categoryorder: 'array', categoryarray: [...ids],
    tickmode: 'array', tickvals: [...ids], ticktext: labels.map(wrapPlotlyLabel),
    automargin: true, showgrid: false, zeroline: false, tickfont: { ...plotFont },
  }
}

/** Wrap long labels without dropping any source characters. */
function wrapPlotlyLabel(label: string): string {
  const characters = Array.from(label)
  const lines: string[] = []
  for (let start = 0; start < characters.length;) {
    let end = Math.min(start + 25, characters.length)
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

function entityHoverLabel(group: GroupIdentity | undefined, id: string): string {
  return group?.kind === 'others' ? 'Others (pooled)' : group?.label ?? id
}

function rightLegendHeight(traces: readonly PlotTrace[], minimum: number): number {
  const lines = traces.reduce((total, trace) => total + (trace.name?.split('<br>').length ?? 1), 0)
  return Math.max(minimum, 80 + lines * 19)
}

function valueText(typed: TypedValue | undefined): string {
  const value = numericValue(typed)
  if (value !== null) return String(value)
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
}

function barTrace(series: BarSeries): PlotTrace {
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
    categories.push(category)
    values.push(width !== null && series.shareWidth ? toPercent(width) : width)
    text.push(visible === null ? '' : series.shareLabel ? formatPercent(visible) : formatAbsoluteLabel(visible))
    customdata.push([
      escapeHtml(series.label(category)),
      `Value ${valueText(absolute)}`,
      ...(share ? [`Share ${valueText(share)}`] : []),
    ].join('<br>'))
  }

  const color = insideTextColor(series.style.color)
  return {
    type: 'bar', name: series.name, orientation: series.horizontal ? 'h' : 'v',
    x: series.horizontal ? values : categories, y: series.horizontal ? categories : values,
    marker: { color: series.style.color, pattern: { shape: series.style.pattern, fgcolor: color, solidity: 0.12 } },
    text, textposition: 'inside', insidetextanchor: series.offsetGroup ? 'start' : 'middle',
    textangle: series.verticalText ? -90 : 0, textfont: { size: MANAGED_V2_FIGURE_TYPE.labelPx, color },
    constraintext: 'inside', customdata, hovertemplate: '%{customdata}<extra>%{fullData.name}</extra>',
    legendrank: series.legendRank, offsetgroup: series.offsetGroup,
  }
}

function stackTotals(
  result: ChartResult, categories: readonly string[], categoryFor: (key: RowKey) => string | null,
): Annotation[] {
  const ordinals = new Map(categories.map((id, index) => [id, index]))
  return result.annotations.flatMap((annotation) => {
    if (annotation.kind !== DashboardQueryAnnotationKind.STACK_TOTAL) return []
    const category = categoryFor(annotation.dimensions)
    const x = category === null ? undefined : ordinals.get(category)
    const value = numericValue(annotation.value)
    if (x === undefined) return []
    return [{
      x, xref: 'x', y: value ?? 1, yref: value === null ? 'paper' : 'y',
      text: value === null ? `Total unavailable: ${valueText(annotation.value)}` : formatAbsoluteLabel(value),
      hovertext: valueText(annotation.value), showarrow: false, yanchor: 'bottom', yshift: 5, font: { size: MANAGED_V2_FIGURE_TYPE.labelPx },
    }]
  })
}

function marketStack(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput,
): ManagedChartFigure {
  const weekly = chart.period === 'iso_week_previous_year'
  const share = chart.kind === PackageChartKind.SHARE_BAR
  const categoryFor = (key: RowKey) => weekly ? weekId(key.iso_year, key.iso_week) : rowDimension(key, 'year')
  const observed = new Set(result.rows.flatMap(({ key }) => categoryFor(key) ?? []))
  const periods = weekly ? result.scope.weekly_periods.flatMap((period) => weekId(period.iso_year, period.iso_week) ?? []) : []
  const categories = [...new Set([...periods, ...observed])].sort((a, b) => weekly ? a.localeCompare(b) : Number(a) - Number(b))
  const rows = rowsBySeries(result.rows, (key) => rowDimension(key, 'group'))
  const bars = result.groups.flatMap((group, index) => {
    const seriesRows = rows.get(group.id)
    return seriesRows ? [barTrace({
      name: wrapPlotlyLabel(entityLabel(group)), style: entitySeriesStyle(input, group), rows: seriesRows,
      category: categoryFor, label: (category) => `${category} · ${entityHoverLabel(group, group.id)}`, shareWidth: share, shareLabel: share,
      verticalText: weekly, legendRank: result.groups.length - index,
    })] : []
  })

  const traces = [...bars]
  if (weekly) {
    const prior = new Map<string, TypedValue>()
    for (const comparison of result.comparisons) {
      const id = weekId(comparison.key.iso_year, comparison.key.iso_week)
      if (id !== null && comparison.values.prior && !prior.has(id)) prior.set(id, comparison.values.prior)
    }
    traces.push({
      type: 'scatter', mode: 'lines+markers', name: 'Prior ISO year total', legendrank: result.groups.length + 1,
      x: categories, y: categories.map((id) => numericValue(prior.get(id))), connectgaps: false,
      line: { color: COMPARISON_LINE_COLOR, dash: 'dot' }, marker: { color: COMPARISON_LINE_COLOR },
      customdata: categories.map((id) => valueText(prior.get(id))),
      hovertemplate: '%{x}<br>%{customdata}<extra>%{fullData.name}</extra>',
    })
  }

  return figure(chart, traces, {
    height: rightLegendHeight(traces, weekly ? 420 : 350), barmode: 'stack', bargap: weekly ? 0.06 : 0.2,
    showlegend: true, legend: { ...rightLegend, font: { ...plotFont } }, xaxis: categoricalAxis(categories),
    yaxis: { ...hiddenValueAxis, ...(share ? { range: [0, 100] } : {}) },
    annotations: chart.show_totals ? stackTotals(result, categories, categoryFor) : [],
    margin: { t: 48, r: 16, b: 54, l: 20 },
  })
}

function comparableBars(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput,
): ManagedChartFigure {
  const groups = new Map(result.groups.map((group) => [group.id, group]))
  const ids = [...groups.keys()]
  const byYear = rowsBySeries(result.rows, (key) => rowDimension(key, 'year'))
  const years = [...byYear.keys()].sort((a, b) => Number(a) - Number(b))
  const traces = years.map((year, index) => barTrace({
    name: year, style: yearSeriesStyle(input.paletteId, Number(year)), rows: byYear.get(year) ?? [],
    category: (key) => rowDimension(key, 'group'), label: (id) => entityHoverLabel(groups.get(id), id),
    verticalText: true, legendRank: index, offsetGroup: year,
  }))
  return figure(chart, traces, {
    height: 370, barmode: 'group', showlegend: true, legend: { ...topLegend, font: { ...plotFont } },
    xaxis: categoricalAxis(ids, result.groups.map(entityLabel)), yaxis: { ...hiddenValueAxis },
    margin: { t: 76, r: 22, b: 58, l: 20 },
  })
}

export function comparableWindowNotes(result: ChartResult): string[] {
  return (result.comparable_ytd?.windows ?? []).flatMap((window) => {
    if (window.observed_start === window.start && window.observed_end === window.end) return []
    return [`${window.year} observed ${window.observed_start} to ${window.observed_end}. Requested ${window.start} to ${window.end}.`]
  })
}

function durationRail(result: ChartResult, ids: readonly string[]): Annotation[] {
  const ordinals = new Map(ids.map((id, index) => [id, index]))
  return result.annotations.flatMap((annotation) => {
    if (annotation.kind !== DashboardQueryAnnotationKind.DURATION_AVERAGE) return []
    const id = rowDimension(annotation.dimensions, 'group')
    const y = id === null ? undefined : ordinals.get(id)
    if (y === undefined) return []
    const seconds = numericValue(annotation.value)
    const text = seconds === null ? 'Av unavailable' : formatDurationAverage(seconds)
    return [{ x: 1.025, xref: 'paper', y, yref: 'y', text, xanchor: 'left', showarrow: false,
      hovertext: seconds === null ? valueText(annotation.value) : `${String(seconds)} s`, font: { size: MANAGED_V2_FIGURE_TYPE.labelPx } }]
  })
}

function profileStack(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput,
): ManagedChartFigure {
  const groups = new Map(result.groups.map((group) => [group.id, group]))
  const ids = [...groups.keys()]
  const bySegment = rowsBySeries(result.rows, (key) => rowDimension(key, 'segment'))
  const field = chart.segment_field ?? ''
  const horizontal = chart.orientation === 'h'
  const share = chart.kind === PackageChartKind.SHARE_BAR
  const segments = result.segment_order ?? [...bySegment.keys()].sort((a, b) => field === 'duration_seconds'
    ? Number(a) - Number(b) || a.localeCompare(b) : a.localeCompare(b))
  const traces = segments.flatMap((segment, index) => {
    const rows = bySegment.get(segment)
    if (!rows) return []
    const segmentLabel = field === 'duration_seconds' ? `${segment} s` : segment
    return [barTrace({
      name: wrapPlotlyLabel(segmentLabel),
      style: segmentSeriesStyle(input.paletteId, field, segment), rows,
      category: (key) => rowDimension(key, 'group'), label: (id) => `${entityHoverLabel(groups.get(id), id)} · ${segmentLabel}`,
      horizontal, shareWidth: share, shareLabel: true, legendRank: horizontal ? index : segments.length - index,
    })]
  })

  const namesAxis = categoricalAxis(ids, result.groups.map(entityLabel))
  const valueAxis: Partial<Axis> = share
    ? { ticksuffix: '%', range: [0, 100], showgrid: false, zeroline: false }
    : { tickformat: '~s', showgrid: false, zeroline: false }
  const topMargin = horizontal ? Math.max(76, 50 + traces.length * 6) : 48
  return figure(chart, traces, {
    height: horizontal ? Math.max(360, topMargin + 64 + ids.length * 24) : rightLegendHeight(traces, 400),
    barmode: 'stack', showlegend: true, legend: { ...(horizontal ? topLegend : rightLegend), font: { ...plotFont } },
    xaxis: horizontal ? valueAxis : namesAxis,
    yaxis: horizontal ? { ...namesAxis, autorange: 'reversed' } : { ...valueAxis, visible: false },
    annotations: chart.show_duration_average ? durationRail(result, ids) : [],
    margin: { t: topMargin, r: chart.show_duration_average ? 96 : 20, b: 54, l: 20 },
  })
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

function freeAxis(title: string, range: [number, number], position: number): Partial<Axis> {
  return {
    type: 'linear', domain: [0, 1], range, autorange: false, anchor: 'free', position,
    showline: true, showgrid: false, zeroline: false, fixedrange: true, visible: true,
    linecolor: '#526373', linewidth: 1, tickfont: { ...plotFont }, automargin: true, title: { text: title },
  }
}

/** Build native axes from supplied centres and padded display ranges. */
export function profileScatterAxes(scatter: ProfileScatter): Pick<Partial<Layout>, 'xaxis' | 'yaxis'> | null {
  const xCenter = numericValue(scatter.x_center)
  const yCenter = numericValue(scatter.y_center)
  if (xCenter === null || yCenter === null) return null
  const x = paddedRange(xCenter, scatter.points.map((point) => point.observed_weeks))
  const y = paddedRange(yCenter, scatter.points.map((point) => point.aww))
  if (!x || !y) return null
  // Both domains span the unit paper interval, so each position is the opposite centre's fraction of its range.
  return {
    xaxis: freeAxis('Weeks on air', x, (yCenter - y[0]) / (y[1] - y[0])),
    yaxis: freeAxis('AWW', y, (xCenter - x[0]) / (x[1] - x[0])),
  }
}

function profileScatterFigure(
  chart: PackageChartDefinition, scatter: ProfileScatter, input: ManagedV2FigureInput,
): ManagedChartFigure {
  const points = scatter.points
  const styles = points.map((point) => entitySeriesStyle(input, point.group))
  const data: PlotTrace[] = points.length > 0 ? [{
    type: 'scatter', mode: 'markers+text', x: points.map((point) => point.observed_weeks),
    y: points.map((point) => point.aww), text: points.map((point) => escapeHtml(point.group.label)),
    textposition: 'top center', textfont: { size: MANAGED_V2_FIGURE_TYPE.labelPx, color: '#344255' },
    marker: { size: 10, color: styles.map((style) => style.color), symbol: styles.map((style) => style.symbol),
      line: { color: '#ffffff', width: 1 } },
    customdata: points.map((point) => [escapeHtml(point.group.label), `Weeks ${point.observed_weeks}`,
      `Total rating ${point.total_rating}`, `AWW ${point.aww}`].join('<br>')),
    hovertemplate: '%{customdata}<extra></extra>',
  }] : []

  return figure(chart, data, {
    ...profileScatterAxes(scatter), height: 420, showlegend: false, dragmode: false,
    margin: { t: 48, r: 40, b: 48, l: 54 },
  })
}

/** The caller admits only trusted, supported V2 figure inputs. */
export function convertManagedV2Figure(
  chart: PackageChartDefinition, result: ChartResult, input: ManagedV2FigureInput,
): ManagedChartFigure {
  if (chart.kind === PackageChartKind.SCATTER && result.profile_scatter) {
    return profileScatterFigure(chart, result.profile_scatter, input)
  }
  if (chart.period === 'profile_year') return profileStack(chart, result, input)
  if (chart.period === 'comparable_ytd') return comparableBars(chart, result, input)
  return marketStack(chart, result, input)
}
