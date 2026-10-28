import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { Data, Layout } from 'react-plotly.js'
import type { PackageChartDefinition } from '../../../shared/types/api.types'
import type {
  ChartResult,
  CoverageMetadata,
  GroupIdentity,
  TypedRow,
} from '../../../shared/types/managedDashboard.types'
import { brandGroupId, POOLED_OTHERS_GROUP_ID } from '../../../shared/types/managedDashboard.types'

// The renderer's only Plotly boundary is the wrapper; stub it so the card chrome
// (scope/coverage/state) is what this suite asserts, with the trace payload
// captured for the passthrough checks.
const plotProps = vi.hoisted(() => ({
  last: null as { data: Data[]; layout?: Partial<Layout> } | null,
}))

vi.mock('../ui/charts/PlotlyChart', () => ({
  PlotlyChart: ({ data, layout }: { data: Data[]; layout?: Partial<Layout> }) => {
    plotProps.last = { data, layout }
    return <div data-testid="plotly-stub" />
  },
}))

import { ManagedChartCard } from '../ui/managed/ManagedChartCard'

const BRAND_A: GroupIdentity = { kind: 'brand', value: 'A', id: brandGroupId('A'), label: 'A' }
const POOLED: GroupIdentity = { kind: 'others', value: null, id: POOLED_OTHERS_GROUP_ID, label: 'OTHERS' }

function chart(overrides: Partial<PackageChartDefinition> = {}): PackageChartDefinition {
  return {
    id: 'c',
    code: 'X',
    title: 'Chart',
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
    ...overrides,
  }
}

function scope(overrides: Partial<ChartResult['scope']> = {}): ChartResult['scope'] {
  return {
    audience: 'Adults',
    category: null,
    advertisers: [],
    date_start: '2026-01-01',
    date_end: '2026-03-31',
    profile_year: null,
    iso_year: null,
    iso_week_start: null,
    iso_week_end: null,
    current_partial_week: false,
    active_week_threshold: null,
    ...overrides,
  }
}

function result(overrides: Partial<ChartResult> = {}): ChartResult {
  return {
    chart_id: 'c',
    status: 'complete',
    scope: scope(),
    groups: [],
    rows: [],
    comparisons: [],
    annotations: [],
    scatter_points: [],
    scatter_summaries: [],
    true_row_count: 0,
    returned_row_count: 0,
    unavailable_reason: null,
    ...overrides,
  }
}

function row(
  key: Record<string, string | number | null>,
  values: TypedRow['values'],
): TypedRow {
  return { key, values }
}

const coverage: CoverageMetadata = {
  coverage: 'observed_only',
  observed_start: '2026-01-01',
  observed_end: '2026-03-15',
  observed_date_count: 74,
  observed_gaps: true,
}

function renderCard(props: Partial<Parameters<typeof ManagedChartCard>[0]> = {}) {
  return render(
    <ManagedChartCard
      chart={props.chart ?? chart()}
      result={
        props.result ??
        result({
          groups: [BRAND_A],
          rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })],
          true_row_count: 1,
          returned_row_count: 1,
        })
      }
      measureLabel={props.measureLabel ?? 'Rating'}
      audience={props.audience ?? 'Adults'}
      effectivePeriod={props.effectivePeriod ?? '2026-01-01 to 2026-03-31'}
      referenceDate={props.referenceDate ?? '2026-03-20'}
      businessTimezone={props.businessTimezone ?? 'Europe/Podgorica'}
      coverage={props.coverage ?? coverage}
    />,
  )
}

describe('ManagedChartCard', () => {
  it('renders the chart body through the renderer with the literal value', () => {
    renderCard()
    expect(screen.getByTestId('managed-chart-card-c')).toBeInTheDocument()
    expect(screen.getByTestId('plotly-stub')).toBeInTheDocument()
    expect((plotProps.last?.data[0] as unknown as { y: number[] }).y).toEqual([100])
  })

  it('shows the selected measure, audience and effective period', () => {
    renderCard({ measureLabel: 'Rating', audience: 'Adults', effectivePeriod: '2026-01-01 to 2026-03-31' })
    expect(screen.getByText('Measure: Rating')).toBeInTheDocument()
    expect(screen.getByText('Audience: Adults')).toBeInTheDocument()
    expect(screen.getByText('Period: 2026-01-01 to 2026-03-31')).toBeInTheDocument()
  })

  it('shows OBSERVED_ONLY coverage and gaps without a completeness claim', () => {
    renderCard()
    const cov = screen.getByText(/Coverage:/).textContent ?? ''
    expect(cov).toContain('OBSERVED_ONLY')
    expect(cov).toContain('with gaps')
    expect(cov).toContain('74 dates')
    // No fabricated completeness wording.
    expect(cov.toLowerCase()).not.toContain('complete')
  })

  it('shows the server ISO scope and reference date/timezone', () => {
    renderCard({
      result: result({
        chart_id: 'c',
        scope: scope({
          iso_year: 2026,
          iso_week_start: 1,
          iso_week_end: 12,
          current_partial_week: true,
        }),
      }),
    })
    expect(screen.getByText(/ISO scope:/).textContent).toContain('2026 ISO W1–W12')
    expect(screen.getByText(/ISO scope:/).textContent).toContain('current partial week')
    expect(screen.getByText(/Reference:/).textContent).toContain('2026-03-20')
    expect(screen.getByText(/Reference:/).textContent).toContain('Europe/Podgorica')
  })

  it('omits the ISO scope line when the server declares no ISO year', () => {
    renderCard({ result: result({ scope: scope({ iso_year: null }) }) })
    expect(screen.queryByText(/ISO scope:/)).not.toBeInTheDocument()
  })

  it('shows an OUTPUT_LIMIT card with the true row count and no partial data', () => {
    renderCard({
      result: result({
        status: 'output_limit',
        true_row_count: 9000,
        returned_row_count: 0,
        unavailable_reason: 'output_limit',
        scatter_summaries: [],
        annotations: [],
      }),
    })
    const card = screen.getByTestId('managed-chart-card-c')
    expect(card.getAttribute('data-chart-state')).toBe('output_limit')
    expect(screen.getByTestId('managed-chart-card-limit-c').textContent).toContain('9,000')
    // No partial payload is drawn.
    expect(plotProps.last?.data).toHaveLength(0)
    expect(screen.getByText('Output limit')).toBeInTheDocument()
  })

  it('renders an empty card distinctly from an output-limit card', () => {
    renderCard({ result: result({ status: 'empty' }) })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-chart-state')).toBe('empty')
    expect(screen.getByText('No data')).toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-card-limit-c')).not.toBeInTheDocument()
  })

  it('marks an unavailable card without showing a fabricated value', () => {
    renderCard({
      result: result({
        groups: [BRAND_A],
        rows: [
          row({ year: 2024, group: BRAND_A.id }, { value: { value: null, reason: 'zero_denominator' } }),
        ],
      }),
    })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-chart-state')).toBe(
      'zero_denominator',
    )
    expect(plotProps.last?.data).toHaveLength(0)
  })

  it('renders an arbitrary source label as React text, not injected HTML', () => {
    const htmlLabel = '<img src=x onerror=alert(1)>'
    const htmlGroup: GroupIdentity = {
      kind: 'brand',
      value: htmlLabel,
      id: brandGroupId(htmlLabel),
      label: htmlLabel,
    }
    renderCard({
      chart: chart({ id: 'html', kind: 'grouped_bar', code: 'G03' }),
      result: result({
        chart_id: 'html',
        groups: [htmlGroup],
        rows: [row({ year: 2024, group: htmlGroup.id }, { value: { value: 10, reason: null } })],
      }),
    })
    // The label is a plain text node; no image element was created from it.
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
    const trace = plotProps.last?.data[0] as unknown as { name: string }
    expect(trace.name).toBe(htmlLabel)
  })

  it('keeps a pooled others group and a real OTHERS brand card distinct by chart id', () => {
    render(
      <ManagedChartCard
        chart={chart({ id: 'pooled' })}
        result={result({
          chart_id: 'pooled',
          groups: [BRAND_A, POOLED],
          rows: [
            row({ year: 2024, group: BRAND_A.id }, { value: { value: 1, reason: null } }),
            row({ year: 2024, group: POOLED.id }, { value: { value: 2, reason: null } }),
          ],
        })}
      />,
    )
    expect(screen.getByTestId('managed-chart-card-pooled')).toBeInTheDocument()
    expect(plotProps.last?.data).toHaveLength(2)
  })
})
