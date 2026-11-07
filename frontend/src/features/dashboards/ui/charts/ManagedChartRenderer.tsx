/**
 * Render one managed {@link ChartResult} through the shared Plotly wrapper.
 *
 * The component is deliberately thin: it converts the accepted typed result
 * with the capability-driven {@link convertManagedChart} module and hands the
 * resulting typed traces/layout to the existing ESM `PlotlyChart` wrapper. No
 * analytical value is recalculated here and nothing is dispatched on a chart
 * code or local id — the chart definition's declared capabilities drive the
 * conversion.
 */

import { useEffect, useMemo } from 'react'
import { Box } from '@mui/material'
import type { Config, ModeBarDefaultButtons } from 'plotly.js'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import { PLOTLY_CHART_DEFAULT_CONFIG } from '../../../../shared/components/plotlyChartConfig'
import {
  MANAGED_CHART_HEIGHT,
  convertManagedChartPresentation,
  isManagedChartDrawable,
  stateMessage,
  type ManagedChartPresentationState,
} from './managedChartConversion'
import type { ManagedV2FigureInput } from './managedChartPalette'
import { PlotlyChart } from './PlotlyChart'

/**
 * Plotly's built-in "download plot as png" modebar button.
 *
 * A marked V2 chart exports through the shared, metadata-bearing callable
 * command instead, so the built-in button is removed **only** on a V2 plot the
 * card offered for export. V1 and unmanaged plots never receive this override,
 * so their modebar is exactly Plotly's default.
 */
const MANAGED_V2_PNG_MODE_BAR_BUTTON: ModeBarDefaultButtons = 'toImage'

const V2_EXPORT_CONFIG: Readonly<Partial<Config>> = Object.freeze({
  ...PLOTLY_CHART_DEFAULT_CONFIG,
  modeBarButtonsToRemove: [MANAGED_V2_PNG_MODE_BAR_BUTTON],
})

export interface ManagedChartRendererProps {
  /** The declared chart definition supplying the capability metadata. */
  chart: PackageChartDefinition
  /** The accepted result for this chart within the current generation. */
  result: ChartResult
  /** Cards own a wrapping heading; standalone renderers retain the plot title. */
  showTitle?: boolean
  v2?: ManagedV2FigureInput
  /**
   * Whether the host replaced Plotly's PNG button with its own export action.
   * Only a marked V2 plot can set it; a V1/unmanaged renderer ignores it.
   */
  replacePngModeBarButton?: boolean
  /** Optional observer receiving the explicit visible state of this chart. */
  onState?: (state: ManagedChartPresentationState) => void
}

/**
 * The Plotly config this renderer hands the shared wrapper.
 *
 * The converted figure's own config is extended, never mutated: the wrapper's
 * defaults stay intact and only a marked, exportable V2 plot drops Plotly's
 * built-in PNG button.
 */
function plotlyConfig(
  figureConfig: Readonly<Partial<Config>>,
  replacePngModeBarButton: boolean,
): Partial<Config> {
  return replacePngModeBarButton ? { ...V2_EXPORT_CONFIG, ...figureConfig } : figureConfig
}

/**
 * Render one managed chart result through the shared Plotly wrapper.
 *
 * The figure is capability-driven; the explicit presentation state (ready,
 * empty, a reasoned gap, or an OUTPUT_LIMIT refusal) is derived by
 * {@link convertManagedChartPresentation} and surfaced through a text label as
 * well as handed to an optional {@link ManagedChartRendererProps.onState}
 * observer, so a caller can fold the state into the card's own chrome.
 *
 * The built-in PNG button is removed only when the host passes
 * {@link ManagedChartRendererProps.replacePngModeBarButton} — that is, for a
 * drawable marked V2 plot whose card owns the export action. V1 and unmanaged
 * plots keep Plotly's own modebar untouched.
 */
export function ManagedChartRenderer({
  chart, result, onState, showTitle = true, v2, replacePngModeBarButton = false,
}: ManagedChartRendererProps) {
  const presentation = useMemo(
    () => convertManagedChartPresentation(chart, result, v2),
    [chart, result, v2],
  )
  const message = stateMessage(presentation.state)
  const drawable = isManagedChartDrawable(presentation.state)
  const config = plotlyConfig(presentation.figure.config, v2 !== undefined && replacePngModeBarButton && drawable)

  // Report the state to the observer whenever it changes.
  useEffect(() => {
    onState?.(presentation.state)
  }, [onState, presentation.state])

  return (
    <Box
      data-testid={`managed-chart-${chart.id}`}
      data-chart-state={presentation.state.kind}
      sx={{ width: '100%', minWidth: 0 }}
    >
      {message.length > 0 && (
        <Box
          component="p"
          data-testid={`managed-chart-state-${chart.id}`}
          sx={{ m: 0, mb: 1, fontSize: 13, color: 'text.secondary' }}
        >
          {message}
        </Box>
      )}
      {(!v2 || drawable) && <Box data-testid={`managed-chart-plot-${chart.id}`} sx={{ width: '100%', height: presentation.figure.layout.height ?? MANAGED_CHART_HEIGHT }}>
        <PlotlyChart
          data={presentation.figure.data}
          layout={showTitle ? presentation.figure.layout : { ...presentation.figure.layout, title: { text: '' } }}
          config={config}
        />
      </Box>}
      {presentation.notes.length > 0 && (
        <Box component="ul" aria-label={v2 ? 'Chart observation notes' : 'Unavailable chart points'} sx={{ mt: 1, mb: 0, pl: 2, fontSize: 13, color: 'text.secondary', overflowWrap: 'anywhere' }}>
          {presentation.notes.map((note, index) => <li key={index}>{note}</li>)}
        </Box>
      )}
    </Box>
  )
}
