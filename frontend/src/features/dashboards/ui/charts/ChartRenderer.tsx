import { PlotlyChart } from './PlotlyChart'
import { LineChart } from './LineChart'
import { TableChart } from './TableChart'
import type { GraphDataWithConfig, ChartLayoutConfig } from '../../../../shared/types/api.types'
import { BarmodeEnum } from '../../../../shared/types/enums'
import type { Data, Layout } from 'plotly.js'
import {
  makeTrace,
  readScalar,
  toLabelValue,
  toLayoutAxis,
  toLayoutTemplate,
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
  resolveMeasureColumn,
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

function collectSeries(
  records: Data[],
  xCol: string,
  metricCol: string,
): { xVals: ChartLabel[]; yVals: ChartMeasure[] } {
  const xVals: ChartLabel[] = []
  const yVals: ChartMeasure[] = []
  for (const record of records) {
    xVals.push(toLabelValue(readScalar(record, xCol)))
    yVals.push(toMeasureValue(readScalar(record, metricCol)))
  }
  return { xVals, yVals }
}

function groupByColor(
  records: Data[],
  colorCol: string,
  xCol: string,
  metricCol: string,
): Map<string, { x: ChartLabel[]; y: ChartMeasure[] }> {
  const groups = new Map<string, { x: ChartLabel[]; y: ChartMeasure[] }>()
  for (const record of records) {
    const colorValue = readScalar(record, colorCol)
    const color = colorValue === undefined || colorValue === null ? 'unknown' : String(colorValue)
    const group = groups.get(color) ?? { x: [], y: [] }
    group.x.push(toLabelValue(readScalar(record, xCol)))
    group.y.push(toMeasureValue(readScalar(record, metricCol)))
    groups.set(color, group)
  }
  return groups
}

function convertToPlotlyData(graph: GraphDataWithConfig): Data[] {
  const config = graph.config ?? {}
  // Served names win over the operator's pre-alias guess: the served list is a
  // union of every emitted key, so a configured name that resolves is the
  // operator's own pick, and an unresolved one falls back to the first served
  // name rather than a column that is not on the rows.
  const xCol = resolveColumnName(config.x, graph.dimensions) ?? graph.dimensions?.[0] ?? 'x'
  const colorCol = resolveColumnName(config.color, graph.dimensions)
  // The same resolution the state predicate reads, so the trace and the
  // classification can never disagree about which column is the measure.
  const metricCol = resolveMeasureColumn(graph) ?? 'y'
  // One options bag per graph, consumed by the ungrouped trace and every
  // colour-group trace below, so the two branches cannot drift apart.
  const traceType = traceTypeFor(graph.type)
  const traceOptions = traceOptionsFor(graph)

  if (graph.data.length === 0) return []

  // Already Plotly-shaped: the server sent traces, not flat records.
  if (isPlotlyShaped(graph.data) && !colorCol) {
    return graph.data
  }

  if (colorCol) {
    const groups = groupByColor(graph.data, colorCol, xCol, metricCol)
    return [...groups.entries()].map(([name, series]) =>
      makeTrace(traceType, series.x, series.y, { ...traceOptions, name }),
    )
  }

  const { xVals, yVals } = collectSeries(graph.data, xCol, metricCol)
  return [makeTrace(traceType, xVals, yVals, traceOptions)]
}

/**
 * Converts ChartLayoutConfig to Plotly's Layout format.
 */
function convertChartLayoutToPlotly(
  layout: ChartLayoutConfig | undefined,
): Partial<Layout> | undefined {
  if (!layout) return undefined

  const plotLayout: Partial<Layout> = {}

  if (layout.title !== undefined) {
    plotLayout.title = { text: layout.title }
  }
  if (layout.xaxis) {
    plotLayout.xaxis = toLayoutAxis(layout.xaxis)
  }
  if (layout.yaxis) {
    plotLayout.yaxis = toLayoutAxis(layout.yaxis)
  }
  if (layout.showlegend !== undefined) {
    plotLayout.showlegend = layout.showlegend
  }
  if (layout.height !== undefined) {
    plotLayout.height = layout.height
  }
  if (layout.width !== undefined) {
    plotLayout.width = layout.width
  }
  if (layout.template !== undefined) {
    plotLayout.template = toLayoutTemplate(layout.template)
  }

  return plotLayout
}

export function ChartRenderer({ graph }: ChartRendererProps) {
  // Table charts render as native HTML tables (no Plotly conversion)
  if (graph.type === 'table') {
    return <TableChart data={{ rows: graph.data }} />
  }

  if (graph.data.length === 0) {
    return (
      <div className="flex items-center justify-center h-64 text-gray-500">
        {NO_ROWS_MESSAGE}
      </div>
    )
  }

  if (graph.type === 'line') {
    return (
      <LineChart
        data={convertToPlotlyData(graph)}
        layout={convertChartLayoutToPlotly(graph.layout)}
      />
    )
  }

  const plotlyData = convertToPlotlyData(graph)

  if (graph.type === 'bar') {
    const convertedLayout = convertChartLayoutToPlotly(graph.layout)
    const barLayout: Partial<Layout> = {
      ...convertedLayout,
      barmode: graph.config?.barmode ?? BarmodeEnum.GROUP,
      xaxis: { type: 'category', ...convertedLayout?.xaxis },
    }
    return <PlotlyChart data={plotlyData} layout={barLayout} />
  }

  return <PlotlyChart data={plotlyData} layout={convertChartLayoutToPlotly(graph.layout)} />
}
