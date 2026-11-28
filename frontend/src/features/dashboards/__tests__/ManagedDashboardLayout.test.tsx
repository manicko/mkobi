import { describe, it, expect, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import type {
  PackageChartDefinition,
  PackageFilterDefinition,
  PackageLayoutDefinition,
} from '../../../shared/types/api.types'
import type { OptionPage } from '../../../shared/types/managedDashboard.types'
import { ManagedDashboardLayout } from '../ui/managed/ManagedDashboardLayout'
import {
  UNKNOWN_CHART_REFERENCE_MESSAGE,
  captureSelectedLabels,
  resolveLayoutSections,
  resolveSectionCharts,
  sectionGridColumns,
} from '../ui/managed/managedDashboardLayoutState'

/**
 * Every case here renders the real dashboard layout under load,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1999 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

function makeChart(id: string): PackageChartDefinition {
  return {
    id,
    code: id,
    title: `Chart ${id}`,
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
  }
}

const chartA = makeChart('a')
const chartB = makeChart('b')
const chartC = makeChart('c')

const layout: PackageLayoutDefinition = {
  top_filter_ids: [],
  sections: [
    { id: 's1', chart_ids: ['a', 'b'], filter_ids: [] },
    { id: 's2', chart_ids: ['c'], filter_ids: [] },
  ],
  stack_on_narrow_screens: true,
}

const observedRange = { start: null, end: null }

describe('resolveSectionCharts', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('resolves chart ids in declared order and reports unknown ids', () => {
    const resolved = resolveSectionCharts(
      [chartA, chartB],
      { id: 's', chart_ids: ['b', 'a', 'missing'], filter_ids: [] },
    )
    expect(resolved.charts.map((chart) => chart.id)).toEqual(['b', 'a'])
    expect(resolved.unknownChartIds).toEqual(['missing'])
  })
})

describe('resolveLayoutSections', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('resolves every section in declared order', () => {
    const sections = resolveLayoutSections(layout, [chartA, chartB, chartC], [], [])
    expect(sections.map((section) => section.section.id)).toEqual(['s1', 's2'])
    expect(sections[0].charts.map((chart) => chart.id)).toEqual(['a', 'b'])
    expect(sections[1].charts.map((chart) => chart.id)).toEqual(['c'])
  })
})

describe('ManagedDashboardLayout', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('keeps the resolved year beside its heading above the declared chart pair', () => {
    const heading = 'Structure'
    const years = Array.from({ length: 24 }, (_, index) => String(2025 - index))
    render(
      <ManagedDashboardLayout
        entityScopeV2
        layout={{ ...layout, sections: [{ ...layout.sections[0], heading, filter_ids: ['year'] }] }}
        charts={[chartA, chartB]}
        filters={[{ id: 'year', label: 'Year', kind: 'segmented', binding: 'row', field: 'year', scope: 'profile', chart_ids: ['a', 'b'] }]}
        selections={{ year: 2025 }}
        onChange={vi.fn()}
        optionPages={{ year: { control_id: 'year', total_count: years.length, offset: 0, limit: 100, validity: null, values: years.map((year) => ({ value: year, label: year })) } }}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        renderChart={(chart) => <h3>{chart.title}</h3>}
      />,
    )

    const section = within(screen.getByRole('region', { name: heading }))
    const title = section.getByRole('heading', { level: 2, name: heading })
    const year = section.getByRole('group', { name: 'Year' })
    // The year sits in the heading row, immediately after the heading text, and
    // that row places the heading first and the year at the trailing edge.
    const headingRow = title.parentElement!
    expect(headingRow).toContainElement(year)
    expect(headingRow.firstElementChild).toBe(title)
    expect(headingRow.lastElementChild?.querySelector('[aria-label="Year"]')).toBe(year)
    expect(headingRow).toHaveStyle({ justifyContent: 'space-between' })
    expect(year).toHaveStyle({ flexWrap: 'wrap' })
    expect(within(year).getAllByRole('button')).toHaveLength(years.length)
    expect(within(year).getByRole('button', { name: '2025' })).toHaveAttribute('aria-pressed', 'true')
    expect(section.getAllByRole('heading', { level: 3 }).map((card) => card.textContent)).toEqual([chartA.title, chartB.title])
    expect(sectionGridColumns(2, true)).toEqual({ xs: 'minmax(0, 1fr)', md: 'repeat(2, minmax(0, 1fr))' })
  })

  it('keeps a paired chart section at a 50/50 two-column grid without stacking', () => {
    render(
      <ManagedDashboardLayout
        entityScopeV2
        layout={layout}
        charts={[chartA, chartB, chartC]}
        filters={[]}
        selections={{}}
        onChange={vi.fn()}
        optionPages={{}}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        renderChart={(chart) => <div data-testid={`rendered-${chart.id}`}>{chart.title}</div>}
      />,
    )
    // Both pair members live in one grid whose two equal columns are the design's
    // 50/50 split and whose slots may shrink, so no overflow is possible.
    const pair = screen.getByTestId('managed-chart-slot-a').parentElement!
    expect(pair).toContainElement(screen.getByTestId('managed-chart-slot-b'))
    expect(pair).toHaveStyle({ display: 'grid' })
    expect(screen.getByTestId('managed-chart-slot-a')).toHaveStyle({ minWidth: '0px' })
  })

  it('renders sections and calls renderChart for each resolved chart in declared order', () => {
    const renderChart = vi.fn((chart: PackageChartDefinition) => (
      <div data-testid={`rendered-${chart.id}`}>{chart.title}</div>
    ))

    render(
      <ManagedDashboardLayout
        layout={layout}
        charts={[chartA, chartB, chartC]}
        filters={[]}
        selections={{}}
        onChange={vi.fn()}
        optionPages={{}}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        renderChart={renderChart}
      />,
    )

    expect(renderChart).toHaveBeenCalledTimes(3)
    expect(renderChart.mock.calls.map(([chart]) => chart.id)).toEqual(['a', 'b', 'c'])
    expect(screen.getByTestId('managed-section-s1')).toBeInTheDocument()
    expect(screen.getByTestId('managed-section-s2')).toBeInTheDocument()
    expect(screen.getByTestId('rendered-c')).toBeInTheDocument()
  })

  it('renders a one-chart section', () => {
    render(
      <ManagedDashboardLayout
        layout={layout}
        charts={[chartA, chartB, chartC]}
        filters={[]}
        selections={{}}
        onChange={vi.fn()}
        optionPages={{}}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        renderChart={(chart) => <div data-testid={`rendered-${chart.id}`}>{chart.title}</div>}
      />,
    )

    expect(screen.getByTestId('managed-chart-slot-c')).toBeInTheDocument()
  })

  it('shows an explicit error for an unknown chart reference', () => {
    render(
      <ManagedDashboardLayout
        layout={{
          ...layout,
          sections: [{ id: 'bad', chart_ids: ['nope'], filter_ids: [] }],
        }}
        charts={[chartA]}
        filters={[]}
        selections={{}}
        onChange={vi.fn()}
        optionPages={{}}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        renderChart={(chart) => <span>{chart.id}</span>}
      />,
    )

    expect(
      screen.getByText(new RegExp(UNKNOWN_CHART_REFERENCE_MESSAGE)),
    ).toBeInTheDocument()
  })
})

/**
 * Task 183: the pure selection-transition capture. It reports only the labels
 * the currently accepted pages supply for the values being selected, so the
 * view can retain them across the query-key change without caching a page,
 * promoting a row value or inventing selection validity.
 */
const capturedControl: PackageFilterDefinition = {
  id: 'audience',
  label: 'Audience',
  kind: 'select',
  binding: 'row',
  field: 'audience',
  scope: 'global',
  chart_ids: [],
  required: true,
}

const capturedPage: OptionPage = {
  control_id: 'audience',
  total_count: 2,
  offset: 0,
  limit: 100,
  values: [
    { value: 'Adults 18+', label: 'Adults 18+' },
    { value: 'adults-25', label: 'Adults 25+' },
    { value: '2026', label: 'Year 2026' },
  ],
  validity: null,
}

describe('captureSelectedLabels', () => {
  it('reports the accepted page label for a scalar, array and numeric selection', () => {
    expect(captureSelectedLabels([capturedPage], [capturedControl], { audience: 'Adults 18+' }))
      .toEqual({ audience: { 'Adults 18+': 'Adults 18+' } })
    expect(captureSelectedLabels([capturedPage], [capturedControl], { audience: ['adults-25'] }))
      .toEqual({ audience: { 'adults-25': 'Adults 25+' } })
    expect(captureSelectedLabels([capturedPage], [capturedControl], { audience: 2026 }))
      .toEqual({ audience: { '2026': 'Year 2026' } })
  })

  it('skips a null and a structured interval selection and omits an unlabelled control', () => {
    expect(captureSelectedLabels([capturedPage], [capturedControl], {
      audience: null,
      period: { start: '2026-01-01', end: '2026-01-31' },
    })).toEqual({})
  })

  it('omits a value no accepted page names and a control the pages never label', () => {
    expect(captureSelectedLabels([capturedPage], [capturedControl], { audience: 'missing' })).toEqual({})
    expect(captureSelectedLabels([capturedPage], [], {})).toEqual({})
  })

  it('resolves a value from the first page that names it and never promotes a row value', () => {
    const duplicate: OptionPage = { ...capturedPage, values: [{ value: 'adults-25', label: 'Duplicate' }] }
    expect(captureSelectedLabels([capturedPage, duplicate], [capturedControl], { audience: ['adults-25'] }))
      .toEqual({ audience: { 'adults-25': 'Adults 25+' } })
    // `validity.valid` is not a label: the capture carries presentation evidence only.
    const eligible: OptionPage = { ...capturedPage, values: [], validity: { control_id: 'audience', valid: ['promoted'], invalid: [] } }
    expect(captureSelectedLabels([eligible], [capturedControl], { audience: 'promoted' })).toEqual({})
  })
})
