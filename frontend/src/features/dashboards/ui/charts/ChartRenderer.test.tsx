import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import { useState } from 'react'
import type { Data, Layout } from 'plotly.js'

// Spy components capture the props the renderer hands to Plotly, so the
// conversion can be asserted without mounting real Plotly. The spies are
// declared here and returned from the mock factories (hoisted by vitest).
const plotlySpy = vi.hoisted(() => vi.fn())
const lineSpy = vi.hoisted(() => vi.fn())
const tableSpy = vi.hoisted(() => vi.fn())
// Counts each trace the converter builds, so a test can prove an unrelated
// parent render does not re-run the plot conversion. It never asserts React
// internals — only how often the conversion is asked to build a trace.
const conversionSpy = vi.hoisted(() => vi.fn())

interface PlotProps {
  data?: Data[]
  layout?: Partial<Layout>
}

interface TableProps {
  data?: { columns?: string[]; rows?: unknown[] }
  title?: string
}

vi.mock('./PlotlyChart', () => ({
  PlotlyChart: (props: PlotProps) => {
    plotlySpy(props)
    return <div data-testid="plotly" />
  },
}))
vi.mock('./LineChart', () => ({
  LineChart: (props: PlotProps) => {
    lineSpy(props)
    return <div data-testid="line" />
  },
}))
vi.mock('./TableChart', () => ({
  TableChart: (props: TableProps) => {
    tableSpy(props)
    return <div data-testid="table" />
  },
}))

// Partial mock: keep every real conversion helper, but route `makeTrace`
// through the spy first. This is the conversion call the renderer memoises.
vi.mock('./chartConversion', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./chartConversion')>()
  return {
    ...actual,
    makeTrace: (...args: Parameters<typeof actual.makeTrace>) => {
      conversionSpy()
      return actual.makeTrace(...args)
    },
  }
})

import { ChartRenderer } from './ChartRenderer'
import type { GraphDataWithConfig } from '../../../../shared/types/api.types'

/**
 * Builds a graph fixture from the **server wire shape** for `data`: a list of
 * flat records, not Plotly traces. `GraphDataWithConfig.data` is declared as
 * `Data[]` in the peer-owned `api.types.ts`, so the wire shape is bridged here
 * with one documented cast at the fixture boundary. The production conversion
 * itself never casts — it narrows with `isChartRecord`.
 */
function makeGraph(overrides: Partial<GraphDataWithConfig> & { data?: unknown[] }): GraphDataWithConfig {
  const { data = [], ...rest } = overrides
  return {
    graph_id: 'g1',
    type: 'bar',
    name: 'Test',
    returned_rows: 0,
    total_rows: 0,
    rows_truncated: false,
    ...rest,
    data,
  }
}

function lastPlotlyProps(): PlotProps {
  const call = plotlySpy.mock.calls.at(-1)
  return (call?.[0] as PlotProps | undefined) ?? {}
}

function lastLineProps(): PlotProps {
  const call = lineSpy.mock.calls.at(-1)
  return (call?.[0] as PlotProps | undefined) ?? {}
}

function lastTableProps(): TableProps {
  const call = tableSpy.mock.calls.at(-1)
  return (call?.[0] as TableProps | undefined) ?? {}
}

/** The pie-trace members these tests inspect; `Data` is a union, so it is narrowed here. */
interface PieTraceView {
  name?: string
  labels?: Array<string | number>
  values?: number[]
  domain?: { x: [number, number]; y: [number, number] }
}

function pieTraces(): PieTraceView[] {
  return (lastPlotlyProps().data ?? []) as PieTraceView[]
}

/** Every pie series' domain, refusing a series that has none. */
function pieDomains(traces: PieTraceView[]): Array<{ x: [number, number]; y: [number, number] }> {
  return traces.map((trace) => {
    if (trace.domain === undefined) {
      throw new Error(`pie series "${trace.name ?? ''}" has no domain`)
    }
    return trace.domain
  })
}

/** True when two plot-fraction boxes cover a shared area. */
function boxesOverlap(
  a: { x: [number, number]; y: [number, number] },
  b: { x: [number, number]; y: [number, number] },
): boolean {
  const horizontallyShared = a.x[0] < b.x[1] && b.x[0] < a.x[1]
  const verticallyShared = a.y[0] < b.y[1] && b.y[0] < a.y[1]
  return horizontallyShared && verticallyShared
}

function expectOverlapFree(
  domains: Array<{ x: [number, number]; y: [number, number] }>,
): void {
  for (let first = 0; first < domains.length; first += 1) {
    for (let second = first + 1; second < domains.length; second += 1) {
      expect(boxesOverlap(domains[first], domains[second])).toBe(false)
    }
  }
}

describe('ChartRenderer', () => {
  beforeEach(() => {
    plotlySpy.mockClear()
    lineSpy.mockClear()
    tableSpy.mockClear()
    conversionSpy.mockClear()
  })

  it('renders a flat-record single series as one trace', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue: 10 }, { category: 'B', revenue: 20 }],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A', 'B'], y: [10, 20], type: 'bar', orientation: 'v' },
    ])
  })

  it('renders a multi-trace grouped series when a color column is declared', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [
            { category: 'A', year: '2023', revenue: 10 },
            { category: 'A', year: '2024', revenue: 15 },
          ],
          config: { x: 'category', color: 'year', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A'], y: [10], type: 'bar', orientation: 'v', name: '2023' },
      { x: ['A'], y: [15], type: 'bar', orientation: 'v', name: '2024' },
    ])
  })

  it('passes already-Plotly-shaped data through unchanged', async () => {
    const trace: Data = { x: ['A'], y: [1], type: 'bar' }
    render(
      <ChartRenderer graph={makeGraph({ data: [trace], config: { x: 'x', metrics: ['y'] } })} />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([trace])
  })

  it('merges the converted axis into a bar chart instead of replacing it', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue: 1 }],
          config: { x: 'category', metrics: ['revenue'] },
          layout: { xaxis: { title: 'Category', range: [0, 10] } },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().layout).toEqual({
      xaxis: { type: 'category', title: { text: 'Category' }, range: [0, 10] },
      barmode: 'group',
    })
  })

  it('lets a converted axis type win and omits absent members', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue: 1 }],
          config: { x: 'category', metrics: ['revenue'] },
          layout: { xaxis: { type: 'linear' } },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const axis = lastPlotlyProps().layout?.xaxis
    expect(axis?.type).toBe('linear')
    // The omission is pinned by the key set: keeping `title: undefined` /
    // `range: undefined` would leave those keys present and fail here.
    expect(Object.keys(axis ?? {})).toEqual(['type'])
  })

  it('hands LineChart exactly the converted layout with no re-stated defaults', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'line',
          data: [{ x: 'A', y: 1 }],
          config: { x: 'x', metrics: ['y'] },
          layout: {
            title: 'Trend',
            xaxis: { title: 'Period', type: 'category', range: [0, 10] },
          },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('line')).toBeInTheDocument())
    const layout = lastLineProps().layout
    // The declared title wins the spread; a re-stated `title: { text: '' }`
    // written before the spread would be caught by this whole-object compare.
    expect(layout).toEqual({
      title: { text: 'Trend' },
      xaxis: { title: { text: 'Period' }, type: 'category', range: [0, 10] },
    })
    // LineChart supplies its own defaults; re-declaring them here is the
    // mistake VAL-16-006 warns about, so their absence is the tripwire.
    expect(layout).not.toHaveProperty('xAxisLabel')
    expect(layout).not.toHaveProperty('yAxisLabel')
    expect(layout?.title).not.toHaveProperty('xAxisLabel')
  })

  it('drops an unknown axis type rather than forcing it through', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'line',
          data: [{ x: 'A', y: 1 }],
          config: { x: 'x', metrics: ['y'] },
          layout: { xaxis: { type: 'not-a-plotly-axis' } },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('line')).toBeInTheDocument())
    expect(lastLineProps().layout?.xaxis?.type).toBeUndefined()
  })

  // --- R4: per-type trace shape and served-name consumption ---

  it('emits a pie trace with labels/values and no x/y', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'pie',
          data: [
            { category: 'A', revenue_sum: 3 },
            { category: 'B', revenue_sum: 7 },
          ],
          config: { x: 'category', metrics: ['revenue_sum'] },
          metrics: ['revenue_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const traces = lastPlotlyProps().data ?? []
    // Whole-trace compare pins labels[i]/values[i] pairing, not just presence.
    expect(traces).toEqual([
      { labels: ['A', 'B'], values: [3, 7], type: 'pie' },
    ])
    expect(traces[0]).not.toHaveProperty('x')
    expect(traces[0]).not.toHaveProperty('y')
  })

  it('resolves the served metric for a pie so its values are not all zero', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'pie',
          data: [
            { category: 'A', revenue_sum: 4 },
            { category: 'B', revenue_sum: 6 },
          ],
          config: { x: 'category', metrics: ['revenue'] },
          metrics: ['revenue_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const values = (lastPlotlyProps().data?.[0] as { values?: number[] }).values ?? []
    expect(Math.max(...values)).toBeGreaterThan(0)
  })

  it('resolves the served metric for a bar so y is not all zero', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'bar',
          data: [
            { category: 'A', revenue_sum: 5 },
            { category: 'B', revenue_sum: 8 },
          ],
          config: { x: 'category', metrics: ['revenue'] },
          metrics: ['revenue_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const y = (lastPlotlyProps().data?.[0] as { y?: number[] }).y ?? []
    expect(Math.max(...y)).toBeGreaterThan(0)
  })

  it('prefers a configured name that resolves over the first served name', async () => {
    // Precedence pin, passes before and after: guards a future
    // "served position 0 always wins" from discarding operator intent on a
    // multi-measure graph.
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'bar',
          data: [{ category: 'A', revenue: 11 }],
          config: { x: 'category', metrics: ['revenue'] },
          metrics: ['revenue'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A'], y: [11], type: 'bar', orientation: 'v' },
    ])
  })

  it('does not let an empty served list override a configured name', async () => {
    // Precedence pin, passes before and after: an empty served list carries no
    // authority. This decouples R6's empty/absent states from R4.
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'bar',
          data: [{ category: 'A', revenue: 9 }],
          config: { x: 'category', metrics: ['revenue'] },
          metrics: [],
          dimensions: [],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A'], y: [9], type: 'bar', orientation: 'v' },
    ])
  })

  it('renders one line per colour group instead of dropping all but the first', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'line',
          data: [
            { period: 'P1', region: 'North', revenue: 1 },
            { period: 'P1', region: 'South', revenue: 2 },
            { period: 'P1', region: 'East', revenue: 3 },
          ],
          config: { x: 'period', color: 'region', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('line')).toBeInTheDocument())
    const data = lastLineProps().data ?? []
    expect(data).toHaveLength(3)
    expect(data.map((trace) => trace.name)).toEqual(['North', 'South', 'East'])
  })

  // --- B12: declared-type dispatch and per-trace presentation options ---

  it('renders a flat x/y scatter as a marker trace with the exact values', async () => {
    // The first `x` is a genuine `0`: a scalar column literally named `x` is
    // aggregated data, never a trace vector, and the value must survive as the
    // number it is.
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'scatter',
          data: [
            { x: 0, y: 12.5 },
            { x: 3, y: 0 },
          ],
          config: { x: 'x', metrics: ['y'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: [0, 3], y: [12.5, 0], type: 'scatter', mode: 'markers' },
    ])
  })

  it('gives every colour-group scatter the marker mode, not just the first', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'scatter',
          data: [
            { period: 'P1', region: 'North', revenue: 1 },
            { period: 'P2', region: 'North', revenue: 2 },
            { period: 'P1', region: 'South', revenue: 3 },
          ],
          config: { x: 'period', color: 'region', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['P1', 'P2'], y: [1, 2], type: 'scatter', mode: 'markers', name: 'North' },
      { x: ['P1'], y: [3], type: 'scatter', mode: 'markers', name: 'South' },
    ])
  })

  it('keeps a grouped one-point line in lines mode', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'line',
          data: [
            { period: 'P1', region: 'North', revenue: 1 },
            { period: 'P1', region: 'South', revenue: 2 },
          ],
          config: { x: 'period', color: 'region', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('line')).toBeInTheDocument())
    expect(lastLineProps().data).toEqual([
      { x: ['P1'], y: [1], type: 'scatter', mode: 'lines', name: 'North' },
      { x: ['P1'], y: [2], type: 'scatter', mode: 'lines', name: 'South' },
    ])
  })

  it('puts a horizontal grouped bar measure on x and the category on y', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'bar',
          data: [
            { category: 'A', year: '2023', revenue: 10 },
            { category: 'A', year: '2024', revenue: 15 },
          ],
          config: {
            x: 'category',
            color: 'year',
            orientation: 'h',
            metrics: ['revenue'],
          },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: [10], y: ['A'], type: 'bar', orientation: 'h', name: '2023' },
      { x: [15], y: ['A'], type: 'bar', orientation: 'h', name: '2024' },
    ])
  })

  it('converts flat rows whose columns are literally named x and y', async () => {
    // The passthrough check requires array-valued members: a scalar `x` and `y`
    // on a row is aggregated data, so it must be converted, not passed through.
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [
            { x: 'A', y: 1 },
            { x: 'B', y: 2 },
          ],
          config: { x: 'x', metrics: ['y'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A', 'B'], y: [1, 2], type: 'bar', orientation: 'v' },
    ])
  })

  it('preserves the trace count and sorted name set across row order', async () => {
    const rows = [
      { period: 'P1', region: 'North', revenue: 1 },
      { period: 'P1', region: 'South', revenue: 2 },
    ] as unknown as Data[]
    const graph = (data: Data[]) =>
      makeGraph({
        type: 'line',
        data,
        config: { x: 'period', color: 'region', metrics: ['revenue'] },
      })

    render(<ChartRenderer graph={graph(rows)} />)
    await waitFor(() => expect(screen.getAllByTestId('line')).toHaveLength(1))
    const forward = lastLineProps().data ?? []

    render(<ChartRenderer graph={graph([...rows].reverse())} />)
    await waitFor(() => expect(screen.getAllByTestId('line')).toHaveLength(2))
    const reversed = lastLineProps().data ?? []

    expect(forward).toHaveLength(2)
    expect(reversed).toHaveLength(2)
    // Never assert an identical first trace: groupByColor follows first-seen
    // order, so a reversed fixture reverses the trace order.
    expect([...forward.map((t) => t.name)].sort()).toEqual(
      [...reversed.map((t) => t.name)].sort(),
    )
  })

  it('does not throw on empty data and never reaches either chart', () => {
    // Tripwire, passes before and after: ChartRenderer's length guard fires
    // first. It fails if the branch order changes or the [0] returns.
    expect(() =>
      render(
        <ChartRenderer
          graph={makeGraph({ type: 'line', data: [], config: { x: 'x', metrics: ['y'] } })}
        />,
      ),
    ).not.toThrow()
    expect(screen.getByText('No data available for this chart')).toBeInTheDocument()
    expect(lineSpy).not.toHaveBeenCalled()
    expect(plotlySpy).not.toHaveBeenCalled()
  })

  it('hands LineChart exactly data and layout, no re-stated defaults as props', async () => {
    // Props-level VAL-16-006 tripwire: R2's shipped check inspects props.layout
    // and would miss <LineChart xAxisLabel="Category" />, the idiomatic way to
    // write the mistake. The key set pins this call site's prop set: any
    // declared or spread default the renderer adds here grows it and fails.
    // It does NOT cover LineChart re-stating its own defaults internally, which
    // leaves this key set unchanged.
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'line',
          data: [{ period: 'P1', revenue: 1 }],
          config: { x: 'period', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('line')).toBeInTheDocument())
    expect(Object.keys(lastLineProps()).sort()).toEqual(['data', 'layout'])
  })

  // --- R6: an absent measure is a gap, not a zero ---

  it('draws an absent measure as a null point in y, not a zero', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A' }, { category: 'B' }],
          metrics: ['revenue'],
          dimensions: ['category'],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const y = (lastPlotlyProps().data?.[0] as { y?: Array<number | null> }).y ?? []
    expect(y).toEqual([null, null])
    expect(y).not.toContain(0)
  })

  it('renders the chart and suppresses the no-rows message when the measure is absent', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A' }],
          metrics: ['revenue'],
          dimensions: ['category'],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(screen.queryByText('No data available for this chart')).not.toBeInTheDocument()
  })

  it('keeps a present zero as a number, never a gap', async () => {
    // Discriminates D3's key order: the number check must run before any
    // absence test, or a real `0` becomes `null`.
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue: 0 }],
          metrics: ['revenue'],
          dimensions: ['category'],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const y = (lastPlotlyProps().data?.[0] as { y?: Array<number | null> }).y ?? []
    expect(y).toEqual([0])
    expect(y[0]).not.toBeNull()
  })

  it('draws a non-numeric string measure as a gap, not NaN and not zero', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue: 'abc' }],
          metrics: ['revenue'],
          dimensions: ['category'],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const y = (lastPlotlyProps().data?.[0] as { y?: Array<number | null> }).y ?? []
    expect(y).toEqual([null])
    expect(y).not.toContain(NaN)
    expect(y).not.toContain(0)
  })

  it('reads the measure correctly when a record carries an extra null field', async () => {
    // D4 widening: today `isChartRecord` rejects the whole row, so the measure
    // reads as absent and becomes `0`; a `null` field must not poison the row.
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue: 7, note: null }],
          metrics: ['revenue'],
          dimensions: ['category'],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const y = (lastPlotlyProps().data?.[0] as { y?: Array<number | null> }).y ?? []
    expect(y).toEqual([7])
  })

  it('draws a null point in the grouped-colour branch too', async () => {
    // Fails if only `collectSeries` is fixed: `groupByColor` has its own
    // coercion site and its own `y` array.
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [
            { category: 'A', year: '2023' },
            { category: 'A', year: '2024' },
          ],
          config: { x: 'category', color: 'year', metrics: ['revenue'] },
          metrics: ['revenue'],
          dimensions: ['category', 'year'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const data = lastPlotlyProps().data ?? []
    expect(data).toHaveLength(2)
    for (const trace of data) {
      const y = (trace as { y?: Array<number | null> }).y ?? []
      expect(y).toEqual([null])
    }
  })

  // --- B15: plural measure series ---

  it('renders every post-alias served measure as its own named series', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [
            { category: 'A', revenue_sum: 10, cost_sum: 4 },
            { category: 'B', revenue_sum: 5, cost_sum: 6 },
          ],
          config: { x: 'category', metrics: ['revenue'] },
          metrics: ['revenue_sum', 'cost_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A', 'B'], y: [10, 5], type: 'bar', orientation: 'v', name: 'revenue_sum' },
      { x: ['A', 'B'], y: [4, 6], type: 'bar', orientation: 'v', name: 'cost_sum' },
    ])
  })

  it('renders every measure of a scatter as its own marker series', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'scatter',
          data: [{ category: 'A', revenue_sum: 1, cost_sum: 2 }],
          config: { x: 'category', metrics: ['revenue_sum', 'cost_sum'] },
          metrics: ['revenue_sum', 'cost_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A'], y: [1], type: 'scatter', mode: 'markers', name: 'revenue_sum' },
      { x: ['A'], y: [2], type: 'scatter', mode: 'markers', name: 'cost_sum' },
    ])
  })

  it('draws the configured measure first and the remaining served measures after it', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue_sum: 10, cost_sum: 4 }],
          config: { x: 'category', metrics: ['cost_sum'] },
          metrics: ['revenue_sum', 'cost_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data?.map((trace) => trace.name)).toEqual([
      'cost_sum',
      'revenue_sum',
    ])
  })

  it('keeps a measure that appears only on a later row to its own series', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [
            { category: 'A', revenue_sum: 1 },
            { category: 'B', cost_sum: 2 },
          ],
          config: { x: 'category', metrics: ['revenue_sum', 'cost_sum'] },
          metrics: ['revenue_sum', 'cost_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    // The earlier position of each series is a gap, never a zero.
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A', 'B'], y: [1, null], type: 'bar', orientation: 'v', name: 'revenue_sum' },
      { x: ['A', 'B'], y: [null, 2], type: 'bar', orientation: 'v', name: 'cost_sum' },
    ])
  })

  it('renders a repeated served measure once instead of twice', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue_sum: 1, cost_sum: 2 }],
          config: { x: 'category', metrics: ['revenue_sum'] },
          metrics: ['revenue_sum', 'revenue_sum', 'cost_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data?.map((trace) => trace.name)).toEqual([
      'revenue_sum',
      'cost_sum',
    ])
  })

  it('names one series per measure and colour group without collisions', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [
            { category: 'A', year: '2023', revenue_sum: 10, cost_sum: 4 },
            { category: 'A', year: '2024', revenue_sum: 15, cost_sum: 6 },
          ],
          config: {
            x: 'category',
            color: 'year',
            metrics: ['revenue_sum', 'cost_sum'],
          },
          metrics: ['revenue_sum', 'cost_sum'],
          dimensions: ['category', 'year'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A'], y: [10], type: 'bar', orientation: 'v', name: 'revenue_sum: 2023' },
      { x: ['A'], y: [15], type: 'bar', orientation: 'v', name: 'revenue_sum: 2024' },
      { x: ['A'], y: [4], type: 'bar', orientation: 'v', name: 'cost_sum: 2023' },
      { x: ['A'], y: [6], type: 'bar', orientation: 'v', name: 'cost_sum: 2024' },
    ])
  })

  it('uses the configured metrics observed on a legacy payload without metadata', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ category: 'A', revenue: 3 }],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A'], y: [3], type: 'bar', orientation: 'v' },
    ])
  })

  it('falls back to the literal y on a legacy payload when no configured metric is observed', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          data: [{ x: 'A', y: 5 }],
          config: { x: 'x', metrics: ['revenue'] },
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    expect(lastPlotlyProps().data).toEqual([
      { x: ['A'], y: [5], type: 'bar', orientation: 'v' },
    ])
  })

  it('gives each of several pie series an independent, non-overlapping domain', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'pie',
          data: [
            { category: 'A', revenue_sum: 3, cost_sum: 1 },
            { category: 'B', revenue_sum: 7, cost_sum: 2 },
          ],
          config: { x: 'category', metrics: ['revenue_sum', 'cost_sum'] },
          metrics: ['revenue_sum', 'cost_sum'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const traces = pieTraces()
    expect(traces.map((trace) => trace.name)).toEqual(['revenue_sum', 'cost_sum'])
    expect(traces.map((trace) => trace.labels)).toEqual([
      ['A', 'B'],
      ['A', 'B'],
    ])
    expect(traces.map((trace) => trace.values)).toEqual([
      [3, 7],
      [1, 2],
    ])
    for (const domain of pieDomains(traces)) {
      expect(domain.x[0]).toBeGreaterThanOrEqual(0)
      expect(domain.x[1]).toBeLessThanOrEqual(1)
      expect(domain.y[0]).toBeGreaterThanOrEqual(0)
      expect(domain.y[1]).toBeLessThanOrEqual(1)
      expect(domain.x[0]).toBeLessThan(domain.x[1])
      expect(domain.y[0]).toBeLessThan(domain.y[1])
    }
    expectOverlapFree(pieDomains(traces))
  })

  it('keeps three pie series apart so every one stays inspectable', async () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'pie',
          data: [{ category: 'A', one: 1, two: 2, three: 3 }],
          config: { x: 'category', metrics: ['one', 'two', 'three'] },
          metrics: ['one', 'two', 'three'],
          dimensions: ['category'],
        })}
      />,
    )

    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const domains = pieDomains(pieTraces())
    expect(domains).toHaveLength(3)
    expectOverlapFree(domains)
  })

  // --- B17: table served columns and the effective layout title ---

  it('passes the served dimensions-plus-measures union and the layout title to the table', () => {
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'table',
          data: [{ category: 'A', revenue_sum: 1 }],
          dimensions: ['category'],
          metrics: ['revenue_sum', 'cost_sum'],
          layout: { title: 'Sales by Category' },
        })}
      />,
    )

    expect(screen.getByTestId('table')).toBeInTheDocument()
    // Dimensions come first, then every served measure — including one that
    // first appears on a later row and is therefore absent from row zero.
    expect(lastTableProps().data?.columns).toEqual(['category', 'revenue_sum', 'cost_sum'])
    expect(lastTableProps().title).toBe('Sales by Category')
  })

  it('passes no served columns for an older table payload so the row-zero fallback applies', () => {
    render(
      <ChartRenderer graph={makeGraph({ type: 'table', data: [{ category: 'A' }] })} />,
    )

    expect(screen.getByTestId('table')).toBeInTheDocument()
    expect(lastTableProps().data?.columns).toBeUndefined()
    expect(lastTableProps().title).toBeUndefined()
  })

  it('renders a dimension-only table without the chart no-rows surface', () => {
    // A table has no plottable measure: its dimensions alone are a complete
    // table, never the empty-chart message the other types share.
    render(
      <ChartRenderer
        graph={makeGraph({
          type: 'table',
          data: [{ category: 'A' }],
          dimensions: ['category'],
        })}
      />,
    )

    expect(screen.getByTestId('table')).toBeInTheDocument()
    expect(screen.queryByText('No data available for this chart')).not.toBeInTheDocument()
  })

  // --- B19: memoised conversion ---

  it('does not re-run plot conversion when an unrelated parent re-renders', async () => {
    // The dashboard hands each chart the same immutable graph object from its
    // query cache. A parent re-render for any other reason must therefore not
    // pay for the conversion again — proven by the conversion call count, never
    // by asserting React internals.
    const graph = makeGraph({
      data: [{ category: 'A', revenue: 1 }],
      config: { x: 'category', metrics: ['revenue'] },
    })

    render(<ChartRendererParent graph={graph} />)
    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const afterInitial = conversionSpy.mock.calls.length
    expect(afterInitial).toBeGreaterThan(0)

    fireEvent.click(screen.getByRole('button', { name: /parent render/ }))

    expect(conversionSpy).toHaveBeenCalledTimes(afterInitial)
  })

  it('re-runs plot conversion and updates the view when the graph changes', async () => {
    const firstGraph = makeGraph({
      data: [{ category: 'A', revenue: 1 }],
      config: { x: 'category', metrics: ['revenue'] },
    })
    const { rerender } = render(<ChartRenderer graph={firstGraph} />)
    await waitFor(() => expect(screen.getByTestId('plotly')).toBeInTheDocument())
    const afterFirst = conversionSpy.mock.calls.length

    const secondGraph = makeGraph({
      data: [{ category: 'B', revenue: 2 }],
      config: { x: 'category', metrics: ['revenue'] },
    })
    rerender(<ChartRenderer graph={secondGraph} />)

    await waitFor(() => {
      expect(lastPlotlyProps().data).toEqual([
        { x: ['B'], y: [2], type: 'bar', orientation: 'v' },
      ])
    })
    expect(conversionSpy.mock.calls.length).toBeGreaterThan(afterFirst)
  })
  it('renders the no-rows branch with MUI and no Tailwind utility class', () => {
    // An empty row set is the NO_ROWS surface. The application has no Tailwind
    // layer, so a utility-class string would be inert; the branch must use the
    // same MUI components as its neighbours.
    const { container } = render(
      <ChartRenderer
        graph={makeGraph({
          data: [],
          metrics: ['revenue'],
          dimensions: ['category'],
          config: { x: 'category', metrics: ['revenue'] },
        })}
      />,
    )

    const message = screen.getByText('No data available for this chart')
    expect(message).toHaveClass('MuiTypography-root')
    expect(message.parentElement).toHaveClass('MuiStack-root')

    const classNames = Array.from(container.querySelectorAll('[class]')).flatMap(
      (element) => Array.from(element.classList),
    )
    for (const utility of [
      'flex',
      'items-center',
      'justify-center',
      'h-64',
      'text-gray-500',
    ]) {
      expect(classNames).not.toContain(utility)
    }
    expect(container.querySelector('[class*="text-gray-"]')).toBeNull()
  })
})

/**
 * A parent that re-renders on its own state while passing the renderer the same
 * graph reference - the shape a dashboard produces for an unrelated update.
 */
function ChartRendererParent({ graph }: { graph: GraphDataWithConfig }) {
  const [renderCount, setRenderCount] = useState(0)
  return (
    <div>
      <button type="button" onClick={() => setRenderCount((value) => value + 1)}>
        parent render {renderCount}
      </button>
      <ChartRenderer graph={graph} />
    </div>
  )
}
