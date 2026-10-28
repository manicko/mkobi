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
 * Traces and layout are typed with `@types/plotly.js` (`Data` / `Layout` /
 * `Config`) and rendered through the existing `PlotlyChart` wrapper.
 */

import type { Config, Data, Layout } from 'react-plotly.js'
import type { PlotData } from 'plotly.js'
import type {
  OrientationEnum,
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type {
  ChartAnnotation,
  ChartResult,
  ComparisonLine,
  GroupIdentity,
  TypedRow,
  TypedValue,
} from '../../../../shared/types/managedDashboard.types'
import { POOLED_OTHERS_GROUP_ID } from '../../../../shared/types/managedDashboard.types'
import { PackageChartKind, DashboardQueryRowStatus } from '../../../../shared/types/enums'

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

/** The one color the prior-year comparison line always uses. */
export const COMPARISON_LINE_COLOR = '#7f7f7f'

/** A figure ready to hand to {@link PlotlyChart}. */
export interface ManagedChartFigure {
  data: Data[]
  layout: Partial<Layout>
  config: Partial<Config>
}

/** Narrow one typed value to a finite number, or a gap (`null`). */
function numericValue(value: TypedValue | undefined): number | null {
  if (!value || value.value === null || !Number.isFinite(value.value)) return null
  return value.value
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

/** Convert a share fraction to a percent value for display only. */
export function toPercent(fraction: number): number {
  return fraction * 100
}

/** Format a percent value with a bounded fraction digit count and `%` suffix. */
export function formatPercent(fraction: number): string {
  return `${toPercent(fraction).toFixed(1)}%`
}

/** A duration-average annotation formatted with a seconds suffix. */
export function formatDurationAverage(seconds: number): string {
  return `Av ${seconds.toFixed(1)} s`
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

/** The absolute value axis formatting: thousands are abbreviated for display. */
function absoluteValueAxis(orientation: OrientationEnum): Partial<Layout> {
  const axis = { tickformat: '~s' }
  return orientation === 'h' ? { xaxis: axis } : { yaxis: axis }
}

/** The percent value axis formatting for a 100-percent stack. */
function percentValueAxis(orientation: OrientationEnum): Partial<Layout> {
  const axis = { ticksuffix: '%', range: [0, 100] as number[] }
  return orientation === 'h' ? { xaxis: axis } : { yaxis: axis }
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

/** A figure with no traces and an explicit gap message for the empty result. */
function emptyFigure(chart: PackageChartDefinition): ManagedChartFigure {
  return {
    data: [],
    layout: {
      title: { text: chart.title },
      height: MANAGED_CHART_HEIGHT,
      showlegend: false,
      annotations: [
        {
          text: 'No data available for this chart',
          showarrow: false,
          xref: 'paper',
          yref: 'paper',
          x: 0.5,
          y: 0.5,
        },
      ],
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/**
 * Annual absolute stacks (G01) and annual grouped bars (G03).
 *
 * One stacked or grouped trace per display group across the returned year
 * categories; a nullable value is a gap carrying its reason.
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

  const data: Data[] = ids.map((id) => {
    const yValues: (number | null)[] = []
    const reasons: string[] = []
    for (const year of years) {
      const row = findRow(result.rows, (candidate) => String(candidate.key.year) === year && String(candidate.key.group) === id)
      const value = numericValue(row?.values.value)
      yValues.push(value)
      reasons.push(gapReason(row?.values.value) ?? formatHoverValue(row?.values.value))
    }
    const trace: Partial<PlotData> = {
      type: 'bar',
      name: groupLabel(groups.get(id), id),
      x: years,
      y: yValues,
      marker: { color: colors.get(id) },
      customdata: reasons,
      hovertemplate: `%{x}<br>%{customdata}<extra>%{fullData.name}</extra>`,
    }
    return trace
  })

  return {
    data,
    layout: {
      title: { text: chart.title },
      height: MANAGED_CHART_HEIGHT,
      barmode: stacked ? 'stack' : 'group',
      showlegend: true,
      legend: managedLegend(),
      ...categoryAxis('v'),
      ...absoluteValueAxis('v'),
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/** Format a present value for hover text; a gap is never a number. */
function formatHoverValue(value: TypedValue | undefined): string {
  const numeric = numericValue(value)
  return numeric === null ? '' : String(numeric)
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

  const data: Data[] = ids.map((id) => {
    const yValues: (number | null)[] = []
    const hover: string[] = []
    for (const year of years) {
      const row = findRow(result.rows, (candidate) => String(candidate.key.year) === year && String(candidate.key.group) === id)
      const share = numericValue(row?.values.share)
      yValues.push(share === null ? null : toPercent(share))
      hover.push(share === null ? (gapReason(row?.values.share) ?? '') : formatPercent(share))
    }
    const trace: Partial<PlotData> = {
      type: 'bar',
      name: groupLabel(groups.get(id), id),
      x: years,
      y: yValues,
      marker: { color: colors.get(id) },
      customdata: hover,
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

  const barTraces: Data[] = ids.map((id) => {
    const yValues: (number | null)[] = []
    const hover: string[] = []
    for (const week of weeks) {
      const row = findRow(
        result.rows,
        (candidate) =>
          String(candidate.key.iso_year) === String(week.year) &&
          String(candidate.key.iso_week) === String(week.week) &&
          String(candidate.key.group) === id,
      )
      const value = numericValue(row?.values.value)
      yValues.push(value)
      hover.push(value === null ? (gapReason(row?.values.value) ?? '') : String(value))
    }
    const trace: Partial<PlotData> = {
      type: 'bar',
      name: groupLabel(groups.get(id), id),
      x: weeks.map((week) => week.label),
      y: yValues,
      marker: { color: colors.get(id) },
      customdata: hover,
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
    priorY.push(prior)
    priorHover.push(
      prior === null ? (gapReason(comparison?.values.prior) ?? 'no_prior_data') : String(prior),
    )
  }
  const priorTrace: Partial<PlotData> = {
    type: 'scatter',
    mode: 'lines+markers',
    name: 'Prior ISO year total',
    x: weeks.map((week) => week.label),
    y: priorY,
    connectgaps: false,
    line: { color: COMPARISON_LINE_COLOR, dash: 'dot' },
    marker: { color: COMPARISON_LINE_COLOR },
    customdata: priorHover,
    hovertemplate: `%{x}<br>%{customdata}<extra>%{fullData.name}</extra>`,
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
      ...absoluteValueAxis('v'),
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
  return new Map(annotations.map((annotation) => [annotation.key, annotation.value] as const))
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

  const groupLabelFor = (id: string): string => {
    const base = groupLabel(groups.get(id), id)
    const average = averages.get(id)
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
        text.push(share === null ? '' : formatPercent(share))
        hover.push(share === null ? (gapReason(row?.values.share) ?? '') : formatPercent(share))
      } else {
        const value = numericValue(row?.values.value)
        const share = numericValue(row?.values.share)
        values.push(value)
        text.push(share === null ? '' : formatPercent(share))
        hover.push(value === null ? (gapReason(row?.values.value) ?? '') : String(value))
      }
    }
    const trace: Partial<PlotData> = {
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
    if (!percent) {
      trace.text = text
      trace.textposition = 'inside'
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
      ...categoryAxis(chart.orientation),
      ...(percent ? percentValueAxis(chart.orientation) : absoluteValueAxis(chart.orientation)),
    },
    config: { responsive: true, displayModeBar: 'hover' },
  }
}

/**
 * Convert one accepted chart result into a typed Plotly figure.
 *
 * The dispatch is exhaustive over the four bar/stack/share/grouped/mixed-line
 * capabilities; a `scatter` result is deferred to the scatter sub-slice and a
 * non-complete result yields an explicit empty figure rather than fabricated
 * data.
 */
export function convertManagedChart(
  chart: PackageChartDefinition,
  result: ChartResult,
): ManagedChartFigure {
  if (result.status !== DashboardQueryRowStatus.COMPLETE || result.rows.length === 0) {
    return emptyFigure(chart)
  }
  if (chart.period === 'profile_year') {
    return profileStack(chart, result)
  }
  if (chart.period === 'iso_week_previous_year') {
    return weeklyBarsWithPriorLine(chart, result)
  }
  if (chart.kind === PackageChartKind.SHARE_BAR) {
    return annualShareBars(chart, result)
  }
  return annualBars(chart, result)
}
