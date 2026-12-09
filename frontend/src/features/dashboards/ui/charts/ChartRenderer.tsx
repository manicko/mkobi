import { memo, useMemo } from 'react'
import { Stack, Typography } from '@mui/material'
import { PlotlyChart } from './PlotlyChart'
import { LineChart } from './LineChart'
import { TableChart } from './TableChart'
import type { GraphDataWithConfig } from '../../../../shared/types/api.types'
import { BarmodeEnum } from '../../../../shared/types/enums'
import type { Data, Domain, Layout } from 'plotly.js'
import {
  convertChartLayoutToPlotly,
  makeTrace,
  readScalar,
  toLabelValue,
  toMeasureValue,
  toOrientation,
  type ChartMeasure,
  type ChartLabel,
  type ChartTraceOptions,
  type ChartTraceType,
} from './chartConversion'
import {
  NO_ROWS_MESSAGE,
  resolveColumnName,
  resolveMeasureColumns,
  resolveServedColumns,
} from './chartStates'

interface ChartRendererProps {
  graph: GraphDataWithConfig
}

/**
 * Narrows any non-null object to its string-keyed member view.
 *
 * The server may send already-Plotly traces or flat records, and both are `Data`
 * at the type level, so probing a prebuilt trace's members goes through an
 * `unknown` step; this guard is that step, with no assertion.
 */
function isMemberRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

/** True when `value` carries an array under `key`, i.e. a Plotly trace vector. */
function hasTraceVector(value: unknown, key: 'x' | 'y'): boolean {
  return isMemberRecord(value) && Array.isArray(value[key])
}

/**
 * True when the server already sent Plotly-shaped traces (`x` and `y` present
 * as **arrays** on the first record) rather than flat aggregated records.
 *
 * Both members must be array-valued: a flat row whose column happens to be
 * named `x` or `y` holds a scalar there, is aggregated data, and must still be
 * converted instead of leaking through as a scalar-valued "trace".
 */
function isPlotlyShaped(data: Data[]): boolean {
  const first: unknown = data[0]
  return hasTraceVector(first, 'x') && hasTraceVector(first, 'y')
}

/**
 * The trace payload type each declared graph type builds.
 *
 * The table entry exists only because the map is total over the declared graph
 * types; a table renders as native HTML and never reaches the converter. Every
 * other type is named explicitly, so a scatter is a scatter trace and never
 * falls through to the bar default.
 */
const TRACE_TYPE_BY_GRAPH_TYPE: Record<GraphDataWithConfig['type'], ChartTraceType> = {
  bar: 'bar',
  line: 'scatter',
  pie: 'pie',
  scatter: 'scatter',
  table: 'bar',
}

function traceTypeFor(graphType: GraphDataWithConfig['type']): ChartTraceType {
  return TRACE_TYPE_BY_GRAPH_TYPE[graphType]
}

/**
 * The type-specific presentation options every trace of one graph carries.
 *
 * Built once per conversion and reused for the single ungrouped trace and for
 * each colour-group trace, so a grouped series can never lose the orientation
 * or mode its ungrouped counterpart gets. A line keeps `lines` even when a
 * colour group holds one point; a scatter is markers; a pie carries no
 * cartesian presentation member.
 */
function traceOptionsFor(graph: GraphDataWithConfig): ChartTraceOptions {
  switch (graph.type) {
    case 'bar':
      return { orientation: toOrientation(graph.config?.orientation) }
    case 'line':
      return { mode: 'lines' }
    case 'scatter':
      return { mode: 'markers' }
    case 'pie':
    case 'table':
      return {}
  }
}

/** The plot-fraction margin kept between two neighbouring pie domains. */
const PIE_DOMAIN_GAP = 0.02

/**
 * The plot-fraction box of one of `count` pie series.
 *
 * Several pies in one plot otherwise stack on top of each other and only the
 * last stays inspectable. Each series gets its own cell of a near-square grid,
 * inset by {@link PIE_DOMAIN_GAP}; the cells are disjoint, so the domains can
 * never overlap. A lone pie keeps Plotly's default full-plot domain.
 */
function pieDomainFor(index: number, count: number): Domain | undefined {
  if (count <= 1) return undefined
  const columns = Math.ceil(Math.sqrt(count))
  const rows = Math.ceil(count / columns)
  const cellWidth = 1 / columns
  const cellHeight = 1 / rows
  const column = index % columns
  const row = Math.floor(index / columns)
  const inset = PIE_DOMAIN_GAP / 2
  return {
    x: [column * cellWidth + inset, (column + 1) * cellWidth - inset],
    // Rows are placed top-down: row 0 is the topmost cell.
    y: [1 - (row + 1) * cellHeight + inset, 1 - row * cellHeight - inset],
  }
}

/**
 * The legend name of one (measure, colour group) series.
 *
 * A graph with several measures prefixes the measure, so two colour groups of
 * different measures can never share a legend entry; with a lone measure the
 * group names itself and an ungrouped series stays unnamed (the chart title
 * names it). No two series collide: the measure columns are deduplicated before
 * they reach here and the groups are keyed by their own distinct colour values.
 */
function seriesName(
  measure: string,
  color: string | undefined,
  measureCount: number,
): string | undefined {
  if (color === undefined) return measureCount > 1 ? measure : undefined
  return measureCount > 1 ? `${measure}: ${color}` : color
}

function collectSeries(
  records: Data[],
  xCol: string,
  measureCol: string,
): { xVals: ChartLabel[]; yVals: ChartMeasure[] } {
  const xVals: ChartLabel[] = []
  const yVals: ChartMeasure[] = []
  for (const record of records) {
    xVals.push(toLabelValue(readScalar(record, xCol)))
    yVals.push(toMeasureValue(readScalar(record, measureCol)))
  }
  return { xVals, yVals }
}

function groupByColor(
  records: Data[],
  colorCol: string,
  xCol: string,
  measureCol: string,
): Map<string, { x: ChartLabel[]; y: ChartMeasure[] }> {
  const groups = new Map<string, { x: ChartLabel[]; y: ChartMeasure[] }>()
  for (const record of records) {
    const colorValue = readScalar(record, colorCol)
    const color = colorValue === undefined || colorValue === null ? 'unknown' : String(colorValue)
    const group = groups.get(color) ?? { x: [], y: [] }
    group.x.push(toLabelValue(readScalar(record, xCol)))
    group.y.push(toMeasureValue(readScalar(record, measureCol)))
    groups.set(color, group)
  }
  return groups
}

/** One plotted series: a measure, optionally split by a colour group. */
interface MeasureSeries {
  name?: string
  x: ChartLabel[]
  y: ChartMeasure[]
}

/**
 * Builds one series per measure and colour group, in resolved measure order.
 *
 * Source-row order is preserved inside every series, so a gap stays on the row
 * it came from. A measure that is served only on a later row still gets its own
 * series — the earlier positions are gaps, never zeroes — and a wholly absent
 * measure leaves its own series empty without disturbing the others.
 */
function buildMeasureSeries(
  records: Data[],
  measureColumns: string[],
  xCol: string,
  colorCol: string | undefined,
): MeasureSeries[] {
  const series: MeasureSeries[] = []
  for (const measure of measureColumns) {
    if (colorCol === undefined) {
      const { xVals, yVals } = collectSeries(records, xCol, measure)
      series.push({
        name: seriesName(measure, undefined, measureColumns.length),
        x: xVals,
        y: yVals,
      })
      continue
    }
    for (const [color, group] of groupByColor(records, colorCol, xCol, measure)) {
      series.push({
        name: seriesName(measure, color, measureColumns.length),
        x: group.x,
        y: group.y,
      })
    }
  }
  return series
}

function convertToPlotlyData(graph: GraphDataWithConfig): Data[] {
  const config = graph.config ?? {}
  // Served names win over the operator's pre-alias guess: the served list is a
  // union of every emitted key, so a configured name that resolves is the
  // operator's own pick, and an unresolved one falls back to the first served
  // name rather than a column that is not on the rows.
  const xCol = resolveColumnName(config.x, graph.dimensions) ?? graph.dimensions?.[0] ?? 'x'
  const colorCol = resolveColumnName(config.color, graph.dimensions)
  // The same resolution the state predicate reads, so the traces and the
  // classification can never disagree about which columns are the measures.
  const measureColumns = resolveMeasureColumns(graph)
  // One options bag per graph, consumed by every measure/colour series below,
  // so no series can drift from its siblings' presentation.
  const traceType = traceTypeFor(graph.type)
  const traceOptions = traceOptionsFor(graph)

  if (graph.data.length === 0) return []

  // Already Plotly-shaped: the server sent traces, not flat records. There is
  // no flat measure column to resolve here — the traces *are* the series — so
  // this check precedes the column resolution instead of depending on it.
  if (isPlotlyShaped(graph.data) && !colorCol) {
    return graph.data
  }

  if (measureColumns.length === 0) return []

  const series = buildMeasureSeries(graph.data, measureColumns, xCol, colorCol)
  return series.map((slice, index) =>
    makeTrace(traceType, slice.x, slice.y, {
      ...traceOptions,
      name: slice.name,
      domain: traceType === 'pie' ? pieDomainFor(index, series.length) : undefined,
    }),
  )
}

/**
 * Renders one served graph as a native table or a Plotly-backed chart.
 *
 * Memoised on its single `graph` prop. The dashboard passes the graph straight
 * from the aggregated-data query cache, so an unrelated parent render hands back
 * the same immutable object and this component is skipped entirely — the trace
 * conversion never re-runs. A changed graph is a new object, so its view
 * updates.
 *
 * Inside the component the expensive work is memoised on the values it actually
 * reads, as a second guard for the renders that do reach this component: the
 * trace conversion on the whole graph (its only input), the table payload on the
 * graph, and the layout conversion on the served layout.
 */
export const ChartRenderer = memo(function ChartRenderer({ graph }: ChartRendererProps) {
  const isTable = graph.type === 'table'
  const barmode = graph.config?.barmode

  // Table charts render as native HTML tables (no Plotly conversion). The table
  // shows every served column and the effective layout title. When the payload
  // carries no served lists, `columns` stays undefined and the component keeps
  // its own row-zero fallback.
  const tableData = useMemo(
    () => ({ columns: resolveServedColumns(graph), rows: graph.data }),
    [graph],
  )

  // The trace conversion is the expensive step. It is skipped for a table (which
  // never reaches Plotly) and otherwise recomputed only when the graph changes.
  const plotlyData = useMemo(
    () => (isTable ? [] : convertToPlotlyData(graph)),
    [graph, isTable],
  )

  const convertedLayout = useMemo(
    () => convertChartLayoutToPlotly(graph.layout),
    [graph.layout],
  )

  // The bar layout spreads the served axes under the category default and the
  // configured barmode. Memoised so a bar chart does not rebuild it per render.
  const barLayout = useMemo<Partial<Layout>>(
    () => ({
      ...convertedLayout,
      barmode: barmode ?? BarmodeEnum.GROUP,
      xaxis: { type: 'category', ...convertedLayout?.xaxis },
    }),
    [convertedLayout, barmode],
  )

  if (isTable) {
    return <TableChart data={tableData} title={graph.layout?.title} />
  }

  // No rows, or no measure column resolves at all: there is nothing to plot.
  // The state predicate reports the same surface (`NO_ROWS`) for both cases.
  // Rendered with MUI like every neighbouring surface: the application has no
  // Tailwind layer, so a utility-class string would be inert.
  if (plotlyData.length === 0) {
    return (
      <Stack sx={{ alignItems: 'center', justifyContent: 'center', height: 256 }}>
        <Typography color="text.secondary">{NO_ROWS_MESSAGE}</Typography>
      </Stack>
    )
  }

  if (graph.type === 'line') {
    return <LineChart data={plotlyData} layout={convertedLayout} />
  }

  if (graph.type === 'bar') {
    return <PlotlyChart data={plotlyData} layout={barLayout} />
  }

  return <PlotlyChart data={plotlyData} layout={convertedLayout} />
})
