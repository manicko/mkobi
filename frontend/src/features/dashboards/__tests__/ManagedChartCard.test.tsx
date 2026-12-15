import { beforeEach, describe, it, expect, vi } from 'vitest'
import { render, screen, cleanup } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import type { Data, Layout } from 'plotly.js'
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
  /** How many times the card handed the chart boundary a figure. */
  renders: 0,
}))

vi.mock('../ui/charts/PlotlyChart', () => ({
  PlotlyChart: ({ data, layout }: { data: Data[]; layout?: Partial<Layout> }) => {
    plotProps.renders += 1
    plotProps.last = { data, layout }
    return <div data-testid="plotly-stub" />
  },
}))

// The card's only export boundary is the callable command (005) and the hook's
// URL/document ports; both are replaced so this suite proves the action surface,
// never Plotly's renderer or the browser download plumbing.
const commandMocks = vi.hoisted(() => ({
  exportManagedChartPng: vi.fn((input: unknown) => { void input; return Promise.resolve({ ok: false as const, reason: 'busy' as const, chartIds: [] as string[], message: 'busy' }) }),
  releaseArtifactUrl: vi.fn(),
}))

vi.mock('../model/managedDashboardExport', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../model/managedDashboardExport')>()
  return {
    ...actual,
    createManagedExportCommands: () => ({
      exportManagedChartPng: commandMocks.exportManagedChartPng,
      exportManagedDashboardPdf: vi.fn(),
      isBusy: () => false,
      releaseArtifactUrl: commandMocks.releaseArtifactUrl,
    }),
  }
})

import { ManagedChartCard } from '../ui/managed/ManagedChartCard'
import type { ManagedExportCaptureInput } from '../model/managedDashboardExport'
import { describeMeasureCoverage } from '../model/managedMetricCoverage'

/**
 * Every case here renders the real chart card and Plotly body,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1354 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

/** The accepted capture source the host hands a V2 card. */
const CAPTURE = { dashboardId: 'dash-1' } as ManagedExportCaptureInput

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
    weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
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
      v2={props.v2}
      readExportCapture={props.readExportCapture}
      exportCaptureReady={props.exportCaptureReady}
    />,
  )
}

describe('ManagedChartCard', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('keeps the routine-detail toggle inside the title/action row, not a separate full-width row', () => {
    renderCard({ v2: { paletteId: 'D', dimensionMode: 'brand' }, referenceDate: '2026-03-20' })
    const toggle = screen.getByRole('button', { name: 'Scope and observed coverage' })
    const title = screen.getByRole('heading', { level: 3 })
    // The title row is the flex container that holds the title and its actions.
    const titleRow = title.parentElement!
    expect(titleRow).toContainElement(toggle)
    // The toggle shares that row with the PNG action, which is the compact action set.
    const png = screen.queryByRole('button', { name: 'Export chart as PNG' })
    if (png) expect(toggle.parentElement).toBe(png.parentElement)
    // It is NOT its own full-width row under the title: no wrapper whose only child
    // is the icon button and which is justified to the far edge.
    expect(toggle.parentElement).toBe(titleRow.lastElementChild)
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
  })
  it('hides routine scope details behind one compact toggle instead of a repeated text row', async () => {
    const user = userEvent.setup()
    renderCard({ v2: { paletteId: 'D', dimensionMode: 'brand' }, referenceDate: '2026-03-20' })

    // A ready card never shows the openable routine text row; a compact icon
    // toggle reveals the same scope/coverage detail instead.
    expect(screen.queryByText('Scope and observed coverage')).not.toBeInTheDocument()
    const toggle = screen.getByRole('button', { name: 'Scope and observed coverage' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    // The collapsed detail is not in the document, so the card stays compact.
    expect(screen.queryByText(/Query coverage:/)).not.toBeInTheDocument()

    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText(/Query coverage:/)).toBeVisible()
    expect(screen.getByText('Reference: 2026-03-20 (Europe/Podgorica)')).toBeVisible()
  })

  it('keeps the observed-zero note visible without opening the detail while the gap renders silently', () => {
    renderCard({
      v2: { paletteId: 'D', dimensionMode: 'brand' },
      result: result({
        groups: [BRAND_A],
        rows: [row({ year: 2024, group: BRAND_A.id }, { RtgPerSum: { value: 0, reason: null } })],
        metric_coverage: {
          strict: true,
          observed_facts: 4, applicable_facts: 10, measured_facts: 10, missing_dimension_facts: 0,
          ratio_observed_weeks: null, measures: { RtgPerSum: { observed: 4, available: true } }, unavailable_reason: null,
        },
      }),
    })
    // The detail is collapsed, the zero the reader sees is still stated, and the
    // source-blank gap adds no statement of its own.
    expect(screen.getByRole('button', { name: 'Scope and observed coverage' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText(/Query coverage:/)).not.toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-coverage-c')).not.toBeInTheDocument()
    expect(screen.getByTestId('managed-chart-coverage-zero-c')).toBeVisible()
  })

  it('shows a single marked title and makes exact requested and observed windows available in the disclosure', async () => {
    const title = 'Comparable year-to-date chart with a long heading'
    renderCard({
      v2: { paletteId: 'D', dimensionMode: 'brand' },
      chart: chart({ title, kind: 'grouped_bar', period: 'comparable_ytd' }),
      result: result({
        comparable_ytd: {
          cutoff: '2024-02-29',
          windows: [{ year: 2023, start: '2023-01-01', end: '2023-02-28', observed_start: '2023-01-09', observed_end: '2023-02-27' }],
        },
      }),
    })

    expect(screen.getAllByRole('heading', { level: 3, name: title })).toHaveLength(1)
    expect(screen.queryByText('Measure: Rating')).not.toBeInTheDocument()
    // The routine detail is collapsed until the compact toggle is used.
    expect(screen.queryByText('2023 requested 2023-01-01 to 2023-02-28, observed 2023-01-09 to 2023-02-27')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Scope and observed coverage' }))
    const observed = screen.getByText('2023 requested 2023-01-01 to 2023-02-28, observed 2023-01-09 to 2023-02-27')
    expect(observed).toBeVisible()
    expect(screen.getByText('Comparable YTD cutoff: 2024-02-29')).toBeVisible()
    expect(screen.getByText(/Query coverage:/)).toHaveTextContent('with gaps')
  })

  it('expands supplied weekly clipping and complete prior weeks once per bucket across the ISO year boundary', async () => {
    const user = userEvent.setup()
    renderCard({ chart: chart({ kind: 'bar_line', period: 'iso_week_previous_year' }), result: result({ scope: scope({
      date_start: '2025-12-27', date_end: '2026-01-06', current_partial_week: true,
      weekly_periods: [
        { iso_year: 2025, iso_week: 52, week_start: '2025-12-22', week_end: '2025-12-28', effective_start: '2025-12-27', effective_end: '2025-12-28', current_partial_week: true, prior_start: '2024-12-23', prior_end: '2024-12-29', prior_reason: null },
        { iso_year: 2026, iso_week: 2, week_start: '2026-01-05', week_end: '2026-01-11', effective_start: '2026-01-05', effective_end: '2026-01-06', current_partial_week: true, prior_start: '2025-01-06', prior_end: '2025-01-12', prior_reason: null },
      ],
    }) }) })
    await user.click(screen.getByText('Weekly comparison periods (2)'))
    expect(screen.getByText('ISO 2025-W52; Full week: 2025-12-22 to 2025-12-28; Effective current: 2025-12-27 to 2025-12-28; Current partial week: yes; Prior full week: 2024-12-23 to 2024-12-29')).toBeVisible()
    expect(screen.getByText('ISO 2026-W02; Full week: 2026-01-05 to 2026-01-11; Effective current: 2026-01-05 to 2026-01-06; Current partial week: yes; Prior full week: 2025-01-06 to 2025-01-12')).toBeVisible()
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByText(/Coverage:/)).toHaveTextContent('OBSERVED_ONLY')
  })

  it('keeps an impossible prior week53 explicit instead of substituting a week or zero', async () => {
    const user = userEvent.setup()
    renderCard({ chart: chart({ kind: 'bar_line', period: 'iso_week_previous_year' }), result: result({ scope: scope({
      weekly_periods: [{ iso_year: 2026, iso_week: 53, week_start: '2026-12-28', week_end: '2027-01-03', effective_start: '2026-12-30', effective_end: '2027-01-01', current_partial_week: true, prior_start: null, prior_end: null, prior_reason: 'missing_iso_week' }],
    }) }) })
    await user.click(screen.getByText('Weekly comparison periods (1)'))
    expect(screen.getByRole('listitem')).toHaveTextContent('Prior full week: Unavailable: missing ISO week')
    expect(screen.getByRole('listitem')).toHaveTextContent('Effective current: 2026-12-30 to 2027-01-01')
    expect(screen.getByRole('listitem')).not.toHaveTextContent('2025-W52')
  })

  it('shows Sunday server ISO dates and full prior baseline without a partial warning or profile-year scope', () => {
    renderCard({ chart: chart({ kind: 'scatter', period: 'current_iso_ytd' }), effectivePeriod: 'Profile year 1999', referenceDate: '2026-01-18', result: result({ scope: scope({
      iso_year: 2026, iso_week_start: 1, iso_week_end: 3,
      date_start: '2025-12-29', date_end: '2026-01-18', profile_year: null, current_partial_week: false,
      prior_date_start: '2024-12-30', prior_date_end: '2025-01-19', prior_reason: null,
    }) }) })
    expect(screen.getByText('Current ISO period: 2025-12-29 to 2026-01-18')).toBeVisible()
    expect(screen.getByText('Prior ISO period: 2024-12-30 to 2025-01-19')).toBeVisible()
    expect(screen.getByText('ISO scope: 2026 ISO W1–W3 (current partial week: no)')).toBeVisible()
    expect(screen.getByText('Reference: 2026-01-18 (Europe/Podgorica)')).toBeVisible()
    expect(screen.queryByText(/Profile year 1999/)).not.toBeInTheDocument()
  })

  it('shows the supplied G11 partial flag and impossible prior ISO scope independently of current dates', () => {
    renderCard({ chart: chart({ kind: 'scatter', period: 'current_iso_ytd' }), referenceDate: '2026-12-31', result: result({ scope: scope({
      iso_year: 2026, iso_week_start: 1, iso_week_end: 53,
      date_start: '2025-12-29', date_end: '2026-12-31', current_partial_week: true,
      prior_date_start: null, prior_date_end: null, prior_reason: 'missing_iso_week',
    }) }) })
    expect(screen.getByText('Current ISO period: 2025-12-29 to 2026-12-31')).toBeVisible()
    expect(screen.getByText('Prior ISO period: Unavailable: missing ISO week')).toBeVisible()
    expect(screen.getByText(/ISO scope:/)).toHaveTextContent('current partial week: yes')
  })

  it.each(['no_current_data', 'no_prior_data'] as const)('retains valid ISO windows when observations are %s', (reason) => {
    renderCard({ chart: chart({ kind: 'scatter', period: 'current_iso_ytd' }), result: result({
      scope: scope({ iso_year: 2026, iso_week_start: 1, iso_week_end: 3, date_start: '2025-12-29', date_end: '2026-01-18', prior_date_start: '2024-12-30', prior_date_end: '2025-01-19' }),
      groups: [BRAND_A], scatter_points: [{ group: BRAND_A, iso_year: reason === 'no_current_data' ? 2026 : 2025, x: { value: null, reason }, y: { value: null, reason: 'no_defined_aww' }, active_weeks: { value: null, reason } }],
    }) })
    expect(screen.getByText('Prior ISO period: 2024-12-30 to 2025-01-19')).toBeVisible()
    expect(screen.getByText(reason === 'no_current_data' ? 'No current-period data for this chart' : 'No prior-period data for this chart')).toBeVisible()
    expect(screen.queryByText(/Prior ISO period: Unavailable/)).not.toBeInTheDocument()
  })

  it('renders the chart body through the renderer with the literal value', () => {
    renderCard()
    expect(screen.getByTestId('managed-chart-card-c')).toBeInTheDocument()
    expect(screen.getByTestId('plotly-stub')).toBeInTheDocument()
    expect((plotProps.last?.data[0] as unknown as { y: number[] }).y).toEqual([100])
    expect(screen.getAllByRole('heading', { level: 3, name: 'Chart' })).toHaveLength(1)
    expect(plotProps.last?.layout?.title).toEqual({ text: '' })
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

  it('renders no coverage line for an uncomputed payload', () => {
    // An options-only response states `uncomputed`: nothing was counted for it,
    // so the card prints neither a coverage line nor a "0 dates" zero.
    const uncomputed: CoverageMetadata = {
      coverage: 'uncomputed',
      observed_start: null,
      observed_end: null,
      observed_date_count: 0,
      observed_gaps: false,
    }
    renderCard({ coverage: uncomputed })
    expect(screen.queryByText(/Coverage:/)).not.toBeInTheDocument()
    expect(screen.queryByText(/UNCOMPUTED/)).not.toBeInTheDocument()
    expect(screen.queryByText(/0 dates/)).not.toBeInTheDocument()
    expect(screen.queryByText(/no observed dates/)).not.toBeInTheDocument()
    // The rest of the card is untouched by the missing coverage statement.
    expect(screen.getByText('Audience: Adults')).toBeInTheDocument()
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
          date_start: '2025-12-29', date_end: '2026-03-20',
          prior_date_start: '2024-12-30', prior_date_end: '2025-03-23',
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

  it('shows an OUTPUT_LIMIT card with the refusal sentence, the true count and the typed limit', () => {
    renderCard({
      result: result({
        status: 'output_limit',
        true_row_count: 9000,
        returned_row_count: 0,
        output_limit: 2000,
        unavailable_reason: 'output_limit',
        scatter_summaries: [],
        annotations: [],
      }),
    })
    const card = screen.getByTestId('managed-chart-card-c')
    expect(card.getAttribute('data-chart-state')).toBe('output_limit')
    // Both numbers come from the typed payload through the card's own
    // formatter; neither is a literal in the sentence.
    expect(screen.getByTestId('managed-chart-card-limit-c').textContent).toBe(
      'This chart requires 9,000 data points, exceeding the limit of 2,000. Narrow the filters and try again.',
    )
    // No partial payload is drawn.
    expect(plotProps.last?.data).toHaveLength(0)
    expect(screen.getByText('Output limit')).toBeInTheDocument()
  })

  it('omits the data-point count when the refusal payload carries none', () => {
    // A refusal without `true_row_count` states the typed limit and never
    // invents a count for the chart it refused.
    renderCard({
      result: result({
        status: 'output_limit',
        true_row_count: null as unknown as number,
        returned_row_count: 0,
        output_limit: 2000,
        unavailable_reason: 'output_limit',
      }),
    })
    const message = screen.getByTestId('managed-chart-card-limit-c').textContent
    expect(message).toBe(
      'This chart exceeds the limit of 2,000 data points. Narrow the filters and try again.',
    )
    expect(message).not.toContain('requires')
    expect(message).not.toContain('null')
    expect(message).not.toContain('NaN')
  })

  it('renders no coverage statement on an OUTPUT_LIMIT card, even when the object would otherwise speak', () => {
    // The status guard is the only thing that decides this: the object is the
    // one state whose statement exists (an unobserved measure), and a refused
    // chart must show the refusal instead of a coverage statement.
    renderCard({
      result: result({
        status: 'output_limit',
        true_row_count: 2001,
        returned_row_count: 0,
        output_limit: 2000,
        unavailable_reason: 'output_limit',
        metric_coverage: {
          strict: true,
          observed_facts: 0, applicable_facts: 0, measured_facts: 0,
          missing_dimension_facts: 0, ratio_observed_weeks: null,
          measures: { RtgPerSum: { observed: 0, available: false } },
          unavailable_reason: 'no_data',
        },
      }),
    })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('unavailable')
    expect(screen.queryByTestId('managed-chart-coverage-c')).not.toBeInTheDocument()
    expect(screen.queryByText(/No observations/)).not.toBeInTheDocument()
    expect(screen.getByTestId('managed-chart-card-limit-c').textContent).toContain('2,001')
  })

  it('states the refusal exactly once per card, with no body caption or annotation', () => {
    const limited = result({
      status: 'output_limit',
      true_row_count: 9000,
      returned_row_count: 0,
      output_limit: 2000,
      unavailable_reason: 'output_limit',
    })
    // V1 renders an empty figure through the card's own body: the sentence must
    // appear once, at the card's status area, and never as an annotation.
    const capturedLayout = () => plotProps.last?.layout
    plotProps.last = null
    const first = renderCard({ result: limited })
    expect(screen.getAllByText(/This chart requires 9,000 data points/)).toHaveLength(1)
    expect(capturedLayout()?.annotations ?? []).toHaveLength(0)
    first.unmount()
    cleanup()

    // The marked V2 card draws no figure at all; the same single sentence stands
    // at the card's status area, and the renderer body carries none of it.
    renderCard({ result: limited, v2: { paletteId: 'D', dimensionMode: 'brand' } })
    expect(screen.getAllByText(/This chart requires 9,000 data points/)).toHaveLength(1)
    expect(screen.getByTestId('managed-chart-c').textContent ?? '').not.toContain('data points')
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
    expect(plotProps.last?.layout?.xaxis).toMatchObject({ ticktext: ['&lt;img src=x onerror=alert(1)&gt;'] })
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

describe('ManagedChartCard — V2 PNG action presence', { timeout: SUITE_TIMEOUT_MS }, () => {
  const V2 = { paletteId: 'D', dimensionMode: 'brand' } as const
  const readCapture = () => CAPTURE
  const renderV2Card = (props: Partial<Parameters<typeof ManagedChartCard>[0]> = {}) =>
    renderCard({
      ...props,
      v2: V2,
      readExportCapture: props.readExportCapture ?? readCapture,
      exportCaptureReady: props.exportCaptureReady ?? true,
    })

  beforeEach(() => {
    commandMocks.exportManagedChartPng.mockClear()
  })

  it('offers the PNG action for a drawable chart, including a known zero', () => {
    renderV2Card()
    expect(screen.getByRole('button', { name: 'Export chart as PNG' })).toBeInTheDocument()

    cleanup()
    renderV2Card({ result: result({ groups: [BRAND_A], rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 0, reason: null } })] }) })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-chart-state')).toBe('ready')
    expect(screen.getByRole('button', { name: 'Export chart as PNG' })).toBeInTheDocument()
    expect(commandMocks.exportManagedChartPng).not.toHaveBeenCalled()
  })

  it.each([
    ['empty', () => result({ status: 'empty', groups: [], rows: [], true_row_count: 0, returned_row_count: 0 })],
    ['output_limit', () => result({ status: 'output_limit', groups: [], rows: [], true_row_count: 9000, returned_row_count: 0, unavailable_reason: 'output_limit' })],
    ['zero_denominator', () => result({ groups: [BRAND_A], rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: null, reason: 'zero_denominator' } })] })],
  ] as const)('omits the PNG action for a %s result', (state, make) => {
    renderV2Card({ result: make() })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-chart-state')).toBe(state)
    expect(screen.queryByRole('button', { name: 'Export chart as PNG' })).not.toBeInTheDocument()
    expect(commandMocks.exportManagedChartPng).not.toHaveBeenCalled()
  })

  it('omits the action when the host has no capture source yet', () => {
    renderCard({ v2: V2 })
    expect(screen.getByTestId('plotly-stub')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Export chart as PNG' })).not.toBeInTheDocument()
  })

  it('uses the readiness flag for availability and reads the current capture on press', async () => {
    const first = { ...CAPTURE, paletteId: 'first' }
    const second = { ...CAPTURE, paletteId: 'second' }
    let current = first
    const reader = vi.fn(() => current)
    const view = renderV2Card({
      readExportCapture: reader, exportCaptureReady: true, onContentWidth: vi.fn(),
    })
    expect(screen.getByRole('button', { name: 'Export chart as PNG' })).toBeInTheDocument()
    current = second
    view.rerender(
      <ManagedChartCard
        chart={chart()}
        result={result({
          groups: [BRAND_A],
          rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })],
          true_row_count: 1, returned_row_count: 1,
        })}
        measureLabel="Rating" audience="Adults" effectivePeriod="2026-01-01 to 2026-03-31"
        referenceDate="2026-03-20" businessTimezone="Europe/Podgorica" coverage={coverage}
        v2={V2} readExportCapture={reader} exportCaptureReady
      />,
    )
    const callsBefore = commandMocks.exportManagedChartPng.mock.calls.length
    await userEvent.click(screen.getByRole('button', { name: 'Export chart as PNG' }))
    expect(reader).toHaveBeenCalled()
    expect(commandMocks.exportManagedChartPng).toHaveBeenCalledTimes(callsBefore + 1)
    expect(commandMocks.exportManagedChartPng.mock.calls.at(-1)?.[0]).toMatchObject({
      capture: second,
    })
  })

  it('keeps the action hidden while the readiness flag is false even if a reader exists', () => {
    renderV2Card({ readExportCapture: () => CAPTURE, exportCaptureReady: false })
    expect(screen.queryByRole('button', { name: 'Export chart as PNG' })).not.toBeInTheDocument()
  })

  it('issues exactly one command call per click through the shared callable', async () => {
    renderV2Card()
    await userEvent.click(screen.getByRole('button', { name: 'Export chart as PNG' }))
    expect(commandMocks.exportManagedChartPng).toHaveBeenCalledTimes(1)
    expect(commandMocks.exportManagedChartPng.mock.calls[0][0]).toMatchObject({
      chartId: 'c',
      filename: { code: 'X', label: 'Chart' },
    })
    // 005's own refusal is surfaced, not converted into a second attempt.
    expect(await screen.findByText('busy')).toBeInTheDocument()
    expect(commandMocks.exportManagedChartPng).toHaveBeenCalledTimes(1)
  })

  it('shows no export action on a V1/unmanaged card', () => {
    render(
      <ManagedChartCard
        chart={chart()}
        result={result({ groups: [BRAND_A], rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })] })}
      />,
    )
    expect(screen.getByTestId('managed-chart-card-c')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Export chart as PNG' })).not.toBeInTheDocument()
  })
})





describe('ManagedChartCard — metric coverage', { timeout: SUITE_TIMEOUT_MS }, () => {
  const complete = {
    strict: true,
    observed_facts: 4, applicable_facts: 4, measured_facts: 4,
    missing_dimension_facts: 0, ratio_observed_weeks: null,
    measures: { RtgPerSum: { observed: 4, available: true } }, unavailable_reason: null,
  } as const
  const partial = { ...complete, observed_facts: 10, applicable_facts: 10, measured_facts: 10 } as const
  const unavailable = {
    ...complete, observed_facts: 0, applicable_facts: 0, measured_facts: 0,
    measures: { RtgPerSum: { observed: 0, available: false } }, unavailable_reason: 'no_data',
  } as const

  function drawn(value: number, metricCoverage: ChartResult['metric_coverage']) {
    return result({
      metric_coverage: metricCoverage,
      groups: [BRAND_A],
      rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value, reason: null } })],
    })
  }

  /** A drawn zero whose returned row keys its mark by the selected measure id. */
  function drawnMeasureZero(value: number) {
    return result({
      metric_coverage: partial,
      groups: [BRAND_A],
      rows: [row({ year: 2024, group: BRAND_A.id }, { RtgPerSum: { value, reason: null } })],
    })
  }

  it('renders an older response without metric_coverage exactly as before', () => {
    renderCard()
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('absent')
    expect(screen.queryByTestId('managed-chart-coverage-c')).not.toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-coverage-zero-c')).not.toBeInTheDocument()
    // The date-range coverage line is untouched by metric coverage.
    expect(screen.getByText(/Coverage:/).textContent).toContain('OBSERVED_ONLY')
  })

  it('shows no metric-coverage warning affordance for a completely observed chart', () => {
    renderCard({ result: drawn(100, complete) })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('complete')
    expect(screen.queryByTestId('managed-chart-coverage-c')).not.toBeInTheDocument()
    expect(screen.queryByTestId('managed-chart-coverage-zero-c')).not.toBeInTheDocument()
  })

  it('renders no chip and no sentence for a source-blank gap, keeping the payload counts', () => {
    const gap = drawn(100, partial)
    renderCard({ result: gap })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('source_gap')
    // The chip and the sentence live under one condition, and neither renders.
    expect(screen.queryByTestId('managed-chart-coverage-c')).not.toBeInTheDocument()
    expect(screen.queryByText(/Partial:/)).not.toBeInTheDocument()
    expect(screen.queryByText('Partial coverage')).not.toBeInTheDocument()
    // A source-blank gap is not a volume refusal: it states no data-point count
    // and never the refusal sentence.
    const card = screen.getByTestId('managed-chart-card-c')
    expect(card.textContent).not.toContain('data points')
    expect(card.textContent).not.toContain('Narrow the filters')
    expect(screen.queryByTestId('managed-chart-card-limit-c')).not.toBeInTheDocument()
    // The date-range coverage line is a different derivation and is untouched.
    expect(screen.getByText(/Coverage:/).textContent).toContain('OBSERVED_ONLY')
  })

  it('renders exactly the shared formatter text for the one statement a card still shows', () => {
    // The card and the artifact must not diverge. With the warning sentence
    // gone, the only coverage statement left is the never-observed one, and the
    // card renders the formatter's text verbatim rather than re-deriving it.
    const emptyWindow = result({ metric_coverage: unavailable, status: 'empty' })
    renderCard({ result: emptyWindow })
    const expected = describeMeasureCoverage(emptyWindow)?.text
    expect(expected).toBe('No observations: the measure was not observed, which is not zero')
    const texts = Array.from(screen.getByTestId('managed-chart-coverage-c').querySelectorAll('*'))
      .map((node) => node.textContent)
    expect(texts).toContain(expected)
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('unavailable')
  })
  it('omits a transitional coverage object that lacks applicable_facts, exactly like legacy', () => {
    const transitional = {
      strict: true,
      observed_facts: 3, measured_facts: 1, missing_dimension_facts: 0, ratio_observed_weeks: null,
      measures: { RtgPerSum: { observed: 2, available: true } }, unavailable_reason: null,
    } as unknown as ChartResult['metric_coverage']
    renderCard({ result: drawn(0, transitional) })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('absent')
    expect(screen.queryByTestId('managed-chart-coverage-c')).not.toBeInTheDocument()
    // Neither the statement nor the zero note invents a denominator (no NaN).
    expect(screen.queryByTestId('managed-chart-coverage-zero-c')).not.toBeInTheDocument()
    expect(screen.getByTestId('managed-chart-card-c').textContent).not.toContain('NaN')
  })
  it('marks an all-missing chart unobserved and never renders it as a zero', () => {
    renderCard({ result: result({ metric_coverage: unavailable, status: 'empty' }) })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('unavailable')
    const chip = screen.getByTestId('managed-chart-coverage-c')
    expect(chip.textContent).toContain('No observations')
    expect(chip.textContent).toContain('not zero')
    expect(screen.queryByTestId('managed-chart-coverage-zero-c')).not.toBeInTheDocument()
  })

  it('renders the no-data affordance for a covered store with zero facts, never a zero', () => {
    // A covered store's empty window: the object is present (`strict: true`),
    // `observed_facts` is 0 and the measure is NO_DATA. That is the covered
    // no-data state, not the legacy fallback and never a zero.
    const emptyWindow = result({ metric_coverage: unavailable, status: 'empty' })
    renderCard({ result: emptyWindow })
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('unavailable')
    const chip = screen.getByTestId('managed-chart-coverage-c')
    expect(chip.textContent).toContain('No observations')
    expect(chip.textContent).toContain('which is not zero')
    expect(screen.queryByTestId('managed-chart-coverage-zero-c')).not.toBeInTheDocument()
    expect(screen.queryByText(/Observed zero/)).not.toBeInTheDocument()
  })
  it('distinguishes a visible observed zero from an unavailable measure on the same chart', () => {
    renderCard({ result: drawnMeasureZero(0) })
    // A source-blank gap renders no coverage statement, but the zero the reader
    // sees is still stated as a measured zero.
    expect(screen.queryByTestId('managed-chart-coverage-c')).not.toBeInTheDocument()
    expect(screen.getByTestId('managed-chart-card-c').getAttribute('data-metric-coverage')).toBe('source_gap')
    const zero = screen.getByTestId('managed-chart-coverage-zero-c')
    expect(zero.textContent).toBe('Observed zero: RtgPerSum: 0 observed of 10 facts')

    cleanup()
    renderCard({ result: result({ metric_coverage: unavailable, status: 'empty' }) })
    expect(screen.queryByTestId('managed-chart-coverage-zero-c')).not.toBeInTheDocument()
    expect(screen.getByTestId('managed-chart-coverage-c').textContent).toContain('No observations')
  })
})

/**
 * Task 369: the card is the memo boundary that isolates charts from unrelated
 * parent state.
 *
 * A draft filter edit changes the host's state; the host re-renders and asks the
 * layout for cards again. With the card memoised and every prop a stable value,
 * the chart body is not re-rendered — and therefore not re-plotted — until one
 * of the card's own inputs changes.
 */
describe('ManagedChartCard identity (task 369)', { timeout: SUITE_TIMEOUT_MS }, () => {
  const accepted = result({
    groups: [BRAND_A],
    rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })],
    true_row_count: 1,
    returned_row_count: 1,
  })
  const v2 = { paletteId: 'D', dimensionMode: 'brand' } as const
  // Every prop is a value the host owns and keeps: the declaration comes from the
  // activated package, exactly as the real host hands it over.
  const definition = chart()
  const readCapture = () => CAPTURE

  /** A host whose own state changes without changing any card prop. */
  function Host({ value }: { value: ChartResult }) {
    const [tick, setTick] = useState(0)
    return (
      <>
        <button onClick={() => setTick((count) => count + 1)}>{`Unrelated ${tick}`}</button>
        <ManagedChartCard chart={definition} result={value} measureLabel="Rating" audience="Adults"
          effectivePeriod="2026-01-01 to 2026-03-31" referenceDate="2026-03-20"
          businessTimezone="Europe/Podgorica" coverage={coverage} v2={v2}
          readExportCapture={readCapture} exportCaptureReady />
      </>
    )
  }

  it('does not re-render its chart body when an unrelated parent state changes', async () => {
    const user = userEvent.setup()
    plotProps.renders = 0
    render(<Host value={accepted} />)
    // The card settles its own effects (the PNG hook reports availability).
    const settled = plotProps.renders
    expect(settled).toBeGreaterThan(0)

    await user.click(screen.getByRole('button', { name: /^Unrelated/ }))
    await user.click(screen.getByRole('button', { name: /^Unrelated/ }))
    await user.click(screen.getByRole('button', { name: /^Unrelated/ }))

    // Three parent commits, zero additional chart-body renders.
    expect(plotProps.renders).toBe(settled)
  })

  it('re-renders its chart body once when its accepted result changes', () => {
    plotProps.renders = 0
    const { rerender } = render(<Host value={accepted} />)
    const settled = plotProps.renders

    rerender(<Host value={{ ...accepted }} />)
    expect(plotProps.renders).toBe(settled + 1)

    // The new result identity is kept: rendering it again is not a change.
    const afterChange = plotProps.renders
    rerender(<Host value={{ ...accepted }} />)
    expect(plotProps.renders).toBe(afterChange + 1)
  })
})

describe('ManagedChartCard chart cutoff (task 465)', { timeout: SUITE_TIMEOUT_MS }, () => {
  const known = (value: number) => ({ value, reason: null })
  const observed = (end: string) => ({
    coverage: 'observed_only' as const,
    observed_start: '2026-01-01',
    observed_end: end,
  })
  const weekly = chart({ kind: 'bar_line', period: 'iso_week_previous_year' })
  function weeklyResult(end: string = '2026-11-30'): ChartResult {
    return result({
      groups: [BRAND_A],
      rows: [
        row({ iso_year: 2026, iso_week: 1, group: BRAND_A.id }, { value: known(10) }),
        row({ iso_year: 2026, iso_week: 2, group: BRAND_A.id }, { value: known(20) }),
      ],
      observed_range: observed(end),
    })
  }

  it('shows the chart cutoff caption without conflating the query coverage line', () => {
    renderCard({ chart: weekly, result: weeklyResult(), coverage })
    const caption = screen.getByTestId('managed-chart-cutoff-c')
    expect(caption).toBeVisible()
    expect(caption.textContent).toBe('2026 (по 30.11)')
    // The query-level coverage chrome still states its own range, unchanged.
    const coverageLine = screen.getByText(/Coverage:/)
    expect(coverageLine).toHaveTextContent('OBSERVED_ONLY')
    expect(coverageLine).toHaveTextContent('2026-03-15')
    expect(coverageLine).not.toHaveTextContent('30.11')
  })

  it('updates the visible cutoff when the accepted chart result changes after apply', () => {
    const { rerender } = renderCard({ chart: weekly, result: weeklyResult('2026-11-30') })
    expect(screen.getByTestId('managed-chart-cutoff-c').textContent).toBe('2026 (по 30.11)')

    rerender(
      <ManagedChartCard
        chart={weekly}
        result={weeklyResult('2026-06-15')}
        measureLabel="Rating"
        audience="Adults"
        effectivePeriod="2026-01-01 to 2026-03-31"
        referenceDate="2026-03-20"
        businessTimezone="Europe/Podgorica"
        coverage={coverage}
      />,
    )
    expect(screen.getByTestId('managed-chart-cutoff-c').textContent).toBe('2026 (по 15.06)')
  })

  it('passes the year-axis cutoff label through the card figure', () => {
    const annual = chart({ kind: 'stacked_bar', period: 'calendar_year' })
    const annualResult = result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2026, group: BRAND_A.id }, { value: known(100) }),
      ],
      observed_range: observed('2026-11-30'),
    })
    renderCard({ chart: annual, result: annualResult })
    expect((plotProps.last?.layout?.xaxis as { ticktext?: string[] } | undefined)?.ticktext)
      .toEqual(['2026 (по 30.11)'])
  })

  it('shows no cutoff for uncomputed, legacy-absent or empty chart coverage', () => {
    renderCard({ chart: weekly, result: result({ ...weeklyResult(), observed_range: undefined }) })
    expect(screen.queryByTestId('managed-chart-cutoff-c')).not.toBeInTheDocument()
    cleanup()

    renderCard({
      chart: weekly,
      result: {
        ...weeklyResult(),
        observed_range: { coverage: 'uncomputed', observed_start: null, observed_end: null },
      },
    })
    expect(screen.queryByTestId('managed-chart-cutoff-c')).not.toBeInTheDocument()
    cleanup()

    renderCard({ chart: weekly, result: result({ ...weeklyResult(), status: 'empty', rows: [] }) })
    expect(screen.queryByTestId('managed-chart-cutoff-c')).not.toBeInTheDocument()
  })
})
