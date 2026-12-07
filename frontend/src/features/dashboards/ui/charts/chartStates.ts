/**
 * The dashboard chart state vocabulary and the served-measure resolution.
 *
 * The server serves a graph list whose rows may be non-empty while every
 * measure column the chart reads is *not* on those rows. Such a chart used to
 * draw a flat zero, indistinguishable from a genuine zero. This module names
 * that state, the state it is not, and the single resolution rule the predicate
 * and the traces must agree on — so a chart cannot claim one column and draw
 * another.
 *
 * A graph may serve several measures (the server publishes the full union of
 * emitted keys), so resolution is plural: every served measure is its own
 * series, and a measure that is absent affects only its own series.
 *
 * The definitions live here, in the dashboards feature, because only this
 * feature consumes them; `model/` cannot own them (the predicate needs the
 * chart-record reader that lives in `ui/charts/`), and `shared/` would be a
 * speculative widening for a feature-local vocabulary.
 *
 * State families use the project's `as const` object idiom, matching
 * `shared/types/enums.ts`: TypeScript `enum` is banned by
 * `erasableSyntaxOnly`.
 */

import type {
  AggregatedDataResponse,
  GraphDataWithConfig,
} from '../../../../shared/types/api.types'
import { readScalar } from './chartConversion'

/** The chart states a single graph can be in. */
export const GraphRenderState = {
  /** The server served a graph but no rows for it. */
  NO_ROWS: 'NO_ROWS',
  /** Rows exist, but no resolved measure column carries a value on them. */
  MEASURE_ABSENT: 'MEASURE_ABSENT',
  /** Rows exist and at least one measure column is on them. */
  RENDERED: 'RENDERED',
} as const

export type GraphRenderState = (typeof GraphRenderState)[keyof typeof GraphRenderState]

/** The dashboard-level states over the whole served graph list. */
export const DashboardDataState = {
  /** The server served an empty graph list. */
  NO_CHARTS: 'NO_CHARTS',
  /** The server served at least one graph. */
  RENDERED: 'RENDERED',
} as const

export type DashboardDataState = (typeof DashboardDataState)[keyof typeof DashboardDataState]

/** Shown when the dashboard has no graphs at all. */
export const NO_CHARTS_MESSAGE = 'This dashboard has no charts to display.'

/** Shown when a graph exists but the server served no rows for it. */
export const NO_ROWS_MESSAGE = 'No data available for this chart'

/** Shown per graph when rows exist but no resolved measure is among them. */
export const MEASURE_ABSENT_MESSAGE =
  'The measure "{column}" is not in the served data, so this chart shows a gap instead of a value.'

/** Shown once at dashboard scope when any graph's measure is absent. */
export const DASHBOARD_MEASURE_ABSENT_MESSAGE =
  'One or more charts have a measure that is not in the served data. Those charts are drawn as gaps, not zeros.'

/** Shown at dashboard scope when retained data could not be refreshed. */
export const STALE_DATA_MESSAGE = 'Data may be out of date — last updated {time}'

/** The table's counterpart of a chart gap. */
export const ABSENT_CELL_MARKER = '—'

/**
 * The literal axis key a legacy flat payload falls back to.
 *
 * A payload that carries no measure metadata, no observed configured metric and
 * no configured `config.y` column is the pre-contract shape, where the measure
 * column was simply named `y`.
 */
const LEGACY_MEASURE_COLUMN = 'y'

/**
 * Reads the documented legacy `config.y` fallback defensively.
 *
 * `config` is user-supplied, so the value is narrowed at runtime instead of
 * trusted: only a non-blank string names a column, and surrounding whitespace is
 * not part of the name. The member is declared on the server contract
 * (`GraphConfigDict.y`) and mirrors the generated schema; the legacy chain is
 * its only reader.
 */
function readConfiguredLegacyMeasure(config: GraphDataWithConfig['config']): string | undefined {
  const value: unknown = config?.y
  if (typeof value !== 'string') return undefined
  const column = value.trim()
  return column.length === 0 ? undefined : column
}

/**
 * Resolves an operator-configured dimension name against the served names.
 *
 * Precedence: the served names are keys on served rows by construction, while
 * the configured names are the operator's pre-alias guess — a guess that misses
 * zeroes the dimension. So a configured name that is also served wins, an
 * absent/empty served list is no authority at all and the configured name
 * stands, and anything else is unresolved.
 */
export function resolveColumnName(
  configured: string | undefined,
  served: string[] | undefined,
): string | undefined {
  if (served === undefined || served.length === 0) return configured
  if (configured !== undefined && served.includes(configured)) return configured
  return undefined
}

/** Appends `column` once, at the position it was first seen. */
function addOnce(columns: string[], seen: Set<string>, column: string): void {
  if (seen.has(column)) return
  seen.add(column)
  columns.push(column)
}

/**
 * True when `column` is a key on at least one served row.
 *
 * A present `null` is observed: the cell is a gap, but the column was served.
 * An absent key and a non-record value are not observed.
 */
function isObservedColumn(records: GraphDataWithConfig['data'], column: string): boolean {
  return records.some((record) => readScalar(record, column) !== undefined)
}

/**
 * Resolves every measure column one graph renders, in series order.
 *
 * Ordering contract, exactly:
 *
 * 1. the exact configured keys that occur in the served measure list, in
 *    configured order — the operator's own picks come first;
 * 2. then every remaining served key in served (first-seen) order.
 *
 * Served keys are post-alias and are keys on the served rows by construction,
 * so they are consumed directly: the client cannot infer an alias from the
 * stored config or from a JSONB key position. Repetition — a configured metric
 * listed twice, or a served key sent twice — is kept once at its first
 * position, so no two traces can share a name.
 *
 * A legacy flat payload without measure metadata falls back to the configured
 * metrics observed on the rows, then to the documented `config.y` column, then
 * to the literal `y` when it is observed. `config.y` names a single measure and
 * is honoured only at that point, so a graph whose served measures or observed
 * configured metrics already resolve never consults it. A configured column
 * that is absent from every row — including `config.y` itself — is kept as the
 * gap diagnostic when no supported fallback resolves, so the chart reports a
 * named gap instead of claiming it has no rows or silently reading another
 * column.
 */
export function resolveMeasureColumns(graph: GraphDataWithConfig): string[] {
  const configured = graph.config?.metrics ?? []
  const served = graph.metrics
  const columns: string[] = []
  const seen = new Set<string>()

  if (served !== undefined && served.length > 0) {
    for (const column of configured) {
      if (served.includes(column)) addOnce(columns, seen, column)
    }
    for (const column of served) addOnce(columns, seen, column)
    return columns
  }

  for (const column of configured) {
    if (isObservedColumn(graph.data, column)) addOnce(columns, seen, column)
  }
  if (columns.length > 0) return columns

  // The legacy single-measure fallback sits exactly here: after the configured
  // metrics that the rows actually carry and before the literal `y`. A column
  // the operator named but the rows do not carry stays the selection, so the gap
  // diagnostic names that column rather than falling through to `y`.
  const configuredLegacy = readConfiguredLegacyMeasure(graph.config)
  if (configuredLegacy !== undefined) return [configuredLegacy]

  if (isObservedColumn(graph.data, LEGACY_MEASURE_COLUMN)) {
    addOnce(columns, seen, LEGACY_MEASURE_COLUMN)
  } else if (configured.length > 0) {
    addOnce(columns, seen, configured[0])
  }
  return columns
}

/**
 * The ordered, deduplicated union of the served dimension and measure keys.
 *
 * A table shows the raw served rows, so every served key is a column — a
 * dimension with no measure beside it still has to be displayed. Dimensions
 * come first, then measures, each kept once at its first position, which is the
 * same ordering contract the measure resolver follows.
 *
 * `undefined` means the payload carries no served lists at all: an older
 * response, where the row-zero key set is the only column authority.
 */
export function resolveServedColumns(graph: GraphDataWithConfig): string[] | undefined {
  const dimensions = graph.dimensions ?? []
  const measures = graph.metrics ?? []
  if (dimensions.length === 0 && measures.length === 0) return undefined

  const columns: string[] = []
  const seen = new Set<string>()
  for (const column of dimensions) addOnce(columns, seen, column)
  for (const column of measures) addOnce(columns, seen, column)
  return columns
}

/**
 * The columns a table renders: the served union, or the row-zero key set for an
 * older payload without served lists.
 *
 * A table has no plottable measure, so this — not {@link resolveMeasureColumns}
 * — is what its state is classified by.
 */
export function resolveTableColumns(graph: GraphDataWithConfig): string[] {
  const served = resolveServedColumns(graph)
  if (served !== undefined) return served
  const firstRow = graph.data[0]
  return firstRow === undefined ? [] : Object.keys(firstRow)
}

/** True when a value read off a row is absent (never a real `0` or `''`). */
export function isAbsentValue(value: unknown): boolean {
  return value === null || value === undefined
}

/** Classifies the dashboard-level state over the served graph list. */
export function classifyDashboard(response: AggregatedDataResponse): DashboardDataState {
  return response.graphs.length === 0 ? DashboardDataState.NO_CHARTS : DashboardDataState.RENDERED
}

/**
 * Classifies one graph by its served rows and columns.
 *
 * A present-but-`0` measure is `RENDERED`, never `MEASURE_ABSENT`: the whole
 * point of the state is that the column is served, whatever its value is. A
 * measure that is absent affects only its own series: the graph is
 * `MEASURE_ABSENT` only when *no* resolved measure is on the rows, which is
 * exactly when the per-chart gap warning is shown.
 *
 * A table draws the served rows themselves, so it has no plottable measure to
 * resolve. Its state derives from rows and columns instead: a table with rows
 * and at least one column is `RENDERED` — a dimension-only table is complete,
 * not a gap — and only a table with nothing to show is `NO_ROWS`.
 *
 * Rows that resolve no measure at all (no served metadata, no configured
 * metric and no literal `y`) leave nothing to read or name, so they share the
 * empty-chart surface with a graph the server served no rows for.
 */
export function classifyGraph(graph: GraphDataWithConfig): GraphRenderState {
  if (graph.data.length === 0) return GraphRenderState.NO_ROWS
  if (graph.type === 'table') {
    return resolveTableColumns(graph).length > 0
      ? GraphRenderState.RENDERED
      : GraphRenderState.NO_ROWS
  }
  const measureColumns = resolveMeasureColumns(graph)
  if (measureColumns.length === 0) return GraphRenderState.NO_ROWS
  const hasValue = measureColumns.some((column) => isObservedColumn(graph.data, column))
  return hasValue ? GraphRenderState.RENDERED : GraphRenderState.MEASURE_ABSENT
}

/** True when a graph has rows but none of its resolved measures is on them. */
export function hasAbsentMeasure(graph: GraphDataWithConfig): boolean {
  return classifyGraph(graph) === GraphRenderState.MEASURE_ABSENT
}
