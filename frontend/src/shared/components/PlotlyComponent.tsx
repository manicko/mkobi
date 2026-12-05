// ESM wrapper for react-plotly.js to avoid CJS/ESM interop issues.
// react-plotly.js 4.1.0 is dual ESM/CJS with an explicit `exports` map; a CJS
// consumer (and the dev server's interop for one) can still hand back
// { default: Component }, so the resolved value is unwrapped defensively.
import { type ComponentType, type CSSProperties } from 'react'
import type { Config, Data, Layout } from 'plotly.js'
import PlotlyDefault from 'react-plotly.js'
import { PLOTLY_CHART_DEFAULT_CONFIG } from './plotlyChartConfig'

interface PlotlyChartProps {
  data: Data | Data[]
  layout?: Partial<Layout>
  config?: Partial<Config>
  style?: CSSProperties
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

export function PlotlyChart({
  data,
  layout,
  config,
  style,
}: PlotlyChartProps) {
  if (!PlotComponent) return null

  const chartData = Array.isArray(data) ? data : [data]

  return (
    <PlotComponent
      data={chartData}
      layout={{
        autosize: true,
        margin: { t: 40, r: 20, b: 40, l: 40 },
        ...layout,
      }}
      config={{
        ...PLOTLY_CHART_DEFAULT_CONFIG,
        ...config,
      }}
      style={{ width: '100%', height: '100%', ...style }}
    />
  )
}
