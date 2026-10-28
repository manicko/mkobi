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

import { useMemo } from 'react'
import { Box } from '@mui/material'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import { MANAGED_CHART_HEIGHT, convertManagedChart } from './managedChartConversion'
import { PlotlyChart } from './PlotlyChart'

export interface ManagedChartRendererProps {
  /** The declared chart definition supplying the capability metadata. */
  chart: PackageChartDefinition
  /** The accepted result for this chart within the current generation. */
  result: ChartResult
}

/** Render one managed chart result as a typed Plotly figure. */
export function ManagedChartRenderer({ chart, result }: ManagedChartRendererProps) {
  const figure = useMemo(() => convertManagedChart(chart, result), [chart, result])

  return (
    <Box
      data-testid={`managed-chart-${chart.id}`}
      sx={{ width: '100%', height: MANAGED_CHART_HEIGHT }}
    >
      <PlotlyChart data={figure.data} layout={figure.layout} config={figure.config} />
    </Box>
  )
}
