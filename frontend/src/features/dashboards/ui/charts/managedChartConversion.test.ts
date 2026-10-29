import { describe, it, expect } from 'vitest'
import type {
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type {
  ChartResult,
  GroupIdentity,
  TypedRow,
} from '../../../../shared/types/managedDashboard.types'
import { brandGroupId, POOLED_OTHERS_GROUP_ID } from '../../../../shared/types/managedDashboard.types'
import {
  COMPARISON_LINE_COLOR,
  GROUP_COLOR_PALETTE,
  buildGroupColorMap,
  convertManagedChart,
  convertManagedChartPresentation,
  formatPercent,
  toPercent,
} from './managedChartConversion'

const BRAND_A: GroupIdentity = { kind: 'brand', value: 'A', id: brandGroupId('A'), label: 'A' }
const BRAND_B: GroupIdentity = { kind: 'brand', value: 'B', id: brandGroupId('B'), label: 'B' }
const BRAND_OTHERS: GroupIdentity = { kind: 'brand', value: 'OTHERS', id: brandGroupId('OTHERS'), label: 'OTHERS' }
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

function result(overrides: Partial<ChartResult> = {}): ChartResult {
  return {
    chart_id: 'c',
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
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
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

describe('group colors', () => {
  it('keys colors on group id, never on label', () => {
    const colors = buildGroupColorMap([
      BRAND_OTHERS.id,
      POOLED.id,
      BRAND_A.id,
    ])
    // A real brand literally named OTHERS stays distinct from pooled others.
    expect(colors.get(BRAND_OTHERS.id)).not.toBe(colors.get(POOLED.id))
    expect(colors.get(BRAND_A.id)).not.toBe(colors.get(POOLED.id))
  })

  it('is deterministic regardless of input order', () => {
    const a = buildGroupColorMap([BRAND_B.id, BRAND_A.id])
    const b = buildGroupColorMap([BRAND_A.id, BRAND_B.id])
    expect(a.get(BRAND_A.id)).toBe(b.get(BRAND_A.id))
    expect(a.get(BRAND_B.id)).toBe(b.get(BRAND_B.id))
  })

  it('assigns a distinct palette color to each identity', () => {
    const ids = GROUP_COLOR_PALETTE.map((_, index) => `brand:g${index}`)
    const colors = buildGroupColorMap(ids)
    expect(new Set(colors.values()).size).toBe(ids.length)
  })
})

describe('percent helpers', () => {
  it('converts a share fraction to percent for display only', () => {
    expect(toPercent(2 / 7)).toBeCloseTo(28.571, 3)
    expect(formatPercent(0.5)).toBe('50.0%')
  })
})

describe('annual absolute stacks (G01)', () => {
  it('anchors reversed server totals to category positions without changing literal year labels or values', () => {
    const figure = convertManagedChart(chart({ show_totals: true }), result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2025, group: BRAND_A.id }, { value: { value: 12, reason: null } }),
        row({ year: 2026, group: BRAND_A.id }, { value: { value: 34, reason: null } }),
      ],
      annotations: [
        { key: 'stack:year:2026', kind: 'stack_total', dimensions: { year: 2026 }, value: { value: 901, reason: null } },
        { key: 'stack:year:2025', kind: 'stack_total', dimensions: { year: 2025 }, value: { value: 802, reason: null } },
        { key: 'stack:year:2024', kind: 'stack_total', dimensions: { year: 2024 }, value: { value: 777, reason: null } },
      ],
    }))

    expect(figure.data[0]).toMatchObject({ x: ['2025', '2026'], y: [12, 34] })
    expect(figure.layout.xaxis).toMatchObject({ type: 'category', categoryorder: 'array', categoryarray: ['2025', '2026'] })
    expect(figure.layout.annotations).toHaveLength(2)
    expect(figure.layout.annotations).toMatchObject([{ x: 1, y: 901, text: '901' }, { x: 0, y: 802, text: '802' }])
  })

  it.each([
    [560.7500000000025, '560.75'],
    [1.23456789e-12, '1.23457e-12'],
    [1.23456789e25, '1.23457e+25'],
    [0, '0'],
  ])('bounds visible absolute labels for %s while preserving raw marks and hover precision', (value, label) => {
    const figure = convertManagedChart(chart({ show_totals: true }), result({
      groups: [BRAND_A],
      rows: [row({ year: 2025, group: BRAND_A.id }, { value: { value, reason: null } })],
      annotations: [{ key: 'stack:year:2025', kind: 'stack_total', dimensions: { year: 2025 }, value: { value, reason: null } }],
    }))

    expect(figure.data[0]).toMatchObject({ y: [value], text: [label], customdata: [String(value)] })
    expect(figure.layout.annotations).toMatchObject([{ x: 0, y: value, text: label, hovertext: String(value) }])
  })

  it('labels segments and positions only supplied totals, preserving zero and unavailable totals', () => {
    const fixture = result({
      groups: [BRAND_A, BRAND_B],
      rows: [
        row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } }),
        row({ year: 2024, group: BRAND_B.id }, { value: { value: 200, reason: null } }),
        row({ year: 2025, group: BRAND_A.id }, { value: { value: 0, reason: null } }),
        row({ year: 2026, group: BRAND_A.id }, { value: { value: 5, reason: null } }),
      ],
      annotations: [
        { key: 'stack:year:2024', kind: 'stack_total', dimensions: { year: 2024 }, value: { value: 777, reason: null } },
        { key: 'stack:year:2025', kind: 'stack_total', dimensions: { year: 2025 }, value: { value: 0, reason: null } },
        { key: 'stack:year:2026', kind: 'stack_total', dimensions: { year: 2026 }, value: { value: null, reason: 'no_data' } },
        { key: 'stack:year:2024', kind: 'duration_average', dimensions: { group: BRAND_A.id }, value: { value: 99, reason: null } },
      ],
    })
    const figure = convertManagedChart(chart({ show_totals: true }), fixture)
    expect(figure.data[0]).toMatchObject({ text: ['100', '0', '5'], textposition: 'inside' })
    expect(figure.layout.annotations).toMatchObject([
      { x: 0, y: 777, yref: 'y', text: '777' },
      { x: 1, y: 0, yref: 'y', text: '0' },
      { x: 2, yref: 'paper', text: 'Total unavailable: no data observed' },
    ])
    expect(convertManagedChart(chart({ show_totals: false }), fixture).layout.annotations).toBeUndefined()
  })

  it('emits one stacked bar trace per group over the returned years with server values', () => {
    const figure = convertManagedChart(
      chart({ kind: 'stacked_bar', denominator: 'none' }),
      result({
        groups: [BRAND_A, BRAND_B],
        rows: [
          row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } }),
          row({ year: 2024, group: BRAND_B.id }, { value: { value: 200, reason: null } }),
          row({ year: 2025, group: BRAND_A.id }, { value: { value: 50, reason: null } }),
        ],
      }),
    )
    expect(figure.layout.barmode).toBe('stack')
    expect(figure.data).toHaveLength(2)
    const a = figure.data[0] as { name: string; x: unknown[]; y: unknown[] }
    expect(a.name).toBe('A')
    expect(a.x).toEqual(['2024', '2025'])
    // A present 0 stays a real 0; absence is not fabricated here.
    expect(a.y).toEqual([100, 50])
  })

  it('renders a nullable value as a gap, never a zero', () => {
    const figure = convertManagedChart(
      chart({ kind: 'stacked_bar', denominator: 'none' }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ year: 2024, group: BRAND_A.id }, { value: { value: null, reason: 'no_data' } }),
          row({ year: 2025, group: BRAND_A.id }, { value: { value: 0, reason: null } }),
        ],
      }),
    )
    const a = figure.data[0] as { y: unknown[]; customdata: string[] }
    expect(a.y).toEqual([null, 0])
    expect(a.customdata[0]).toBe('no_data')
  })
})

describe('annual share bars (G02)', () => {
  it('scales returned share fractions to a percent axis without re-normalizing', () => {
    const figure = convertManagedChart(
      chart({ kind: 'share_bar', denominator: 'eligible_year' }),
      result({
        groups: [BRAND_A, BRAND_B],
        rows: [
          row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null }, share: { value: 2 / 7, reason: null } }),
          row({ year: 2024, group: BRAND_B.id }, { value: { value: 200, reason: null }, share: { value: 4 / 7, reason: null } }),
          row({ year: 2024, group: POOLED.id }, { value: { value: 50, reason: null }, share: { value: 1 / 7, reason: null } }),
        ],
      }),
    )
    expect((figure.layout.yaxis as { ticksuffix?: string }).ticksuffix).toBe('%')
    const a = figure.data[0] as { y: number[] }
    expect(a.y[0]).toBeCloseTo(28.571, 3)
  })
})

describe('annual grouped bars (G03)', () => {
  it('compares literal brand values with one trace per returned year over the same brand axis', () => {
    const figure = convertManagedChart(
      chart({ kind: 'grouped_bar' }),
      result({
        groups: [BRAND_A, BRAND_B],
        rows: [
          row({ year: 2035, group: BRAND_B.id }, { value: { value: 230, reason: null } }),
          row({ year: 2032, group: BRAND_A.id }, { value: { value: 100, reason: null } }),
          row({ year: 2035, group: BRAND_A.id }, { value: { value: 150, reason: null } }),
          row({ year: 2032, group: BRAND_B.id }, { value: { value: 210, reason: null } }),
        ],
      }),
    )
    expect(figure.layout.barmode).toBe('group')
    expect(figure.data).toHaveLength(2)
    expect(figure.data[0]).toMatchObject({ name: '2035', x: ['brand:A', 'brand:B'], y: [150, 230], customdata: ['150', '230'] })
    expect(figure.data[1]).toMatchObject({ name: '2032', x: ['brand:A', 'brand:B'], y: [100, 210], customdata: ['100', '210'] })
    expect(figure.layout.xaxis).toMatchObject({ categoryarray: ['brand:A', 'brand:B'], tickvals: ['brand:A', 'brand:B'], ticktext: ['A', 'B'] })
    // The value axis abbreviates for display only.
    expect((figure.layout.yaxis as { tickformat?: string }).tickformat).toBe('~s')
  })

  it('keeps zero and unavailable or absent brand values distinct across dynamic years', () => {
    const figure = convertManagedChart(chart({ kind: 'grouped_bar' }), result({
      groups: [BRAND_B, BRAND_A],
      rows: [
        row({ year: 2022, group: BRAND_A.id }, { value: { value: 0, reason: null } }),
        row({ year: 2024, group: BRAND_B.id }, { value: { value: null, reason: 'no_prior_data' } }),
        row({ year: 2027, group: BRAND_B.id }, { value: { value: 17.125, reason: null } }),
      ],
    }))
    expect(figure.data).toMatchObject([
      { name: '2022', x: ['brand:B', 'brand:A'], y: [null, 0], customdata: ['', '0'] },
      { name: '2024', x: ['brand:B', 'brand:A'], y: [null, null], customdata: ['no_prior_data', ''] },
      { name: '2027', x: ['brand:B', 'brand:A'], y: [17.125, null], customdata: ['17.125', ''] },
    ])
  })
})

describe('scatter summary geometry and year key', () => {
  it('separates literal server means above the plot and exposes open and filled year markers', () => {
    const figure = convertManagedChart(chart({ kind: 'scatter', period: 'current_iso_ytd' }), result({
      scope: { ...result().scope, iso_year: 2037, prior_date_start: '2035-12-31', prior_date_end: '2036-01-13' },
      groups: [BRAND_A],
      scatter_points: [
        { group: BRAND_A, iso_year: 2037, x: { value: 0, reason: null }, y: { value: 20, reason: null }, active_weeks: { value: 0, reason: null } },
        { group: BRAND_A, iso_year: 2036, x: { value: 3, reason: null }, y: { value: 10, reason: null }, active_weeks: { value: 3, reason: null } },
      ],
      scatter_summaries: [
        { iso_year: 2036, mean_aww: { value: null, reason: 'no_defined_aww' }, mean_active_weeks: { value: 0, reason: null } },
        { iso_year: 2037, mean_aww: { value: 1119.25, reason: null }, mean_active_weeks: { value: 7.5, reason: null } },
      ],
    }))
    expect(figure.data).toMatchObject([
      { name: '2036', showlegend: true, x: [3], y: [10], marker: { symbol: 'circle-open' } },
      { name: '2037', showlegend: true, x: [0], y: [20], marker: { symbol: 'circle' } },
    ])
    const boxes = figure.layout.annotations!.filter((annotation) => !annotation.showarrow)
    expect(boxes).toMatchObject([
      { text: '2037: mean AWW 1119.3<br>mean active weeks 7.5', x: 0, y: 1, yshift: 152, xref: 'paper', yref: 'paper', xanchor: 'left', yanchor: 'top' },
      { text: '2036: mean AWW<br>no defined average weekly weight<br>mean active weeks 0.0', x: 0, y: 1, yshift: 88, xref: 'paper', yref: 'paper', xanchor: 'left', yanchor: 'top' },
    ])
    expect(figure.layout.margin).toMatchObject({ t: 192, b: 80 })
    expect(figure.layout.height).toBe(488)
    expect(figure.layout.showlegend).toBe(true)
  })
})

describe('weekly stacked bars with a prior line (G04)', () => {
  it('maps supplied totals by ISO year and week and formats supplied shares without summing bars', () => {
    const figure = convertManagedChart(chart({ kind: 'bar_line', period: 'iso_week_previous_year', show_totals: true, segment_labels: 'percent' }), result({
      groups: [BRAND_A],
      rows: [
        row({ iso_year: 2025, iso_week: 1, group: BRAND_A.id }, { value: { value: 8, reason: null }, share: { value: 0.125, reason: null } }),
        row({ iso_year: 2026, iso_week: 1, group: BRAND_A.id }, { value: { value: 0, reason: null }, share: { value: 0, reason: null } }),
      ],
      annotations: [
        { key: 'stack:iso:2026:1', kind: 'stack_total', dimensions: { iso_year: 2026, iso_week: 1 }, value: { value: 0, reason: null } },
        { key: 'stack:iso:2025:1', kind: 'stack_total', dimensions: { iso_year: 2025, iso_week: 1 }, value: { value: 319, reason: null } },
        { key: 'stack:iso:2026:2', kind: 'stack_total', dimensions: { iso_year: 2026, iso_week: 2 }, value: { value: 888, reason: null } },
      ],
      comparisons: [{ key: { iso_year: 2025, iso_week: 1, group: BRAND_A.id }, values: { prior: { value: null, reason: 'no_prior_data' } } }],
    }))
    expect(figure.data[0]).toMatchObject({ y: [8, 0], text: ['12.5%', '0.0%'] })
    expect(figure.layout.xaxis).toMatchObject({ categoryorder: 'array', categoryarray: ['2025-W01', '2026-W01'] })
    expect(figure.layout.annotations).toHaveLength(2)
    expect(figure.layout.annotations).toMatchObject([{ x: 1, y: 0, text: '0' }, { x: 0, y: 319, text: '319' }])
    expect(figure.data[1]).toMatchObject({ y: [null, null], line: { color: '#7f7f7f' }, connectgaps: false })
  })

  it('renders stacked bars plus a gray prior-ISO-total line', () => {
    const figure = convertManagedChart(
      chart({ kind: 'bar_line', period: 'iso_week_previous_year' }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ iso_year: 2025, iso_week: 1, group: BRAND_A.id }, { value: { value: 30, reason: null } }),
          row({ iso_year: 2025, iso_week: 2, group: BRAND_A.id }, { value: { value: 20, reason: null } }),
        ],
        comparisons: [
          { key: { iso_year: 2025, iso_week: 1, group: BRAND_A.id }, values: { prior: { value: 40, reason: null } } },
          { key: { iso_year: 2025, iso_week: 2, group: BRAND_A.id }, values: { prior: { value: null, reason: 'missing_iso_week' } } },
        ],
      }),
    )
    const names = figure.data.map((trace) => (trace as { name: string }).name)
    expect(names).toContain('Prior ISO year total')
    const prior = figure.data[figure.data.length - 1] as {
      type: string
      y: unknown[]
      connectgaps: boolean
      line: { color: string }
    }
    expect(prior.type).toBe('scatter')
    // The null comparison is a gap with its reason, and never connects across it.
    expect(prior.y).toEqual([40, null])
    expect(prior.connectgaps).toBe(false)
    expect(prior.line.color).toBe(COMPARISON_LINE_COLOR)
  })

  it('keeps the ISO year/week pair labels in returned order', () => {
    const figure = convertManagedChart(
      chart({ kind: 'bar_line', period: 'iso_week_previous_year' }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ iso_year: 2025, iso_week: 1, group: BRAND_A.id }, { value: { value: 30, reason: null } }),
          row({ iso_year: 2025, iso_week: 2, group: BRAND_A.id }, { value: { value: 20, reason: null } }),
        ],
      }),
    )
    expect((figure.data[0] as { x: unknown[] }).x).toEqual(['2025-W01', '2025-W02'])
  })
})

describe('profile duration stack (G05)', () => {
  it('uses duration kind and group dimension for Av and obeys its visibility flag', () => {
    const definition = chart({ period: 'profile_year', orientation: 'h', show_duration_average: true })
    const fixture = result({ groups: [BRAND_A], rows: [row({ group: BRAND_A.id, segment: '10' }, { value: { value: 7, reason: null } })], annotations: [
      { key: 'different-key', kind: 'duration_average', dimensions: { group: BRAND_A.id }, value: { value: 0, reason: null } },
      { key: BRAND_A.id, kind: 'stack_total', dimensions: { year: 2024 }, value: { value: 999, reason: null } },
    ] })
    expect(convertManagedChart(definition, fixture).data[0]).toMatchObject({ y: ['A (Av 0.0 s)'], text: ['7'] })
    expect(convertManagedChart({ ...definition, show_duration_average: false }, fixture).data[0]).toMatchObject({ y: ['A'] })
  })

  it('uses absolute server lengths with within-group percent text and an Av annotation', () => {
    const figure = convertManagedChart(
      chart({
        kind: 'stacked_bar',
        orientation: 'h',
        period: 'profile_year',
        denominator: 'display_group',
        segment_field: 'duration_seconds',
        segment_labels: 'percent',
        show_duration_average: true,
      }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: '10' }, { value: { value: 100, reason: null }, share: { value: 0.25, reason: null } }),
          row({ group: BRAND_A.id, segment: '20' }, { value: { value: 300, reason: null }, share: { value: 0.75, reason: null } }),
        ],
        annotations: [{ key: BRAND_A.id, kind: 'duration_average', dimensions: { group: BRAND_A.id }, value: { value: 17.5, reason: null } }],
      }),
    )
    expect(figure.layout.barmode).toBe('stack')
    expect(figure.data).toHaveLength(2)
    const first = figure.data[0] as { orientation?: string; name: string; x: number[]; text: string[] }
    expect(first.orientation).toBe('h')
    expect(first.name).toBe('10')
    expect(first.x).toEqual([100])
    expect(first.text).toEqual(['25.0%'])
    // The Av annotation is the supplied family result with a seconds suffix.
    expect((figure.layout.yaxis as { type?: string }).type).toBe('category')
    const second = figure.data[1] as { name: string; x: number[]; text: string[] }
    expect(second.name).toBe('20')
    expect(second.x).toEqual([300])
    expect(second.text).toEqual(['75.0%'])
  })

  it('preserves numeric duration order and a real zero length', () => {
    const figure = convertManagedChart(
      chart({
        kind: 'stacked_bar',
        orientation: 'h',
        period: 'profile_year',
        denominator: 'display_group',
        segment_field: 'duration_seconds',
        segment_labels: 'percent',
      }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: '0' }, { value: { value: 0, reason: null }, share: { value: 0, reason: null } }),
          row({ group: BRAND_A.id, segment: '10' }, { value: { value: 10, reason: null }, share: { value: 0.5, reason: null } }),
          row({ group: BRAND_A.id, segment: '35' }, { value: { value: 35, reason: null }, share: { value: 0.5, reason: null } }),
        ],
      }),
    )
    expect((figure.data[0] as { name: string }).name).toBe('0')
    expect((figure.data[1] as { name: string }).name).toBe('10')
    expect((figure.data[2] as { name: string }).name).toBe('35')
    expect((figure.data[0] as { x: number[] }).x).toEqual([0])
  })

  it('shows the Av value with a seconds suffix in the group axis label', () => {
    const figure = convertManagedChart(
      chart({
        kind: 'stacked_bar',
        orientation: 'h',
        period: 'profile_year',
        denominator: 'display_group',
        segment_field: 'duration_seconds',
        show_duration_average: true,
      }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: '10' }, { value: { value: 100, reason: null }, share: { value: 1, reason: null } }),
        ],
        annotations: [{ key: BRAND_A.id, kind: 'duration_average', dimensions: { group: BRAND_A.id }, value: { value: 17.5, reason: null } }],
      }),
    )
    expect((figure.data[0] as { y: string[] }).y).toEqual(['A (Av 17.5 s)'])
  })
})

describe('profile share mixes (G06-G10)', () => {
  it('renders a horizontal 100-percent stack from returned shares (G06)', () => {
    const figure = convertManagedChart(
      chart({
        kind: 'share_bar',
        orientation: 'h',
        period: 'profile_year',
        denominator: 'display_group',
        segment_field: 'ad_type',
        segment_labels: 'percent',
      }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: 'A' }, { value: { value: 1, reason: null }, share: { value: 0.2, reason: null } }),
          row({ group: BRAND_A.id, segment: 'B' }, { value: { value: 1, reason: null }, share: { value: 0.5, reason: null } }),
          row({ group: BRAND_A.id, segment: 'C' }, { value: { value: 1, reason: null }, share: { value: 0.3, reason: null } }),
        ],
      }),
    )
    expect((figure.layout.xaxis as { ticksuffix?: string }).ticksuffix).toBe('%')
    const names = figure.data.map((trace) => (trace as { name: string }).name)
    expect(names).toEqual(['A', 'B', 'C'])
    const a = figure.data[0] as { orientation?: string; x: number[] }
    const b = figure.data[1] as { x: number[] }
    const c = figure.data[2] as { x: number[] }
    expect(a.orientation).toBe('h')
    // Each segment is its own trace; the single group sits on the category axis.
    expect(a.x).toEqual([20])
    expect(b.x).toEqual([50])
    expect(c.x).toEqual([30])
  })

  it('renders a vertical 100-percent stack from returned shares (G10)', () => {
    const figure = convertManagedChart(
      chart({
        kind: 'share_bar',
        orientation: 'v',
        period: 'profile_year',
        denominator: 'display_group',
        segment_field: 'channel',
        segment_labels: 'percent',
      }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: 'TV' }, { value: { value: 1, reason: null }, share: { value: 0.3, reason: null } }),
          row({ group: BRAND_A.id, segment: 'Digital' }, { value: { value: 1, reason: null }, share: { value: 0.7, reason: null } }),
        ],
      }),
    )
    expect((figure.layout.yaxis as { ticksuffix?: string }).ticksuffix).toBe('%')
    const tv = figure.data[0] as { orientation?: string; y: number[] }
    expect(tv.orientation).toBe('v')
    expect(tv.y).toEqual([30])
  })

  it('keeps canonical segment labels as trace names', () => {
    const figure = convertManagedChart(
      chart({
        kind: 'share_bar',
        orientation: 'h',
        period: 'profile_year',
        denominator: 'display_group',
        segment_field: 'prime_status',
        segment_labels: 'percent',
      }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: 'Unknown prime' }, { value: { value: 1, reason: null }, share: { value: 1, reason: null } }),
        ],
      }),
    )
    expect((figure.data[0] as { name: string }).name).toBe('Unknown prime')
  })
})

describe('non-complete results', () => {
  it('exposes plain unavailable scatter notes even when no numerical point can be drawn', () => {
    const label = '<brand> & a long unavailable source name'
    const group: GroupIdentity = { kind: 'brand', value: label, id: brandGroupId(label), label }
    const fixture = result({
      groups: [group], scope: { ...result().scope, iso_year: 2026 },
      scatter_points: [
        { group, iso_year: 2026, x: { value: null, reason: 'no_qualifying_weeks' }, y: { value: null, reason: 'no_defined_aww' }, active_weeks: { value: 0, reason: null } },
        { group, iso_year: 2025, x: { value: null, reason: 'no_prior_data' }, y: { value: null, reason: 'no_prior_data' }, active_weeks: { value: null, reason: 'no_prior_data' } },
      ],
    })
    const presentation = convertManagedChartPresentation(chart({ kind: 'scatter' }), fixture)

    expect(presentation.notes).toEqual([
      '<brand> & a long unavailable source name (2026): no defined average weekly weight; active weeks 0',
      '<brand> & a long unavailable source name (2025): no prior-period data; active weeks unavailable (no prior-period data)',
    ])
    expect(presentation.figure.data).toEqual([])
    expect(convertManagedChartPresentation(chart({ kind: 'scatter' }), { ...fixture, status: 'output_limit' }).notes).toEqual([])
  })

  it('returns an explicit empty figure for an OUTPUT_LIMIT result', () => {
    const figure = convertManagedChart(
      chart(),
      result({ status: 'output_limit', rows: [], true_row_count: 9000 }),
    )
    expect(figure.data).toHaveLength(0)
    expect(figure.layout.annotations).toHaveLength(1)
  })
})
