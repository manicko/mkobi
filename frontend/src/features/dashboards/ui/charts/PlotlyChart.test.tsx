import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import type { Layout, Config } from 'plotly.js'

/** One counted plot render: the exact arguments the factory forwarded to Plotly. */
export interface PlotRenderRecord {
  readonly data: unknown
  readonly dataLength: number
  readonly layout: unknown
  readonly config: unknown
  readonly frames: number
}

const plotHarness = vi.hoisted(() => ({
  last: null as { onRelayout?: unknown; revision?: unknown } | null,
  /** The exact props of the most recent render, so a test can compare identities. */
  props: null as { data: unknown; layout: unknown; config: unknown; style: unknown } | null,
  /** Completed plot renders the installed factory would perform. */
  renders: 0,
  history: [] as PlotRenderRecord[],
}))

/**
 * Reset the plot-render counter (task 369's jsdom observable).
 *
 * The counter is the factory predicate's own answer, not a render count: the
 * mock below re-plots exactly when `react-plotly.js` would, so a zero here
 * asserts "no `Plotly.react` call" at the wrapper boundary. It is test-local
 * state and never exists in a production build.
 */
export function resetPlotRenderCount(): void {
  plotHarness.renders = 0
  plotHarness.history.length = 0
}

/** The plot renders the installed factory would have performed since the reset. */
export function readPlotRenderCount(): number {
  return plotHarness.renders
}

/** The arguments each counted plot render received, in order. */
export function readPlotRenderHistory(): readonly PlotRenderRecord[] {
  return plotHarness.history
}

/**
 * The wrapper's only boundary is react-plotly.js: record exactly which props
 * cross it, so the forwarding contract is asserted at the seam (task 356).
 *
 * The mock also reproduces the installed factory's re-plot predicate (task 369):
 * `react-plotly.js` re-plots unless `layout`, `data`, `config` and the frame
 * count are all identical (`numPrev === numNext`), and additionally when a
 * previously defined `revision` changed. Counting only under that predicate is
 * what lets a test assert "no plot" rather than "no render".
 */
vi.mock('react-plotly.js', async () => {
  const { createElement, useEffect, useRef } = await import('react')
  /** The factory stand-in: it reproduces the installed factory's re-plot predicate. */
  function MockPlotly({ data, layout, config, style, onRelayout, revision, frames }: {
    data?: unknown
    layout?: Record<string, unknown>
    config?: Record<string, unknown>
    style?: Record<string, string>
    onRelayout?: (event: unknown) => void
    revision?: unknown
    frames?: readonly unknown[]
  }) {
    const previous = useRef<{
      data: unknown
      layout: unknown
      config: unknown
      frames: number
      revision: unknown
    } | null>(null)
    useEffect(() => {
      const prev = previous.current
      const numPrev = prev?.frames ?? 0
      const numNext = frames?.length ?? 0
      const figureChanged = prev === null || !(prev.layout === layout && prev.data === data &&
        prev.config === config && numPrev === numNext)
      const revisionWasDefined = prev !== null && prev.revision !== undefined
      const revisionChanged = prev !== null && prev.revision !== revision
      previous.current = { data, layout, config, frames: numNext, revision }
      if (!figureChanged && (!revisionWasDefined || !revisionChanged)) return
      plotHarness.renders += 1
      plotHarness.history.push({
        data, dataLength: Array.isArray(data) ? data.length : 1, layout, config, frames: numNext,
      })
    })
    plotHarness.props = { data, layout, config, style }
    plotHarness.last = { onRelayout, revision }
    return createElement(
      'div',
      {
        'data-testid': 'plotly-chart',
        'data-layout': JSON.stringify(layout),
        'data-config': JSON.stringify(config),
        'data-style': JSON.stringify(style),
      },
      createElement('div', { 'data-testid': 'plotly-data' }, JSON.stringify(data)),
    )
  }
  return { default: MockPlotly }
})

// Import AFTER mock
import { PlotlyChart } from './PlotlyChart'

describe('PlotlyChart', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    plotHarness.last = null
    plotHarness.props = null
    resetPlotRenderCount()
  })

  const mockBarData = {
    x: ['A', 'B', 'C'],
    y: [1, 2, 3],
    type: 'bar' as const,
  }

  const mockLineData = {
    x: [1, 2, 3],
    y: [10, 20, 30],
    type: 'scatter' as const,
    mode: 'lines' as const,
  }

  it('renders with single data object', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      expect(screen.getByTestId('plotly-chart')).toBeInTheDocument()
    })
  })

  it('renders with array of data objects', async () => {
    render(<PlotlyChart data={[mockBarData, mockLineData]} />)

    await waitFor(() => {
      expect(screen.getByTestId('plotly-chart')).toBeInTheDocument()
      expect(screen.getByTestId('plotly-data')).toHaveTextContent(JSON.stringify([mockBarData, mockLineData]))
    })
  })

  it('applies default layout with autosize', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const layout = JSON.parse(chart.getAttribute('data-layout') || '{}') as Record<string, unknown>
      expect(layout.autosize).toBe(true)
    })
  })

  it('applies default margin to layout', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const layout = JSON.parse(chart.getAttribute('data-layout') || '{}') as Record<string, unknown>
      expect(layout.margin).toEqual({ t: 40, r: 20, b: 40, l: 40 })
    })
  })

  it('merges custom layout with defaults', async () => {
    render(<PlotlyChart data={mockBarData} layout={{ title: { text: 'Custom Title' } }} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const layout = JSON.parse(chart.getAttribute('data-layout') || '{}') as Record<string, unknown>
      expect((layout.title as Record<string, unknown>).text).toBe('Custom Title')
      expect(layout.autosize).toBe(true)
    })
  })

  it('applies default config with responsive', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const config = JSON.parse(chart.getAttribute('data-config') || '{}') as Record<string, unknown>
      expect(config.responsive).toBe(true)
    })
  })

  it('applies default displayModeBar', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const config = JSON.parse(chart.getAttribute('data-config') || '{}') as Record<string, unknown>
      expect(config.displayModeBar).toBe('hover')
    })
  })

  it('merges custom config with defaults', async () => {
    render(<PlotlyChart data={mockBarData} config={{ displayModeBar: false }} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const config = JSON.parse(chart.getAttribute('data-config') || '{}') as Record<string, unknown>
      expect(config.responsive).toBe(true)
      expect(config.displayModeBar).toBe(false)
    })
  })

  it('applies default style with width and height', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const style = JSON.parse(chart.getAttribute('data-style') || '{}') as Record<string, string>
      expect(style.width).toBe('100%')
      expect(style.height).toBe('100%')
    })
  })

  it('merges custom styles with defaults', async () => {
    render(<PlotlyChart data={mockBarData} style={{ border: '1px solid red' }} />)

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const style = JSON.parse(chart.getAttribute('data-style') || '{}') as Record<string, string>
      expect(style.width).toBe('100%')
      expect(style.height).toBe('100%')
      expect(style.border).toBe('1px solid red')
    })
  })

  it('renders with all props combined', async () => {
    const customLayout = { title: 'Sales Chart', xaxis: { title: 'Months' } } as Partial<Layout> as Layout
    const customConfig = { displayModeBar: true, scrollZoom: true } as Partial<Config> as Config
    const customStyle = { backgroundColor: 'blue' }

    render(
      <PlotlyChart
        data={mockBarData}
        layout={customLayout}
        config={customConfig}
        style={customStyle}
      />
    )

    await waitFor(() => {
      const chart = screen.getByTestId('plotly-chart')
      const layout = JSON.parse(chart.getAttribute('data-layout') || '{}') as Record<string, unknown>
      const config = JSON.parse(chart.getAttribute('data-config') || '{}') as Record<string, unknown>
      const style = JSON.parse(chart.getAttribute('data-style') || '{}') as Record<string, string>

      expect(layout.title).toBe('Sales Chart')
      expect((layout.xaxis as Record<string, unknown>)?.title).toBe('Months')
      expect(layout.autosize).toBe(true)

      expect(config.responsive).toBe(true)
      expect(config.displayModeBar).toBe(true)
      expect(config.scrollZoom).toBe(true)

      expect(style.width).toBe('100%')
      expect(style.height).toBe('100%')
      expect(style.backgroundColor).toBe('blue')
    })
  })

  it('renders with pie chart data', async () => {
    const pieData = {
      values: [30, 20, 50],
      labels: ['A', 'B', 'C'],
      type: 'pie' as const,
    }

    render(<PlotlyChart data={pieData} />)

    await waitFor(() => {
      expect(screen.getByTestId('plotly-chart')).toBeInTheDocument()
    })
  })

  it('renders with table data', async () => {
    const tableData = {
      type: 'table' as const,
      header: { values: ['A', 'B'] },
      cells: { values: [[1, 2], [3, 4]] },
    }

    render(<PlotlyChart data={tableData} />)

    await waitFor(() => {
      expect(screen.getByTestId('plotly-chart')).toBeInTheDocument()
    })
  })

  // Task 356: the wrapper gains ONE optional event prop and forwards it untouched.
  // No `revision` is added: the app-owned figure changes prop identity on every
  // re-derivation, so the wrapper never needs a second refresh channel.
  it('forwards onRelayout to Plotly untouched', async () => {
    const onRelayout = vi.fn()
    render(<PlotlyChart data={mockBarData} onRelayout={onRelayout} />)

    await waitFor(() => {
      expect(plotHarness.last?.onRelayout).toBe(onRelayout)
    })
    // The payload shape is Plotly's own; the wrapper hands it over verbatim.
    const event = { 'xaxis.range[0]': 20.3, 'xaxis.range[1]': 26.4 }
    ;(plotHarness.last?.onRelayout as (payload: unknown) => void)(event)
    expect(onRelayout).toHaveBeenCalledTimes(1)
    expect(onRelayout).toHaveBeenCalledWith(event)
  })

  it('passes no onRelayout and never invents a revision when the caller supplies none', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      expect(screen.getByTestId('plotly-chart')).toBeInTheDocument()
    })
    expect(plotHarness.last?.onRelayout).toBeUndefined()
    expect(plotHarness.last?.revision).toBeUndefined()
  })

  /**
   * Task 369: the wrapper hands Plotly arguments by identity, so a parent
   * re-render that changed nothing must not re-plot.
   *
   * The mock counts exactly what the installed factory would forward to
   * `Plotly.react`; the identity assertions prove WHY it forwards nothing — the
   * merged `layout`, `config`, `data` and `style` are the same objects.
   */
  it('does not re-plot when a parent re-renders with identical argument identities', () => {
    const data = { x: ['A', 'B'], y: [1, 2], type: 'bar' as const }
    const layout = { title: { text: 'Stable' } }
    const config = { displayModeBar: false }
    const style = { border: '1px solid red' }

    const { rerender } = render(<PlotlyChart data={data} layout={layout} config={config} style={style} />)
    expect(readPlotRenderCount()).toBe(1)
    const atFirstRender = plotHarness.props!

    rerender(<PlotlyChart data={data} layout={layout} config={config} style={style} />)
    rerender(<PlotlyChart data={data} layout={layout} config={config} style={style} />)

    expect(readPlotRenderCount()).toBe(1)
    // Same input identities, same merged identities: nothing was re-allocated.
    expect(plotHarness.props!.data).toBe(atFirstRender.data)
    expect(plotHarness.props!.layout).toBe(atFirstRender.layout)
    expect(plotHarness.props!.config).toBe(atFirstRender.config)
    expect(plotHarness.props!.style).toBe(atFirstRender.style)
  })

  it('re-plots exactly once for each changed layout, data or config identity', () => {
    const data = { x: ['A', 'B'], y: [1, 2], type: 'bar' as const }
    const layout = { title: { text: 'Stable' } }
    const config = { displayModeBar: false }
    const { rerender } = render(<PlotlyChart data={data} layout={layout} config={config} />)
    expect(readPlotRenderCount()).toBe(1)

    // A new layout identity is a re-plot — however deep-equal it is.
    resetPlotRenderCount()
    rerender(<PlotlyChart data={data} layout={{ ...layout }} config={config} />)
    expect(readPlotRenderCount()).toBe(1)

    // A new data identity is a re-plot, and the wrapper re-wraps it once.
    resetPlotRenderCount()
    rerender(<PlotlyChart data={{ ...data }} layout={{ ...layout }} config={config} />)
    expect(readPlotRenderCount()).toBe(1)
    expect(readPlotRenderHistory()[0].dataLength).toBe(1)

    // A new config identity is a re-plot.
    resetPlotRenderCount()
    rerender(<PlotlyChart data={{ ...data }} layout={{ ...layout }} config={{ ...config }} />)
    expect(readPlotRenderCount()).toBe(1)
  })

  it('does not re-plot for a style-only change, which the factory does not compare', () => {
    const data = { x: ['A'], y: [1], type: 'bar' as const }
    const { rerender } = render(<PlotlyChart data={data} style={{ border: '1px solid red' }} />)
    expect(readPlotRenderCount()).toBe(1)

    resetPlotRenderCount()
    rerender(<PlotlyChart data={data} style={{ border: '1px solid blue' }} />)

    // The style crossed the boundary (the DOM carries it) without a plot.
    expect(readPlotRenderCount()).toBe(0)
    const style = JSON.parse(screen.getByTestId('plotly-chart').getAttribute('data-style') ?? '{}') as Record<string, string>
    expect(style.border).toBe('1px solid blue')
  })

  it('re-wraps a single trace only when the data identity changed', () => {
    const trace = { x: ['A'], y: [1], type: 'bar' as const }
    const { rerender } = render(<PlotlyChart data={trace} />)
    const atFirstRender = plotHarness.props!
    expect(Array.isArray(atFirstRender.data)).toBe(true)
    expect((atFirstRender.data as unknown[]).length).toBe(1)

    rerender(<PlotlyChart data={trace} />)
    // The wrapper memoises the trace list, so the array identity survives the render.
    expect(plotHarness.props!.data).toBe(atFirstRender.data)
    expect(readPlotRenderCount()).toBe(1)
  })
})

