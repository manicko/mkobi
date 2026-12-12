/**
 * The test-only plot-render counter shared by the suites that protect render
 * isolation (tasks 369 and 377).
 *
 * `react-plotly.js` is the only place a plot can happen: its factory re-plots
 * when `data`, `layout` or `config` gains a new identity (or the frame count
 * changes), so a counter installed at that very boundary counts exactly the
 * `Plotly.react` calls the wrapper would forward. Counting under that predicate
 * is what lets a suite assert "no plot" rather than "no render".
 *
 * The state is test-local and exists only while a suite installs the mock
 * below; no production module imports this file and no production build
 * contains it.
 */

import { createElement, useEffect, useRef, type ComponentType } from 'react'

/** One counted plot render: the exact arguments the factory forwarded to Plotly. */
export interface PlotRenderRecord {
  readonly data: unknown
  readonly dataLength: number
  readonly layout: unknown
  readonly config: unknown
  readonly frames: number
}

/** The props the installed factory forwards to Plotly on the latest render. */
interface PlotRenderProps {
  readonly data: unknown
  readonly layout: unknown
  readonly config: unknown
  readonly style: unknown
}

/** The two values a test compares for identity at the wrapper boundary. */
interface PlotRenderBoundary {
  readonly onRelayout?: unknown
  readonly revision?: unknown
}

interface PlotRenderHarness {
  last: PlotRenderBoundary | null
  props: PlotRenderProps | null
  /** Completed plot renders the installed factory would perform. */
  renders: number
  history: PlotRenderRecord[]
}

/**
 * The mutable probe the installed factory writes and every suite reads.
 *
 * Reset through {@link resetPlotRenderCount}; read through
 * {@link readPlotRenderCount} and {@link readPlotRenderHistory}.
 */
export const plotRenderProbe: PlotRenderHarness = {
  last: null,
  props: null,
  renders: 0,
  history: [],
}

/**
 * Reset the plot-render counter (task 369's jsdom observable).
 *
 * The counter is the factory predicate's own answer, not a render count: the
 * mock re-plots exactly when `react-plotly.js` would, so a zero here asserts
 * "no `Plotly.react` call" at the wrapper boundary.
 */
export function resetPlotRenderCount(): void {
  plotRenderProbe.renders = 0
  plotRenderProbe.history.length = 0
}

/** The plot renders the installed factory would have performed since the reset. */
export function readPlotRenderCount(): number {
  return plotRenderProbe.renders
}

/** The arguments each counted plot render received, in order. */
export function readPlotRenderHistory(): readonly PlotRenderRecord[] {
  return plotRenderProbe.history
}

/** The props shape the installed factory (and this stand-in) accepts. */
interface PlotlyFactoryProps {
  data?: unknown
  layout?: Record<string, unknown>
  config?: Record<string, unknown>
  style?: Record<string, string>
  onRelayout?: (event: unknown) => void
  revision?: unknown
  frames?: readonly unknown[]
}

/**
 * Build the `react-plotly.js` mock module a suite installs with `vi.mock`.
 *
 * The stand-in reproduces the installed factory's re-plot predicate: it counts
 * a plot unless `layout`, `data`, `config` and the frame count are all identical
 * (`numPrev === numNext`), and additionally when a previously defined
 * `revision` changed. The factory's JSX-free rendering keeps the module a
 * `.ts` file and hands the DOM only what a suite needs to read the figure.
 */
export function createPlotlyMockModule(): { default: ComponentType<PlotlyFactoryProps> } {
  function MockPlotly({ data, layout, config, style, onRelayout, revision, frames }: PlotlyFactoryProps) {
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
      plotRenderProbe.renders += 1
      plotRenderProbe.history.push({
        data, dataLength: Array.isArray(data) ? data.length : 1, layout, config, frames: numNext,
      })
    })
    plotRenderProbe.props = { data, layout, config, style }
    plotRenderProbe.last = { onRelayout, revision }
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
}
