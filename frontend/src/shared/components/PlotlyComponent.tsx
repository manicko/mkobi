// ESM wrapper for react-plotly.js to avoid CJS/ESM interop issues.
// react-plotly.js 4.1.0 is dual ESM/CJS with an explicit `exports` map; a CJS
// consumer (and the dev server's interop for one) can still hand back
// { default: Component }, so the resolved value is unwrapped defensively.
import { useMemo, type ComponentType, type CSSProperties } from 'react'
import type { Config, Data, Layout, PlotRelayoutEvent } from 'plotly.js'
import PlotlyDefault from 'react-plotly.js'
import { PLOTLY_CHART_DEFAULT_CONFIG } from './plotlyChartConfig'

interface PlotlyChartProps {
  data: Data | Data[]
  layout?: Partial<Layout>
  config?: Partial<Config>
  style?: CSSProperties
  /**
   * Forwarded untouched to the graph's `plotly_relayout` handler.
   *
   * The wrapper adds no behaviour of its own: it neither parses the payload nor
   * refreshes the plot. A caller that owns a range keeps it in its own figure
   * input, which changes prop identity and so re-renders through Plotly.react —
   * no `revision` channel is needed (task 356).
   */
  onRelayout?: (event: PlotRelayoutEvent) => void
}

// Resolve the actual Plotly component.
// CJS interop hands back { default: Component }; an ESM build returns the
// component function directly. Resolve whichever shape this bundle produced.
const raw: unknown = PlotlyDefault
const PlotComponent: ComponentType<PlotlyChartProps> | null =
  typeof raw === "object" && raw !== null
    ? ((raw as { default?: unknown }).default as ComponentType<PlotlyChartProps>) ??
      (raw as ComponentType<PlotlyChartProps>)
    : typeof raw === "function"
      ? (raw as ComponentType<PlotlyChartProps>)
      : null

/**
 * The window channel the dev-build plot-render probe publishes (task 369).
 *
 * A measurement channel for this task's trace only. It is installed on the
 * development build and is absent from the production bundle, from the test
 * environment and from every log: the probe counts completed `Plotly.react`
 * calls so an interaction can be traced as a number of plot renders rather
 * than as a stopwatch.
 */
const PLOTLY_REACT_PROBE_KEY = '__mkobiPlotlyReactProbe'

/** The dev-build probe a trace reads: a count and the reset that starts a sample. */
interface PlotlyReactProbe {
  /** Completed `Plotly.react` calls since the last reset. */
  readonly count: number
  /** Start a new sample at zero. */
  reset(): void
}

/** The Plotly object `react-plotly.js` itself was built with. */
interface PlotlyReactHost {
  react: (...args: unknown[]) => unknown
}

/**
 * Patch the plotly object's `react` so completed calls are counted.
 *
 * `react-plotly.js` looks `Plotly.react` up on this very object at call time
 * (`react-plotly.js/dist/chunk-WUFMRSJ6.mjs` → `Plotly.react(el, {...})`), so a
 * patch on the shared instance observes the real call and its settlement. A
 * rejected call is not a completed plot and is not counted.
 */
function installPlotlyReactProbe(plotly: PlotlyReactHost): void {
  const original = plotly.react
  let completed = 0
  plotly.react = (...args: unknown[]) => {
    const result = original.apply(plotly, args)
    if (result && typeof (result as PromiseLike<unknown>).then === 'function') {
      void Promise.resolve(result).then(() => { completed += 1 }, () => undefined)
    } else {
      completed += 1
    }
    return result
  }
  const probe: PlotlyReactProbe = {
    get count() { return completed },
    reset() { completed = 0 },
  }
  ;(window as unknown as Record<string, unknown>)[PLOTLY_REACT_PROBE_KEY] = probe
}

// Development build only: the production bundle carries neither the probe nor
// the import that installs it, and the test environment never loads Plotly
// itself (its suites replace this boundary).
if (import.meta.env.DEV && import.meta.env.MODE !== 'test') {
  // @ts-expect-error -- plotly.js ships no type declarations for its dist bundle.
  void import('plotly.js/dist/plotly')
    .then((module: { default: PlotlyReactHost }) => { installPlotlyReactProbe(module.default) })
    .catch(() => undefined)
}

export function PlotlyChart({
  data,
  layout,
  config,
  style,
  onRelayout,
}: PlotlyChartProps) {
  // Every argument `react-plotly.js` compares by identity is assembled once per
  // input identity, never once per render (task 369): its formula re-plots when
  // `layout`, `data` or `config` is a new object, so a parent re-render that
  // changes nothing may not hand it a fresh literal.
  const chartData = useMemo(() => (Array.isArray(data) ? data : [data]), [data])
  const mergedLayout = useMemo(
    () => ({ autosize: true, margin: { t: 40, r: 20, b: 40, l: 40 }, ...layout }),
    [layout],
  )
  const mergedConfig = useMemo(() => ({ ...PLOTLY_CHART_DEFAULT_CONFIG, ...config }), [config])
  const mergedStyle = useMemo<CSSProperties>(
    () => ({ width: '100%', height: '100%', ...style }),
    [style],
  )
  if (!PlotComponent) return null

  return (
    <PlotComponent
      data={chartData}
      layout={mergedLayout}
      config={mergedConfig}
      style={mergedStyle}
      onRelayout={onRelayout}
    />
  )
}
