import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { Data, Layout } from 'react-plotly.js'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import { brandGroupId } from '../../../../shared/types/managedDashboard.types'

// The renderer's only boundary is the Plotly wrapper; capture exactly what it
// receives so the conversion (typed traces/layout) stays under test.
const plotProps = vi.hoisted(() => ({
  last: null as { data: Data[]; layout?: Partial<Layout> } | null,
}))

vi.mock('./PlotlyChart', () => ({
  PlotlyChart: ({ data, layout }: { data: Data[]; layout?: Partial<Layout> }) => {
    plotProps.last = { data, layout }
    return <div data-testid="plotly-stub" />
  },
}))

import { ManagedChartRenderer } from './ManagedChartRenderer'

const chart: PackageChartDefinition = {
  id: 'annual-brand-volume',
  code: 'G01',
  title: 'Annual brand volume',
  kind: 'stacked_bar',
  orientation: 'v',
  period: 'calendar_year',
  dimensions: [],
  measure_ids: [],
  denominator: 'none',
  segment_labels: 'absolute',
}

const result: ChartResult = {
  chart_id: 'annual-brand-volume',
  status: 'complete',
  scope: {
    audience: null,
    category: null,
    advertisers: [],
    date_start: null,
    date_end: null,
    profile_year: null,
    iso_year: null,
    iso_week_start: null,
    iso_week_end: null,
    current_partial_week: false,
    active_week_threshold: null,
  },
  groups: [{ kind: 'brand', value: 'A', id: brandGroupId('A'), label: 'A' }],
  rows: [
    { key: { year: 2024, group: brandGroupId('A') }, values: { value: { value: 100, reason: null } } },
  ],
  comparisons: [],
  annotations: [],
  scatter_points: [],
  scatter_summaries: [],
  true_row_count: 1,
  returned_row_count: 1,
  unavailable_reason: null,
}

describe('ManagedChartRenderer', () => {
  it('renders a typed figure for the given chart and result', () => {
    render(<ManagedChartRenderer chart={chart} result={result} />)

    expect(screen.getByTestId('plotly-stub')).toBeInTheDocument()
    expect(screen.getByTestId('managed-chart-annual-brand-volume')).toBeInTheDocument()
    expect(plotProps.last?.data).toHaveLength(1)
    expect((plotProps.last?.data[0] as { y: number[] }).y).toEqual([100])
    expect(plotProps.last?.layout?.barmode).toBe('stack')
  })

  it('dispatches on declared capabilities, never on chart id or code', () => {
    const renamed: PackageChartDefinition = { ...chart, id: 'not-g01', code: 'ZZ' }
    render(<ManagedChartRenderer chart={renamed} result={{ ...result, chart_id: 'not-g01' }} />)
    expect(plotProps.last?.data).toHaveLength(1)
    expect((plotProps.last?.data[0] as { type: string }).type).toBe('bar')
  })
})
