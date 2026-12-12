import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import type { Layout, Config } from 'plotly.js'
import {
  plotRenderProbe,
  readPlotRenderCount,
  readPlotRenderHistory,
  resetPlotRenderCount,
} from '../../../../test/plotRenderCounter'

/**
 * The wrapper's only boundary is react-plotly.js: record exactly which props
 * cross it, so the forwarding contract is asserted at the seam (task 356).
 *
 * The shared test-only counter reproduces the installed factory's re-plot
 * predicate (task 369), and is the same module the shared-surface interaction
 * suite reads (task 377), so both suites assert one counter rather than two
 * slightly different ones.
 */
vi.mock('react-plotly.js', async () => (await import('../../../../test/plotRenderCounter')).createPlotlyMockModule())

// Import AFTER mock
import { PlotlyChart } from './PlotlyChart'

describe('PlotlyChart', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    plotRenderProbe.last = null
    plotRenderProbe.props = null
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
      expect(plotRenderProbe.last?.onRelayout).toBe(onRelayout)
    })
    // The payload shape is Plotly's own; the wrapper hands it over verbatim.
    const event = { 'xaxis.range[0]': 20.3, 'xaxis.range[1]': 26.4 }
    ;(plotRenderProbe.last?.onRelayout as (payload: unknown) => void)(event)
    expect(onRelayout).toHaveBeenCalledTimes(1)
    expect(onRelayout).toHaveBeenCalledWith(event)
  })

  it('passes no onRelayout and never invents a revision when the caller supplies none', async () => {
    render(<PlotlyChart data={mockBarData} />)

    await waitFor(() => {
      expect(screen.getByTestId('plotly-chart')).toBeInTheDocument()
    })
    expect(plotRenderProbe.last?.onRelayout).toBeUndefined()
    expect(plotRenderProbe.last?.revision).toBeUndefined()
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
    const atFirstRender = plotRenderProbe.props!

    rerender(<PlotlyChart data={data} layout={layout} config={config} style={style} />)
    rerender(<PlotlyChart data={data} layout={layout} config={config} style={style} />)

    expect(readPlotRenderCount()).toBe(1)
    // Same input identities, same merged identities: nothing was re-allocated.
    expect(plotRenderProbe.props!.data).toBe(atFirstRender.data)
    expect(plotRenderProbe.props!.layout).toBe(atFirstRender.layout)
    expect(plotRenderProbe.props!.config).toBe(atFirstRender.config)
    expect(plotRenderProbe.props!.style).toBe(atFirstRender.style)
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
    const atFirstRender = plotRenderProbe.props!
    expect(Array.isArray(atFirstRender.data)).toBe(true)
    expect((atFirstRender.data as unknown[]).length).toBe(1)

    rerender(<PlotlyChart data={trace} />)
    // The wrapper memoises the trace list, so the array identity survives the render.
    expect(plotRenderProbe.props!.data).toBe(atFirstRender.data)
    expect(readPlotRenderCount()).toBe(1)
  })
})
