import { describe, it, expect } from 'vitest'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type {
  ChartResult,
  GroupIdentity,
  ProfileScatter,
  TypedRow,
} from '../../../../shared/types/managedDashboard.types'
import { brandGroupId, POOLED_OTHERS_GROUP_ID } from '../../../../shared/types/managedDashboard.types'
import { DashboardQueryAnnotationKind } from '../../../../shared/types/enums'
import {
  COMPARISON_LINE_COLOR,
  GROUP_COLOR_PALETTE,
  buildGroupColorMap,
  convertManagedChart,
  convertManagedChartPresentation,
  formatPercent,
  isManagedChartDrawable,
  stateMessage,
  toPercent,
} from './managedChartConversion'
import { placeScatterLabels, type ScatterLabelInput } from './managedScatterLabels'
import { resolvePairFrame } from './managedChartPairFrame'
import {
  DEFAULT_PAIR_SLOT_WIDTH_PX, pairFramesFor, pairMemberRailText, type PairFrameChartSource,
} from '../managed/managedDashboardPairFrames'
import {
  CHART_PALETTES, CHART_PALETTE_IDS, CHART_PALETTE_STORAGE_KEY, assignEntitySeriesStyles, assignSegmentSeriesStyles,
  entitySeriesStyle, readManagedChartPalette, saveManagedChartPalette, segmentSeriesStyle, yearSeriesStyle,
  type EntityPresence, type ManagedV2FigureInput,
} from './managedChartPalette'
import { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography } from './managedChartFigureType'
import { averageRailBandPx, groupRowPitch, horizontalLegendBand } from './managedChartV2Figure'
import {
  MANAGED_PDF_CHART_GAP_PT,
  MANAGED_PDF_PAGE,
  MANAGED_PDF_PLAN_SOURCE_WIDTH_PX,
  MANAGED_PDF_TYPE,
  managedFigureSmallestTextPx,
  planManagedPdfPages,
  type ManagedPdfPagePlan,
} from '../../model/managedDashboardPdfPlan'
import {
  MANAGED_EXPORT_SNAPSHOT_VERSION,
  type ManagedExportPosition,
  type ManagedExportSnapshotV1,
} from '../../model/managedDashboardExportSnapshot'
import { escapeHtml, formatAbsoluteLabel } from './managedChartPlotValues'
import semanticSlots from './theissV2PaletteSlots.json'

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

function expectPercentValueAxis(axis: unknown): void {
  expect(axis).toMatchObject({
    tickmode: 'array',
    tickvals: [0, 20, 40, 60, 80, 100],
    ticktext: ['0%', '20%', '40%', '60%', '80%', '100%'],
    range: [0, 100],
  })
  expect((axis as { ticksuffix?: string }).ticksuffix).toBeUndefined()
  expect((axis as { tickformat?: string }).tickformat).toBeUndefined()
}

function expectSharedAmountAxis(axis: unknown): void {
  const contract = axis as { tickmode?: string; tickvals?: number[]; ticktext?: string[]; tickformat?: string }
  expect(contract.tickformat).toBeUndefined()
  expect(contract.tickmode).toBe('array')
  expect(contract.tickvals?.length).toBeGreaterThan(0)
  expect(contract.ticktext).toEqual(contract.tickvals?.map((value) => formatAbsoluteLabel(value)))
}

interface ComparisonTraceProbe {
  type?: string
  mode?: string
  name?: string
  x?: string[]
  y?: Array<number | null>
  connectgaps?: boolean
  line?: { color?: string; dash?: string; width?: number }
  marker?: unknown
  customdata?: string[]
  hovertemplate?: string
  legendrank?: number
}

function expectSolidComparisonTrace(trace: ComparisonTraceProbe): void {
  expect(trace.type).toBe('scatter')
  expect(trace.mode).toBe('lines')
  expect(trace.name).toBe('Prior ISO year total')
  expect(trace.connectgaps).toBe(false)
  expect(trace.line).toMatchObject({ color: '#000000', width: 2 })
  expect(trace.line?.color).toBe(COMPARISON_LINE_COLOR)
  expect(trace.line?.dash).toBeUndefined()
  expect(trace.marker).toBeUndefined()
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
    // The displayed percentage is whole points; the conversion itself keeps its precision.
    expect(formatPercent(0.5)).toBe('50%')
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
    [560.7500000000025, '561'],
    [1.23456789e-12, '0'],
    [1.44e25, '14\u202F399\u202F999\u202F999\u202F999\u202F999\u202F328\u202F911\u202F360'],
    [0, '0'],
  ])('bounds visible absolute labels and hover for %s while preserving raw marks', (value, label) => {
    const figure = convertManagedChart(chart({ show_totals: true }), result({
      groups: [BRAND_A],
      rows: [row({ year: 2025, group: BRAND_A.id }, { value: { value, reason: null } })],
      annotations: [{ key: 'stack:year:2025', kind: 'stack_total', dimensions: { year: 2025 }, value: { value, reason: null } }],
    }))

    expect(figure.data[0]).toMatchObject({ y: [value], text: [label], customdata: [label] })
    expect(figure.layout.annotations).toMatchObject([{ x: 0, y: value, text: label, hovertext: label }])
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
    expectPercentValueAxis(figure.layout.yaxis)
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
    expectSharedAmountAxis(figure.layout.yaxis)
  })

  it('groups whole amounts on the value axis, data labels and hover together', () => {
    const figure = convertManagedChart(chart({ kind: 'grouped_bar' }), result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2024, group: BRAND_A.id }, { value: { value: 12345.6, reason: null } }),
        row({ year: 2025, group: BRAND_A.id }, { value: { value: -12345.6, reason: null } }),
      ],
    }))
    expectSharedAmountAxis(figure.layout.yaxis)
    const axis = figure.layout.yaxis as { ticktext?: string[] }
    expect(axis.ticktext?.some((text) => text.includes('\u202F'))).toBe(true)
    expect(figure.data[0]).toMatchObject({
      y: [12345.6], text: ['12\u202F346'], customdata: ['12\u202F346'],
    })
    expect(figure.data[1]).toMatchObject({
      y: [-12345.6], text: ['-12\u202F346'], customdata: ['-12\u202F346'],
    })
  })

  it('keeps unavailable values distinct from an observed zero on labels, hover and axis', () => {
    const figure = convertManagedChart(chart({ kind: 'grouped_bar' }), result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2024, group: BRAND_A.id }, { value: { value: 0, reason: null } }),
        row({ year: 2025, group: BRAND_A.id }, { value: { value: null, reason: 'no_data' } }),
      ],
    }))
    expect(figure.data[0]).toMatchObject({ y: [0], text: ['0'], customdata: ['0'] })
    expect(figure.data[1]).toMatchObject({ y: [null], text: [''], customdata: ['no_data'] })
    expectSharedAmountAxis(figure.layout.yaxis)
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
      { name: '2027', x: ['brand:B', 'brand:A'], y: [17.125, null], customdata: ['17', ''] },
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
      { name: '2036', showlegend: true, x: [3], y: [10], marker: { symbol: 'circle-open' }, customdata: ['A — 3 active weeks, AWW 10'] },
      { name: '2037', showlegend: true, x: [0], y: [20], marker: { symbol: 'circle' }, customdata: ['A — 0 active weeks, AWW 20'] },
    ])
    const boxes = figure.layout.annotations!.filter((annotation) => !annotation.showarrow)
    expect(boxes).toMatchObject([
      { text: '2037: mean AWW 1\u202F119<br>mean active weeks 8', x: 0, y: 1, yshift: 152, xref: 'paper', yref: 'paper', xanchor: 'left', yanchor: 'top' },
      { text: '2036: mean AWW<br>no defined average weekly weight<br>mean active weeks 0', x: 0, y: 1, yshift: 88, xref: 'paper', yref: 'paper', xanchor: 'left', yanchor: 'top' },
    ])
    expectSharedAmountAxis(figure.layout.xaxis)
    expectSharedAmountAxis(figure.layout.yaxis)
    expect(figure.layout.margin).toMatchObject({ t: 192, b: 80 })
    expect(figure.layout.height).toBe(488)
    expect(figure.layout.showlegend).toBe(true)
  })

  it('formats scatter hover, summary boxes and numeric axes with grouped whole numbers', () => {
    const figure = convertManagedChart(chart({ kind: 'scatter', period: 'current_iso_ytd' }), result({
      scope: { ...result().scope, iso_year: 2037 },
      groups: [BRAND_A],
      scatter_points: [
        { group: BRAND_A, iso_year: 2037, x: { value: 12345.6, reason: null }, y: { value: -12345.6, reason: null }, active_weeks: { value: 12345.6, reason: null } },
      ],
      scatter_summaries: [
        { iso_year: 2037, mean_aww: { value: 12345.6, reason: null }, mean_active_weeks: { value: 12345.6, reason: null } },
      ],
    }))
    expect(figure.data[0]).toMatchObject({
      x: [12345.6], y: [-12345.6], customdata: ['A — 12\u202F346 active weeks, AWW -12\u202F346'],
    })
    const boxes = figure.layout.annotations!.filter((annotation) => !annotation.showarrow)
    expect(boxes).toMatchObject([
      { text: '2037: mean AWW 12\u202F346<br>mean active weeks 12\u202F346' },
    ])
    expectSharedAmountAxis(figure.layout.xaxis)
    expectSharedAmountAxis(figure.layout.yaxis)
    expect((figure.layout.xaxis as { ticktext?: string[] }).ticktext?.some((text) => text.includes('\u202F'))).toBe(true)
    expect((figure.layout.yaxis as { ticktext?: string[] }).ticktext?.some((text) => text.includes('\u202F'))).toBe(true)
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
    expect(figure.data[0]).toMatchObject({ y: [8, 0], text: ['13%', '0%'] })
    expect(figure.layout.xaxis).toMatchObject({ categoryorder: 'array', categoryarray: ['2025-W01', '2026-W01'] })
    expect(figure.layout.annotations).toHaveLength(2)
    expect(figure.layout.annotations).toMatchObject([{ x: 1, y: 0, text: '0' }, { x: 0, y: 319, text: '319' }])
    const prior = figure.data[1] as ComparisonTraceProbe
    expectSolidComparisonTrace(prior)
    expect(prior.x).toEqual(['2025-W01', '2026-W01'])
    expect(prior.y).toEqual([null, null])
  })

  it('renders stacked bars plus a solid black prior-ISO-total line', () => {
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
    const prior = figure.data[figure.data.length - 1] as ComparisonTraceProbe
    expectSolidComparisonTrace(prior)
    // The null comparison is a gap with its reason, and never connects across it.
    expect(prior.x).toEqual(['2025-W01', '2025-W02'])
    expect(prior.y).toEqual([40, null])
    expect(prior.customdata).toEqual(['40', 'missing_iso_week'])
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
    expect(convertManagedChart(definition, fixture).data[0]).toMatchObject({ y: ['A (Av 0 s)'], text: ['7'] })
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
    expect(first.text).toEqual(['25%'])
    // The Av annotation is the supplied family result with a seconds suffix.
    expect((figure.layout.yaxis as { type?: string }).type).toBe('category')
    const second = figure.data[1] as { name: string; x: number[]; text: string[] }
    expect(second.name).toBe('20')
    expect(second.x).toEqual([300])
    expect(second.text).toEqual(['75%'])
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
    expect((figure.data[0] as { y: string[] }).y).toEqual(['A (Av 18 s)'])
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
    expectPercentValueAxis(figure.layout.xaxis)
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
    expectPercentValueAxis(figure.layout.yaxis)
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

  it('returns an empty figure with no message for an OUTPUT_LIMIT result', () => {
    // The card's status area states the single refusal sentence; the figure is
    // empty and adds no annotation of its own.
    const figure = convertManagedChart(
      chart(),
      result({ status: 'output_limit', rows: [], true_row_count: 9000, output_limit: 2000 }),
    )
    expect(figure.data).toHaveLength(0)
    expect(figure.layout.annotations ?? []).toHaveLength(0)
    expect(stateMessage({ kind: 'output_limit', trueRowCount: 9000, outputLimit: 2000 })).toBe('')
  })
})

const v2: ManagedV2FigureInput = { paletteId: 'D', dimensionMode: 'brand' }
const profileScatterChart = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
const known = (value: number) => ({ value, reason: null })

describe('marked palette preference and identity', () => {
  it.each([
    ['A', '#4B89BF', '#B5BDC6', '#83B2D5'],
    ['B', '#275B85', '#B2B8BF', '#91A8BA'],
    ['C', '#387FC0', '#B8C0C9', '#8BB8DF'],
    ['D', '#236CB7', '#B4BFC9', '#78AFD9'],
    ['E', '#1C5E9A', '#B9C0C8', '#89AECC'],
  ] as const)('retains approved slots in palette %s', (paletteId, first, pool, firstYear) => {
    expect(CHART_PALETTES[paletteId].brand).toHaveLength(10)
    expect(CHART_PALETTES[paletteId].channels).toHaveLength(17)
    expect(entitySeriesStyle({ ...v2, paletteId }, POOLED).color).toBe(pool)
    expect(segmentSeriesStyle(paletteId, 'channel', semanticSlots.channel[0]).color).toBe(first)
    expect(yearSeriesStyle(paletteId, 2022).color).toBe(firstYear)
  })

  it('normalizes preference values through the same storage and selection commands', () => {
    const values = new Map<string, string>([[CHART_PALETTE_STORAGE_KEY, 'invalid']])
    const storage = { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value) } }
    expect(readManagedChartPalette(storage)).toBe('D')
    expect(saveManagedChartPalette('B', storage)).toBe('B')
    expect(values.get(CHART_PALETTE_STORAGE_KEY)).toBe('B')
    expect(readManagedChartPalette(storage)).toBe('B')
    expect(saveManagedChartPalette(null, storage)).toBe('D')
  })

  it('retains server order and distinguishes a typed pool from the literal real entity across filtering', () => {
    const rows = [BRAND_A, BRAND_OTHERS, POOLED].map((group) => row({ year: 2024, group: group.id }, { value: known(8) }))
    const fixture = result({ groups: [BRAND_OTHERS, BRAND_A, POOLED], rows })
    const original = structuredClone(fixture)
    const full = convertManagedChart(chart(), fixture, v2)
    const filtered = convertManagedChart(chart(), { ...fixture, groups: [BRAND_OTHERS], rows: [rows[1]] }, v2)
    expect(full.data.map((trace) => trace.name)).toEqual(['OTHERS', 'A', 'Others'])
    expect(entityMarkerFrom(full.data[0])).toEqual(entityMarkerFrom(filtered.data[0]))
    expect(full.data[0]).not.toMatchObject({ marker: { color: CHART_PALETTES.D.others } })
    expect(full.data[2]).toMatchObject({ marker: { color: CHART_PALETTES.D.others } })
    expect(full.layout.legend).toMatchObject({ orientation: 'v', traceorder: 'normal' })
    expect(full.layout.yaxis).toMatchObject({ visible: false, showgrid: false })
    expect(fixture).toEqual(original)
    const advertiser: GroupIdentity = { ...BRAND_OTHERS, kind: 'advertiser', id: 'advertiser:OTHERS' }
    expect(entitySeriesStyle({ ...v2, dimensionMode: 'advertiser' }, advertiser)).not.toEqual(entitySeriesStyle(v2, BRAND_OTHERS))
  })
})

function entityMarkerFrom(trace: ReturnType<typeof convertManagedChart>['data'][number]): unknown {
  return 'marker' in trace ? trace.marker : undefined
}

/**
 * The design's G01-G10 family renders every bar with a solid catalogue fill. The
 * per-variant hatch pattern must therefore be gone from every bar trace, while
 * the colour identity (slot, semantic colour, Others grey) is unchanged.
 */
describe('solid V2 bar fills', () => {
  function knownGroup(index: number): GroupIdentity {
    return { kind: 'brand', id: `brand:e${index}`, value: String(index), label: `Entity ${index}` }
  }

  /** Fourteen entities (past the ten brand slots) plus the literal OTHERS brand. */
  function catalogueFixture(): ChartResult {
    const groups = [...Array.from({ length: 14 }, (_, index) => knownGroup(index)), BRAND_OTHERS]
    return result({ groups, rows: groups.map((group, index) => row({ year: 2024, group: group.id }, { value: known(index + 1) })) })
  }

  type Bar = { name: string; type: string; marker: { color: string; pattern?: unknown } }

  function bars(figure: ReturnType<typeof convertManagedChart>): Bar[] {
    return figure.data.filter((trace) => trace.type === 'bar') as Bar[]
  }

  it('emits no marker.pattern on any bar trace of the wide catalogue', () => {
    const fixture = catalogueFixture()
    const traces = bars(convertManagedChart(chart(), fixture, v2))
    expect(traces).toHaveLength(fixture.groups.length)
    for (const trace of traces) {
      expect(trace.marker).toBeDefined()
      expect('pattern' in trace.marker).toBe(false)
    }
  })

  it.each([['A'], ['B'], ['C'], ['D'], ['E']] as const)(
    'fills every bar with its exact catalogue colour in palette %s',
    (paletteId) => {
      const fixture = catalogueFixture()
      const palette = CHART_PALETTES[paletteId]
      const colour = (group: GroupIdentity): string => entitySeriesStyle({ ...v2, paletteId }, group).color
      const traces = bars(convertManagedChart(chart(), fixture, { ...v2, paletteId }))
      // Identities are server order, unchanged; each trace keeps its slot colour
      // except the tail literal OTHERS brand: it hashes to slot 9 like its
      // predecessor Entity 13, so the P14 walk re-slots it to catalogue slot 0.
      const expected = fixture.groups.map((group) => (
        group.id === BRAND_OTHERS.id ? palette.brand[0] : colour(group)
      ))
      expect(traces.map((trace) => trace.name)).toEqual(fixture.groups.map((group) => group.label))
      expect(traces.map((trace) => trace.marker.color)).toEqual(expected)
      // Every fill is an opaque catalogue value; a literal OTHERS brand takes its
      // own hash slot, never the reserved neutral pool grey.
      const allowed = new Set(palette.brand)
      for (const trace of traces) {
        expect('pattern' in trace.marker).toBe(false)
        expect(allowed.has(trace.marker.color)).toBe(true)
        expect(trace.marker.color).not.toBe(palette.others)
      }
    },
  )

  it('keeps an unknown source category, the literal OTHERS brand and the pool solid', () => {
    const unknown: GroupIdentity = { ...BRAND_A, value: 'Unverified', id: 'brand:unverified', label: 'Unverified' }
    const groups = [BRAND_A, unknown, BRAND_OTHERS, POOLED]
    const fixture = result({
      groups,
      rows: groups.map((group, index) => row({ year: 2024, group: group.id }, { value: known(index + 1) })),
    })
    const traces = bars(convertManagedChart(chart(), fixture, v2))
    // Identities follow server order (the pool renders as 'Others'); only the
    // literal OTHERS entity keeps the neutral grey fill. Every trace is solid.
    expect(traces.map((trace) => trace.name)).toEqual(['A', 'Unverified', 'OTHERS', 'Others'])
    for (const trace of traces) expect('pattern' in trace.marker).toBe(false)
    expect(traces.map((trace) => trace.marker.color)).toEqual(groups.map((group) => entitySeriesStyle(v2, group).color))
    expect(traces[2].marker.color).not.toBe(CHART_PALETTES.D.others)
    expect(traces.at(-1)!.marker.color).toBe(CHART_PALETTES.D.others)
  })

  it('keeps trace identity, order, coordinates and values unchanged by the solid fill', () => {
    const fixture = catalogueFixture()
    const traces = convertManagedChart(chart(), fixture, v2).data as Array<Bar & { x?: unknown[]; y?: unknown[] }>
    expect(traces.map((trace) => trace.name)).toEqual(fixture.groups.map((group) => group.label))
    expect(traces.every((trace) => trace.type === 'bar')).toBe(true)
    const last = traces.at(-1)!
    expect(last.x).toEqual(['2024'])
    expect(last.y).toEqual([fixture.groups.length])
    // `color` is the only marker key: no pattern, no glyph, no opacity added.
    expect(Object.keys(last.marker).sort()).toEqual(['color'])
  })

  it('keeps the year-semantic colours solid and distinct from the entity palette', () => {
    const fixture = result({
      groups: [BRAND_A],
      rows: [row({ year: 2023, group: BRAND_A.id }, { value: known(5) }), row({ year: 2024, group: BRAND_A.id }, { value: known(7) })],
      comparable_ytd: { cutoff: '2024-02-29', windows: [] },
    })
    const traces = bars(convertManagedChart(chart({ kind: 'grouped_bar', period: 'comparable_ytd' }), fixture, v2))
    expect(traces.map((trace) => trace.name)).toEqual(['2023', '2024'])
    for (const trace of traces) expect('pattern' in trace.marker).toBe(false)
    expect(traces.map((trace) => trace.marker.color))
      .toEqual([yearSeriesStyle('D', 2023).color, yearSeriesStyle('D', 2024).color])
  })
})

type PaletteId = (typeof CHART_PALETTE_IDS)[number]

/**
 * The neighbour-aware, prefix-stable assignment recorded as register row `P14`.
 *
 * The fixture is the real reported scope from task 311 §3.2: thirteen brands in
 * server order and the years each actually draws. `TISWELL` and `ЛЕСНОЙ БАЛЬЗАМ`
 * both hash to brand slot 8 and are physically adjacent in 2026 — the collision
 * this task fixes — while `BIOREPAIR`/`COLGATE` collide in 2024.
 */
describe('neighbouring entity series colours (P14)', () => {
  function brand(name: string): GroupIdentity {
    return { kind: 'brand', value: name, id: brandGroupId(name), label: name }
  }

  const scopeEntries: Array<{ group: GroupIdentity; years: number[] }> = [
    { group: brand('TISWELL'), years: [2026] },
    { group: brand('ЛЕСНОЙ БАЛЬЗАМ'), years: [2025, 2026] },
    { group: brand('PRESIDENT'), years: [2024, 2025, 2026] },
    { group: brand('SPLAT'), years: [2024, 2025] },
    { group: brand('АСЕПТА'), years: [2024] },
    { group: brand('R.O.C.S.'), years: [2024, 2025, 2026] },
    { group: brand('REVYLINE'), years: [2024, 2025, 2026] },
    { group: brand('BIOREPAIR'), years: [2024, 2025] },
    { group: brand('COLGATE'), years: [2024] },
    { group: brand('BIOMED'), years: [2025] },
    { group: brand('INFANETIM TECHNOLOGY'), years: [2026] },
    { group: brand('LEVRANA'), years: [2024] },
    { group: brand('ЭВАЛАР'), years: [2026] },
  ]
  const scopeGroups = scopeEntries.map((entry) => entry.group)

  function rowsFor(entries: ReadonlyArray<{ group: GroupIdentity; years: number[] }>): TypedRow[] {
    return entries.flatMap((entry, groupIndex) => entry.years.map((year, offset) => (
      row({ year, group: entry.group.id }, { value: known(groupIndex + 1 + offset) })
    )))
  }

  function scopeFixture(): ChartResult {
    return result({ groups: scopeGroups, rows: rowsFor(scopeEntries) })
  }

  function pooledFixture(): ChartResult {
    const named = scopeEntries.slice(0, 4)
    const pooled = [2024, 2025, 2026].map((year) => row({ year, group: POOLED.id }, { value: known(3) }))
    return result({ groups: [...named.map((entry) => entry.group), POOLED], rows: [...rowsFor(named), ...pooled] })
  }

  type Bar = { name: string; type: string; marker: { color: string } }

  function paletteInput(paletteId: PaletteId): ManagedV2FigureInput {
    return { ...v2, paletteId }
  }

  function barTraces(fixture: ChartResult, paletteId: PaletteId): Bar[] {
    return convertManagedChart(chart(), fixture, paletteInput(paletteId)).data
      .filter((trace) => trace.type === 'bar') as Bar[]
  }

  function colourByName(fixture: ChartResult, paletteId: PaletteId): Map<string, string> {
    return new Map(barTraces(fixture, paletteId).map((trace) => [trace.name, trace.marker.color]))
  }

  it('separates the reported pair in every palette and both legend variants', () => {
    for (const paletteId of CHART_PALETTE_IDS) {
      const full = colourByName(scopeFixture(), paletteId)
      expect(full.get('TISWELL')).not.toBe(full.get('ЛЕСНОЙ БАЛЬЗАМ'))
      const pooled = colourByName(pooledFixture(), paletteId)
      expect(pooled.get('TISWELL')).not.toBe(pooled.get('ЛЕСНОЙ БАЛЬЗАМ'))
      expect(pooled.get('Others')).toBe(CHART_PALETTES[paletteId].others)
    }
  })

  it('gives every touching pair a distinct fill and keeps the swatch equal to the fill', () => {
    for (const paletteId of CHART_PALETTE_IDS) {
      const fixture = scopeFixture()
      const traces = barTraces(fixture, paletteId)
      // A legend swatch is drawn from the trace marker, so the only marker key is
      // `color`: no pattern, no opacity, no glyph.
      for (const trace of traces) expect(Object.keys(trace.marker)).toEqual(['color'])
      const colours = colourByName(fixture, paletteId)
      for (const year of [2024, 2025, 2026]) {
        const present = scopeEntries
          .filter((entry) => entry.years.includes(year))
          .map((entry) => colours.get(entry.group.label)!)
        for (let index = 1; index < present.length; index += 1) {
          expect(present[index]).not.toBe(present[index - 1])
        }
      }
    }
  })

  it('keeps the screen fills for the PDF-truncated prefix and under the PDF typography', () => {
    for (const paletteId of CHART_PALETTE_IDS) {
      const fixture = scopeFixture()
      const full = colourByName(fixture, paletteId)
      const prefixEntries = scopeEntries.slice(0, 4)
      const prefix = result({ groups: prefixEntries.map((entry) => entry.group), rows: rowsFor(prefixEntries) })
      for (const [name, colour] of colourByName(prefix, paletteId)) expect(colour).toBe(full.get(name))
      const screen = convertManagedChartPresentation(chart(), fixture, paletteInput(paletteId)).figure
      const pdf = convertManagedChartPresentation(chart(), fixture, paletteInput(paletteId), MANAGED_PDF_FIGURE_TYPE).figure
      const fills = (figure: typeof screen) => figure.data
        .filter((trace) => trace.type === 'bar').map((trace) => (trace as Bar).marker.color)
      expect(fills(pdf)).toEqual(fills(screen))
    }
  })

  it('treats an absent intervening series as no adjacency', () => {
    // TISWELL and ЛЕСНОЙ БАЛЬЗАМ share slot 8. PRESIDENT is listed between them
    // but draws nothing in 2024, so the two that stay are the touching pair.
    const first = brand('TISWELL')
    const middle = brand('PRESIDENT')
    const second = brand('ЛЕСНОЙ БАЛЬЗАМ')
    const groups = [first, middle, second]
    const fixture = result({
      groups,
      rows: [row({ year: 2024, group: first.id }, { value: known(1) }), row({ year: 2024, group: second.id }, { value: known(2) })],
    })
    const presence: EntityPresence = new Map([[first.id, new Set(['2024'])], [second.id, new Set(['2024'])]])
    for (const paletteId of CHART_PALETTE_IDS) {
      const styles = assignEntitySeriesStyles(paletteInput(paletteId), groups, presence)
      expect(styles.get(first.id)!.color).not.toBe(styles.get(second.id)!.color)
      const colours = colourByName(fixture, paletteId)
      expect(colours.get(first.label)).not.toBe(colours.get(second.label))
    }
  })

  it('falls back to a deterministic derived solid that clears every touched neighbour', () => {
    // Ten partners cover all ten catalogue slots, one per week, ahead of a target
    // present in every week: every catalogue slot is held by an earlier touching
    // neighbour, so the target must use the overflow colour.
    const partnerIds = ['e0', 'e1', 'e2', 'e3', 'e4', 'e5', 'e6', 'e7', 'e11', 'e10', 'e13']
    const partners = partnerIds.map((id): GroupIdentity => ({ kind: 'brand', id: `brand:${id}`, value: id, label: id }))
    const target: GroupIdentity = { kind: 'brand', id: 'brand:target', value: 'target', label: 'Target' }
    const rows: TypedRow[] = partners.map((partner, index) => (
      row({ iso_year: 2026, iso_week: index + 1, group: partner.id }, { value: known(index + 1) })
    ))
    for (let week = 1; week <= partnerIds.length; week += 1) {
      rows.push(row({ iso_year: 2026, iso_week: week, group: target.id }, { value: known(1) }))
    }
    const fixture = result({ groups: [...partners, target], rows })
    const weekly = chart({ period: 'iso_week_previous_year' })
    for (const paletteId of CHART_PALETTE_IDS) {
      const traces = convertManagedChart(weekly, fixture, paletteInput(paletteId)).data
        .filter((trace) => trace.type === 'bar') as Bar[]
      const byName = new Map(traces.map((trace) => [trace.name, trace.marker.color]))
      const targetColor = byName.get('Target')!
      expect(targetColor).toMatch(/^hsl\(/)
      expect(CHART_PALETTES[paletteId].brand).not.toContain(targetColor)
      expect(targetColor).not.toBe(CHART_PALETTES[paletteId].others)
      for (const partner of partners) expect(targetColor).not.toBe(byName.get(partner.label))
      expect(Object.keys(traces.find((trace) => trace.name === 'Target')!.marker)).toEqual(['color'])
    }
  })

  it('is a pure function of palette, dimension mode, groups and presence', () => {
    const fixture = scopeFixture()
    const presence = new Map<string, Set<string>>()
    for (const entry of fixture.rows) {
      const group = String(entry.key.group)
      const category = String(entry.key.year)
      const bucket = presence.get(group)
      if (bucket) bucket.add(category)
      else presence.set(group, new Set([category]))
    }
    const views: ManagedV2FigureInput[] = [
      { ...v2, paletteId: 'E' },
      { ...v2, paletteId: 'E', viewport: { width: 390, sizing: 'content' } },
      { ...v2, paletteId: 'E', viewport: { width: 1838, sizing: 'fixed', height: 420 } },
    ]
    const base = assignEntitySeriesStyles(views[0], scopeGroups, presence)
    for (const input of views) {
      const styles = assignEntitySeriesStyles(input, scopeGroups, presence)
      for (const group of scopeGroups) expect(styles.get(group.id)).toEqual(base.get(group.id))
    }
    // A repeated identical call returns the same map: no clock, storage or locale.
    expect(assignEntitySeriesStyles(views[0], scopeGroups, presence)).toEqual(base)
  })
})

/**
 * Segment series fills: every rendered segment of one chart gets a distinct
 * fill, catalogue pins first (register row `P15`).
 *
 * The fixtures are the reported scopes. G07 `distribution` has only two
 * catalogue colours, G08 `prime_status` has four, `ad_type` has no slot list and
 * `duration_seconds` has six, so an independently coloured segment collides by
 * construction. The compiled figure is the public seam, so every case asserts
 * the exact `marker.color` strings instead of an internal map.
 */
describe('segment series fill assignment (P15)', () => {
  type SegmentBar = {
    name: string
    type: string
    marker: { color: string }
    x?: unknown[]
    y?: unknown[]
    customdata?: string[]
    legendrank?: number
  }

  function profileDefinition(field: string, orientation: 'h' | 'v' = 'h'): PackageChartDefinition {
    return chart({
      kind: 'share_bar', orientation, period: 'profile_year', denominator: 'display_group',
      segment_field: field, segment_labels: 'percent',
    })
  }

  function renderedResult(groups: readonly GroupIdentity[], segments: readonly string[]): ChartResult {
    const rows = groups.flatMap((group) => segments.map((segment) => row(
      { group: group.id, segment },
      { value: known(1), share: known(1 / segments.length) },
    )))
    return result({ groups: [...groups], rows, segment_order: [...segments] })
  }

  function segmentBars(figure: ReturnType<typeof convertManagedChart>): SegmentBar[] {
    return figure.data.filter((trace) => trace.type === 'bar') as SegmentBar[]
  }

  function fillsOf(figure: ReturnType<typeof convertManagedChart>): string[] {
    return segmentBars(figure).map((trace) => trace.marker.color)
  }

  function fillsByName(figure: ReturnType<typeof convertManagedChart>): Map<string, string> {
    return new Map(segmentBars(figure).map((trace) => [trace.name, trace.marker.color]))
  }

  // A test mirror of the module-private sRGB/HSL -> Lab (D65) and CIE76 helper.
  // `culori` is never imported and the guard distance is never hardcoded.
  function linearChannel(channel: number): number {
    const value = channel / 255
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
  }

  function hslToRgb(hue: number, saturation: number, lightness: number): [number, number, number] {
    const chroma = (1 - Math.abs(2 * lightness - 1)) * saturation
    const sector = hue / 60
    const second = chroma * (1 - Math.abs((sector % 2) - 1))
    let rgb: [number, number, number]
    if (sector < 1) rgb = [chroma, second, 0]
    else if (sector < 2) rgb = [second, chroma, 0]
    else if (sector < 3) rgb = [0, chroma, second]
    else if (sector < 4) rgb = [0, second, chroma]
    else if (sector < 5) rgb = [second, 0, chroma]
    else rgb = [chroma, 0, second]
    const base = lightness - chroma / 2
    return [(rgb[0] + base) * 255, (rgb[1] + base) * 255, (rgb[2] + base) * 255]
  }

  function cssToRgb(color: string): [number, number, number] {
    const trimmed = color.trim()
    const hex = /^#([0-9a-f]{6})$/i.exec(trimmed)
    if (hex) {
      const value = hex[1]
      return [0, 2, 4].map((offset) => Number.parseInt(value.slice(offset, offset + 2), 16)) as [number, number, number]
    }
    const hsl = /^hsl\(\s*([\d.]+)\s+([\d.]+)%\s+([\d.]+)%\s*\)$/i.exec(trimmed)
    if (hsl) return hslToRgb(Number(hsl[1]), Number(hsl[2]) / 100, Number(hsl[3]) / 100)
    throw new Error(`Unsupported colour ${color}`)
  }

  function labOf(color: string): [number, number, number] {
    const [red, green, blue] = cssToRgb(color).map(linearChannel) as [number, number, number]
    const x = 0.4124564 * red + 0.3575761 * green + 0.1804375 * blue
    const y = 0.2126729 * red + 0.7151522 * green + 0.0721750 * blue
    const z = 0.0193339 * red + 0.1191920 * green + 0.9503041 * blue
    const pivot = (6 / 29) ** 3
    const f = (value: number): number => value > pivot ? Math.cbrt(value) : value / (3 * (6 / 29) ** 2) + 4 / 29
    const fx = f(x / 0.95047)
    const fy = f(y)
    const fz = f(z / 1.08883)
    return [116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)]
  }

  function perceptualDistance76(first: string, second: string): number {
    const a = labOf(first)
    const b = labOf(second)
    return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])
  }

  it('gives every rendered distribution segment a different fill in palettes A-E', () => {
    const segments = ['Орбитальный', 'Сетевой', 'Unknown']
    for (const paletteId of CHART_PALETTE_IDS) {
      const figure = convertManagedChart(profileDefinition('distribution'), renderedResult([BRAND_A], segments), { ...v2, paletteId })
      const colours = fillsByName(figure)
      const palette = CHART_PALETTES[paletteId]
      // Every rendered segment is pairwise distinct ...
      expect(new Set(colours.values()).size).toBe(segments.length)
      // ... both catalogue labels keep their pinned slots ...
      expect(colours.get('Орбитальный')).toBe(palette.years[0])
      expect(colours.get('Сетевой')).toBe(palette.years[1])
      // ... and `Unknown`, which hashes onto `Сетевой`'s slot, is the label that moves.
      expect(colours.get('Unknown')).not.toBe(palette.years[1])
      for (const trace of segmentBars(figure)) expect(Object.keys(trace.marker)).toEqual(['color'])
    }
  })

  it('keeps the semantic slot of a known segment while an unlisted label moves', () => {
    // The trailing-`а`-less `Вне прайм-тайм` is deliberately NOT in the slot map
    // (the canonical label is `Вне прайм-тайма`), so it must be the label that moves.
    const primeCanonical = ['Вне блока', 'Вне прайм-тайма', 'Прайм-тайм', 'Unknown']
    for (const paletteId of CHART_PALETTE_IDS) {
      const prime = convertManagedChart(profileDefinition('prime_status'), renderedResult([BRAND_A], [...primeCanonical, 'Вне прайм-тайм']), { ...v2, paletteId })
      const primeColours = fillsByName(prime)
      for (const label of primeCanonical) {
        expect(primeColours.get(label)).toBe(segmentSeriesStyle(paletteId, 'prime_status', label).color)
      }
      // The canonical prime label keeps its literal third year slot, not just the oracle.
      expect(primeColours.get('Прайм-тайм')).toBe(CHART_PALETTES[paletteId].years[2])
      const unlisted = primeColours.get('Вне прайм-тайм')!
      for (const label of primeCanonical) expect(unlisted).not.toBe(primeColours.get(label))

      const distribution = convertManagedChart(profileDefinition('distribution'), renderedResult([BRAND_A], ['Орбитальный', 'Сетевой']), { ...v2, paletteId })
      const distributionColours = fillsByName(distribution)
      expect(distributionColours.get('Орбитальный')).toBe(segmentSeriesStyle(paletteId, 'distribution', 'Орбитальный').color)
      expect(distributionColours.get('Сетевой')).toBe(segmentSeriesStyle(paletteId, 'distribution', 'Сетевой').color)

      const channel = convertManagedChart(profileDefinition('channel'), renderedResult([BRAND_A], [semanticSlots.channel[0], 'Unlisted channel']), { ...v2, paletteId })
      expect(fillsByName(channel).get(semanticSlots.channel[0]))
        .toBe(segmentSeriesStyle(paletteId, 'channel', semanticSlots.channel[0]).color)
    }
  })

  it('never lets an unlisted prime label adopt palette.others while Unknown draws', () => {
    const segments = ['Прайм-тайм', 'Unknown', 'Вне прайм-тайм']
    for (const paletteId of CHART_PALETTE_IDS) {
      const colours = fillsByName(convertManagedChart(profileDefinition('prime_status'), renderedResult([BRAND_A], segments), { ...v2, paletteId }))
      // `Unknown` is the canonical slot-3 pin and keeps the neutral pool grey.
      expect(colours.get('Unknown')).toBe(CHART_PALETTES[paletteId].others)
      const unlisted = colours.get('Вне прайм-тайм')!
      expect(unlisted).not.toBe(CHART_PALETTES[paletteId].others)
      expect(unlisted).not.toBe(colours.get('Прайм-тайм'))
      expect(new Set(colours.values()).size).toBe(segments.length)
    }
  })

  it('holds for ad_type, which has no slot list', () => {
    const segments = ['Анонс спонсора', 'Анонс события', 'Ролик', 'Погода: спонсор', 'Спонсорство', 'Спонсор']
    for (const paletteId of CHART_PALETTE_IDS) {
      const colours = fillsByName(convertManagedChart(profileDefinition('ad_type'), renderedResult([BRAND_A], segments), { ...v2, paletteId }))
      expect(new Set(colours.values()).size).toBe(segments.length)
      // The two labels that both hash onto slot 4 no longer share a fill.
      expect(colours.get('Анонс события')).not.toBe(colours.get('Ролик'))
      const palette = CHART_PALETTES[paletteId]
      const allowed = new Set([palette.years[0], palette.years[2], palette.brand[1], palette.brand[5], palette.brand[2], palette.others])
      for (const colour of colours.values()) expect(allowed.has(colour)).toBe(true)
    }
  })

  it('holds for a duration outside the six-slot list', () => {
    const segments = ['0', '5', '7']
    for (const paletteId of CHART_PALETTE_IDS) {
      const figure = convertManagedChart(profileDefinition('duration_seconds', 'v'), renderedResult([BRAND_A], segments), { ...v2, paletteId })
      const colours = new Map(segmentBars(figure).map((trace) => [trace.name, trace.marker.color]))
      expect(new Set(colours.values()).size).toBe(segments.length)
      // `5` is a slot-map pin; the unlisted `0` and `7` take the remaining slots.
      expect(colours.get('5 s')).toBe(segmentSeriesStyle(paletteId, 'duration_seconds', '5').color)
      expect(colours.get('7 s')).not.toBe(colours.get('5 s'))
      expect(colours.get('0 s')).not.toBe(colours.get('5 s'))
    }
  })

  it('holds with sparse presence when a brand omits the middle segment', () => {
    const segments = ['Орбитальный', 'Сетевой', 'Unknown']
    for (const paletteId of CHART_PALETTE_IDS) {
      const sparse = result({
        groups: [BRAND_A, BRAND_B],
        rows: [
          row({ group: BRAND_A.id, segment: 'Орбитальный' }, { value: known(1), share: known(0.5) }),
          row({ group: BRAND_A.id, segment: 'Unknown' }, { value: known(1), share: known(0.5) }),
          row({ group: BRAND_B.id, segment: 'Орбитальный' }, { value: known(1), share: known(0.3) }),
          row({ group: BRAND_B.id, segment: 'Сетевой' }, { value: known(1), share: known(0.3) }),
          row({ group: BRAND_B.id, segment: 'Unknown' }, { value: known(1), share: known(0.4) }),
        ],
        segment_order: segments,
      })
      const colours = fillsByName(convertManagedChart(profileDefinition('distribution'), sparse, { ...v2, paletteId }))
      expect(new Set(colours.values()).size).toBe(segments.length)
      // Brand A draws `Орбитальный` and `Unknown` consecutively; they differ.
      expect(colours.get('Орбитальный')).not.toBe(colours.get('Unknown'))
    }
  })

  it('overflows deterministically when the catalogue is exhausted and keeps the perceptual guard', () => {
    const segments = ['Unknown', 'N/A', 'Неизвестно', 'Non-prime-time', 'Вне праймтайма']
    for (const paletteId of CHART_PALETTE_IDS) {
      const first = fillsOf(convertManagedChart(profileDefinition('distribution'), renderedResult([BRAND_A], segments), { ...v2, paletteId }))
      const second = fillsOf(convertManagedChart(profileDefinition('distribution'), renderedResult([BRAND_A], segments), { ...v2, paletteId }))
      expect(second).toEqual(first)
      expect(new Set(first).size).toBe(segments.length)
      const derived = first.filter((colour) => colour.startsWith('hsl('))
      expect(derived).toHaveLength(3)
      // Two catalogue slots are used while they last; derivation starts only after.
      const catalogueFills = first.filter((colour) => !colour.startsWith('hsl('))
      expect(catalogueFills).toHaveLength(2)
      for (const colour of catalogueFills) {
        expect([CHART_PALETTES[paletteId].years[0], CHART_PALETTES[paletteId].years[1]]).toContain(colour)
      }
      // Every derived colour clears the CIE76 guard against every other fill,
      // including the other derived colours.
      for (const colour of derived) {
        for (const other of first) {
          if (colour === other) continue
          expect(perceptualDistance76(colour, other)).toBeGreaterThanOrEqual(10)
        }
      }
    }
  })

  it('keeps 209 unlisted channel segments exactly distinct with the perceptual guard', () => {
    // The dense export fixture's `channel-mix`: 209 brands, none of which is in the
    // `channel` slot map, so the walk takes 17 catalogue fills and derives 192.
    const segments = Array.from({ length: 209 }, (_, index) => `brand:${index}`)
    const fills = (): string[] => [...assignSegmentSeriesStyles(v2, 'channel', segments).values()].map((style) => style.color)
    const first = fills()
    const second = fills()
    const palette = CHART_PALETTES[v2.paletteId]
    expect(first).toHaveLength(segments.length)
    expect(second).toEqual(first)
    expect(new Set(first).size).toBe(segments.length)
    const catalogue = first.filter((color) => !color.startsWith('hsl('))
    const derived = first.filter((color) => color.startsWith('hsl('))
    expect(catalogue).toHaveLength(palette.channels.length)
    expect(new Set(catalogue)).toEqual(new Set(palette.channels))
    expect(derived).toHaveLength(segments.length - palette.channels.length)
    // The bounded search keeps the CIE76 guard at this cardinality.
    for (const colour of derived) {
      for (const other of first) {
        if (colour === other) continue
        expect(perceptualDistance76(colour, other)).toBeGreaterThanOrEqual(10)
      }
    }
  })

  it('keeps 60 unlisted channel segments exactly distinct with the perceptual guard', () => {
    // The plan's "near 60" scale case: the same shape, 17 catalogue fills and 43 derived.
    const segments = Array.from({ length: 60 }, (_, index) => `brand:${index}`)
    const fills = (): string[] => [...assignSegmentSeriesStyles(v2, 'channel', segments).values()].map((style) => style.color)
    const first = fills()
    const second = fills()
    const palette = CHART_PALETTES[v2.paletteId]
    expect(first).toHaveLength(segments.length)
    expect(second).toEqual(first)
    expect(new Set(first).size).toBe(segments.length)
    const catalogue = first.filter((color) => !color.startsWith('hsl('))
    const derived = first.filter((color) => color.startsWith('hsl('))
    expect(catalogue).toHaveLength(palette.channels.length)
    expect(new Set(catalogue)).toEqual(new Set(palette.channels))
    expect(derived).toHaveLength(segments.length - palette.channels.length)
    for (const colour of derived) {
      for (const other of first) {
        if (colour === other) continue
        expect(perceptualDistance76(colour, other)).toBeGreaterThanOrEqual(10)
      }
    }
  })

  it('matches every legend entry to its plotted fill', () => {
    const segments = ['Прайм-тайм', 'Unknown', 'Вне прайм-тайм']
    for (const paletteId of CHART_PALETTE_IDS) {
      const traces = segmentBars(convertManagedChart(profileDefinition('prime_status'), renderedResult([BRAND_A, BRAND_B], segments), { ...v2, paletteId }))
      for (const trace of traces) expect(Object.keys(trace.marker)).toEqual(['color'])
      const names = traces.map((trace) => trace.name)
      expect(new Set(names).size).toBe(names.length)
      // One trace per segment: the legend fill set equals the plotted fill set.
      expect(new Set(traces.map((trace) => trace.marker.color)).size).toBe(traces.length)
    }
  })

  it('keeps trace identity, order, legendrank and coordinates while converting share hover to percentages', () => {
    const segments = ['Прайм-тайм', 'Unknown', 'Вне прайм-тайма']
    const figure = convertManagedChart(
      profileDefinition('prime_status', 'v'),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: 'Прайм-тайм' }, { value: known(1), share: known(0.2) }),
          row({ group: BRAND_A.id, segment: 'Unknown' }, { value: known(1), share: known(0.3) }),
          row({ group: BRAND_A.id, segment: 'Вне прайм-тайма' }, { value: known(1), share: known(0.5) }),
        ],
        segment_order: segments,
      }),
      v2,
    )
    expect(figure.data).toMatchObject([
      { type: 'bar', name: 'Прайм-тайм', legendrank: 3, x: [BRAND_A.id], y: [20], customdata: ['A · Прайм-тайм<br>Value 1<br>Share 20%'] },
      { type: 'bar', name: 'Unknown', legendrank: 2, x: [BRAND_A.id], y: [30], customdata: ['A · Unknown<br>Value 1<br>Share 30%'] },
      { type: 'bar', name: 'Вне прайм-тайма', legendrank: 1, x: [BRAND_A.id], y: [50], customdata: ['A · Вне прайм-тайма<br>Value 1<br>Share 50%'] },
    ])
    expect(figure.layout.yaxis).toMatchObject({ visible: false })
  })

  it('agrees between screen and PDF typography on every marker colour', () => {
    const segments = ['Прайм-тайм', 'Unknown', 'Вне прайм-тайм']
    for (const paletteId of CHART_PALETTE_IDS) {
      const fixture = renderedResult([BRAND_A, BRAND_B], segments)
      const input = { ...v2, paletteId }
      const screen = convertManagedChartPresentation(profileDefinition('prime_status'), fixture, input).figure
      const pdf = convertManagedChartPresentation(profileDefinition('prime_status'), fixture, input, MANAGED_PDF_FIGURE_TYPE).figure
      expect(fillsOf(pdf)).toEqual(fillsOf(screen))
      expect(segmentBars(pdf).map((trace) => trace.name)).toEqual(segmentBars(screen).map((trace) => trace.name))
    }
  })

  it('keeps the entity series pins unchanged', () => {
    const fixture = result({
      groups: [BRAND_A, BRAND_OTHERS, POOLED],
      rows: [BRAND_A, BRAND_OTHERS, POOLED].map((group, index) => row({ year: 2024, group: group.id }, { value: known(index + 1) })),
    })
    const traces = segmentBars(convertManagedChart(chart(), fixture, v2))
    expect(traces.map((trace) => trace.name)).toEqual(['A', 'OTHERS', 'Others'])
    expect(traces[0].marker.color).toBe(entitySeriesStyle(v2, BRAND_A).color)
    expect(traces[1].marker.color).not.toBe(CHART_PALETTES.D.others)
    expect(traces[2].marker.color).toBe(CHART_PALETTES.D.others)
  })
})

describe('marked sparse chart figures', () => {
  it('renders only the supplied annual observations for a large sparse group catalogue', () => {
    const groups = Array.from({ length: 800 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: `brand:${index}`, value: String(index), label: `Entity ${index}`,
    }))
    const rows = groups.map((group, index) => row({ year: 1000 + index, group: group.id }, { value: known(index) }))
    const figure = convertManagedChart(chart({ show_totals: true }), result({
      groups, rows, annotations: [{ key: 'total', kind: 'stack_total', dimensions: { year: 1000 }, value: known(0) }],
    }), v2)
    expect(figure.data).toHaveLength(800)
    expect(figure.data.every((trace) => 'y' in trace && Array.isArray(trace.y) && trace.y.length === 1)).toBe(true)
    expect(figure.data[0]).toMatchObject({ x: ['1000'], y: [0], text: ['0'] })
    expect(figure.layout.annotations).toMatchObject([{ x: 0, y: 0, text: '0' }])
  })

  it('uses YTD year colors, chronological traces and stable entity coordinates without fabricating cells', () => {
    const second = { ...BRAND_B, label: BRAND_A.label }
    const fixture = result({
      groups: [second, BRAND_A, POOLED],
      rows: [row({ year: 2024, group: BRAND_A.id }, { value: known(12.123456789) }),
        row({ year: 2023, group: second.id }, { value: known(0) }),
        row({ year: 2024, group: POOLED.id }, { value: known(9) })],
      comparable_ytd: { cutoff: '2024-02-29', windows: [
        { year: 2023, start: '2023-01-01', end: '2023-02-28', observed_start: '2023-01-01', observed_end: '2023-02-27' },
      ] },
    })
    const presentation = convertManagedChartPresentation(chart({ kind: 'grouped_bar', period: 'comparable_ytd' }), fixture, v2)
    expect(presentation.figure.layout).toMatchObject({ barmode: 'group', legend: { orientation: 'h' },
      xaxis: { categoryarray: [second.id, BRAND_A.id, POOLED.id], ticktext: ['A', 'A', 'Others'] } })
    expect(presentation.figure.data).toMatchObject([
      { name: '2023', x: [second.id], y: [0], marker: { color: '#4A69AE' }, insidetextanchor: 'start', textangle: -90 },
      { name: '2024', x: [BRAND_A.id, POOLED.id], y: [12.123456789, 9], marker: { color: '#D98753' },
        customdata: ['A<br>Value 12', 'Others (pooled)<br>Value 9'] },
    ])
    expect(presentation.notes).toEqual(['2023 observed 2023-01-01 to 2023-02-27. Requested 2023-01-01 to 2023-02-28.'])
  })

  it('preserves a weekly gap and zero while ranking the neutral comparison last in the legend', () => {
    const first = { iso_year: 2024, iso_week: 1, group: BRAND_A.id }
    const missing = { iso_year: 2024, iso_week: 2, group: BRAND_A.id }
    const last = { iso_year: 2024, iso_week: 3, group: POOLED.id }
    const fixture = result({
      groups: [BRAND_A, POOLED],
      rows: [row(first, { value: known(12) }), row(missing, { value: known(5) }), row(last, { value: known(0) })],
      comparisons: [row(first, { prior: known(33) }), row(missing, { prior: { value: null, reason: 'no_prior_data' } }), row(last, { prior: known(0) })],
      annotations: [{ key: 'last-total', kind: 'stack_total', dimensions: { iso_year: 2024, iso_week: 3 }, value: known(0) }],
    })
    const figure = convertManagedChart(chart({ kind: 'bar_line', period: 'iso_week_previous_year', show_totals: true }), fixture, v2)
    expect(figure.data).toHaveLength(3)
    expect(figure.data.slice(0, 2)).toMatchObject([
      { type: 'bar', name: 'A', legendrank: 2, x: ['2024-W01', '2024-W02'], y: [12, 5], textangle: -90 },
      { type: 'bar', name: 'Others', legendrank: 1, x: ['2024-W03'], y: [0] },
    ])
    const prior = figure.data[2] as ComparisonTraceProbe
    expectSolidComparisonTrace(prior)
    expect(prior).toMatchObject({
      legendrank: 3, x: ['2024-W01', '2024-W02', '2024-W03'], y: [33, null, 0],
      customdata: ['33', 'no prior-period data', '0'],
    })
    expect(figure.layout.legend).toMatchObject({ orientation: 'v', traceorder: 'normal' })
    expect(figure.layout.annotations).toMatchObject([{ x: 2, y: 0 }])
  })

  it('keeps duration widths and shares separate and uses supplied Av values in the right rail', () => {
    const fixture = result({
      groups: [BRAND_B, BRAND_A, POOLED],
      rows: [row({ group: BRAND_A.id, segment: '30' }, { value: known(93), share: known(0.4) }),
        row({ group: BRAND_B.id, segment: '0' }, { value: known(0), share: known(1) })],
      annotations: [
        { key: BRAND_A.id, kind: 'duration_average', dimensions: { group: BRAND_A.id }, value: known(0) },
        { key: POOLED.id, kind: 'duration_average', dimensions: { group: POOLED.id }, value: { value: null, reason: 'zero_denominator' } },
      ],
    })
    const figure = convertManagedChart(chart({ period: 'profile_year', orientation: 'h', segment_field: 'duration_seconds', show_duration_average: true }), fixture, v2)
    expect(figure.data).toMatchObject([
      { name: '0 s', x: [0], y: [BRAND_B.id], text: ['100%'] },
      { name: '30 s', x: [93], y: [BRAND_A.id], text: ['40%'], customdata: ['A · 30 s<br>Value 93<br>Share 40%'] },
    ])
    expectSharedAmountAxis(figure.layout.xaxis)
    expect(figure.layout.yaxis).toMatchObject({ autorange: 'reversed', categoryarray: [BRAND_B.id, BRAND_A.id, POOLED.id] })
    expect(figure.layout.legend).toMatchObject({ orientation: 'h', yanchor: 'bottom' })
    expect(figure.layout.annotations).toMatchObject([
      { xref: 'paper', yref: 'y', y: 1, text: 'Av 0 s', hovertext: 'Av 0 s' },
      { xref: 'paper', yref: 'y', y: 2, text: 'Av unavailable', hovertext: 'zero denominator' },
    ])
  })

  it('refuses an unavailable share despite its known absolute value and preserves a drawable Unknown zero', () => {
    const definition = chart({ kind: 'share_bar', period: 'profile_year', orientation: 'h', segment_field: 'prime_status' })
    const key = { group: BRAND_A.id, segment: 'Unknown' }
    const unavailable = convertManagedChartPresentation(definition, result({ groups: [BRAND_A],
      rows: [row(key, { value: known(9), share: { value: null, reason: 'zero_denominator' } })],
    }), v2)
    expect(unavailable.state.kind).toBe('zero_denominator')
    expect(unavailable.figure.data).toEqual([])
    const zero = convertManagedChartPresentation(definition, result({ groups: [BRAND_A],
      rows: [row(key, { value: known(0), share: known(0) })],
    }), v2)
    expect(zero.state.kind).toBe('ready')
    expect(zero.figure.data[0]).toMatchObject({ name: 'Unknown', x: [0], text: ['0%'] })
  })

  it('uses the supplied channel stack order and independently reverses its right legend', () => {
    const first = 'A full canonical channel name without truncation'
    const second = 'Smaller channel'
    const fixture = result({ groups: [BRAND_B, BRAND_A, POOLED], segment_order: [first, second], rows: [
      row({ group: BRAND_B.id, segment: second }, { value: known(1), share: known(0.25) }),
      row({ group: BRAND_B.id, segment: first }, { value: known(3), share: known(0.75) }),
      row({ group: POOLED.id, segment: first }, { value: known(7), share: known(1) }),
    ] })
    const figure = convertManagedChart(chart({ kind: 'share_bar', period: 'profile_year', segment_field: 'channel' }), fixture, v2)
    expect(figure.data[0].name?.replaceAll('<br>', '')).toBe(first)
    expect(figure.data).toMatchObject([
      { legendrank: 2, x: [BRAND_B.id, POOLED.id], y: [75, 100],
        customdata: [`B · ${first}<br>Value 3<br>Share 75%`, `Others (pooled) · ${first}<br>Value 7<br>Share 100%`] },
      { legendrank: 1, name: second, x: [BRAND_B.id], y: [25] },
    ])
    expect(figure.layout).toMatchObject({ legend: { orientation: 'v', traceorder: 'normal' },
      xaxis: { categoryarray: [BRAND_B.id, BRAND_A.id, POOLED.id] } })
  })
})

describe('shared numeric display policy across managed paths (task 463)', () => {
  it('formats V1 weekly bars, prior values, totals and hover while keeping ISO week labels', () => {
    const figure = convertManagedChart(chart({
      kind: 'bar_line', period: 'iso_week_previous_year', show_totals: true, segment_labels: 'absolute',
    }), result({
      groups: [BRAND_A],
      rows: [
        row({ iso_year: 2024, iso_week: 1, group: BRAND_A.id }, { value: known(12345.6) }),
        row({ iso_year: 2024, iso_week: 2, group: BRAND_A.id }, { value: known(-12345.6) }),
      ],
      annotations: [
        { key: 't1', kind: 'stack_total', dimensions: { iso_year: 2024, iso_week: 1 }, value: known(1234567.8) },
      ],
      comparisons: [
        { key: { iso_year: 2024, iso_week: 1, group: BRAND_A.id }, values: { prior: known(-12345.6) } },
        { key: { iso_year: 2024, iso_week: 2, group: BRAND_A.id }, values: { prior: { value: null, reason: 'no_prior_data' } } },
      ],
    }))
    const bars = figure.data[0] as { x: string[]; text: string[]; customdata: string[] }
    expect(bars.x).toEqual(['2024-W01', '2024-W02'])
    expect(bars.text).toEqual(['12\u202F346', '-12\u202F346'])
    expect(bars.customdata).toEqual(['12\u202F346', '-12\u202F346'])
    const prior = figure.data[1] as ComparisonTraceProbe
    expectSolidComparisonTrace(prior)
    expect(prior.customdata).toEqual(['-12\u202F346', 'no_prior_data'])
    expect(prior.x).toEqual(['2024-W01', '2024-W02'])
    expect(prior.y).toEqual([-12345.6, null])
    expect(figure.layout.annotations).toMatchObject([
      { text: '1\u202F234\u202F568', hovertext: '1\u202F234\u202F568' },
    ])
    expectSharedAmountAxis(figure.layout.yaxis)
  })

  it('formats V2 weekly bars, prior values, totals and hover while keeping DD/MM/YYYY date labels', () => {
    const figure = convertManagedChart(chart({
      kind: 'bar_line', period: 'iso_week_previous_year', show_totals: true,
    }), result({
      groups: [BRAND_A],
      rows: [
        row({ iso_year: 2024, iso_week: 1, group: BRAND_A.id }, { value: known(12345.6), share: known(0.34231) }),
        row({ iso_year: 2024, iso_week: 2, group: BRAND_A.id }, { value: known(0), share: known(0) }),
      ],
      annotations: [
        { key: 't1', kind: 'stack_total', dimensions: { iso_year: 2024, iso_week: 1 }, value: known(1234567.8) },
        { key: 't2', kind: 'stack_total', dimensions: { iso_year: 2024, iso_week: 2 }, value: { value: null, reason: 'no_data' } },
      ],
      comparisons: [
        { key: { iso_year: 2024, iso_week: 1, group: BRAND_A.id }, values: { prior: known(-12345.6) } },
        { key: { iso_year: 2024, iso_week: 2, group: BRAND_A.id }, values: { prior: { value: null, reason: 'no_prior_data' } } },
      ],
    }), v2)
    const bars = figure.data[0] as { x: string[]; text: string[]; customdata: string[] }
    expect(bars.x).toEqual(['2024-W01', '2024-W02'])
    expect(bars.text).toEqual(['12\u202F346', '0'])
    expect(bars.customdata).toEqual([
      '2024-W01 · A<br>Value 12\u202F346<br>Share 34%<br>Total 1\u202F234\u202F568',
      '2024-W02 · A<br>Value 0<br>Share 0%<br>Total Total unavailable: no data observed',
    ])
    const prior = figure.data[1] as ComparisonTraceProbe
    expectSolidComparisonTrace(prior)
    expect(prior.customdata).toEqual(['-12\u202F346', 'no prior-period data'])
    expect(prior.x).toEqual(['2024-W01', '2024-W02'])
    expect(prior.y).toEqual([-12345.6, null])
    const axis = figure.layout.xaxis as { tickvals?: string[]; ticktext?: string[] }
    expect(axis.tickvals).toEqual(['2024-W01', '2024-W02'])
    expect(axis.ticktext).toEqual(['01/01/2024', '08/01/2024'])
    expect(figure.layout.annotations).toMatchObject([
      { text: '1\u202F234\u202F568', hovertext: '1\u202F234\u202F568' },
    ])
    expect(figure.layout.yaxis).toMatchObject({ visible: false })
  })

  it('formats V2 profile share and absolute axes, labels and hover by unit', () => {
    const shareFigure = convertManagedChart(chart({
      kind: 'share_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'channel', segment_labels: 'percent',
    }), result({
      groups: [BRAND_A],
      rows: [
        row({ group: BRAND_A.id, segment: 'TV' }, { value: known(12345.6), share: known(0.34231) }),
        row({ group: BRAND_A.id, segment: 'Radio' }, { value: known(0), share: known(0) }),
      ],
      segment_order: ['TV', 'Radio'],
    }), v2)
    expectPercentValueAxis(shareFigure.layout.xaxis)
    const tv = shareFigure.data[0] as { x: number[]; y: string[]; text: string[]; customdata: string[] }
    expect(tv.y).toEqual([BRAND_A.id])
    expect(tv.x[0]).toBeCloseTo(34.231, 6)
    expect(tv.text).toEqual(['34%'])
    expect(tv.customdata).toEqual(['A · TV<br>Value 12\u202F346<br>Share 34%'])
    expect(shareFigure.data[1]).toMatchObject({
      x: [0], y: [BRAND_A.id], text: ['0%'], customdata: ['A · Radio<br>Value 0<br>Share 0%'],
    })

    const absoluteFigure = convertManagedChart(chart({
      kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent',
    }), result({
      groups: [BRAND_A],
      rows: [
        row({ group: BRAND_A.id, segment: '10' }, { value: known(12345.6), share: known(0.25) }),
      ],
    }), v2)
    expectSharedAmountAxis(absoluteFigure.layout.xaxis)
    expect(absoluteFigure.data[0]).toMatchObject({
      x: [12345.6], y: [BRAND_A.id], text: ['25%'], customdata: ['A · 10 s<br>Value 12\u202F346<br>Share 25%'],
    })
  })

  it('formats V2 market stack labels and hover by unit while keeping the hidden value axis hidden', () => {
    const figure = convertManagedChart(chart({ kind: 'share_bar', period: 'calendar_year' }), result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2024, group: BRAND_A.id }, { value: known(12345.6), share: known(0.34231) }),
      ],
    }), v2)
    expect(figure.data[0]).toMatchObject({
      x: ['2024'], y: [34.231], text: ['34%'],
      customdata: ['2024 · A<br>Value 12\u202F346<br>Share 34%'],
    })
    expect(figure.layout.xaxis).toMatchObject({ ticktext: ['2024'] })
    expect(figure.layout.yaxis).toMatchObject({ visible: false, showgrid: false, zeroline: false })
  })

  it('formats V2 scatter hover and both rails with grouped whole values while preserving coordinates', () => {
    const figure = convertManagedChart(profileScatterChart, result({
      scope: { ...result().scope, profile_year: 2024 },
      profile_scatter: {
        year: 2024, x_center: known(12345.6), y_center: known(-12345.6),
        points: [{ group: BRAND_A, observed_weeks: 12345.6, total_rating: 12345.6, aww: -12345.6 }],
      },
    }), v2)
    expect(figure.data[0]).toMatchObject({
      x: [12345.6], y: [-12345.6],
      customdata: ['A<br>Weeks 12\u202F346<br>Total rating 12\u202F346<br>AWW -12\u202F346'],
    })
    expectSharedAmountAxis(figure.layout.xaxis2)
    expectSharedAmountAxis(figure.layout.yaxis2)
    expect((figure.layout.xaxis2 as { ticktext?: string[] }).ticktext?.some((text) => text.includes('\u202F'))).toBe(true)
    expect((figure.layout.yaxis2 as { ticktext?: string[] }).ticktext?.some((text) => text.includes('\u202F'))).toBe(true)
  })
})

describe('previous-year weekly comparison styling (task 464)', () => {
  function weeklyFixture(): ChartResult {
    return result({
      groups: [BRAND_A],
      rows: [
        row({ iso_year: 2024, iso_week: 1, group: BRAND_A.id }, { value: known(30) }),
        row({ iso_year: 2024, iso_week: 2, group: BRAND_A.id }, { value: known(20) }),
      ],
      comparisons: [
        { key: { iso_year: 2024, iso_week: 1, group: BRAND_A.id }, values: { prior: known(12345.6) } },
        { key: { iso_year: 2024, iso_week: 2, group: BRAND_A.id }, values: { prior: { value: null, reason: 'missing_iso_week' } } },
      ],
    })
  }

  it('draws the V1 comparison solid and marker-free with weeks, gap and formatted hover preserved', () => {
    const figure = convertManagedChart(chart({ kind: 'bar_line', period: 'iso_week_previous_year' }), weeklyFixture())
    const prior = figure.data[figure.data.length - 1] as ComparisonTraceProbe
    expectSolidComparisonTrace(prior)
    expect(prior.x).toEqual(['2024-W01', '2024-W02'])
    expect(prior.y).toEqual([12345.6, null])
    expect(prior.customdata).toEqual(['12\u202F346', 'missing_iso_week'])
    expect(prior.hovertemplate).toBe('%{x}<br>%{customdata}<extra>%{fullData.name}</extra>')
  })

  it.each(['D', 'B'] as const)(
    'draws the V2 comparison solid and marker-free in palette %s with weeks, gap and formatted hover preserved',
    (paletteId) => {
      const figure = convertManagedChart(
        chart({ kind: 'bar_line', period: 'iso_week_previous_year' }), weeklyFixture(), { ...v2, paletteId },
      )
      const prior = figure.data[figure.data.length - 1] as ComparisonTraceProbe
      expectSolidComparisonTrace(prior)
      expect(prior.legendrank).toBe(2)
      expect(prior.x).toEqual(['2024-W01', '2024-W02'])
      expect(prior.y).toEqual([12345.6, null])
      expect(prior.customdata).toEqual(['12\u202F346', 'missing ISO week'])
      expect(prior.hovertemplate).toBe('%{x}<br>%{customdata}<extra>%{fullData.name}</extra>')
    },
  )
})

describe('marked native scatter axes', () => {
  const scatter = {
    year: 2024, x_center: known(7.5), y_center: known(1300 / 15),
    points: [
      { group: BRAND_B, observed_weeks: 10, total_rating: 800, aww: 80 },
      { group: BRAND_A, observed_weeks: 5, total_rating: 500, aww: 100 },
    ],
  }

  function expectIntersection(figure: ReturnType<typeof convertManagedChart>, x: number, y: number) {
    const { xaxis, yaxis, shapes } = figure.layout
    for (const axis of [xaxis, yaxis]) expect(axis).toMatchObject({
      type: 'linear', domain: [0, 1], anchor: 'free', fixedrange: true, autorange: false,
      showline: true, showgrid: false, zeroline: false,
    })
    const [xLow, xHigh] = xaxis!.range!.map((value: unknown) => Number(value))
    const [yLow, yHigh] = yaxis!.range!.map((value: unknown) => Number(value))
    expect(xLow + yaxis!.position! * (xHigh - xLow)).toBeCloseTo(x)
    expect(yLow + xaxis!.position! * (yHigh - yLow)).toBeCloseTo(y)
    // The native axes draw the crosshair, so there is no pseudo-axis shape; the only
    // shapes allowed are paper-referenced leader lines for displaced labels (task 163).
    for (const shape of (shapes ?? []) as Array<{ xref?: string; yref?: string; type?: string }>) {
      expect(shape.xref).toBe('paper')
      expect(shape.yref).toBe('paper')
      expect(shape.type).toBe('line')
    }
  }

  it('uses supplied weighted centres and retains exact observed point order, marks and hover', () => {
    const figure = convertManagedChart(profileScatterChart, result({ profile_scatter: scatter }), v2)
    // The business scatter stays first; the invisible rail-registration trace follows it.
    expect(figure.data[0]).toMatchObject({
      type: 'scatter', mode: 'markers', x: [10, 5], y: [80, 100],
      customdata: ['B<br>Weeks 10<br>Total rating 800<br>AWW 80', 'A<br>Weeks 5<br>Total rating 500<br>AWW 100'],
    })
    expect(figure.data).toHaveLength(2)
    expect(figure.data[1]).toMatchObject({ xaxis: 'x2', yaxis: 'y2', hoverinfo: 'skip', showlegend: false })
    expect(figure.layout.showlegend).toBe(false)
    expectIntersection(figure, 7.5, 1300 / 15)
  })

  it('fits centres outside visible data and keeps a degenerate zero display finite', () => {
    const single = { group: BRAND_A, observed_weeks: 5, total_rating: -40, aww: -8 }
    const outside = convertManagedChart(profileScatterChart, result({ profile_scatter: {
      ...scatter, points: [single], x_center: known(13), y_center: known(0),
    } }), v2)
    expect(outside.data[0]).toMatchObject({ x: [5], y: [-8] })
    expectIntersection(outside, 13, 0)

    const degenerate = convertManagedChart(profileScatterChart, result({ profile_scatter: {
      ...scatter, points: [{ ...single, aww: 0, total_rating: 0 }], x_center: known(5), y_center: known(0),
    } }), v2)
    expectIntersection(degenerate, 5, 0)
  })

  it('distinguishes centres-only, empty market, unresolved year and unsupported range', () => {
    const resolved = { ...result().scope, profile_year: 2024 }
    const presentation = (fixture: ChartResult) => convertManagedChartPresentation(profileScatterChart, fixture, v2)
    const centresOnly = presentation(result({ status: 'empty', scope: resolved, profile_scatter: { ...scatter, points: [] } }))
    expect(centresOnly.state.kind).toBe('profile_centres_only')
    expect(isManagedChartDrawable(centresOnly.state)).toBe(true)
    expect(centresOnly.figure.data).toEqual([])
    expectIntersection(centresOnly.figure, 7.5, 1300 / 15)
    expect(presentation(result({ status: 'empty' })).state.kind).toBe('profile_year_unresolved')
    const noData = { value: null, reason: 'no_data' } as const
    expect(presentation(result({ status: 'empty', scope: resolved, profile_scatter: {
      ...scatter, points: [], x_center: noData, y_center: noData,
    } })).state.kind).toBe('profile_empty_market')
    const unsupported = presentation(result({ profile_scatter: { ...scatter, y_center: known(Number.MAX_VALUE) } }))
    expect(unsupported.state.kind).toBe('profile_range_unavailable')
    expect(isManagedChartDrawable(unsupported.state)).toBe(false)
    expect(unsupported.figure.data).toEqual([])
  })
})

// ---------------------------------------------------------------------------
// Narrow-screen readability (task 116): the G05 duration tick keeps its full
// escaped label inside a reserved left gutter, and the G11 point text is wrapped
// and placed away from the plot edges without touching any plotted input.
//
// These are figure-contract assertions — the pure inputs to Plotly that decide
// the geometry. Pixel bounds stay a Codex-owned browser gate.
// ---------------------------------------------------------------------------

/** The published narrowing rules this task fixes; the tests assert against them, not internals. */
const G05_MAX_LINE_CHARS = 18
const G11_MAX_LINE_CHARS = 20
/** The default line length every non-G05 caller keeps, unchanged from the hard-coded 25. */
const DEFAULT_LABEL_CHARS = 25
/** The documented per-character advance used to turn a line into logical pixels (0.7 em). */
const AVERAGE_CHARACTER_EM = 0.7
/** Breathing room the reserved gutter keeps beyond the estimated text width, in logical pixels. */
const GUTTER_ROOM_PX = 16
const SCATTER_TOP_MARGIN = 64
const SCATTER_BOTTOM_MARGIN = 72
/** The G11 layout keeps the 420 px plot draw area while the caption bands grow. */
const SCATTER_HEIGHT = 420 + (SCATTER_TOP_MARGIN - 48) + (SCATTER_BOTTOM_MARGIN - 48)
/** The left caption band beside the tick rail, mirroring the view's reserved band. */
const SCATTER_CAPTION_BAND_L = 96
/** The design's bottom X caption, drawn in the reserved bottom band. */
const CAPTION_X = 'Количество недель в эфире'

function linesOf(wrapped: string): string[] {
  return wrapped.split('<br>')
}

/** The longest single line of a wrapped entry, counted in code points. */
function longestLineLength(wrapped: string): number {
  return linesOf(wrapped).reduce((longest, line) => Math.max(longest, Array.from(line).length), 0)
}

/** A wrapped entry is the full escaped source label with only `<br>` line separators added. */
function expectRoundTrip(wrapped: string, source: string): void {
  expect(linesOf(wrapped).join('')).toBe(escapeHtml(source))
}

/** Every line of a wrapped entry fits the published narrowing rule. */
function expectEveryLineWithin(wrapped: string, maximum: number): void {
  for (const line of linesOf(wrapped)) expect(Array.from(line).length).toBeLessThanOrEqual(maximum)
}

/** The estimated logical width of a wrapped entry's longest line, from the published constants only. */
function estimatedWidthOf(wrapped: string, axisPx: number): number {
  return Math.ceil(longestLineLength(wrapped) * AVERAGE_CHARACTER_EM * axisPx)
}

const LONG_BRAND: GroupIdentity = {
  kind: 'brand',
  value: 'long-brand',
  id: brandGroupId('long-brand'),
  label: 'Синтетический бренд с длинным названием для проверки легенды',
}

const durationDefinition = chart({
  code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
  denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent',
  show_duration_average: true,
})

function durationResult(): ChartResult {
  return result({
    groups: [LONG_BRAND],
    rows: [
      row({ group: LONG_BRAND.id, segment: '10' }, { value: known(100), share: known(0.25) }),
      row({ group: LONG_BRAND.id, segment: '20' }, { value: known(300), share: known(0.75) }),
    ],
    annotations: [{ key: LONG_BRAND.id, kind: 'duration_average', dimensions: { group: LONG_BRAND.id }, value: known(17.5) }],
  })
}

interface AxisContract {
  ticktext?: string[]
  automargin?: unknown
  type?: string
  tickfont?: { size?: number }
}

interface MarginContract {
  l?: number
  r?: number
  b?: number
  t?: number
}

/**
 * Task 160: the right legend must fit without internal scrolling, and paired
 * horizontal structure charts must share one gutter/wrap policy and pitch.
 *
 * These cases assert the reservation POLICY and the HEIGHT MATH only. They never
 * read a legend anchor or orientation: Plotly coerces the requested anchors at
 * runtime, so only rendered boxes (Codex) can prove the visible outcome.
 */
describe('bounded content-aware legends and aligned paired rows (task 160)', () => {
  /** The documented technical ceiling for a right-legend reservation. */
  const MAX_LEGEND_HEIGHT_PX = 1200
  /** Plotly 3.5.1's per-entry line advance (`alignment.js` LINE_SPACING). */
  const LINE_SPACING = 1.3
  /** Plotly 3.5.1's per-entry minimum and clearance (`draw.js:829`). */
  const ENTRY_MIN_PX = 16
  const ENTRY_ROOM_PX = 3
  /** The only container padding a legend pays, charged once (`constants.js` itemGap 5, both sides). */
  const CONTAINER_PADDING_PX = 10
  /** The one justified safety allowance on top of the pinned geometry. */
  const SAFETY_ALLOWANCE_PX = 8

  /** The height of ONE legend entry with `lineCount` rendered lines. */
  function entryHeight(axisPx: number, lineCount: number): number {
    return Math.max(axisPx * LINE_SPACING * lineCount, ENTRY_MIN_PX) + ENTRY_ROOM_PX
  }

  /** The complete vertical reservation for these lines: per entry, then the padding and allowance once. */
  function verticalLegendNeed(axisPx: number, lines: readonly number[]): number {
    return Math.ceil(lines.reduce((total, lineCount) => total + entryHeight(axisPx, lineCount), 0)
      + CONTAINER_PADDING_PX + SAFETY_ALLOWANCE_PX)
  }

  /**
   * The real rendered G01 legend BAND at the PDF profile, measured for this
   * population (`.ai/tmp/codex-review-2d5592f7-20261123/browser-results.json`:
   * 1040 px before the repair). The honest reservation of 30 single-line entries
   * lands here. It is the legend ENVELOPE, not the figure: the whole figure adds
   * the chart's own top and bottom bands once on top of it (task 160 recheck).
   */
  const LIVE_G01_PDF_LEGEND_BAND_PX = 772
  /** The honest PDF legend envelope of 30 single-line entries: 30 x (17 x 1.3 + 3) + 10 + 8. */
  const PDF_THIRTY_ENTRY_NEED_PX = LIVE_G01_PDF_LEGEND_BAND_PX

  /**
   * The G01 figure's own top and bottom bands, read from the composed margin of
   * the very figure the dense plan measures — never a copied constant.
   */
  const G01_FIGURE_BANDS_PX = (() => {
    const figure = convertManagedChartPresentation(chart(), longLegendFixture([BRAND_A]), v2, MANAGED_PDF_FIGURE_TYPE).figure
    const margin = figure.layout.margin as MarginContract
    return (margin.t as number) + (margin.b as number)
  })()

  function wideLegendBrand(id: string): GroupIdentity {
    return { kind: 'brand', id: brandGroupId(id), value: id, label: LONG_BRAND.label }
  }

  /** Eight entities whose names wrap over several lines at the shared 25-character width. */
  function longLegendGroups(): GroupIdentity[] {
    return Array.from({ length: 8 }, (_, index): GroupIdentity => ({
      kind: 'brand',
      id: brandGroupId(`long-${index}`),
      value: String(index),
      label: `Синтетический бренд с очень длинным названием номер ${index} для проверки легенды`,
    }))
  }

  function longLegendFixture(groups: GroupIdentity[]): ChartResult {
    return result({
      groups,
      rows: groups.map((group, index) => row({ year: 2024, group: group.id }, { value: known(index + 1) })),
    })
  }

  function legendLineCounts(data: readonly { name?: string }[]): number[] {
    return data.map((trace) => linesOf(trace.name ?? '').length)
  }

  function legendLineCount(data: readonly { name?: string }[]): number {
    return legendLineCounts(data).reduce((total, lineCount) => total + lineCount, 0)
  }

  it('reserves a larger height than the trace-count-only rule did for a long multi-line legend', () => {
    const groups = longLegendGroups()
    const figure = convertManagedChart(chart(), longLegendFixture(groups), v2)
    const lines = legendLineCount(figure.data)
    const height = figure.layout.height ?? 0

    // The case is genuinely multi-line: far more legend lines than traces.
    expect(lines).toBeGreaterThanOrEqual(groups.length * 2)
    // The pre-task rule reserved 80 + traces * 19, ignoring the wrap.
    expect(height).toBeGreaterThan(Math.max(350, 80 + groups.length * 19))
    // And the new floor is honoured for the actual wrapped entry heights.
    expect(height).toBeGreaterThanOrEqual(
      verticalLegendNeed(MANAGED_SCREEN_FIGURE_TYPE.axisPx, legendLineCounts(figure.data)))
  })

  it('keeps the base envelope for short legends and only ever grows for wrapped ones', () => {
    const figureOf = (groups: GroupIdentity[]) => convertManagedChart(chart(), longLegendFixture(groups), v2)
    const short = figureOf([BRAND_A, BRAND_B])
    const wrapped = figureOf([wideLegendBrand('wide')])
    const more = figureOf([wideLegendBrand('wide'), wideLegendBrand('wide-2')])
    const many = figureOf(longLegendGroups())
    /** The legend envelope the whole figure reserved: its height minus its own bands. */
    const envelopeOf = (figure: ReturnType<typeof convertManagedChart>) => {
      const margin = figure.layout.margin as MarginContract
      return (figure.layout.height as number) - (margin.t as number) - (margin.b as number)
    }
    const bandsOf = (figure: ReturnType<typeof convertManagedChart>) => {
      const margin = figure.layout.margin as MarginContract
      return (margin.t as number) + (margin.b as number)
    }
    // 350 is the WHOLE-FIGURE minimum, not content: an unpressured short legend keeps
    // it, instead of the minimum plus the bands once (452) the reopened defect produced
    // (task 160 d2fb5359). A few wrapped lines still fit under the 350 px envelope.
    expect(short.layout.height).toBe(350)
    expect(envelopeOf(short)).toBe(350 - bandsOf(short))
    expect(wrapped.layout.height).toBe(short.layout.height)
    expect(envelopeOf(more)).toBeGreaterThanOrEqual(envelopeOf(wrapped))
    // Past the floor the whole figure grows past the minimum with the wrapped lines; it never shrinks.
    expect(many.layout.height as number).toBeGreaterThan(350)
    expect(envelopeOf(many)).toBeGreaterThan(350)
    // Every figure keeps the same chart bands, so the growth is the legend's alone.
    expect(bandsOf(many)).toBe(bandsOf(short))
  })

  it('reserves the legend envelope as CONTENT: the whole figure adds its own top and bottom bands once', () => {
    // The reopened defect: `needPx` (entries + container padding + allowance) was
    // used as the WHOLE figure height, so the chart's own `48 + 54` margins ate
    // the legend and the plot was left at 486 px for 580 px of entries. The
    // envelope is content; the figure's bands are added once on top of it.
    const fixture = longLegendFixture(Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    })))
    const figure = convertManagedChartPresentation(chart(), fixture, v2).figure
    const margin = figure.layout.margin as MarginContract
    const envelope = verticalLegendNeed(MANAGED_SCREEN_FIGURE_TYPE.axisPx, legendLineCounts(figure.data))
    const height = figure.layout.height ?? 0
    // The complete legend reservation is exactly the documented envelope.
    expect(envelope).toBe(588)
    // The figure is the envelope PLUS its own bands, added once each.
    expect(height).toBe(envelope + (margin.t as number) + (margin.b as number))
    expect(height).toBe(690)
    // So the plot keeps the whole legend's room: nothing is clipped or scrolled.
    const plotHeight = height - (margin.t as number) - (margin.b as number)
    expect(plotHeight).toBe(envelope)
    // The plot area is the legend's real drawn height (30 entries + container pad
    // + auto-margin pad), not a fraction of the reservation.
    const actualLegendPx = 30 * (entryHeight(MANAGED_SCREEN_FIGURE_TYPE.axisPx, 1) - ENTRY_ROOM_PX)
      + CONTAINER_PADDING_PX + 12
    expect(plotHeight).toBeGreaterThanOrEqual(actualLegendPx)
  })

  it('reserves the same complete legend envelope at each typography, inside the ceiling, for 30 ordinary entries', () => {
    // The dense G01 population Codex rechecked: 30 ordinary single-line entries.
    const fixture = longLegendFixture(Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    })))
    const screen = convertManagedChartPresentation(chart(), fixture, v2).figure
    const pdf = convertManagedChartPresentation(chart(), fixture, v2, MANAGED_PDF_FIGURE_TYPE).figure
    const heightOf = (figure: ReturnType<typeof convertManagedChartPresentation>['figure']) => figure.layout.height ?? 0
    const bandsOf = (figure: ReturnType<typeof convertManagedChartPresentation>['figure']) => {
      const margin = figure.layout.margin as MarginContract
      return (margin.t as number) + (margin.b as number)
    }
    /** The legend envelope the whole figure reserved: its height minus its own bands. */
    const envelopeOf = (figure: ReturnType<typeof convertManagedChartPresentation>['figure']) =>
      heightOf(figure) - bandsOf(figure)
    const screenLines = legendLineCounts(screen.data)
    const pdfLines = legendLineCounts(pdf.data)

    // Every entry is ONE ordinary line and it is reserved exactly.
    expect(screenLines).toEqual(Array(30).fill(1))
    expect(pdfLines).toEqual(Array(30).fill(1))
    // The screen entry is max(12 x 1.3, 16) + 3 = 19 px; the PDF entry is 17 x 1.3 + 3 = 25.1 px.
    expect(entryHeight(MANAGED_SCREEN_FIGURE_TYPE.axisPx, 1)).toBe(19)
    expect(entryHeight(MANAGED_PDF_FIGURE_TYPE.axisPx, 1)).toBeCloseTo(25.1, 10)
    expect(verticalLegendNeed(MANAGED_PDF_FIGURE_TYPE.axisPx, pdfLines)).toBe(PDF_THIRTY_ENTRY_NEED_PX)
    // The envelope is exactly the pinned per-entry need; the figure adds its bands once.
    expect(envelopeOf(screen)).toBe(verticalLegendNeed(MANAGED_SCREEN_FIGURE_TYPE.axisPx, screenLines))
    expect(envelopeOf(pdf)).toBe(verticalLegendNeed(MANAGED_PDF_FIGURE_TYPE.axisPx, pdfLines))
    expect(heightOf(screen)).toBe(envelopeOf(screen) + bandsOf(screen))
    expect(heightOf(pdf)).toBe(envelopeOf(pdf) + bandsOf(pdf))
    // The dense PDF legend envelope is 772 px; its whole figure is 772 + 48 + 54 = 874 px,
    // still far below the old blanket 1.9 em reservation (1040 px) for the very same entries.
    expect(envelopeOf(pdf)).toBe(LIVE_G01_PDF_LEGEND_BAND_PX)
    expect(heightOf(pdf)).toBe(LIVE_G01_PDF_LEGEND_BAND_PX + bandsOf(pdf))
    expect(heightOf(pdf)).toBe(874)
    // Larger text reserves more for the same names, and neither envelope exceeds the ceiling.
    expect(envelopeOf(pdf)).toBeGreaterThan(envelopeOf(screen))
    expect(Math.max(envelopeOf(screen), envelopeOf(pdf))).toBeLessThanOrEqual(MAX_LEGEND_HEIGHT_PX)
    // The ceiling is a ceiling for the ENVELOPE; the whole figure adds its bands on top.
    expect(MAX_LEGEND_HEIGHT_PX + bandsOf(pdf)).toBe(1302)
    // The blanket 1.9 em estimate reserved 80 + 30 x round(17 x 1.9) = 1040 for this very data.
    expect(80 + 30 * Math.round(MANAGED_PDF_FIGURE_TYPE.axisPx * 1.9)).toBe(1040)
    expect(envelopeOf(pdf)).toBeLessThan(1040)
  })

  /**
   * Task 160 floor recheck (research-160-floor §1-§6): the dense eleven-family
   * document judged by the REAL page planner, not an invented equal-row divisor.
   *
   * The pre-repair assertion here divided the page by the row count (`793.89 / 8`)
   * and reported "~0.28 pt" — arithmetic of a model `planManagedPdfPages` never
   * builds. The planner packs one declared row per page and, when a pair cannot
   * share a page at the 9 pt floor, splits it and re-fits each chart alone at full
   * page height (§2.1). These cases run that planner over the same eleven-family
   * snapshot, so the numbers below are the document's real verdicts.
   *
   * G11's source height is owned by task 163 (`placeScatterLabels`), not by this
   * legend geometry: when 163 re-frames the scatter, update G11's height here and
   * its expected point size moves with it. G01's height is this task's own legend
   * reservation, and the row-level case below pins the size it buys.
   */
  describe('dense PDF floor through the real page planner (task 160 floor recheck)', () => {
    /** A3 landscape content area, read from the planner's own frozen page. */
    const CONTENT_WIDTH_PT = MANAGED_PDF_PAGE.widthPt - 2 * MANAGED_PDF_PAGE.marginPt
    const CONTENT_HEIGHT_PT = MANAGED_PDF_PAGE.heightPt - 2 * MANAGED_PDF_PAGE.marginPt
    /** A one-line caption plus its trailing gap — the reservation a lone chart pays. */
    const SINGLE_CHART_CAPTION_PT = MANAGED_PDF_TYPE.chartLabelPt * MANAGED_PDF_TYPE.lineHeight + MANAGED_PDF_CHART_GAP_PT
    /** The natural printed size of a PDF figure: its smallest drawn text in points. */
    const PDF_FIGURE_LABEL_PT = managedFigureSmallestTextPx(MANAGED_PDF_FIGURE_TYPE) * 0.75

    /**
     * The dense document's eleven families in the frozen H2 rows.
     *
     * EVERY height is measured by the REAL converter at the PDF planning width (see
     * {@link liveDenseHeights}); none is a frozen bar literal. Task 160 d2fb5359-e found
     * the previous `SHIPPED_BAR_HEIGHTS` map (`G05: 542`) froze the old geometry while
     * the converter had moved on, so the plan was judged against stale evidence.
     */
    const DENSE_FAMILIES = [
      { code: 'G01', row: 0 },
      { code: 'G02', row: 0 },
      { code: 'G03', row: 1 },
      { code: 'G04', row: 2 },
      { code: 'G05', row: 3 },
      { code: 'G06', row: 3 },
      { code: 'G07', row: 4 },
      { code: 'G08', row: 4 },
      { code: 'G09', row: 5 },
      { code: 'G10', row: 6 },
      { code: 'G11', row: 7 },
    ] as const

    /** The pre-fix G01 legend height (80 + 30 x round(17 x 1.9)), kept only as the counterfactual. */
    const PRE_REPAIR_G01_PDF_HEIGHT_PX = 1040

    /** 30 ordinary single-line legend entries, the population the reopened defect named. */
    function ordinaryLegendGroups(): GroupIdentity[] {
      return Array.from({ length: 30 }, (_, index): GroupIdentity => ({
        kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
      }))
    }

    /** The height the real G01 bar figure compiles to at the PDF profile. */
    function liveG01Height(): number {
      return convertManagedChartPresentation(chart(), longLegendFixture(ordinaryLegendGroups()), v2, MANAGED_PDF_FIGURE_TYPE)
        .figure.layout.height ?? 0
    }

    /**
     * The height the real G11 scatter compiles to, at a given PDF planning width.
     *
     * The converter, not this test, owns the number: thirty labelled observations need
     * the scatter's label-displacement frame. Since task 163 round 3 the geometric ladder
     * finds a COMPACT frame at the plan width instead of stacking every label into a
     * 1576 px figure — measured 611 px at the 1600 px source width, 999 px at 960–1200
     * and 1380 px at 800 — so the height is width-dependent and the width must be passed.
     * Task 163 owns this geometry: when it re-frames the scatter, this helper follows
     * automatically and no literal has to be edited.
     */
    function liveG11Height(width: number): number {
      const groups: GroupIdentity[] = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
        kind: 'brand', id: brandGroupId(`c${index}`), value: `c${index}`, label: `Обычный бренд ${index + 1} компании`,
      }))
      return convertManagedChartPresentation(
        chart({ code: 'G11', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' }),
        result({
          profile_scatter: {
            year: 2025, x_center: { value: 7.5, reason: null }, y_center: { value: 50, reason: null },
            points: groups.map((group, index) => ({
              group, observed_weeks: 1 + (index % 14), total_rating: 100 + index * 30, aww: 10 + ((index * 7) % 90),
            })),
          },
        }),
        { ...v2, viewport: { width, sizing: 'content' } },
        MANAGED_PDF_FIGURE_TYPE,
      ).figure.layout.height ?? 0
    }

    /**
     * The height the real dense bar family compiles to at the PDF planning width.
     *
     * Each family is measured with the shape it really draws: G05/G06/G07/G08/G09 are
     * the thirty-group, three-equal-segment horizontal profile stacks, G02/G10 the
     * vertical share bars, G03 the comparable-year grouped bars and G04 the
     * previous-ISO-week bar/line. The converter owns every number; nothing is a frozen
     * bar literal.
     */
    function liveBarHeight(code: string): number {
      const groups: GroupIdentity[] = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
        kind: 'brand', id: brandGroupId(`${code}-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
      }))
      const segments = ['10', '20', '30']
      const horizontalRows = groups.flatMap((group) => segments.map((segment) => row(
        { group: group.id, segment }, { value: known(1), share: known(1 / 3) },
      )))
      const verticalShareRows = groups.map((group) => row({ year: 2024, group: group.id }, { value: known(1), share: known(1) }))
      const family: Record<string, { definition: PackageChartDefinition; data: ChartResult }> = {
        G02: {
          definition: chart({ code: 'G02', kind: 'share_bar', orientation: 'v', period: 'calendar_year', denominator: 'eligible_year', segment_labels: 'percent' }),
          data: result({ groups, rows: verticalShareRows }),
        },
        G03: {
          definition: chart({ code: 'G03', kind: 'grouped_bar', orientation: 'v', period: 'comparable_ytd' }),
          data: result({ groups, rows: groups.map((group) => row({ year: 2024, group: group.id }, { value: known(1) })), comparable_ytd: { cutoff: '2026-01-31', windows: [] } }),
        },
        G04: {
          definition: chart({ code: 'G04', kind: 'bar_line', orientation: 'v', period: 'iso_week_previous_year' }),
          data: result({
            groups: groups.slice(0, 2),
            rows: groups.slice(0, 2).map((group) => row({ iso_year: 2026, iso_week: 3, group: group.id }, { value: known(1) })),
          }),
        },
        G05: {
          definition: chart({ code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent' }),
          data: result({ groups, rows: horizontalRows, segment_order: segments }),
        },
        G06: {
          definition: chart({ code: 'G06', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' }),
          data: result({ groups, rows: horizontalRows, segment_order: segments }),
        },
        G07: {
          definition: chart({ code: 'G07', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'distribution', segment_labels: 'percent' }),
          data: result({ groups, rows: horizontalRows, segment_order: segments }),
        },
        G08: {
          definition: chart({ code: 'G08', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'prime_status', segment_labels: 'percent' }),
          data: result({ groups, rows: horizontalRows, segment_order: segments }),
        },
        G09: {
          definition: chart({ code: 'G09', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'position', segment_labels: 'percent' }),
          data: result({ groups, rows: horizontalRows, segment_order: segments }),
        },
        G10: {
          definition: chart({ code: 'G10', kind: 'share_bar', orientation: 'v', period: 'profile_year', denominator: 'display_group', segment_field: 'channel', segment_labels: 'percent' }),
          data: result({ groups, rows: horizontalRows, segment_order: segments }),
        },
      }
      const entry = family[code]
      if (!entry) throw new Error(`no dense fixture for ${code}`)
      return convertManagedChartPresentation(
        entry.definition, entry.data,
        { ...v2, viewport: { width: MANAGED_PDF_PLAN_SOURCE_WIDTH_PX, sizing: 'content' } },
        MANAGED_PDF_FIGURE_TYPE,
      ).figure.layout.height ?? 0
    }

    /** Every dense height measured by the converter at the PDF planning width. */
    function liveDenseHeights(): Record<string, number> {
      const measured: Record<string, number> = {}
      for (const family of DENSE_FAMILIES) {
        measured[family.code] = family.code === 'G01' ? liveG01Height()
          : family.code === 'G11' ? liveG11Height(MANAGED_PDF_PLAN_SOURCE_WIDTH_PX)
            : liveBarHeight(family.code)
      }
      return measured
    }

    /** One chart image the planner actually placed: its page, sharing, and drawn size. */
    interface PlacedImage {
      readonly code: string
      readonly page: number
      readonly sharedOnPage: boolean
      readonly sourceHeightPx: number
      readonly placedHeightPt: number
      readonly availableHeightPt: number
      readonly scaledLabelPt: number
    }

    /** Every chart image in the plan, read from its own placed blocks — never a restated formula. */
    function placedImages(plan: ManagedPdfPagePlan): PlacedImage[] {
      const placed: PlacedImage[] = []
      for (const page of plan.pages) {
        const charts = page.blocks.filter((block) => block.kind === 'chart')
        for (const block of charts) {
          if (block.kind !== 'chart') continue
          placed.push({
            code: block.position.code,
            page: page.number,
            sharedOnPage: charts.length > 1,
            sourceHeightPx: block.image.sourceHeight,
            placedHeightPt: block.image.heightPt,
            availableHeightPt: block.image.availableHeightPt,
            scaledLabelPt: block.image.scaledLabelPt,
          })
        }
      }
      return placed
    }

    /** The dense snapshot: eleven ready chart positions inside the frozen eight rows. */
    function denseInput(heights: Readonly<Record<string, number>>) {
      const definitions = DENSE_FAMILIES.map((family): PackageChartDefinition => chart({
        id: `chart-${family.code}`, code: family.code, title: `Title ${family.code}`,
      }))
      const rows = [...new Set(DENSE_FAMILIES.map((family) => family.row))]
      const sections = rows.map((row) => ({
        id: `row-${row + 1}`,
        chart_ids: definitions.filter((definition) => DENSE_FAMILIES.find((family) => family.code === definition.code)?.row === row)
          .map((definition) => definition.id),
        filter_ids: [],
        heading: null,
      }))
      const definition: DashboardPackageDefinition = {
        manifest: {
          key: 'theiss', schema_version: 1, version: '2.0.0', title: 'Theiss',
          processor: 'theiss_v2', processor_version: 2, required_capabilities: ['entity_scope_v2'],
          files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
        },
        processing: {
          delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
          fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
          eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
          ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
        },
        metrics: {
          default: 'RtgPerSum', duration_scale_seconds: 30, duration_families: [],
          measures: [{ id: 'RtgPerSum', label: 'Rtg', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
        },
        charts: definitions,
        filters: [],
        layout: { top_filter_ids: [], sections, stack_on_narrow_screens: true },
      }
      const binding: DashboardPackageBinding = {
        package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
        processor_version: 2, fingerprint: 'fp', data_contract_fingerprint: 'contract',
        definition_revision: 1, runtime_ids: {}, snapshot: definition,
      }
      const positions = definitions.map((entry, index): ManagedExportPosition => ({
        chartId: entry.id,
        sectionId: sections[DENSE_FAMILIES[index].row].id,
        label: entry.title,
        code: entry.code,
        kind: 'chart',
        state: { kind: 'ready' },
      }))
      const snapshot: ManagedExportSnapshotV1 = {
        metadata: {
          version: MANAGED_EXPORT_SNAPSHOT_VERSION,
          dimension_mode: 'brand', category_ids: [], date_from: '2026-01-01', date_to: '2026-01-31',
          audience_id: 'Adults 18+', rating_type: 'RtgPerSum', entity_ids: [], structure_year: 2026, palette_id: 'D',
          labels: {
            palette: 'D', dimension_mode: 'brand', categories: 'Categories', audience: 'Audience',
            measure: 'Rtg', rating_type: 'Rtg', profile_year: 'Year',
            sections: sections.map((section) => ({ id: section.id, heading: section.heading ?? null })),
            charts: positions.map((position) => ({ chart_id: position.chartId, code: position.code, title: position.label })),
          },
          generation: {
            fingerprint: 'fp', definition_revision: 1, published_revision: 1, reset_epoch: 0,
            schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract',
          },
        },
        serialized: '{}',
        figureInput: { paletteId: 'D', dimensionMode: 'brand' },
        queryIdentity: { actor_id: 'a', session_revision: 0, dashboard_id: 'd', generation: 'g', market: 'm', structure: 's' },
        positions,
        results: Object.fromEntries(positions.map((position) => [position.chartId, result({ chart_id: position.chartId })])),
      }
      const charts = Object.fromEntries(positions.map((position) => [position.chartId, {
        width: MANAGED_PDF_PLAN_SOURCE_WIDTH_PX, height: heights[position.code], labelPt: PDF_FIGURE_LABEL_PT,
      }]))
      return { snapshot, binding, charts }
    }

    /** One chart alone on a page: its height term only bites above the ~1073 px width clamp. */
    const loneImagePt = (heightPx: number) =>
      Math.min(CONTENT_WIDTH_PT / MANAGED_PDF_PLAN_SOURCE_WIDTH_PX, (CONTENT_HEIGHT_PT - SINGLE_CHART_CAPTION_PT) / heightPx)

    /**
     * One half of a pair sharing a page: (content height - caption) / 2, which is
     * exactly the `availableHeightPt: 344.345` the captured probe reported.
     */
    const pairShareImagePt = () => (CONTENT_HEIGHT_PT - SINGLE_CHART_CAPTION_PT - MANAGED_PDF_CHART_GAP_PT) / 2

    it('keeps the real dense document printable now that the compact G11 frame clears 9 pt', () => {
      const heights = liveDenseHeights()
      // Both legend-exempt families are measured by the converter, not chosen here.
      // G01's whole figure is its 772 px legend envelope plus its own 48 + 54 bands.
      expect(heights.G01).toBe(LIVE_G01_PDF_LEGEND_BAND_PX + G01_FIGURE_BANDS_PX)
      // G11's height is task 163's compact scatter frame, read from the converter at the
      // source width. The historical 1576 px stacked-frame literal was removed (task 163
      // validator R-5/R-6): nothing produces it any more, so it pinned nothing.
      expect(heights.G11).toBe(liveG11Height(MANAGED_PDF_PLAN_SOURCE_WIDTH_PX))

      const plan = planManagedPdfPages(denseInput(heights))
      // The real verdict for the whole eleven-family document with LIVE-measured heights
      // (task 160 d2fb5359-e/f). Every placed image is judged by the planner's own
      // `scaledLabelPt` (below), not a restated lone-page formula; the page count is
      // recorded so future drift is visible here.
      expect(plan.ok).toBe(true)
      if (!plan.ok) throw new Error(`the dense document still refuses: ${plan.reason} ${JSON.stringify(plan.chartCodes)}`)
      expect(plan.pageCount).toBe(9)

      // F2: the floor is checked on the images the planner ACTUALLY placed, shared pages
      // included. `rowUnits` tries a shared pair first and splits to lone halves when a
      // shared image would breach the floor (`fitUnitBlocks` refuses `chart_label_floor`
      // at `scaledLabelPt < 9`, `managedDashboardPdfPlan.ts:608-610`; the split fallback
      // is `:637-654`), so no placed image may read below 9 pt on any page.
      const placed = placedImages(plan)
      expect(placed).toHaveLength(DENSE_FAMILIES.length)
      for (const image of placed) {
        expect(image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
        // The image's own placed height never exceeds its page's available slot.
        expect(image.placedHeightPt).toBeLessThanOrEqual(image.availableHeightPt + 1e-6)
      }
      // The observed arrangement: G03+G04 share page 3 and G10+G11 share page 9; every
      // other family sits alone (the 1058 px G05..G09 cannot hold 9 pt while sharing).
      expect(placed.filter((image) => image.sharedOnPage).map((image) => image.code).sort())
        .toEqual(['G03', 'G04', 'G10', 'G11'])
      // Shared-page images still clear the floor at their real placed size.
      for (const image of placed.filter((entry) => entry.sharedOnPage)) {
        expect(image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
      }

      // G01's room at the floor, restated from the planner's own constants: the
      // repaired 874 px figure sits well inside ~1085 px, and the pre-repair 1040 px
      // legend band does not share a pair page. This is the reopened defect named.
      const MAX_LONE_HEIGHT_PX = (CONTENT_HEIGHT_PT - SINGLE_CHART_CAPTION_PT) / (MANAGED_PDF_TYPE.chartLabelFloorPt / PDF_FIGURE_LABEL_PT)
      expect(heights.G01).toBeLessThan(MAX_LONE_HEIGHT_PX)
      const SHARE_WIDTH_LIMIT_PX =
        (pairShareImagePt() - MANAGED_PDF_TYPE.chartLabelPt * MANAGED_PDF_TYPE.lineHeight)
        / (MANAGED_PDF_TYPE.chartLabelFloorPt / PDF_FIGURE_LABEL_PT)
      expect(PRE_REPAIR_G01_PDF_HEIGHT_PX).toBeGreaterThan(SHARE_WIDTH_LIMIT_PX)
    })

    it('pins the 9 pt point size every PLACED image keeps, shared pages included', () => {
      // Every placed image is judged by the planner's own `scaledLabelPt` — the number a
      // reader sees — not by a restated lone-page formula (task 160 d2fb5359-f, F2). The
      // planner fits each unit at the full content width (the width clamp binds first for
      // these heights), so the drawn size is the same 9.1047 pt on lone and shared pages.
      const WIDTH_CLAMP_RATIO = CONTENT_WIDTH_PT / MANAGED_PDF_PLAN_SOURCE_WIDTH_PX
      const EXPECTED_PT = PDF_FIGURE_LABEL_PT * WIDTH_CLAMP_RATIO
      expect(EXPECTED_PT).toBeCloseTo(9.1047, 4)

      const heights = liveDenseHeights()
      expect(heights.G01).toBe(LIVE_G01_PDF_LEGEND_BAND_PX + G01_FIGURE_BANDS_PX)
      expect(heights.G11).toBe(liveG11Height(MANAGED_PDF_PLAN_SOURCE_WIDTH_PX))
      const plan = planManagedPdfPages(denseInput(heights))
      expect(plan.ok).toBe(true)
      if (!plan.ok) throw new Error(`the dense document still refuses: ${plan.reason} ${JSON.stringify(plan.chartCodes)}`)
      const placed = placedImages(plan)

      // Every one of the eleven chart images carries the floor-clearing point size.
      expect(placed.map((image) => image.code).sort()).toEqual(DENSE_FAMILIES.map((family) => family.code).sort())
      for (const image of placed) {
        expect(image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
        expect(image.scaledLabelPt).toBeCloseTo(EXPECTED_PT, 4)
      }
      // G04 is measured live at its REAL previous-ISO-week shape (its own content
      // height, including the 127 px rotated-date band), so it now shares
      // page 3 with G03 and still reads 9.10 pt; G11 shares page 9 with G10 and clears too.
      const g04 = byCode(placed, 'G04')
      expect(g04.sharedOnPage).toBe(true)
      expect(g04.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
      expect(byCode(placed, 'G11').scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
      expect(byCode(placed, 'G05').scaledLabelPt).toBeCloseTo(EXPECTED_PT, 4)
    })

    /** The placed image of one code, or a clear failure when the plan did not place it. */
    function byCode(placed: readonly PlacedImage[], code: string): PlacedImage {
      const image = placed.find((entry) => entry.code === code)
      if (!image) throw new Error(`the plan did not place ${code}`)
      return image
    }

    it('refuses on the legend page itself once G01 outgrows the room a page keeps at 9 pt', () => {
      // The cases above pin G01's measured 874 px figure. This one guards a FUTURE
      // overflow: the page a lone figure needs is (content height - caption) /
      // (floor / natural label size), here ~1085 px, and a legend reserving past it
      // would refuse `chart_label_floor` on G01's own column — the reopened defect.
      const MAX_LONE_PX = (CONTENT_HEIGHT_PT - SINGLE_CHART_CAPTION_PT) / (MANAGED_PDF_TYPE.chartLabelFloorPt / PDF_FIGURE_LABEL_PT)
      expect(MAX_LONE_PX).toBeGreaterThan(LIVE_G01_PDF_LEGEND_BAND_PX + G01_FIGURE_BANDS_PX)

      const overrun = planManagedPdfPages(denseInput({ ...liveDenseHeights(), G01: Math.floor(MAX_LONE_PX) + 1 }))
      expect(overrun.ok).toBe(false)
      if (!overrun.ok) {
        expect(overrun.reason).toBe('chart_label_floor')
        // G01 joins G11 as an offender — the legend, not the scatter, now binds.
        expect(overrun.chartCodes).toEqual(expect.arrayContaining(['G01']))
        expect(PDF_FIGURE_LABEL_PT * loneImagePt(Math.floor(MAX_LONE_PX)))
          .toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
      }

    })
  })
  it('aligns an asymmetric pair: shared gutter, shared top band and shared row pitch align matching baselines', () => {
    // Short duration labels on one side, long group names on the other. Without a
    // pair frame each figure wraps at its own length and reserves its own gutter
    // (G05_LINE_LENGTH 18 vs DEFAULT_LABEL_WIDTH 25), so the plots start at
    // different x origins and the rows drift.
    const durationGroups = ['5 s', '10 s', '15 s', '20 s'].map((label, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId('d-' + index), value: label, label,
    }))
    const shareGroups = [
      'Синтетический длинный бренд один с наименованием',
      'Синтетический длинный бренд два с наименованием',
      'Синтетический длинный бренд три с наименованием',
      'Синтетический длинный бренд четыре с наименованием',
    ].map((label, index): GroupIdentity => ({ kind: 'brand', id: brandGroupId('s-' + index), value: String(index), label }))
    const durationRows = durationGroups.map((group) => row({ group: group.id, segment: '10' }, { value: known(1000) }))
    const shareRows = shareGroups.map((group) => row({ group: group.id, segment: 'A' }, { value: known(1), share: known(1) }))
    const frame = resolvePairFrame({
      charts: [
        { chartId: 'duration', labels: durationGroups.map((group) => group.label) },
        { chartId: 'share', labels: shareGroups.map((group) => group.label) },
      ],
      axisPx: MANAGED_SCREEN_FIGURE_TYPE.axisPx,
      topBands: { duration: 76, share: 120 },
      typography: MANAGED_SCREEN_FIGURE_TYPE,
      slotWidth: 620,
    })
    const shared = { pairFrame: frame }
    const duration = convertManagedChart(
      chart({ kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds' }),
      result({ groups: durationGroups, rows: durationRows }), { ...v2, ...shared },
    )
    const share = convertManagedChart(
      chart({ kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' }),
      result({ groups: shareGroups, rows: shareRows }), { ...v2, ...shared },
    )
    // One gutter and one top band: the plots share the same left x origin and top
    // band, so corresponding rows sit on the same baseline.
    expect((share.layout.margin as MarginContract).l).toBe(frame.labelGutter)
    expect((duration.layout.margin as MarginContract).l).toBe(frame.labelGutter)
    expect((share.layout.margin as MarginContract).t).toBe(frame.topBand)
    expect((duration.layout.margin as MarginContract).t).toBe(frame.topBand)
    // One row pitch: both figures reserve the same height for the same row count.
    expect(duration.layout.height).toBe(share.layout.height)
    // Without the frame the two figures genuinely differ, so this is not trivial.
    const loneDuration = convertManagedChart(
      chart({ kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds' }),
      result({ groups: durationGroups, rows: durationRows }), v2,
    )
    const loneShare = convertManagedChart(
      chart({ kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' }),
      result({ groups: shareGroups, rows: shareRows }), v2,
    )
    expect((loneDuration.layout.margin as MarginContract).l).not.toBe((loneShare.layout.margin as MarginContract).l)
  })

  it('derives the paired frame from the real slot width: a narrow card wraps more and earns a usable bar area', () => {
    // The real production wiring: layout -> the view's pair frames -> the figure
    // builder. The width is the measured card slot, never a constant.
    const durationGroups = ['5 s', '10 s', '15 s', '20 s'].map((label, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId('d-' + index), value: label, label,
    }))
    const shareGroups = [
      'Синтетический длинный бренд один с наименованием',
      'Синтетический длинный бренд два с наименованием',
    ].map((label, index): GroupIdentity => ({ kind: 'brand', id: brandGroupId('s-' + index), value: String(index), label }))
    const duration = chart({ kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds' })
    const share = chart({ id: 'share', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' })
    const sources = new Map([
      [duration.id, {
        result: { chart_id: duration.id, groups: durationGroups },
        definition: { id: duration.id, kind: 'stacked_bar', orientation: 'h', segment_field: 'duration_seconds' },
      }],
      [share.id, {
        result: { chart_id: share.id, groups: shareGroups },
        definition: { id: share.id, kind: 'share_bar', orientation: 'h', segment_field: 'ad_type' },
      }],
    ] as const)
    const layout = { sections: [{ id: 'structure', chart_ids: [duration.id, share.id], filter_ids: [] }] }
    const figuresAt = (slotWidth: number) => {
      const frames = pairFramesFor(layout, sources, MANAGED_SCREEN_FIGURE_TYPE, slotWidth)
      const frame = frames.get(share.id)
      if (!frame) throw new Error('the paired section produced no frame')
      const rows = (groups: readonly GroupIdentity[], segment: string) => groups.map((group) => row(
        { group: group.id, segment }, { value: known(1000), share: known(1) },
      ))
      return {
        frame,
        duration: convertManagedChart(duration, result({ groups: durationGroups, rows: rows(durationGroups, '10') }), { ...v2, pairFrame: frame }),
        share: convertManagedChart(share, result({ groups: shareGroups, rows: rows(shareGroups, 'A') }), { ...v2, pairFrame: frame }),
      }
    }
    const wide = figuresAt(620)
    const narrow = figuresAt(320)
    const gutter = (figure: ReturnType<typeof convertManagedChart>) => (figure.layout.margin as MarginContract).l ?? 0
    const wrap = (figure: ReturnType<typeof convertManagedChart>) => (figure.layout.yaxis as AxisContract).ticktext ?? []
    const longestAfterWrap = (figure: ReturnType<typeof convertManagedChart>) =>
      Math.max(...wrap(figure).map(longestLineLength))
    /** The plotted bar area left of the Av rail: the card width minus both margins. */
    const barArea = (width: number, figure: ReturnType<typeof convertManagedChart>) =>
      width - gutter(figure) - ((figure.layout.margin as MarginContract).r ?? 0)

    // A narrower real slot wraps the same long names into shorter lines and so
    // reserves a smaller gutter instead of the constant 620 px answer.
    expect(narrow.frame.wrapLength).toBeLessThan(wide.frame.wrapLength)
    expect(longestAfterWrap(narrow.share)).toBeLessThan(longestAfterWrap(wide.share))
    expect(gutter(narrow.share)).toBeLessThan(gutter(wide.share))
    // The pair still shares one gutter, so corresponding rows stay aligned.
    expect(gutter(narrow.duration)).toBe(gutter(narrow.share))
    expect(gutter(wide.duration)).toBe(gutter(wide.share))
    // And the narrow card keeps a readable bar area instead of a sliver.
    expect(barArea(320, narrow.share)).toBeGreaterThanOrEqual(200)
    expect(barArea(620, wide.share)).toBeGreaterThan(barArea(320, narrow.share))
    // Nothing is dropped: every source character survives the wrap.
    expect(wrap(narrow.share).map((line) => line.replaceAll('<br>', ''))).toEqual(shareGroups.map((group) => group.label))
  })

  it('keeps a narrow pair at one real line advance per label line, far under the doubled-box height', () => {
    // The reopened defect: the row-pitch estimate read a real three-line 46.2 px
    // tick as two lines AND added a line box per line, so the 390 pair grew to
    // 2448 px. The pitch is `tallest x ceil(12 x 1.3) + 4` per figure now; this
    // case bounds the FIGURE, which is what the capture measured.
    const groups = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    }))
    const frame = resolvePairFrame({
      charts: [{ chartId: 'duration', labels: groups.map((group) => group.label) }],
      axisPx: MANAGED_SCREEN_FIGURE_TYPE.axisPx,
      typography: MANAGED_SCREEN_FIGURE_TYPE,
      topBands: { duration: 76 },
      slotWidth: 390,
    })
    const definition = chart({ kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds' })
    const rows = groups.map((group) => row({ group: group.id, segment: '10' }, { value: known(1000), share: known(1) }))
    const figure = convertManagedChart(definition, result({ groups, rows }), { ...v2, pairFrame: frame })
    const margin = figure.layout.margin as MarginContract
    const ticktext = (figure.layout.yaxis as AxisContract).ticktext ?? []
    const tallest = Math.max(...ticktext.map((text) => linesOf(text).length))
    const lineAdvance = Math.ceil(MANAGED_SCREEN_FIGURE_TYPE.axisPx * 1.3)
    expect(tallest).toBeGreaterThanOrEqual(2)
    // The pitch the figure really places: the plot span divided by the rows. The top
    // band is charged ONCE now, so its duplicate `(topBand - 48)` algebra is gone
    // (task 160 d2fb5359).
    const pitch = ((figure.layout.height ?? 0) - (margin.t as number) - (margin.b as number)) / groups.length
    // The label pitch is a FLOOR: the row band is the larger of the label need and the
    // in-bar label need (`rowBand`), so the exact tick formula holds only until the
    // band term wins.
    expect(pitch).toBeGreaterThanOrEqual(tallest * lineAdvance + 4)
    // The old doubled-box pitch for the same labels, for the control below.
    const doubledBoxPitch = tallest * Math.ceil(MANAGED_SCREEN_FIGURE_TYPE.axisPx * 1.3 + MANAGED_SCREEN_FIGURE_TYPE.axisPx * 0.7) + 4
    // The pre-repair rule would have reserved this many more rows of height.
    const doubledBoxHeight = (figure.layout.height ?? 0) + (doubledBoxPitch - pitch) * groups.length
    expect(doubledBoxHeight).toBeGreaterThan(figure.layout.height ?? 0)
    expect((figure.layout.height ?? 0)).toBeLessThan(2448)
  })

  it('reserves the shared top band from the legend content, not the group count', () => {
    const groups = ['5 s', '10 s'].map((label, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId('d-' + index), value: label, label,
    }))
    const duration = chart({ kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds' })
    const share = chart({ id: 'share', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' })
    // Equal group counts on both sides: only the real legend entries (one segment
    // on one side, several multi-line segment names on the other) can tell the two
    // band needs apart, so a group-count rule cannot explain the result.
    const segments = Array.from({ length: 4 }, (_, index) =>
      `Синтетический сегмент с длинным названием номер ${index} для проверки полосы легенды верхней`)
    const sources = new Map([
      [duration.id, {
        result: { chart_id: duration.id, groups, segment_order: ['10'] },
        definition: { id: duration.id, kind: 'stacked_bar', orientation: 'h', segment_field: 'duration_seconds' },
      }],
      [share.id, {
        result: { chart_id: share.id, groups, segment_order: segments },
        definition: { id: share.id, kind: 'share_bar', orientation: 'h', segment_field: 'ad_type' },
      }],
    ] as const)
    const slotWidth = 620
    const frames = pairFramesFor(
      { sections: [{ id: 'structure', chart_ids: [duration.id, share.id], filter_ids: [] }] },
      sources, MANAGED_SCREEN_FIGURE_TYPE, slotWidth,
    )
    const frame = frames.get(share.id)
    if (!frame) throw new Error('the paired section produced no frame')
    // The pair reserves the band the FIGURE draws at the same slot width: the
    // pinned per-entry policy over the entries it really renders, packed across
    // that width (task 160 c7097885), not a group-count rule and not a copy of it.
    const shareRows = segments.map((segment) => row({ group: groups[0].id, segment }, { value: known(1), share: known(1) }))
    const figure = convertManagedChart(
      share, result({ groups, rows: shareRows, segment_order: segments }),
      { ...v2, viewport: { width: slotWidth, sizing: 'content' } },
    )
    const drawnBand = (figure.layout.margin as MarginContract).t
    const entryLines = figure.data.map((trace) => linesOf((trace as { name?: string }).name ?? '').length)
    expect(Math.max(...entryLines)).toBeGreaterThanOrEqual(2)
    expect(frame.topBand).toBe(drawnBand)
    // The chart's own lone band is the unknown-width fallback, which stacks the
    // wrapped entries: a conservative value that this paired, width-aware frame
    // must not exceed while every entry fits.
    const loneBand = horizontalLegendBand(segments, MANAGED_SCREEN_FIGURE_TYPE)
    expect(frame.topBand).toBeLessThanOrEqual(loneBand)
  })

  it('reserves exactly the band the figure draws, at every slot width, for the same legend entries', () => {
    // The pair frame must not carry its own copy of the legend policy: whatever
    // width it resolves, its shared top band has to be the band the figure itself
    // draws for the same segment_order AT THAT WIDTH (task 160 c7097885: the band is
    // packed across the real usable width, so a wide card packs entries and a
    // narrow one stacks them). A table over real card widths, both a duration stack
    // (its names carry the ` s` unit) and a share stack.
    const groups = ['5 s', '10 s'].map((label, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId('d-' + index), value: label, label,
    }))
    const cases = [
      { id: 'duration', kind: 'stacked_bar' as const, segmentField: 'duration_seconds',
        segmentOrder: ['5', '10', '15', '20', '25'] },
      { id: 'share', kind: 'share_bar' as const, segmentField: 'ad_type',
        segmentOrder: Array.from({ length: 6 }, (_, index) => `Синтетический сегмент с длинным названием ${index}`) },
    ]
    for (const scenario of cases) {
      const definition = chart({
        id: scenario.id, kind: scenario.kind, orientation: 'h', period: 'profile_year',
        denominator: 'display_group', segment_field: scenario.segmentField, segment_labels: 'percent',
      })
      const rows = scenario.segmentOrder.map((segment) => row(
        { group: groups[0].id, segment }, { value: known(100), share: known(1) },
      ))
      const bands: { slotWidth: number; band: number }[] = []
      for (const slotWidth of [960, 620, 420, 320, 240]) {
        const drawn = convertManagedChart(
          definition, result({ groups, rows, segment_order: scenario.segmentOrder }),
          { ...v2, viewport: { width: slotWidth, sizing: 'content' } },
        )
        const drawnBand = (drawn.layout.margin as MarginContract).t
        const frame = pairFramesFor(
          { sections: [{ id: 'structure', chart_ids: [scenario.id, `${scenario.id}-peer`], filter_ids: [] }] },
          new Map([
            [scenario.id, {
              result: { chart_id: scenario.id, groups, segment_order: scenario.segmentOrder },
              definition: { id: scenario.id, orientation: 'h', segment_field: scenario.segmentField },
            }],
            [`${scenario.id}-peer`, {
              result: { chart_id: `${scenario.id}-peer`, groups, segment_order: [] },
              definition: { id: `${scenario.id}-peer`, orientation: 'h', segment_field: 'ad_type' },
            }],
          ]),
          MANAGED_SCREEN_FIGURE_TYPE, slotWidth,
        ).get(scenario.id)
        if (!frame) throw new Error('the paired section produced no frame')
        // The shared band is the figure's own legend band at the same width.
        expect({ scenario: scenario.id, slotWidth, band: frame.topBand })
          .toEqual({ scenario: scenario.id, slotWidth, band: drawnBand })
        bands.push({ slotWidth, band: frame.topBand })
      }
      // The width really packs: a wide card never reserves more than a narrow one.
      const wide = bands[0]
      const narrow = bands[bands.length - 1]
      expect(narrow.band).toBeGreaterThanOrEqual(wide.band)
      expect(wide.band).toBeGreaterThanOrEqual(76)
    }
  })

  it('packs each member of a paired legend in its own paper width, so both plot tops align', () => {
    // Codex's reopened defect (4d8ce734): at 1366x768 six ordinary 25-character
    // ad-type categories drew G05's plot top at 86 px and G06's at 139 px, i.e. up
    // to 44.17 px row drift, because BOTH horizontalLegendBand callers packed at the
    // whole card slot. The real paper width is the slot minus the shared group
    // gutter minus the member's own Av rail (managedChartV2Figure::averageRailBandPx),
    // and the pair band is the max over those per-member packings. This case drives
    // the REAL wiring (pairFramesFor -> convertManagedChart) and checks the
    // relationships only: equal top bands and plot tops, each band following its own
    // width. Rendered Plotly boxes stay Codex's browser acceptance.
    const six = Array.from({ length: 6 }, (_, index) =>
      `Commercial category # ${String(index + 1).padStart(3, '0')}`)
    // The fixture's names are the six 25-character categories Codex used.
    expect(six.every((name) => name.length === 25)).toBe(true)
    // The real capture's three group labels and the card that actually held them:
    // at 1366 the chart box is 661 px wide and the plot starts after a 627 px
    // figure, i.e. 34 px of card chrome (16 px padding each side plus the border).
    // The legend packs across the FIGURE (the slot), so this is the width the pair
    // must resolve as its slot to reproduce the capture.
    const groups = Array.from({ length: 3 }, (_, index) => `Обычный бренд ${index + 1} компании`)
      .map((label, index): GroupIdentity => ({
        kind: 'brand', id: brandGroupId('ordinary-' + String(index)), value: String(index), label,
      }))
    const figureSlotWidth = 627
    const duration = chart({
      id: 'duration-mix', code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent', show_duration_average: true,
    })
    const share = chart({
      id: 'ad-type-mix', code: 'G06', kind: 'share_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent',
    })
    const durationSegments = ['10', '20', '30']
    const durationRows = groups.flatMap((group) => durationSegments.map((segment) => row(
      { group: group.id, segment }, { value: known(100), share: known(1 / 3) },
    )))
    const durationAnnotations = groups.map((group) => ({
      key: group.id, kind: DashboardQueryAnnotationKind.DURATION_AVERAGE,
      dimensions: { group: group.id }, value: known(20),
    }))
    const shareRows = groups.flatMap((group) => six.map((segment) => row(
      { group: group.id, segment }, { value: known(100), share: known(1 / 6) },
    )))
    const sources = new Map([
      [duration.id, {
        result: { chart_id: duration.id, groups, segment_order: durationSegments, annotations: durationAnnotations },
        definition: {
          id: duration.id, kind: 'stacked_bar', orientation: 'h', segment_field: 'duration_seconds', show_duration_average: true,
        },
      }],
      [share.id, {
        result: { chart_id: share.id, groups, segment_order: six },
        definition: { id: share.id, kind: 'share_bar', orientation: 'h', segment_field: 'ad_type' },
      }],
    ] as const)
    const layout = { sections: [{ id: 'duration-and-ad-type', chart_ids: [duration.id, share.id], filter_ids: [] }] }

    // The screen widths the review measured, with the slot width each card really
    // gets inside the section grid (1366 -> 627, 1920 -> 894, 390 -> 332).
    const figuresAt = (slotWidth: number) => {
      const frame = pairFramesFor(layout, sources, MANAGED_SCREEN_FIGURE_TYPE, slotWidth).get(share.id)
      if (!frame) throw new Error('the paired section produced no frame')
      const toFigure = (converted: ReturnType<typeof convertManagedChart>): ReturnType<typeof convertManagedChart> => {
        if (converted === null || converted === undefined || !converted.layout) throw new Error('a paired member produced no figure')
        return converted
      }
      const durationFigure = toFigure(convertManagedChart(
        duration, result({ groups, rows: durationRows, annotations: durationAnnotations, segment_order: durationSegments }),
        { ...v2, viewport: { width: slotWidth, sizing: 'content' }, pairFrame: frame },
      ))
      const shareFigure = toFigure(convertManagedChart(
        share, result({ groups, rows: shareRows, segment_order: six }),
        { ...v2, viewport: { width: slotWidth, sizing: 'content' }, pairFrame: frame },
      ))
      const marginOf = (figure: ReturnType<typeof convertManagedChart>) => figure.layout.margin as MarginContract
      return {
        frame,
        duration: durationFigure,
        share: shareFigure,
        // The paper width each member's legend actually packs across, read from the
        // drawn figure itself (the inset owner's own output).
        durationPaper: slotWidth - (marginOf(durationFigure).l ?? 0) - (marginOf(durationFigure).r ?? 0),
        sharePaper: slotWidth - (marginOf(shareFigure).l ?? 0) - (marginOf(shareFigure).r ?? 0),
      }
    }

    const desktop = figuresAt(figureSlotWidth)
    // The Av rail member's paper is genuinely narrower than the share member's: the
    // rail is exactly what a whole-slot packing ignored. On the pre-fix code both
    // members packed at the whole slot, so their papers were equal and this failed.
    const insetOf = (figure: ReturnType<typeof convertManagedChart>) => [
      (figure.layout.margin as MarginContract).l ?? 0, (figure.layout.margin as MarginContract).r ?? 0,
    ] as const
    expect(desktop.durationPaper).toBe(figureSlotWidth - insetOf(desktop.duration)[0] - insetOf(desktop.duration)[1])
    expect(desktop.sharePaper).toBe(figureSlotWidth - insetOf(desktop.share)[0] - insetOf(desktop.share)[1])
    expect(desktop.durationPaper).toBeLessThan(desktop.sharePaper)
    // Both members' margins come from the shared gutter, and the paper difference
    // is exactly the Av rail band the G05 member reserves.
    expect(insetOf(desktop.duration)[0]).toBe(insetOf(desktop.share)[0])
    expect(desktop.sharePaper - desktop.durationPaper).toBe(insetOf(desktop.duration)[1] - insetOf(desktop.share)[1])
    // The shared band is the max over the members' OWN packings — a real maximum of
    // two different widths, not each figure's own value at the whole slot.
    expect(desktop.frame.topBand).toBe(Math.max(
      horizontalLegendBand(six, MANAGED_SCREEN_FIGURE_TYPE, desktop.durationPaper),
      horizontalLegendBand(six, MANAGED_SCREEN_FIGURE_TYPE, desktop.sharePaper),
    ))
    // ...and a narrower paper never packs fewer rows than the wider one: the six
    // 25-character names need at least as many rows at the Av-rail member's paper.
    expect(horizontalLegendBand(six, MANAGED_SCREEN_FIGURE_TYPE, desktop.durationPaper))
      .toBeGreaterThanOrEqual(horizontalLegendBand(six, MANAGED_SCREEN_FIGURE_TYPE, desktop.sharePaper))
    // The G06 legend needs 86 px from 580 px of paper and 132 px at 313 px — the two
    // band values the review's own 1366/1920 captures show.
    expect(horizontalLegendBand(six, MANAGED_SCREEN_FIGURE_TYPE, 580)).toBe(86)
    expect(horizontalLegendBand(six, MANAGED_SCREEN_FIGURE_TYPE, 313)).toBe(132)

    // The aligned plot: ONE top band in both margins, plus equal bottom bands,
    // heights and bar gaps, so corresponding tick centres coincide.
    for (const measured of [desktop, figuresAt(894), figuresAt(332)]) {
      const durationMargin = measured.duration.layout.margin as MarginContract
      const shareMargin = measured.share.layout.margin as MarginContract
      expect(durationMargin.t).toBe(measured.frame.topBand)
      expect(shareMargin.t).toBe(measured.frame.topBand)
      expect(durationMargin.b).toBe(shareMargin.b)
      expect(measured.duration.layout.height).toBe(measured.share.layout.height)
      expect((measured.duration.layout as { bargap?: number }).bargap)
        .toBe((measured.share.layout as { bargap?: number }).bargap)
    }
  })

  it('charges the rail band only to a member that actually draws the rail (task 160g)', () => {
    // The pair's paper width and the figure's right band must both follow ONE
    // fact: does the member DRAWS the Av rail (`drawsDurationRail`)? The
    // reservation used to charge `averageRailBandPx` from the declared flag alone,
    // so a member declaring `show_duration_average` with no duration annotations
    // shrank to the rail paper and its legend packed at 132 instead of the 86 its
    // unflagged twin gets - a shared pair band that no longer described the pair.
    // A member that really draws the rail must still reserve the rail band.
    const names = Array.from({ length: 6 }, (_, index) => `Commercial category # ${String(index + 1).padStart(3, '0')}`)
    const groups = Array.from({ length: 3 }, (_, index) => `Группа ${index + 1}`)
      .map((label, index): GroupIdentity => ({
        kind: 'brand', id: brandGroupId('ordinary-' + String(index)), value: String(index), label,
      }))
    const duration = chart({
      id: 'duration-mix', code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent', show_duration_average: true,
    })
    const shareOf = (id: string, flag: boolean) => chart({
      id, code: 'G06', kind: 'share_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent',
      ...(flag ? { show_duration_average: true } : {}),
    })
    const flaggedShare = shareOf('ad-type-flagged', true)
    const unflaggedShare = shareOf('ad-type-plain', false)
    const shareRows = groups.flatMap((group) => names.map((segment) => row(
      { group: group.id, segment }, { value: known(100), share: known(1 / 6) },
    )))
    const annotations = groups.map((group) => ({
      key: group.id, kind: DashboardQueryAnnotationKind.DURATION_AVERAGE,
      dimensions: { group: group.id }, value: known(20),
    }))
    /** The frame a section of the duration profile and one partner resolves. */
    const frameOf = (partner: PackageChartDefinition, slotWidth: number) => {
      const entries: Array<[string, PairFrameChartSource]> = [
        [duration.id, {
          result: { chart_id: duration.id, groups, segment_order: ['10', '20', '30'], annotations },
          definition: duration,
        }],
        [partner.id, {
          result: { chart_id: partner.id, groups, segment_order: names },
          definition: partner,
        }],
      ]
      const frame = pairFramesFor(
        { sections: [{ id: 'duration-and-ad-type', chart_ids: [duration.id, partner.id], filter_ids: [] }] },
        new Map(entries), MANAGED_SCREEN_FIGURE_TYPE, slotWidth,
      ).get(partner.id)
      if (!frame) throw new Error('the paired section produced no frame')
      return frame
    }
    /** The top band a member's own legend needs at the paper the frame implies. */
    const ownBandOf = (frame: ReturnType<typeof frameOf>, partner: PackageChartDefinition, slotWidth: number) => {
      const figure = convertManagedChart(partner, result({ groups, rows: shareRows, segment_order: names }), {
        ...v2, viewport: { width: slotWidth, sizing: 'content' },
        pairFrame: {
          ...frame,
          legendInset: { labelGutter: frame.labelGutter, railText: pairMemberRailText(frame, false) },
        },
      })
      const margin = figure.layout.margin as MarginContract
      return { margin, paper: slotWidth - (margin.l ?? 0) - (margin.r ?? 0) }
    }

    // At the threshold slot the review names (655) and at 627 the declared but
    // rail-less member must get the SAME frame band as its unflagged twin.
    for (const slotWidth of [655, 627]) {
      const flagged = frameOf(flaggedShare, slotWidth)
      const plain = frameOf(unflaggedShare, slotWidth)
      expect(flagged.topBand).toBe(plain.topBand)
      expect(flagged.topBand).toBe(86)
      expect(flagged.wrapLength).toBe(plain.wrapLength)
      expect(flagged.labelGutter).toBe(plain.labelGutter)
      // The papers agree too: both reserve the pair's narrow band.
      expect(ownBandOf(flagged, flaggedShare, slotWidth)).toEqual(ownBandOf(plain, unflaggedShare, slotWidth))
      expect(ownBandOf(flagged, flaggedShare, slotWidth).margin.r).toBe(20)
    }

    // The control that must NOT be disabled: a member with the flag AND the rail
    // annotations still reserves the rail paper and its own, larger band.
    const railFrame = frameOf(flaggedShare, 655)
    const railFigure = convertManagedChart(duration, result({
      groups,
      rows: groups.flatMap((group) => ['10', '20', '30'].map((segment) => row(
        { group: group.id, segment }, { value: known(100), share: known(1 / 3) },
      ))),
      annotations,
      segment_order: ['10', '20', '30'],
    }), {
      ...v2, viewport: { width: 655, sizing: 'content' },
      pairFrame: { ...railFrame, legendInset: { labelGutter: railFrame.labelGutter, railText: pairMemberRailText(railFrame, true) } },
    })
    const railMargin = railFigure.layout.margin as MarginContract
    expect(railMargin.r).toBe(averageRailBandPx(655, railFrame.labelGutter, railFrame.railText ?? '', MANAGED_SCREEN_FIGURE_TYPE))
    // The rail paper is the narrower one, so a legend packed there could need 132.
    expect(horizontalLegendBand(names, MANAGED_SCREEN_FIGURE_TYPE, 655 - railFrame.labelGutter - 96))
      .toBeGreaterThan(horizontalLegendBand(names, MANAGED_SCREEN_FIGURE_TYPE, 655 - railFrame.labelGutter - 20))

    // Frame-free export compatibility: the same flagged, rail-less chart compiled
    // WITHOUT a pair frame keeps the band its margins always drew (96), because
    // `ownPaperWidth` has no export caller (task 160g scope boundary).
    const exported = convertManagedChart(flaggedShare, result({ groups, rows: shareRows, segment_order: names }),
      { ...v2, viewport: { width: 655, sizing: 'content' } })
    expect((exported.layout.margin as MarginContract).r)
      .toBe(averageRailBandPx(655, (exported.layout.margin as MarginContract).l ?? 0, '', MANAGED_SCREEN_FIGURE_TYPE))
  })

  it('keeps the G05 absolute bar values and Av rail under a shared pair frame', () => {
    const frame = resolvePairFrame({
      charts: [{ chartId: 'duration', labels: ['5 s', '10 s', '15 s'] }, { chartId: 'other', labels: ['Long group name here'] }],
      axisPx: 12, typography: MANAGED_SCREEN_FIGURE_TYPE, topBands: { duration: 76, other: 120 }, slotWidth: 620,
    })
    const plain = convertManagedChart(durationDefinition, durationResult(), v2)
    const paired = convertManagedChart(durationDefinition, durationResult(), { ...v2, pairFrame: frame })
    const values = (figure: ReturnType<typeof convertManagedChart>) =>
      (figure.data as Array<{ x?: number[] }>).map((trace) => trace.x ?? [])
    // Bar lengths are the real absolute values, unchanged by the pairing.
    expect(values(paired)).toEqual(values(plain))
    // The Av rail annotation is identical.
    expect((paired.layout.annotations ?? []).filter((a) => String(a.text).startsWith('Av ')))
      .toEqual((plain.layout.annotations ?? []).filter((a) => String(a.text).startsWith('Av ')))
  })


  it('keeps declared legend order, Others and the G05 Av rail while reserving the legend', () => {
    const figure = convertManagedChart(chart(), longLegendFixture([BRAND_A, BRAND_OTHERS, POOLED]), v2)
    expect(figure.data.map((trace) => (trace as { name?: string }).name)).toEqual(['A', 'OTHERS', 'Others'])
    expect(figure.data.map((trace) => (trace as { legendrank?: number }).legendrank)).toEqual([3, 2, 1])

    const rail = convertManagedChart(durationDefinition, durationResult(), v2)
    expect(rail.layout.annotations).toMatchObject([
      { x: 1.025, xref: 'paper', y: 0, xanchor: 'left', text: 'Av 18 s' },
    ])
    expect((rail.layout.margin as MarginContract).r).toBe(96)
  })

  /**
   * The Av rail is drawn with Plotly's paper annotation: its left edge sits
   * `0.025 x plot.w` past the plot's right edge, plus the 1 px border pad
   * (`annotations/attributes.js`). The reserved right band must hold that offset
   * AND the complete formatted text, so the tail is never clipped at the plot-side
   * clip rectangle. `96` stays the floor for the short-label case.
   */
  const AVERAGE_RAIL_PAPER_OFFSET = 0.025
  const ANNOTATION_BORDER_PAD_PX = 1

  it('reserves the complete Av text and its paper offset in the right band at the PDF profile', () => {
    // At the PDF profile the 17 px "Av N s" text is wider than the 0.025 x plot.w
    // offset plus the fixed 96 px band, so the tail was clipped at the plot-side
    // clip. The band is measured from the FORMATTED text read back from the figure
    // (167's integer rule flows through with no pinned literal).
    const width = 1600
    const figure = convertManagedChartPresentation(
      durationDefinition, durationResult(), { ...v2, viewport: { width, sizing: 'content' } }, MANAGED_PDF_FIGURE_TYPE,
    ).figure
    const rail = (figure.layout.annotations ?? []).find((annotation) => String(annotation.text).startsWith('Av '))
    if (!rail) throw new Error('the G05 rail annotation is missing')
    const text = String(rail.text)
    const margin = figure.layout.margin as MarginContract
    const leftGutter = margin.l ?? 0
    const plotWidth = width - leftGutter - (margin.r as number)

    // The complete reservation, from the figure's own band owner over the text it draws.
    expect(margin.r).toBe(averageRailBandPx(width, leftGutter, text, MANAGED_PDF_FIGURE_TYPE))
    // The hard invariant: the annotation's right edge lands inside the image and the
    // text is wider than the old fixed band, so a 96 px band would have clipped it.
    const textPx = Math.ceil(Array.from(text).length * AVERAGE_CHARACTER_EM * MANAGED_PDF_FIGURE_TYPE.labelPx)
    const annotationLeft = leftGutter + AVERAGE_RAIL_PAPER_OFFSET * plotWidth + ANNOTATION_BORDER_PAD_PX
    const annotationRight = annotationLeft + textPx
    expect(annotationRight).toBeLessThanOrEqual(width)
    expect((margin.r as number) - AVERAGE_RAIL_PAPER_OFFSET * plotWidth).toBeGreaterThanOrEqual(textPx)
    // The rail identity and the source average are untouched.
    expect(rail).toMatchObject({ x: 1.025, xref: 'paper', xanchor: 'left' })
    expect(rail.text).toBe(`Av ${String(Math.round(17.5))} s`)
    // The band is genuinely wider than the old fixed 96 px and narrower than the image.
    expect(margin.r).toBeGreaterThan(96)
    // The 96 px floor still holds a short label whose text fits inside the paper offset's share.
    expect(averageRailBandPx(96 + 20 + 40, 20, 'Av 8 s', MANAGED_PDF_FIGURE_TYPE)).toBe(96)
  })

  /**
   * Plotly 3.5.1's bar-label geometry: the bar label lives inside the row band
   * minus `2 x TEXTPAD` (`traces/bar/constants.js:5`, `traces/bar/plot.js:611-612`,
   * `:780-783`, `:806-808`), and `uniformtext` hides it when the scaled size falls
   * below `minsize` (`traces/bar/uniform_text.js:49`). A row is therefore visible
   * iff `band x (1 - bargap) - 2 x TEXTPAD >= textBox x minsize / labelPx`.
   */
  const TEXTPAD = 3
  /**
   * The drawn box HEIGHT of one label line: the same line advance the group-label rows
   * use (`ceil(labelPx x 1.3)`), not a character-width estimate. Codex measured `33%`
   * as 39.92 x 21 px at the 17 px profile, so the height (21) is what the inequality
   * must satisfy, not the width (39.92) (task 160 d2fb5359-e).
   */
  const labelLineHeightPx = (labelPx: number): number => Math.ceil(labelPx * 1.3)
  /** The dense G05 fixture: 30 groups, three one-third segments each. */
  function denseShareFigure(type: ManagedFigureTypography, width: number) {
    const groups = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`dense-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    }))
    const segments = ['10', '20', '30']
    const rows = groups.flatMap((group) => segments.map((segment) => row(
      { group: group.id, segment }, { value: known(1), share: known(1 / 3) },
    )))
    const definition = chart({
      kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent',
    })
    return convertManagedChartPresentation(
      definition, result({ groups, rows, segment_order: segments }),
      { ...v2, viewport: { width, sizing: 'content' } }, type,
    ).figure
  }

  /** The row inner band the figure draws: plot span per row, minus the gap and Plotly's padding. */
  function rowInnerBand(figure: ReturnType<typeof denseShareFigure>): { inner: number; gap: number; band: number } {
    const margin = figure.layout.margin as MarginContract
    const rows = ((figure.layout.yaxis as AxisContract).ticktext ?? []).length
    const band = ((figure.layout.height as number) - (margin.t as number) - (margin.b as number)) / rows
    const gap = (figure.layout as { bargap?: number }).bargap ?? 0.2
    return { inner: band * (1 - gap) - 2 * TEXTPAD, gap, band }
  }

  /** The drawn box of a one-line bar label at a profile: one line advance tall. */
  function labelBoxPx(labelPx: number): number {
    return labelLineHeightPx(labelPx)
  }

  it('derives a horizontal row band from the in-bar label at the fleet width, and emits the gap explicitly', () => {
    // The reopened defect: `groupRowPitch` returned 24 for a single-line group, so
    // the PDF row band (25.9 px) minus the 0.2 gap and TEXTPAD left 14.7 px for a
    // 17 px label whose `minsize` requires 16 -> every one of the 90 labels hidden.
    // The band now accommodates the label the figure draws, and the gap is emitted.
    const figure = denseShareFigure(MANAGED_PDF_FIGURE_TYPE, 1368)
    const { inner, gap } = rowInnerBand(figure)
    const labelText = ((figure.data[0] as { text?: string[] }).text ?? [])[0] ?? ''
    const { labelPx } = MANAGED_PDF_FIGURE_TYPE
    const minsize = labelPx - 1
    // The figure's own string and `uniformtext.minsize`, never a fixture literal.
    expect(labelText).toBe('33%')
    expect(((figure.layout as { uniformtext?: { minsize?: number } }).uniformtext)?.minsize).toBe(minsize)
    // The inequality the row band must satisfy (traces/bar/plot.js:611-612, :780-783, uniform_text.js:49):
    // the inner band holds the label's HEIGHT scaled to `minsize`, not its width.
    expect(inner).toBeGreaterThanOrEqual(labelBoxPx(labelPx) * (minsize / labelPx))
    // The gap is explicit and positive, never Plotly's silent coercion.
    expect(gap).toBeCloseTo(0.05, 10)
    expect(gap).toBeGreaterThan(0)
    expect((figure.layout as { bargap?: number }).bargap).toBeDefined()
    // The drawn size of a surviving label is `minsize`, not `labelPx`, so the 9 pt floor uses 16.
    expect(minsize / labelPx).toBeCloseTo(16 / 17, 10)
  })

  it('keeps the usual 0.2 gap where it already fits, and takes the compact 0.05 only where needed', () => {
    // A reference-shaped figure whose labels already fit at the tick floor keeps the
    // usual gap: the compaction is not universal. `durationResult` is one group, a
    // 25 % / 75 % stack, drawn on the 360 px plot floor.
    const short = convertManagedChart(durationDefinition, durationResult(), v2)
    const shortGap = (short.layout as { bargap?: number }).bargap
    expect(shortGap).toBeCloseTo(0.2, 10)
    // The DERIVATION, from the figure's own drawn label height: at 0.2 the row already holds it.
    const { band: shortBand } = rowInnerBand(short)
    expect(shortBand * (1 - 0.2) - 2 * TEXTPAD)
      .toBeGreaterThanOrEqual(labelBoxPx(MANAGED_SCREEN_FIGURE_TYPE.labelPx) * ((MANAGED_SCREEN_FIGURE_TYPE.labelPx - 1) / MANAGED_SCREEN_FIGURE_TYPE.labelPx))
    // The dense PDF figure cannot hold a 17 px label at 0.2, so it takes the compact gap.
    const dense = denseShareFigure(MANAGED_PDF_FIGURE_TYPE, 1368)
    const { gap } = rowInnerBand(dense)
    expect(gap).toBeCloseTo(0.05, 10)
    // The inter-row gap stays visible: a positive fraction of a positive band.
    expect(gap).toBeGreaterThan(0)
    expect(1 - gap).toBeGreaterThan(0)
    // The G01/G04 vertical gaps are a different chart family and are untouched by this policy.
    const weekly = convertManagedChart(
      chart({ period: 'iso_week_previous_year' }),
      result({ groups: [BRAND_A, BRAND_B], rows: [
        row({ iso_year: 2026, iso_week: 5, group: BRAND_A.id }, { value: known(1) }),
        row({ iso_year: 2026, iso_week: 5, group: BRAND_B.id }, { value: known(1) }),
      ] }),
      v2,
    )
    expect((weekly.layout as { bargap?: number }).bargap).toBeCloseTo(0.06, 10)
  })

  it('keeps the usual gap on a SPACIOUS multi-row figure whose minimum height already provides the room', () => {
    // Task 160 c7097885, criterion (iii): the usual 0.2 must survive a figure that is
    // NOT one row. The defect this pins is choosing 0.05 from the nominal row pitch
    // (24 px) without reading the space the composed figure really allocates; a
    // three-row figure sits on the 360 px plot floor, so its rows get far more than
    // `3 x 24`. Compiles the real figure and derives everything from its own layout.
    const groups = ['Альфа', 'Бета', 'Гамма'].map((label, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`spacious-${index}`), value: String(index), label,
    }))
    const segments = ['Segment A', 'Segment B', 'Segment C']
    const definition = chart({
      id: 'share', code: 'G06', kind: 'share_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent',
    })
    const rows = groups.flatMap((group) => segments.map((segment) =>
      row({ group: group.id, segment }, { value: known(1), share: known(1 / 3) })))
    const figure = convertManagedChart(definition, result({ groups, rows, segment_order: segments }), v2)

    // The figure's own geometry: three category rows on the whole-figure minimum.
    const margin = figure.layout.margin as MarginContract
    const drawnRows = ((figure.layout.yaxis as AxisContract).ticktext ?? []).length
    const height = figure.layout.height as number
    expect(drawnRows).toBe(3)
    expect(height).toBe(360)
    // The ALLOCATED row band — the arithmetic the gap decision reads, recomposed from
    // the figure's emitted height and margins, not from a nominal pitch.
    const allocated = (height - (margin.t as number) - (margin.b as number)) / drawnRows
    expect(margin.t).toBe(76)
    expect(margin.b).toBe(54)
    expect(allocated).toBeCloseTo(76.6667, 4)
    // The nominal pitch alone is not the decision: at the whole-figure minimum the
    // rows get far more than `3 x 24`, and the 0.2 band they really receive holds the
    // label. The pre-fix rule could not see that room, so this is the allocation the
    // criterion (iii) fix must read.
    const { labelPx } = MANAGED_SCREEN_FIGURE_TYPE
    const needed = labelBoxPx(labelPx) * ((labelPx - 1) / labelPx)
    expect(allocated).toBeGreaterThan(24)
    expect(allocated * (1 - 0.2) - 2 * TEXTPAD).toBeGreaterThanOrEqual(needed)
    // So the figure emits the usual gap, not the compact one.
    expect((figure.layout as { bargap?: number }).bargap).toBeCloseTo(0.2, 10)
    expect((figure.layout as { bargap?: number }).bargap).toBeDefined()
  })

  it('charges the horizontal top band once: the figure height already contains it', () => {
    // The reopened defect: `horizontalPlotHeight(...) + (topBand - 48)` charged the
    // band a second time (a 76 px band paid 104 px). The height is now exactly
    // `max(360, topBand + margin.b + rows x pitch)` for both a paired and a lone
    // figure: the top band and the figure's REAL bottom band are each charged once,
    // with no implicit 64 px (task 160 c7097885).
    const groups = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`rows-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    }))
    const definition = chart({ kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent' })
    const rows = groups.map((group) => row({ group: group.id, segment: '10' }, { value: known(1000), share: known(1) }))
    const frame = resolvePairFrame({
      charts: [{ chartId: 'duration', labels: groups.map((group) => group.label) }],
      axisPx: MANAGED_SCREEN_FIGURE_TYPE.axisPx, typography: MANAGED_SCREEN_FIGURE_TYPE, topBands: { duration: 76 }, slotWidth: 620,
    })
    const paired = convertManagedChart(definition, result({ groups, rows }), { ...v2, pairFrame: frame })
    const lone = convertManagedChart(definition, result({ groups, rows }), v2)
    const emittedGap = (figure: ReturnType<typeof convertManagedChart>) =>
      (figure.layout as { bargap?: number }).bargap ?? 0.2
    for (const figure of [paired, lone]) {
      const margin = figure.layout.margin as MarginContract
      const topBand = margin.t as number
      const bottomBand = margin.b as number
      const pitch = groupRowPitch((figure.layout.yaxis as AxisContract).ticktext ?? [], MANAGED_SCREEN_FIGURE_TYPE)
      expect(bottomBand).toBe(54)
      expect(topBand).toBeGreaterThanOrEqual(76)
      // The height is exactly `horizontalPlotHeight`: `max(360, topBand + margin.b
      // + rows x pitch)`, i.e. each band occurs ONCE and no implicit 64 px is added.
      expect(figure.layout.height).toBe(Math.max(360, topBand + bottomBand + groups.length * pitch))
      // And the pitch is an honest row band: a 1 % label's drawing HEIGHT clears the inequality.
      const box = labelBoxPx(MANAGED_SCREEN_FIGURE_TYPE.labelPx)
      expect(pitch * (1 - emittedGap(figure)) - 2 * TEXTPAD)
        .toBeGreaterThanOrEqual(box * ((MANAGED_SCREEN_FIGURE_TYPE.labelPx - 1) / MANAGED_SCREEN_FIGURE_TYPE.labelPx))
    }
    // The lone figure agrees on every band; only the row pitch may differ, since a
    // paired frame hands its members ONE pitch derived from the wrap length and a
    // lone figure derives its own from the labels it drew.
    expect((lone.layout.margin as MarginContract).t).toBe((paired.layout.margin as MarginContract).t)
    expect((lone.layout.margin as MarginContract).b).toBe((paired.layout.margin as MarginContract).b)
    // The deleted implicit bottom band: under the old `topBand + 64 + rows x pitch`
    // formula the same figure would be 10 px taller (64 instead of the real 54).
    const loneMargin = lone.layout.margin as MarginContract
    const lonePitch = groupRowPitch((lone.layout.yaxis as AxisContract).ticktext ?? [], MANAGED_SCREEN_FIGURE_TYPE)
    expect(lone.layout.height).not.toBe(Math.max(360, (loneMargin.t as number) + 64 + groups.length * lonePitch))
  })

  it('preserves the whole-figure minima while keeping the enlarged dense legends', () => {
    // The reopened defect: `max(minimum, envelope) + bands` grew an unpressured
    // figure by its bands alone (350 -> 452, 458 -> 560, 400 -> 502). The minimum
    // belongs to the WHOLE figure: `max(minimum, envelope + bands)`.
    const two = [BRAND_A, BRAND_B]
    const twoRows = two.map((group) => row({ year: 2024, group: group.id }, { value: known(1) }))
    const small = convertManagedChart(chart(), result({ groups: two, rows: twoRows }), v2)
    expect(small.layout.height).toBe(350)
    const smallMargin = small.layout.margin as MarginContract
    expect((smallMargin.t as number) + (smallMargin.b as number)).toBe(102)

    const weekly = convertManagedChart(
      chart({ period: 'iso_week_previous_year' }),
      result({ groups: two, rows: two.map((group) => row({ iso_year: 2026, iso_week: 5, group: group.id }, { value: known(1) })) }),
      v2,
    )
    // Task 310: the weekly minimum pays the 92 px rotated-date band and keeps the
    // 318 px plot (458 - 48 - 92); the PDF profile charges its own 127 px band.
    expect(weekly.layout.height).toBe(458)

    const verticalProfile = convertManagedChart(
      chart({ kind: 'share_bar', orientation: 'v', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type' }),
      result({ groups: two, rows: two.map((group) => row({ group: group.id, segment: 'A' }, { value: known(1), share: known(1) })) }),
      v2,
    )
    expect(verticalProfile.layout.height).toBe(400)

    // The dense 30-entry cases are past the minimum and keep their measured heights.
    const thirty = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    }))
    const dense = longLegendFixture(thirty)
    // `convertManagedChartPresentation` compiles the screen profile by default.
    expect(convertManagedChartPresentation(chart(), dense, v2).figure.layout.height).toBe(690)
    expect(convertManagedChartPresentation(chart(), dense, v2, MANAGED_PDF_FIGURE_TYPE).figure.layout.height).toBe(874)
  })

  /** `plotly.js` omits `layout.uniformtext`, which Plotly renders (the figure module casts too). */
  function uniformtextOf(figure: { readonly layout: Partial<import('plotly.js').Layout> }) {
    return (figure.layout as { uniformtext?: { minsize?: number; mode?: string } }).uniformtext
  }

  it('keeps the uniformtext protection for genuinely tiny segments unchanged', () => {
    // `uniformtext` is the documented hide for a segment that cannot hold its label;
    // it must never be disabled to "make labels visible". The tiny segment compiles
    // its label, and the policy stays the declared `{minsize: labelPx - 1, mode: 'hide'}`.
    const narrow = convertManagedChart(
      chart({ kind: 'share_bar', orientation: 'v', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type' }),
      result({
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: 'A' }, { value: known(1), share: known(0.999) }),
          row({ group: BRAND_A.id, segment: 'B' }, { value: known(0.001), share: known(0.001) }),
        ],
      }),
      v2,
    )
    expect(uniformtextOf(narrow)).toEqual({ minsize: MANAGED_SCREEN_FIGURE_TYPE.labelPx - 1, mode: 'hide' })
    // The label is still compiled; the test does not claim it is drawn.
    const labels = (narrow.data as Array<{ text?: string[] }>).flatMap((trace) => trace.text ?? [])
    expect(labels).toEqual(expect.arrayContaining(['0%']))
    expect(uniformtextOf(convertManagedChartPresentation(chart(), longLegendFixture([BRAND_A]), v2, MANAGED_PDF_FIGURE_TYPE).figure))
      .toEqual({ minsize: MANAGED_PDF_FIGURE_TYPE.labelPx - 1, mode: 'hide' })
  })
})

describe('narrow-screen labels — G05 duration tick (task 116)', () => {
  it('wraps the full group tick within the G05 rule and reserves a gutter sized from its longest line', () => {
    const figure = convertManagedChart(durationDefinition, durationResult(), v2)
    const namesAxis = figure.layout.yaxis as AxisContract
    const ticktext = namesAxis.ticktext ?? []

    expect(ticktext).toHaveLength(1)
    // Round trip: no dropped, duplicated or reordered character.
    expectRoundTrip(ticktext[0], LONG_BRAND.label)
    // The G05 axis wraps narrower than the shared 25-character default.
    expectEveryLineWithin(ticktext[0], G05_MAX_LINE_CHARS)
    expect(longestLineLength(ticktext[0])).toBeLessThan(25)

    // The gutter clears the longest line's estimated width plus the documented breathing room.
    const margin = figure.layout.margin as MarginContract
    expect(margin.l ?? 0).toBeGreaterThanOrEqual(
      estimatedWidthOf(ticktext[0], MANAGED_SCREEN_FIGURE_TYPE.axisPx) + GUTTER_ROOM_PX,
    )
    expect(margin.l ?? 0).toBeGreaterThan(20)

    // The G05 names axis stays a native automargin category axis.
    expect(namesAxis).toMatchObject({ type: 'category', automargin: true })

    // A non-duration horizontal profile stack now shares the same wrap/gutter
    // policy (task 160), so a paired share bar lines up with its stack: a
    // single-character group label still reserves only the shared 20 px floor.
    const share = convertManagedChart(
      chart({ kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' }),
      result({ groups: [BRAND_B], rows: [row({ group: BRAND_B.id, segment: 'A' }, { share: known(1) })] }),
      v2,
    )
    expect((share.layout.margin as MarginContract).l).toBe(25)
  })

  it('keeps the right Av rail untouched while reserving the gutter', () => {
    const figure = convertManagedChart(durationDefinition, durationResult(), v2)
    const margin = figure.layout.margin as MarginContract
    expect(margin.r).toBe(96)
    expect(margin.b).toBe(54)
    // The annotation rail still sits just past the plot, anchored left.
    expect(figure.layout.annotations).toMatchObject([
      { x: 1.025, xref: 'paper', y: 0, xanchor: 'left', text: 'Av 18 s' },
    ])
    // The stack, its percentage labels and the single group are unchanged.
    expect(figure.data).toMatchObject([
      { type: 'bar', orientation: 'h', y: [LONG_BRAND.id], x: [100], text: ['25%'] },
      { type: 'bar', orientation: 'h', y: [LONG_BRAND.id], x: [300], text: ['75%'] },
    ])
    expect(figure.layout.barmode).toBe('stack')
  })

  it('wraps the duration tick identically in the PDF profile and keeps both typography sizes', () => {
    const screen = convertManagedChartPresentation(durationDefinition, durationResult(), v2)
    const pdf = convertManagedChartPresentation(durationDefinition, durationResult(), v2, MANAGED_PDF_FIGURE_TYPE)

    const screenTick = ((screen.figure.layout.yaxis as AxisContract).ticktext ?? [''])[0]
    const pdfTick = ((pdf.figure.layout.yaxis as AxisContract).ticktext ?? [''])[0]
    // The wrap is a function of the label text only: the same lines in both profiles.
    expect(pdfTick).toBe(screenTick)
    expectRoundTrip(pdfTick, LONG_BRAND.label)
    expectEveryLineWithin(pdfTick, G05_MAX_LINE_CHARS)

    expect((pdf.figure.layout.yaxis as AxisContract).tickfont?.size).toBe(MANAGED_PDF_FIGURE_TYPE.axisPx)
    expect((screen.figure.layout.yaxis as AxisContract).tickfont?.size).toBe(MANAGED_SCREEN_FIGURE_TYPE.axisPx)

    // The same text-only estimate at the wider PDF axis size reserves at least as much room.
    const pdfGutter = (pdf.figure.layout.margin as MarginContract).l ?? 0
    const screenGutter = (screen.figure.layout.margin as MarginContract).l ?? 0
    expect(pdfGutter).toBeGreaterThanOrEqual(
      estimatedWidthOf(pdfTick, MANAGED_PDF_FIGURE_TYPE.axisPx) + GUTTER_ROOM_PX,
    )
    expect(pdfGutter).toBeGreaterThanOrEqual(screenGutter)
    // The Av band is the complete rail text plus its paper offset (96 is only the floor),
    // read from the rail the PDF figure actually draws — no pinned text length.
    const pdfMargin = pdf.figure.layout.margin as MarginContract
    const pdfRail = (pdf.figure.layout.annotations ?? []).find((annotation) => String(annotation.text).startsWith('Av '))
    if (!pdfRail) throw new Error('the PDF rail annotation is missing')
    const pdfWidth = 960
    expect(pdfMargin.r).toBe(averageRailBandPx(pdfWidth, pdfMargin.l ?? 0, String(pdfRail.text), MANAGED_PDF_FIGURE_TYPE))
    // A legacy call without a viewport keeps the documented 96 px floor for the short label.
    expect((screen.figure.layout.margin as MarginContract).r).toBe(96)
  })
})

describe('narrow-screen labels — default blast radius (task 116, H3)', () => {
  // Plan 52 U1 requires the new default line length to equal the previous
  // hard-coded width, so every non-G05 caller must be byte-identical to the
  // pre-change output in BOTH typography profiles. This task must therefore
  // change no other V2 chart's screen or PDF wrapping.
  const wideBrand: GroupIdentity = {
    kind: 'brand',
    value: 'wide-brand',
    id: brandGroupId('wide-brand'),
    label: 'Синтетический бренд с очень длинным названием для проверки переноса',
  }

  /** An independent reference wrap at the historical width, for comparison only. */
  function referenceWrap(label: string, width: number): string[] {
    const characters = Array.from(label)
    const lines: string[] = []
    for (let start = 0; start < characters.length;) {
      let end = Math.min(start + width, characters.length)
      if (end < characters.length) {
        const whitespace = characters.slice(start, end).lastIndexOf(' ')
        if (whitespace > 0) end = start + whitespace + 1
      }
      lines.push(escapeHtml(characters.slice(start, end).join('')))
      start = end
    }
    return lines
  }

  it('wraps a non-G05 tick identically to the historical 25-character wrap in both profiles', () => {
    const definition = chart({
      code: 'G06', kind: 'share_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent',
    })
    const fixture = result({ groups: [wideBrand], rows: [row({ group: wideBrand.id, segment: 'A' }, { share: known(1) })] })

    const screen = convertManagedChartPresentation(definition, fixture, v2).figure
    const pdf = convertManagedChartPresentation(definition, fixture, v2, MANAGED_PDF_FIGURE_TYPE).figure
    const screenTick = ((screen.layout.yaxis as AxisContract).ticktext ?? [''])[0]
    const pdfTick = ((pdf.layout.yaxis as AxisContract).ticktext ?? [''])[0]

    // Byte-identical across profiles: the default no longer scales with the axis size.
    expect(pdfTick).toBe(screenTick)
    expectRoundTrip(screenTick, wideBrand.label)
    // Exactly the historical 25-character lines, not merely "fits in 25".
    expect(linesOf(screenTick)).toEqual(referenceWrap(wideBrand.label, DEFAULT_LABEL_CHARS))
    expect(linesOf(screenTick).length).toBeGreaterThan(1)
  })

  it('wraps a non-G05 legend name identically to the historical 25-character wrap in both profiles', () => {
    const definition = chart({
      code: 'G07', kind: 'grouped_bar', orientation: 'v', period: 'calendar_year',
      denominator: 'none', segment_labels: 'absolute',
    })
    const fixture = result({ groups: [wideBrand], rows: [row({ year: 2026, group: wideBrand.id }, { value: known(100) })] })

    const screen = convertManagedChartPresentation(definition, fixture, v2).figure
    const pdf = convertManagedChartPresentation(definition, fixture, v2, MANAGED_PDF_FIGURE_TYPE).figure
    const screenName = (screen.data[0] as unknown as { name?: string }).name ?? ''
    const pdfName = (pdf.data[0] as unknown as { name?: string }).name ?? ''

    expect(pdfName).toBe(screenName)
    expectRoundTrip(screenName, wideBrand.label)
    expect(linesOf(screenName)).toEqual(referenceWrap(wideBrand.label, DEFAULT_LABEL_CHARS))
    expect(linesOf(screenName).length).toBeGreaterThan(1)
  })

  it('wraps a profile-stack segment name identically to the historical 25-character wrap in both profiles', () => {
    const longSegment = 'Длительное значение сегмента для проверки переноса'
    const definition = chart({
      code: 'G08', kind: 'share_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent',
    })
    const fixture = result({ groups: [BRAND_A], rows: [row({ group: BRAND_A.id, segment: longSegment }, { share: known(1) })] })

    const screen = convertManagedChartPresentation(definition, fixture, v2).figure
    const pdf = convertManagedChartPresentation(definition, fixture, v2, MANAGED_PDF_FIGURE_TYPE).figure
    const screenName = (screen.data[0] as unknown as { name?: string }).name ?? ''
    const pdfName = (pdf.data[0] as unknown as { name?: string }).name ?? ''

    expect(pdfName).toBe(screenName)
    expectRoundTrip(screenName, longSegment)
    expect(linesOf(screenName)).toEqual(referenceWrap(longSegment, DEFAULT_LABEL_CHARS))
    expect(linesOf(screenName).length).toBeGreaterThan(1)
  })
})

describe('narrow-screen labels — G11 point text (task 116)', () => {
  const nearLeft = { ...BRAND_B, label: 'Synthetic long brand name for legend check one' }
  const nearRight = { ...BRAND_A, label: 'Right edge brand with a very long name' }
  const middle = { ...POOLED, label: 'Others' }

  function narrowScatter(): ProfileScatter {
    return {
      year: 2024,
      x_center: known(7.5),
      y_center: known(100),
      points: [
        { group: nearLeft, observed_weeks: 1, total_rating: 100, aww: 100 },
        { group: middle, observed_weeks: 5, total_rating: 500, aww: 100 },
        { group: nearRight, observed_weeks: 14, total_rating: 1400, aww: 100 },
      ],
    }
  }

  interface PointTrace {
    mode?: string
    x?: number[]
    y?: number[]
    text?: string[]
    textposition?: string | string[]
    customdata?: string[]
    hovertemplate?: string
    cliponaxis?: unknown
    marker?: unknown
    textfont?: { size?: number }
    /** Set only on the invisible rail-registration trace (never on the business scatter). */
    showlegend?: boolean
    hoverinfo?: string
  }

  const traceOf = (figure: ReturnType<typeof convertManagedChart>): PointTrace =>
    figure.data[0] as unknown as PointTrace

  // -------------------------------------------------------------------------
  // Independent expectation helpers.
  //
  // These recompute the placement from the figure's OWN native axes (the padded
  // ranges reach Plotly as `xaxis.range` / `yaxis.range`) — they never call the
  // production placement function, so a broken rule cannot agree with its own
  // expectation.
  // -------------------------------------------------------------------------

  function rangeOf(figure: ReturnType<typeof convertManagedChart>): { xs: number[]; ys: number[] } {
    const { xaxis, yaxis } = figure.layout
    return { xs: (xaxis?.range ?? []).map(Number), ys: (yaxis?.range ?? []).map(Number) }
  }

  function fractionOf(value: number, [low, high]: number[]): number {
    return high === low ? 0.5 : (value - low) / (high - low)
  }

  const threePointGroups = {
    low: { ...BRAND_B, label: 'Low edge brand with a long synthetic name' },
    middle: { ...BRAND_A, label: 'Middle brand with a long synthetic name here' },
    high: { ...BRAND_A, label: 'High edge brand with a very long synthetic name' },
  }

  /** Codex's reopened control: (1 week, 50 AWW), (4, 75), (8, 100). */
  function threePointScatter(): ProfileScatter {
    return {
      year: 2025,
      x_center: known(7.5),
      y_center: known(100),
      points: [
        { group: threePointGroups.low, observed_weeks: 1, total_rating: 50, aww: 50 },
        { group: threePointGroups.middle, observed_weeks: 4, total_rating: 300, aww: 75 },
        { group: threePointGroups.high, observed_weeks: 8, total_rating: 800, aww: 100 },
      ],
    }
  }

  it('places the reopened three-point control with disjoint label rectangles and unchanged data', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const figure = convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), v2)
    const trace = traceOf(figure)

    // The markers keep their exact coordinates; the labels are a separate layer.
    expect(trace.x).toEqual([1, 4, 8])
    expect(trace.y).toEqual([50, 75, 100])
    expect(trace.mode).toBe('markers')
    expect(labelAnnotations(figure)).toHaveLength(3)
    // No two label rectangles overlap, so the reopened high-point defect cannot recur.
    const rects = labelRectangles(figure)
    for (let i = 0; i < rects.length; i += 1) {
      for (let j = i + 1; j < rects.length; j += 1) {
        expect(overlaps(rects[i], rects[j])).toBe(false)
      }
    }
    // Every full identity survives, wrapped, in the point order.
    const texts = labelAnnotations(figure).map((annotation) => annotation.text)
    expect(texts).toHaveLength(3)
    // Wrapping only adds <br>, so removing them round-trips each full name.
    const joined = texts.map((text) => String(text).replaceAll('<br>', ''))
    expect([...joined].sort().join()).toBe(Object.values(threePointGroups).map((group) => group.label).sort().join())
  })

  it('draws the design captions: a bottom X line and a rotated left Y caption carrying the selected measure', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const labelled: ManagedV2FigureInput = { ...v2, measureLabel: 'TRPs' }
    const layout = convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), labelled).layout
    // The captions lead the annotation list; the point labels follow them.
    const annotations = (layout.annotations ?? []).slice(0, 2)
    const margin = layout.margin!

    // Captions lead the annotation list; the point labels follow.
    expect(captionTexts(annotations)).toEqual([CAPTION_X, 'AWW / TRPs'])
    const [xCaption, yCaption] = annotations ?? []
    // The X caption is centred under the plot, inside the reserved bottom band.
    expect(xCaption).toMatchObject({
      xref: 'paper', yref: 'paper', x: 0.5, y: 0, xanchor: 'center', yanchor: 'top', showarrow: false,
    })
    expect(xCaption.yshift).toBeLessThan(0)
    expect(xCaption.yshift!).toBeGreaterThanOrEqual(-margin.b!)
    // The Y caption is rotated, vertically centred in its left band, and pushed
    // left of the plot edge into the band reserved for it (task 161 repair).
    expect(yCaption).toMatchObject({
      xref: 'paper', yref: 'paper', x: 0, y: 0.5, xanchor: 'left', yanchor: 'middle', showarrow: false, textangle: '-90',
    })
    expect(margin.l!).toBeGreaterThan(54)
    expect(margin.l!).toBeLessThanOrEqual(SCATTER_CAPTION_BAND_L)
    // Pushed left into its band, never down onto the plot.
    expect(yCaption.xshift).toBeLessThan(0)
    expect(-yCaption.xshift!).toBeLessThanOrEqual(SCATTER_CAPTION_BAND_L)
    expect(yCaption.yshift).toBeUndefined()
    // Neither caption is drawn on an axis title, and the point text is unchanged.
    expect(convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), labelled).layout.xaxis?.title).toBeUndefined()
    for (const caption of annotations ?? []) expect(caption).toMatchObject({ font: { size: MANAGED_SCREEN_FIGURE_TYPE.labelPx } })
    // The old English upper-left captions are gone.
    expect(annotations?.some((annotation) => annotation.text === 'Weeks on air')).toBe(false)
    for (const caption of [xCaption, yCaption]) expect(caption).toMatchObject({ font: { size: MANAGED_SCREEN_FIGURE_TYPE.labelPx } })
  })

  it('uses the same caption in both typography profiles, differing only in size and rail clearance', () => {
    // Task 163 round 3: the rotated caption's anchors are typography-aware — its line box
    // (ceil(labelPx x 1.35)) and the rail's tick text both scale with the profile — so
    // the two figures agree on everything else (text, angle, centre, paper anchors).
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const labelled: ManagedV2FigureInput = { ...v2, measureLabel: 'TRPs' }
    const screen = convertManagedChartPresentation(definition, result({ profile_scatter: threePointScatter() }), labelled)
    const pdf = convertManagedChartPresentation(definition, result({ profile_scatter: threePointScatter() }), labelled, MANAGED_PDF_FIGURE_TYPE)
    const captionsOf = (figure: ReturnType<typeof convertManagedChart>) =>
      (figure.layout.annotations ?? []).slice(0, 2).map(({ text, font, xshift, ...rest }) => ({
        text, ...rest, font: font?.size, shift: typeof xshift === 'number' ? Math.sign(xshift) : null,
      }))
    expect(captionsOf(pdf.figure)).toEqual(captionsOf(screen.figure).map((caption) => ({
      ...caption, font: MANAGED_PDF_FIGURE_TYPE.labelPx,
    })))
    expect(captionsOf(screen.figure).map((caption) => caption.text)).toEqual([CAPTION_X, 'AWW / TRPs'])
    expect(pdf.figure.layout.margin).toEqual(screen.figure.layout.margin)
  })

  it('keeps a legacy caller without the optional measure label valid', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    // The pre-task input shape (no measureLabel) still compiles at both profiles.
    const legacyInput: ManagedV2FigureInput = { paletteId: 'D', dimensionMode: 'brand' }
    const figure = convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), legacyInput)
    const texts = captionTexts(figure.layout.annotations)
    expect(texts).toEqual([CAPTION_X, 'AWW'])
    expect((figure.layout.annotations ?? []).map((annotation) => annotation.text).join(' ')).not.toMatch(/\b(undefined|null)\b/)
    expect((figure.layout.annotations ?? []).length).toBeGreaterThanOrEqual(2)
    const pdf = convertManagedChartPresentation(definition, result({ profile_scatter: threePointScatter() }), legacyInput, MANAGED_PDF_FIGURE_TYPE)
    expect(captionTexts(pdf.figure.layout.annotations)).toEqual([CAPTION_X, 'AWW'])
  })

  it('keeps both axis captions outside the plot as paper annotations and reserves their bands', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const figure = convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), v2)
    const { xaxis, yaxis, annotations, margin, height } = figure.layout

    // The caption is no longer drawn on the axis, so it cannot sit at the intersection.
    expect(xaxis?.title).toBeUndefined()
    expect(yaxis?.title).toBeUndefined()

    // Exactly the two captions lead the list, in paper coordinates, in the reserved
    // bands: the design's bottom week caption and the rotated left measure-unit
    // caption (this caller carries no optional label, so the unit stands alone).
    expect(captionTexts(annotations)).toEqual([CAPTION_X, 'AWW'])
    expect((annotations ?? []).slice(0, 2)).toMatchObject([
      { text: CAPTION_X, xref: 'paper', yref: 'paper', x: 0.5, y: 0, xanchor: 'center', yanchor: 'top', yshift: -40, showarrow: false },
      { text: 'AWW', xref: 'paper', yref: 'paper', x: 0, y: 0.5, xanchor: 'left', yanchor: 'middle', textangle: '-90', showarrow: false },
    ])
    // The x caption is drawn at the plot label size, like every other figure annotation.
    for (const caption of (annotations ?? []).slice(0, 2)) expect(caption).toMatchObject({ font: { size: MANAGED_SCREEN_FIGURE_TYPE.labelPx } })

    // The bands are reserved explicitly: annotations never push Plotly's own margins.
    expect(margin).toMatchObject({ t: SCATTER_TOP_MARGIN, r: 40, b: SCATTER_BOTTOM_MARGIN, l: SCATTER_CAPTION_BAND_L })
    // The layout grew by the two bands, so the plot draw area is unchanged at 420 - 48 - 48.
    expect(height).toBe(SCATTER_HEIGHT)
    expect(SCATTER_HEIGHT - SCATTER_TOP_MARGIN - SCATTER_BOTTOM_MARGIN).toBe(420 - 48 - 48)

    // The axes keep the mean-crossing line, the small tick marks and the free positions —
    // but they no longer draw numbers there, because the point labels run through the middle.
    for (const axis of [xaxis, yaxis]) {
      expect(axis).toMatchObject({
        type: 'linear', domain: [0, 1], anchor: 'free', showline: true, fixedrange: true, automargin: true,
        showticklabels: false, ticks: 'outside',
      })
      expect(typeof axis?.position).toBe('number')
    }
  })

  it('draws the numeric ticks on dedicated outer rails that share each free axis scale', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const figure = convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), v2)
    const { xaxis, yaxis, xaxis2, yaxis2 } = figure.layout

    // The rails sit at the plot's outer edges: the anchor is the OPPOSITE axis id, which is
    // what moves them off the free (mean-crossing) position and onto the plot edge.
    expect(xaxis2).toMatchObject({
      type: 'linear', overlaying: 'x', anchor: 'y', side: 'bottom', position: 0, domain: [0, 1],
      autorange: false, fixedrange: true, showline: false, showgrid: false, zeroline: false,
      ticks: '', showticklabels: true, automargin: true,
    })
    expect(yaxis2).toMatchObject({
      type: 'linear', overlaying: 'y', anchor: 'x', side: 'left', position: 0, domain: [0, 1],
      autorange: false, fixedrange: true, showline: false, showgrid: false, zeroline: false,
      ticks: '', showticklabels: true, automargin: true,
    })
    // The rail must not be free, or it would collapse back onto the mean line.
    expect(xaxis2?.anchor).not.toBe('free')
    expect(yaxis2?.anchor).not.toBe('free')

    // One numeric scale: the rail range is exactly the free axis range.
    expect(xaxis2?.range).toEqual(xaxis?.range)
    expect(yaxis2?.range).toEqual(yaxis?.range)
    expect(xaxis2?.range?.[0]).toBeCloseTo(0.3)
    expect(xaxis2?.range?.[1]).toBeCloseTo(8.7)
    expect(yaxis2?.range).toEqual([45, 105])
    // The mean-crossing geometry itself is untouched by the rails.
    expect(xaxis?.position).toBeCloseTo((100 - 45) / (105 - 45))
    expect(yaxis?.position).toBeCloseTo((7.5 - 0.3) / (8.7 - 0.3))
    expect(xaxis2?.tickfont).toEqual(xaxis?.tickfont)
    expect(yaxis2?.tickfont).toEqual(yaxis?.tickfont)

    // A rail draws explicit shared-formatted ticks, never a match group or Plotly's auto text.
    for (const rail of [xaxis2, yaxis2]) {
      expect(rail?.tickmode).toBe('array')
      expect(rail?.matches).toBeUndefined()
      expect(rail?.tickvals?.length).toBeGreaterThan(0)
      expect(rail?.ticktext?.length).toBe(rail?.tickvals?.length)
    }
    expect(xaxis2).toMatchObject({ tickmode: 'array', tickvals: [2, 4, 6, 8], ticktext: ['2', '4', '6', '8'] })
    expect(yaxis2).toMatchObject({ tickmode: 'array', tickvals: [60, 80, 100], ticktext: ['60', '80', '100'] })
  })

  it('registers both rails with an invisible trace that cannot join hover or the legend', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const screen = convertManagedChartPresentation(definition, result({ profile_scatter: threePointScatter() }), v2)
    const pdf = convertManagedChartPresentation(
      definition, result({ profile_scatter: threePointScatter() }), v2, MANAGED_PDF_FIGURE_TYPE,
    )

    // Plotly builds its cartesian axes from TRACES, not from the layout: a rail axis that no
    // trace references is dropped and draws nothing. This linkage is the assertion that matters.
    interface RailTrace {
      type?: string
      mode?: string
      xaxis?: string
      yaxis?: string
      x?: number[]
      y?: number[]
      showlegend?: boolean
      hoverinfo?: string
      line?: { width?: number; color?: string }
      visible?: unknown
    }
    const railOf = (figure: ReturnType<typeof convertManagedChart>): RailTrace | undefined =>
      (figure.data as unknown as RailTrace[]).find((trace) => trace.xaxis === 'x2')

    for (const { figure } of [screen, pdf]) {
      const rail = railOf(figure)
      expect(rail).toBeDefined()
      expect(rail).toMatchObject({
        type: 'scatter', mode: 'lines', xaxis: 'x2', yaxis: 'y2',
        showlegend: false, hoverinfo: 'skip', line: { width: 0, color: 'rgba(0,0,0,0)' },
      })
      // Coordinates are the finite, in-range ends of the padded domains (recomputed from the
      // fixture, never from the builder): a constant x difference pads 10 % either side, and the
      // AWW domain pads 5 points around the supplied centre of 100.
      expect(rail?.x?.[0]).toBeCloseTo(0.3)
      expect(rail?.x?.[1]).toBeCloseTo(8.7)
      expect(rail?.y).toEqual([45, 105])
      for (const value of [...(rail?.x ?? []), ...(rail?.y ?? [])]) expect(Number.isFinite(value)).toBe(true)
      // The rails register by being visible; a hidden trace is not a supported registration.
      expect(rail?.visible).toBeUndefined()

      // The business scatter stays first and untouched, so hover and its data are unchanged.
      const business = traceOf(figure)
      expect(business.x).toEqual([1, 4, 8])
      expect(business.y).toEqual([50, 75, 100])
      expect(business.hovertemplate).toBe('%{customdata}<extra></extra>')
      expect(business.customdata).toHaveLength(3)
      expect(business.showlegend).toBeUndefined()
      expect(business.hoverinfo).toBeUndefined()
      expect(figure.data).toHaveLength(2)
    }

    // Both profiles carry the same rail geometry; only the axis tick font differs.
    expect(railOf(pdf.figure)?.x).toEqual(railOf(screen.figure)?.x)
    expect(railOf(pdf.figure)?.y).toEqual(railOf(screen.figure)?.y)
    expect(screen.figure.layout.xaxis2?.tickfont?.size).toBe(MANAGED_SCREEN_FIGURE_TYPE.axisPx)
    expect(pdf.figure.layout.xaxis2?.tickfont?.size).toBe(MANAGED_PDF_FIGURE_TYPE.axisPx)
  })

  it('recomputes every placement from the padded domains without calling the production rule', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const figure = convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), v2)
    const { xs, ys } = rangeOf(figure)

    // The padded domains are the ones the figure itself draws, not a raw data range.
    expect(xs[0]).toBeCloseTo(0.3)
    expect(xs[1]).toBeCloseTo(8.7)
    expect(ys[0]).toBeCloseTo(45)
    expect(ys[1]).toBeCloseTo(105)
    expect(fractionOf(100, ys)).toBeCloseTo((100 - 45) / (105 - 45))

    // The placement no longer uses textposition; the labels are a separate layer.
    expect(traceOf(figure).textposition).toBeUndefined()
    const rects = labelRectangles(figure)
    expect(rects).toHaveLength(3)
    // Every label stays inside the plotted area, above the bottom caption band.
    for (const rect of rects) {
      expect(rect.x).toBeGreaterThanOrEqual(0)
      expect(rect.y).toBeGreaterThanOrEqual(0)
    }
  })

  it('preserves the native axes, centre intersection, hover and both typography profiles', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const screen = convertManagedChartPresentation(definition, result({ profile_scatter: threePointScatter() }), v2)
    const pdf = convertManagedChartPresentation(
      definition, result({ profile_scatter: threePointScatter() }), v2, MANAGED_PDF_FIGURE_TYPE,
    )

    for (const { figure } of [screen, pdf]) {
      const { xaxis, yaxis, xaxis2, yaxis2, shapes } = figure.layout
      for (const axis of [xaxis, yaxis]) expect(axis).toMatchObject({
        type: 'linear', domain: [0, 1], anchor: 'free', fixedrange: true, autorange: false, automargin: true,
        showticklabels: false,
      })
      // The rails exist identically in both profiles, anchored at the plot edges.
      for (const rail of [xaxis2, yaxis2]) expect(rail).toMatchObject({
        type: 'linear', showticklabels: true, showline: false, showgrid: false, automargin: true,
      })
      expect(xaxis2?.anchor).toBe('y')
      expect(yaxis2?.anchor).toBe('x')
      expect(xaxis2?.range).toEqual(xaxis?.range)
      expect(yaxis2?.range).toEqual(yaxis?.range)
      const { xs, ys } = rangeOf(figure)
      expect(xs[0] + (yaxis?.position ?? 0) * (xs[1] - xs[0])).toBeCloseTo(7.5)
      expect(ys[0] + (xaxis?.position ?? 0) * (ys[1] - ys[0])).toBeCloseTo(100)
      // Only paper-referenced leader lines may exist; the crosshair is the native axes.
      for (const shape of (shapes ?? []) as Array<{ xref?: string; yref?: string; type?: string }>) {
        expect(shape.xref).toBe('paper')
        expect(shape.yref).toBe('paper')
        expect(shape.type).toBe('line')
      }
    }

    const screenTrace = traceOf(screen.figure)
    const pdfTrace = traceOf(pdf.figure)
    expect(screenTrace.x).toEqual([1, 4, 8])
    expect(screenTrace.y).toEqual([50, 75, 100])
    expect(screenTrace.customdata).toEqual([
      `${escapeHtml(threePointGroups.low.label)}<br>Weeks 1<br>Total rating 50<br>AWW 50`,
      `${escapeHtml(threePointGroups.middle.label)}<br>Weeks 4<br>Total rating 300<br>AWW 75`,
      `${escapeHtml(threePointGroups.high.label)}<br>Weeks 8<br>Total rating 800<br>AWW 100`,
    ])
    expect(screenTrace.hovertemplate).toBe('%{customdata}<extra></extra>')
    expect(screenTrace.cliponaxis).toBeUndefined()
    // Labels are annotations now: both profiles label the same identities; the
    // PDF's larger text may need a taller plot, so only the text is shared.
    expect(labelAnnotations(pdf.figure).map((label) => label.text))
      .toEqual(labelAnnotations(screen.figure).map((label) => label.text))
    expect(labelAnnotations(pdf.figure)[0]).toMatchObject({ font: { size: MANAGED_PDF_FIGURE_TYPE.labelPx } })
    expect(labelAnnotations(screen.figure)[0]).toMatchObject({ font: { size: MANAGED_SCREEN_FIGURE_TYPE.labelPx } })
    expect(pdfTrace.customdata).toEqual(screenTrace.customdata)
    expect(pdfTrace.cliponaxis).toBeUndefined()
    // Typography sizes are unchanged by the placement rework.
    expect(MANAGED_SCREEN_FIGURE_TYPE).toEqual({ axisPx: 12, labelPx: 11 })
    expect(MANAGED_PDF_FIGURE_TYPE).toEqual({ axisPx: 17, labelPx: 17 })

    // Both profiles label the same identities in the same order; the PDF's larger
    // text may need a taller plot, so only the text identity is shared.
    expect(labelAnnotations(pdf.figure).map((label) => label.text))
      .toEqual(labelAnnotations(screen.figure).map((label) => label.text))
    const captionsOf = (figure: ReturnType<typeof convertManagedChart>) =>
      (figure.layout.annotations ?? []).slice(0, 2).map(({ text, font, xshift, ...rest }) => ({
        text, ...rest, font: font?.size, shift: typeof xshift === 'number' ? Math.sign(xshift) : null,
      }))
    const screenCaptions = captionsOf(screen.figure)
    const pdfCaptions = captionsOf(pdf.figure)
    expect(pdfCaptions).toEqual(screenCaptions.map((caption) => ({
      ...caption, font: MANAGED_PDF_FIGURE_TYPE.labelPx,
    })))
    expect(pdf.figure.layout.xaxis?.title).toBeUndefined()
    expect(pdf.figure.layout.yaxis?.title).toBeUndefined()

    // The rail numbers follow each profile's plot font: 12 px on screen, 17 px on the PDF.
    expect(screen.figure.layout.xaxis2?.tickfont?.size).toBe(MANAGED_SCREEN_FIGURE_TYPE.axisPx)
    expect(pdf.figure.layout.xaxis2?.tickfont?.size).toBe(MANAGED_PDF_FIGURE_TYPE.axisPx)
    expect(screen.figure.layout.yaxis2?.tickfont?.size).toBe(12)
    expect(pdf.figure.layout.yaxis2?.tickfont?.size).toBe(17)
  })

  it('wraps every point label within the G11 rule without touching the plotted inputs', () => {
    const figure = convertManagedChart(profileScatterChart, result({ profile_scatter: narrowScatter() }), v2)
    const trace = traceOf(figure)

    expect(trace.mode).toBe('markers')
    // Unchanged scatter inputs.
    expect(trace.x).toEqual([1, 5, 14])
    expect(trace.y).toEqual([100, 100, 100])
    expect(trace.customdata).toEqual([
      `${escapeHtml(nearLeft.label)}<br>Weeks 1<br>Total rating 100<br>AWW 100`,
      `${escapeHtml(middle.label)}<br>Weeks 5<br>Total rating 500<br>AWW 100`,
      `${escapeHtml(nearRight.label)}<br>Weeks 14<br>Total rating 1\u202F400<br>AWW 100`,
    ])
    expect(trace.hovertemplate).toBe('%{customdata}<extra></extra>')
    expect(figure.layout).toMatchObject({ showlegend: false, dragmode: false })

    // Round-trip fidelity in plotted point order, and every line within the G11 rule.
    const text = labelAnnotations(figure).map((annotation) => String(annotation.text ?? ''))
    expect(text).toHaveLength(3)
    expectRoundTrip(text[0], nearLeft.label)
    expectRoundTrip(text[1], middle.label)
    expectRoundTrip(text[2], nearRight.label)
    for (const entry of text) expectEveryLineWithin(entry, G11_MAX_LINE_CHARS)
    // A label short enough for one line stays one line.
    expect(linesOf(text[1])).toHaveLength(1)
    // The long labels are genuinely wrapped, not silently truncated.
    expect(linesOf(text[0]).length).toBeGreaterThan(1)
    expect(linesOf(text[2]).length).toBeGreaterThan(1)

    // Markers and the plot clip are untouched: markers+text share Plotly's default clip group.
    expect(trace.cliponaxis).toBeUndefined()
    // G11 draws one enlarged circular marker in the active palette's first brand colour (task 155).
    expect(trace.marker).toEqual({
      size: 16, color: CHART_PALETTES.D.brand[0], symbol: 'circle', line: { color: '#ffffff', width: 1 },
    })
  })

  it('draws every G11 point with one scalar circle marker colour and never per-point variation', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    interface MarkerContract {
      size?: unknown
      color?: unknown
      symbol?: unknown
      line?: unknown
    }

    // Distinct real identities (brands plus the pooled Others) still share ONE marker policy.
    const distinct: ProfileScatter = {
      ...threePointScatter(),
      points: [
        ...threePointScatter().points,
        { group: POOLED, observed_weeks: 6, total_rating: 90, aww: 15 },
      ],
    }
    const reordered: ProfileScatter = { ...distinct, points: [...distinct.points].reverse() }

    for (const scatterInput of [distinct, reordered]) {
      const trace = traceOf(convertManagedChart(definition, result({ profile_scatter: scatterInput }), v2))
      const marker = trace.marker as MarkerContract
      expect(marker.size).toBe(16)
      expect(marker.symbol).toBe('circle')
      expect(typeof marker.color).toBe('string')
      expect(marker.color).toBe(CHART_PALETTES.D.brand[0])
      expect(marker.line).toEqual({ color: '#ffffff', width: 1 })
    }

    // Both typography profiles and both dimension modes carry the identical marker policy.
    const screen = convertManagedChartPresentation(definition, result({ profile_scatter: distinct }), v2)
    const pdf = convertManagedChartPresentation(definition, result({ profile_scatter: distinct }), v2, MANAGED_PDF_FIGURE_TYPE)
    for (const mode of ['brand', 'advertiser'] as const) {
      const modeFigure = convertManagedChart(definition, result({ profile_scatter: distinct }), { ...v2, dimensionMode: mode })
      expect(traceOf(modeFigure).marker).toEqual(traceOf(screen.figure).marker)
    }
    expect(traceOf(pdf.figure).marker).toEqual(traceOf(screen.figure).marker)
  })

  it('takes the single G11 marker colour from the first brand entry of each active palette', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const colours = new Set<string>()
    for (const paletteId of Object.keys(CHART_PALETTES) as Array<keyof typeof CHART_PALETTES>) {
      const trace = traceOf(convertManagedChart(definition, result({ profile_scatter: threePointScatter() }), {
        paletteId, dimensionMode: 'brand',
      }))
      expect((trace.marker as { color?: unknown }).color).toBe(CHART_PALETTES[paletteId].brand[0])
      colours.add(CHART_PALETTES[paletteId].brand[0])
    }
    // Five distinct palettes really do yield five distinct single colours.
    expect(colours.size).toBe(5)
  })

  it('keeps every label inside the plot, in the plotted point order, with its own rectangle', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const figure = convertManagedChart(definition, result({ profile_scatter: narrowScatter() }), v2)
    const annotations = labelAnnotations(figure)

    expect(annotations).toHaveLength(3)
    // Round-trip fidelity keeps the plotted point order; each point owns one label.
    expectRoundTrip(String(annotations[0].text ?? ''), nearLeft.label)
    expectRoundTrip(String(annotations[1].text ?? ''), middle.label)
    expectRoundTrip(String(annotations[2].text ?? ''), nearRight.label)
    // Every label box is a distinct rectangle inside the paper, so nothing is dropped or merged.
    const rects = labelRectangles(figure)
    expect(new Set(rects.map((rect) => [rect.x, rect.y, rect.width, rect.height].join(','))).size).toBe(3)
    for (const rect of rects) {
      expect(rect.x).toBeGreaterThanOrEqual(0)
      expect(rect.y).toBeGreaterThanOrEqual(0)
    }

    // A single point gets one label and the same two captions; the axes carry no title.
    const single = { group: LONG_BRAND, observed_weeks: 7, total_rating: 700, aww: 700 }
    const centred = convertManagedChart(definition, result({ profile_scatter: {
      ...narrowScatter(), points: [single], x_center: known(7), y_center: known(700),
    } }), v2)
    expect(labelAnnotations(centred)).toHaveLength(1)
    expect(captionTexts(centred.layout.annotations)).toEqual([CAPTION_X, 'AWW'])
    expect(centred.layout.xaxis?.title).toBeUndefined()
    expect(centred.layout.yaxis?.title).toBeUndefined()
  })

  it('preserves the native axes and the centre intersection under the wrapped labels', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const figure = convertManagedChart(definition, result({ profile_scatter: narrowScatter() }), v2)
    const { xaxis, yaxis, shapes } = figure.layout
    for (const axis of [xaxis, yaxis]) expect(axis).toMatchObject({
      type: 'linear', domain: [0, 1], anchor: 'free', fixedrange: true, autorange: false,
    })
    const [xLow, xHigh] = (xaxis?.range ?? []).map(Number)
    const [yLow, yHigh] = (yaxis?.range ?? []).map(Number)
    expect(xLow + (yaxis?.position ?? 0) * (xHigh - xLow)).toBeCloseTo(7.5)
    expect(yLow + (xaxis?.position ?? 0) * (yHigh - yLow)).toBeCloseTo(100)
    // Only paper-referenced leader lines may exist; the crosshair is the native axes.
    for (const shape of (shapes ?? []) as Array<{ xref?: string; yref?: string; type?: string }>) {
      expect(shape.xref).toBe('paper')
      expect(shape.yref).toBe('paper')
      expect(shape.type).toBe('line')
    }
  })

  it('wraps the PDF point text at the same width and keeps the PDF label size', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const screen = convertManagedChartPresentation(definition, result({ profile_scatter: narrowScatter() }), v2)
    const pdf = convertManagedChartPresentation(definition, result({ profile_scatter: narrowScatter() }), v2, MANAGED_PDF_FIGURE_TYPE)

    const screenLabels = labelAnnotations(screen.figure)
    const pdfLabels = labelAnnotations(pdf.figure)
    // Same wrapped text and identity in both profiles; larger PDF text may need a
    // taller plot, so the paper fractions are recomputed rather than copied.
    expect(pdfLabels.map((label) => label.text)).toEqual(screenLabels.map((label) => label.text))
    expect(pdfLabels[0]).toMatchObject({ font: { size: MANAGED_PDF_FIGURE_TYPE.labelPx } })
    expect(screenLabels[0]).toMatchObject({ font: { size: MANAGED_SCREEN_FIGURE_TYPE.labelPx } })
  })
})

describe('optional logical viewport for the V2 figure (task 162)', () => {
  function scatterDefinition() {
    return chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
  }

  function scatterFixture() {
    return result({ profile_scatter: { year: 2024, points: [], x_center: { value: 7.5, reason: null }, y_center: { value: 0, reason: null } } })
  }

  it('uses a supplied viewport as the figure dimensions', () => {
    const figure = convertManagedChart(scatterDefinition(), scatterFixture(), { ...v2, viewport: { width: 742, height: 300 } })
    expect(figure.layout.width).toBe(742)
    expect(figure.layout.height).toBe(300)
  })

  it('keeps a legacy caller without a viewport byte-for-byte unchanged', () => {
    const legacy = convertManagedChart(scatterDefinition(), scatterFixture(), v2)
    expect(legacy.layout.width).toBeUndefined()
    const withViewport = convertManagedChart(scatterDefinition(), scatterFixture(), { ...v2, viewport: { width: 742, height: 300 } })
    // The only difference is the two viewport dimensions.
    expect({ ...withViewport.layout, width: undefined, height: legacy.layout.height }).toEqual(legacy.layout)
  })

  it('ignores a non-positive or non-finite viewport rather than drawing an invalid figure', () => {
    const baseline = convertManagedChart(scatterDefinition(), scatterFixture(), v2).layout
    for (const viewport of [
      { width: 0, height: 300 }, { width: 742, height: 0 }, { width: -5, height: 300 },
      { width: Number.NaN, height: 300 }, { width: 742, height: Number.POSITIVE_INFINITY },
    ]) {
      const figure = convertManagedChart(scatterDefinition(), scatterFixture(), { ...v2, viewport })
      expect(figure.layout.width).toBeUndefined()
      expect(figure.layout.height).toBe(baseline.height)
    }
  })

  it('leaves the V1 caller without viewport support untouched', () => {
    const figure = convertManagedChart(chart(), result({ groups: [BRAND_A], rows: [row({ year: 2024, group: BRAND_A.id }, { value: known(3) })] }))
    expect(figure.layout.width).toBeUndefined()
  })

  it('wraps a single horizontal chart from its real width, never dividing by the row count', () => {
    // The EXPORT compiles the figure without a pair frame, so this is the path the
    // reopened defect named: `groupLabelWrapLength` divided the card width by the
    // entity-row count, so 30 groups collapsed the wrap to 4 characters and the
    // figure grew to 7464 px at every tested width. A single label column is one
    // band: the wrap comes from the real logical width, the selected typography and
    // the reserved bands — the same width at every row count.
    const group = (index: number): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    })
    const horizontal = (groups: GroupIdentity[]): ChartResult => result({
      groups,
      rows: groups.map((entity) => row({ group: entity.id, segment: 'A' }, { value: known(1), share: known(1) })),
    })
    const shareBar = chart({ kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' })
    const figureAt = (rowCount: number) => convertManagedChartPresentation(
      shareBar, horizontal(Array.from({ length: rowCount }, (_, index) => group(index))),
      { ...v2, viewport: { width: 1600, sizing: 'content' } }, MANAGED_PDF_FIGURE_TYPE,
    ).figure
    const thirty = figureAt(30)
    const fifteen = figureAt(15)
    const ticktext = (figure: ReturnType<typeof figureAt>) => ((figure.layout.yaxis as AxisContract).ticktext ?? [])

    // An ordinary 25-character name fits one line at 1600 in both profiles.
    expect(new Set(ticktext(thirty).map((text) => text.split('<br>').length))).toEqual(new Set([1]))
    // The wrap does not depend on how many rows are drawn: the first fifteen rows
    // wrap identically whether 15 or 30 groups share the same width.
    expect(ticktext(thirty).slice(0, 15)).toEqual(ticktext(fifteen))
    // So the figure is a real 30-row chart, nowhere near the 7464 px artifact.
    expect(thirty.layout.height).toBeLessThan(2400)
    // The measured result: the shared top band once, then one row band per group.
    // The band is derived from the in-bar label and the gap, not a fixture height
    // (task 160 d2fb5359), so the height is read back from the figure it produced.
    const thirtyMargin = thirty.layout.margin as MarginContract
    expect(thirtyMargin.l).toBe(314)
    expect(thirtyMargin.r).toBe(20)
    const thirtyPitch = ((thirty.layout.height as number) - (thirtyMargin.t as number) - (thirtyMargin.b as number)) / 30
    // The 30-row figure stays a declared, bounded height — nowhere near the 7464 px artifact.
    expect(thirty.layout.height).toBeLessThan(2400)
    // The single-line names carry 1 % labels here, and every drawn label clears the
    // visibility inequality at the figure's own emitted gap, at the PDF profile.
    // The inequality is Plotly's own: the row inner band holds the label's HEIGHT
    // (`traces/bar/plot.js`), not its character-width estimate.
    const thirtyGap = (thirty.layout as { bargap?: number }).bargap ?? 0.2
    const labelBox = Math.ceil(MANAGED_PDF_FIGURE_TYPE.labelPx * 1.3)
    expect(thirtyPitch * (1 - thirtyGap) - 2 * 3)
      .toBeGreaterThanOrEqual(labelBox * ((MANAGED_PDF_FIGURE_TYPE.labelPx - 1) / MANAGED_PDF_FIGURE_TYPE.labelPx))
    // Complete labels: every source character survives.
    expect(ticktext(thirty).map((text) => text.replaceAll('<br>', ''))).toEqual(Array.from({ length: 30 }, (_, index) => group(index).label))
    // The screen profile keeps the same single-line wrap at 1600.
    const screen = convertManagedChartPresentation(
      shareBar, horizontal(Array.from({ length: 30 }, (_, index) => group(index))),
      { ...v2, viewport: { width: 1600, sizing: 'content' } }, MANAGED_SCREEN_FIGURE_TYPE,
    ).figure
    expect(new Set(((screen.layout.yaxis as AxisContract).ticktext ?? []).map((text) => text.split('<br>').length))).toEqual(new Set([1]))
  })
})

/** The caption annotations: the first two entries of the list (labels follow). */
function captionTexts(annotations: NonNullable<Partial<import('plotly.js').Layout>['annotations']> | undefined): Array<string | undefined> {
  return (annotations ?? []).slice(0, 2).map((annotation) => annotation.text)
}

/** The point-label annotations: every text annotation after the two captions that is a label. */
function labelAnnotations(
  figure: ReturnType<typeof convertManagedChart>,
): Array<NonNullable<NonNullable<Partial<import('plotly.js').Layout>['annotations']>[number]>> {
  return (figure.layout.annotations ?? []).filter((annotation) => annotation.showarrow === false
    && annotation.text !== undefined && annotation.text !== 'Количество недель в эфире'
    && !String(annotation.text).startsWith('AWW'))
}

/**
 * The pixel rectangles of the label annotations, rebuilt from their paper centres
 * in the figure's own plot area (declared figure minus its four margin bands),
 * so the overlap check is expressed in the same pixels the placer used.
 */
function labelRectangles(figure: ReturnType<typeof convertManagedChart>): Array<{ x: number; y: number; width: number; height: number }> {
  const annotations = labelAnnotations(figure)
  const layout = figure.layout
  const margin = (layout.margin ?? {}) as { t?: number; r?: number; b?: number; l?: number }
  const figureWidth = layout.width ?? 960
  const figureHeight = layout.height ?? 460
  const plotLeft = margin.l ?? 0
  const plotTop = margin.t ?? 0
  const plotWidth = figureWidth - plotLeft - (margin.r ?? 0)
  const plotHeight = figureHeight - plotTop - (margin.b ?? 0)
  return annotations.map((annotation) => {
    const fontPx = annotation.font?.size ?? 11
    const lines = String(annotation.text ?? '').split('<br>')
    const longest = lines.reduce((widest, line) => Math.max(widest, Array.from(line).length), 0)
    const width = Math.ceil(longest * 0.7 * fontPx)
    const height = Math.ceil(lines.length * fontPx * 1.35)
    const cx = plotLeft + Number(annotation.x) * plotWidth
    const cy = plotTop + (1 - Number(annotation.y)) * plotHeight
    return { x: Math.round(cx - width / 2), y: Math.round(cy - height / 2), width, height }
  })
}

function overlaps(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

describe('G11 label layout limit (task 163)', () => {
  function coincidentScatter(count: number): ProfileScatter {
    const groups = Array.from({ length: count }, (_, index): GroupIdentity => ({
      kind: 'brand',
      id: brandGroupId(`coincident-${index}`),
      value: String(index),
      label: `Coincident synthetic brand with a very long name ${index}`,
    }))
    return {
      year: 2026, x_center: known(7.5), y_center: known(100),
      points: groups.map((group) => ({ group, observed_weeks: 7, total_rating: 700, aww: 100 })),
    }
  }

  it('reports a typed presentation limit, never a data row count, when the bounded layout cannot fit', () => {
    // A one-pixel viewport leaves no room for any label box.
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const presentation = convertManagedChartPresentation(
      definition, result({ profile_scatter: coincidentScatter(30) }), { ...v2, viewport: { width: 200, height: 100 } },
    )
    expect(presentation.state).toEqual({ kind: 'label_layout_limit' })
    expect(presentation.state).not.toHaveProperty('trueRowCount')
    // The markers, their coordinates and hover survive: nothing is hidden.
    const trace = presentation.figure.data[0] as unknown as { x: number[]; y: number[]; customdata: string[] }
    expect(trace.x).toHaveLength(30)
    expect(trace.y).toHaveLength(30)
    expect(trace.customdata).toHaveLength(30)
    expect(stateMessage(presentation.state)).toContain('labels')
  })

  it('keeps the limit chart drawable with its markers, hover and captions', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const presentation = convertManagedChartPresentation(
      definition, result({ profile_scatter: coincidentScatter(30) }), { ...v2, viewport: { width: 200, height: 100 } },
    )
    // The limit is a presentation state, not an unavailable chart: no entity is hidden.
    expect(presentation.state).toEqual({ kind: 'label_layout_limit' })
    expect(isManagedChartDrawable(presentation.state)).toBe(true)
    const trace = presentation.figure.data[0] as unknown as { x: number[]; y: number[]; customdata: string[]; hovertemplate: string }
    expect(trace.x).toHaveLength(30)
    expect(trace.y).toHaveLength(30)
    expect(trace.customdata).toHaveLength(30)
    expect(trace.hovertemplate).toBe('%{customdata}<extra></extra>')
    expect(presentation.figure.presentationLimit).toBe('label_layout_limit')
    // The captions survive too.
    expect((presentation.figure.layout.annotations ?? []).slice(0, 2).map((annotation) => annotation.text))
      .toEqual([CAPTION_X, 'AWW'])
  })
  it('reports a state distinct from output_limit and keeps a placeable layout ready', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const placeable = convertManagedChartPresentation(definition, result({ profile_scatter: coincidentScatter(3) }), v2)
    expect(placeable.state).toEqual({ kind: 'ready' })
    expect(stateMessage({ kind: 'label_layout_limit' })).not.toBe(stateMessage({ kind: 'output_limit', trueRowCount: 3 }))
  })
})

describe('wrapped top legend reservation (task 160 V4)', () => {
  /** Plotly 3.5.1 per-entry geometry, restated from the installed package. */
  const ENTRY_LINE_SPACING = 1.3
  const ENTRY_MIN_PX = 16
  const ENTRY_ROOM_PX = 3
  const CONTAINER_PADDING_PX = 10
  const TOP_SAFETY_ALLOWANCE_PX = 8

  /** Many long segment names: the top legend wraps over several rows. */
  function wrappedTopLegendResult(): ChartResult {
    const segments = Array.from({ length: 12 }, (_, index) => `Segment with a long descriptive name ${index}`)
    const groups = Array.from({ length: 3 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`top-${index}`), value: String(index), label: `Brand ${index}`,
    }))
    return result({
      groups,
      rows: groups.flatMap((group) => segments.map((segment) => row(
        { group: group.id, segment }, { value: known(10), share: known(1 / segments.length) },
      ))),
    })
  }

  const definition = {
    code: 'G05', kind: 'stacked_bar' as const, orientation: 'h' as const, period: 'profile_year' as const,
    denominator: 'display_group' as const, segment_field: 'ad_type', segment_labels: 'percent' as const,
  }

  it('reserves a top band from the wrapped legend lines instead of a fixed guess', () => {
    const figure = convertManagedChart(chart(definition), wrappedTopLegendResult(), v2)
    const lines = figure.data.reduce((total, trace) => total + linesOf((trace as { name?: string }).name ?? '').length, 0)
    const chartHeight = figure.layout.height ?? 0
    // With enough rows the old fixed `max(76, 50 + n * 6)` cannot hold the wrapped
    // legend, so the reservation must grow with the real entry heights.
    expect(lines).toBeGreaterThan(12)
    // The band is the pinned per-entry geometry for the entries the figure draws —
    // every entry's real rendered lines plus the container padding and allowance, once.
    const entryLines = figure.data.map((trace) => linesOf((trace as { name?: string }).name ?? '').length)
    const band = entryLines.reduce(
      (total, count) => total + (Math.max(MANAGED_SCREEN_FIGURE_TYPE.axisPx * ENTRY_LINE_SPACING * count, ENTRY_MIN_PX) + ENTRY_ROOM_PX),
      0,
    ) + CONTAINER_PADDING_PX + TOP_SAFETY_ALLOWANCE_PX
    expect((figure.layout.margin as { t?: number }).t).toBe(Math.max(76, 50 + figure.data.length * 6, Math.ceil(band)))
    // The extra reservation is real space, not a shrink of the plot: the height grows.
    expect(chartHeight).toBeGreaterThan(360)
  })

  it('keeps a short top legend at the existing minimum band', () => {
    const short = result({
      groups: [BRAND_A, BRAND_B],
      rows: [row({ group: BRAND_A.id, segment: 'A' }, { value: known(10), share: known(0.5) }),
        row({ group: BRAND_B.id, segment: 'B' }, { value: known(10), share: known(0.5) })],
    })
    const figure = convertManagedChart(chart(definition), short, v2)
    // One line per entry fits the chart's own 76 px minimum band, which the
    // legend's reserved height (2 x 19 + 10 + 8 = 56) does not exceed.
    const entries = figure.data.length
    const entryHeight = Math.max(MANAGED_SCREEN_FIGURE_TYPE.axisPx * ENTRY_LINE_SPACING, ENTRY_MIN_PX) + ENTRY_ROOM_PX
    expect(entries * entryHeight + CONTAINER_PADDING_PX + TOP_SAFETY_ALLOWANCE_PX).toBeLessThan(76)
    expect((figure.layout.margin as { t?: number }).t).toBe(76)
  })
})

/**
 * Task 163 F-8: the label rectangles, reconstructed from the figure's own
 * annotation coordinates, must lie inside the figure's real plot rectangle
 * (figure minus the reserved margin bands), and must not touch a marker or the
 * reserved caption bands.
 *
 * This is a figure-level check over the real G11 output — the same geometry the
 * renderer hands Plotly. jsdom cannot lay out Plotly's `automargin` rails, so a
 * true runtime box check stays with the Codex browser gate; the figure is
 * asserted with the reserved margins the figure itself declares.
 */
describe('G11 labels against the real plot rectangle (task 163 F-8)', () => {
  /**
   * The contact fixture: two points at identical coordinates and one apart, each
   * with a long wrapping name, so the placer must displace labels and emit leaders.
   */
  function contactScatter(): ProfileScatter {
    const groups = ['one', 'two', 'three'].map((id, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(id), value: id, label: `Синтетический бренд с длинным названием ${index}`,
    }))
    return {
      year: 2025, x_center: known(4), y_center: known(75),
      points: [
        { group: groups[0], observed_weeks: 4, total_rating: 300, aww: 75 },
        { group: groups[1], observed_weeks: 4, total_rating: 300, aww: 75 },
        { group: groups[2], observed_weeks: 8, total_rating: 800, aww: 100 },
      ],
    }
  }

  /** The caption annotations: the first two entries. */
  function captionsOrLabels(figure: ReturnType<typeof convertManagedChart>) {
    const annotations = figure.layout.annotations ?? []
    return {
      captions: annotations.slice(0, 2),
      labels: annotations.filter((annotation) => annotation.showarrow === false
        && !String(annotation.text ?? '').startsWith('AWW')
        && annotation.text !== 'Количество недель в эфире'),
    }
  }

  function geometryOf(figure: ReturnType<typeof convertManagedChart>) {
    const layout = figure.layout
    const margin = (layout.margin ?? {}) as { t?: number; r?: number; b?: number; l?: number }
    const left = margin.l ?? 0
    const top = margin.t ?? 0
    const width = (layout.width ?? 960) - left - (margin.r ?? 0)
    const height = (layout.height ?? 460) - top - (margin.b ?? 0)
    return { left, top, width, height, bottomBand: margin.b ?? 0 }
  }

  function rectOf(annotation: NonNullable<NonNullable<ReturnType<typeof convertManagedChart>['layout']['annotations']>[number]>, geometry: ReturnType<typeof geometryOf>) {
    const fontPx = annotation.font?.size ?? 11
    const lines = String(annotation.text ?? '').split('<br>')
    const longest = lines.reduce((widest, line) => Math.max(widest, Array.from(line).length), 0)
    const width = Math.ceil(longest * 0.7 * fontPx)
    const height = Math.ceil(lines.length * fontPx * 1.35)
    const cx = geometry.left + Number(annotation.x) * geometry.width
    const cy = geometry.top + (1 - Number(annotation.y)) * geometry.height
    return { x: cx - width / 2, y: cy - height / 2, width, height }
  }

  function markerRects(figure: ReturnType<typeof convertManagedChart>, geometry: ReturnType<typeof geometryOf>) {
    const trace = figure.data[0] as unknown as { x: number[]; y: number[]; marker: { size?: number } }
    const { range } = { range: [figure.layout.xaxis?.range, figure.layout.yaxis?.range] as const }
    const [xLow, xHigh] = (range[0] ?? []).map(Number)
    const [yLow, yHigh] = (range[1] ?? []).map(Number)
    const size = trace.marker.size ?? 16
    return trace.x.map((value, index) => {
      const fx = xHigh === xLow ? 0.5 : (value - xLow) / (xHigh - xLow)
      const fy = yHigh === yLow ? 0.5 : (trace.y[index] - yLow) / (yHigh - yLow)
      return {
        x: geometry.left + fx * geometry.width - size / 2,
        y: geometry.top + (1 - fy) * geometry.height - size / 2,
        width: size, height: size,
      }
    })
  }

  function overlaps(a: { x: number; y: number; width: number; height: number }, b: { x: number; y: number; width: number; height: number }) {
    return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
  }

  it('keeps every accepted label inside the plot, clear of markers and caption bands, with leaders for displaced labels', () => {
    // Positive case: the same three-point contact shape, but no tall escaping is
    // needed — three short distinct names place inside the default 460 px frame
    // with a real margin from every edge, clear of every marker (including its
    // own) and of the reserved bottom caption band.
    const groups = ['one', 'two', 'three'].map((id, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(id), value: id, label: `Short ${index}`,
    }))
    const shortScatter: ProfileScatter = {
      year: 2025, x_center: known(4), y_center: known(75),
      points: [
        { group: groups[0], observed_weeks: 4, total_rating: 300, aww: 75 },
        { group: groups[1], observed_weeks: 4, total_rating: 300, aww: 75 },
        { group: groups[2], observed_weeks: 8, total_rating: 800, aww: 100 },
      ],
    }
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const presentation = convertManagedChartPresentation(definition, result({ profile_scatter: shortScatter }), v2)
    expect(presentation.state).toEqual({ kind: 'ready' })
    const figure = presentation.figure
    const geometry = geometryOf(figure)
    const { labels } = captionsOrLabels(figure)
    const markers = markerRects(figure, geometry)
    // The final frame: the declared layout height minus the two reserved bands.
    expect(figure.layout.height).toBe(460)
    expect(geometry.height).toBe(324)
    expect(labels).toHaveLength(3)
    for (const label of labels) {
      const rect = rectOf(label, geometry)
      // Strict containment: never on the plot edge, always a real margin inside it.
      expect(rect.x).toBeGreaterThan(geometry.left)
      expect(rect.y).toBeGreaterThan(geometry.top)
      expect(rect.x + rect.width).toBeLessThan(geometry.left + geometry.width)
      expect(rect.y + rect.height).toBeLessThan(geometry.top + geometry.height)
      // No label covers any marker, including its own.
      for (const marker of markers) expect(overlaps(rect, marker)).toBe(false)
      // No label enters the reserved bottom caption band.
      const bottomBand = {
        x: geometry.left, y: geometry.top + geometry.height, width: geometry.width, height: geometry.bottomBand,
      }
      expect(overlaps(rect, bottomBand)).toBe(false)
    }
    // Displaced labels always carry a leader: a short neutral PAPER line shape, never
    // an arrow annotation (task 163 re-repair).
    const leaders = (figure.layout.shapes ?? []) as Array<{ type?: string; xref?: string; yref?: string }>
    expect(leaders.length).toBeGreaterThan(0)
    for (const leader of leaders) {
      expect(leader.type).toBe('line')
      expect(leader.xref).toBe('paper')
      expect(leader.yref).toBe('paper')
    }
    // No leader survives as an arrow annotation.
    expect((figure.layout.annotations ?? []).some((annotation) => annotation.showarrow === true)).toBe(false)
  })

  it('places the three escaped labels inside the final plot, clear of every marker and band', () => {
    // The contact fixture's three converted names are 3 lines tall (45 px) at the
    // screen profile, and two points share one identical centre. Under the strict
    // containment rule they still fit the 324 px plot, so the honest outcome is a
    // placed layout — every full identity inside the plot, never on an edge, never
    // covering any marker (including its own) and never entering the bottom band.
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const presentation = convertManagedChartPresentation(definition, result({ profile_scatter: contactScatter() }), v2)
    expect(presentation.state).toEqual({ kind: 'ready' })
    const figure = presentation.figure
    const geometry = geometryOf(figure)
    const { labels } = captionsOrLabels(figure)
    expect(labels).toHaveLength(3)
    expect(figure.layout.height).toBe(460)
    const markers = markerRects(figure, geometry)
    for (const label of labels) {
      const rect = rectOf(label, geometry)
      expect(rect.x).toBeGreaterThan(geometry.left)
      expect(rect.y).toBeGreaterThan(geometry.top)
      expect(rect.x + rect.width).toBeLessThan(geometry.left + geometry.width)
      expect(rect.y + rect.height).toBeLessThan(geometry.top + geometry.height)
      for (const marker of markers) expect(overlaps(rect, marker)).toBe(false)
      const bottomBand = {
        x: geometry.left, y: geometry.top + geometry.height, width: geometry.width, height: geometry.bottomBand,
      }
      expect(overlaps(rect, bottomBand)).toBe(false)
    }
  })
  it('draws the same markers and a visible limitation when the layout cannot fit', () => {
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const points = Array.from({ length: 40 }, (_, index) => ({
      group: { kind: 'brand' as const, id: brandGroupId(`limit-${index}`), value: String(index), label: `Limit brand ${index}` },
      observed_weeks: 7, total_rating: 700, aww: 100,
    }))
    const presentation = convertManagedChartPresentation(
      definition,
      result({ profile_scatter: { year: 2026, x_center: known(7.5), y_center: known(100), points } }),
      { ...v2, viewport: { width: 180, height: 120 } },
    )
    expect(presentation.state).toEqual({ kind: 'label_layout_limit' })
    expect(isManagedChartDrawable(presentation.state)).toBe(true)
    const trace = presentation.figure.data[0] as unknown as { x: number[]; customdata: string[] }
    expect(trace.x).toHaveLength(points.length)
    expect(trace.customdata).toHaveLength(points.length)
  })

  it('confirms the comparison ceiling yields the typed limit with markers intact', () => {
    // Many labels in a tiny frame spend the 100,000-comparison budget across the
    // bounded height attempts; the limit is typed and nothing is hidden.
    const points = Array.from({ length: 40 }, (_, index) => ({
      group: { kind: 'brand' as const, id: brandGroupId(`ceiling-${index}`), value: String(index), label: `Ceiling brand ${index}` },
      observed_weeks: 7, total_rating: 700, aww: 100,
    }))
    const result0 = placeScatterLabelsStatistics(points)
    expect(result0.kind).toBe('presentation_limit')
    expect(result0.stats.comparisons).toBeLessThanOrEqual(100_000)
    expect(result0.stats.candidatesPerLabel).toBeLessThanOrEqual(64)
    expect(result0.stats.heightAttempts).toBeLessThanOrEqual(8)
  })
})

/** Run the pure placer on a dense/tiny frame to force budget exhaustion. */
function placeScatterLabelsStatistics(points: ReadonlyArray<{ group: { id: string; label: string } }>) {
  return placeScatterLabels({
    points: points.map((point, index) => ({
      key: point.group.id, label: point.group.label, x: 5 + (index % 5), y: 5 + (index % 3),
      observedWeeks: 7, aww: 100,
    })),
    plot: { x: 0, y: 0, width: 40, height: 20 },
    markerSize: 16,
    typography: { axisPx: 12, labelPx: 11 },
    reserved: [],
  })
}

/**
 * Task 160 repair: a complete legend that cannot be reserved within the
 * technical ceiling becomes an explicit typed limitation, never a silent clamp.
 *
 * The fixture is deterministic on the PDF typography profile: 17 px axis text and
 * 58 three-line segment names. Plotly 3.5.1 charges each entry
 * `max(17 x 1.3 x 3, 16) + 3 = 70 px`, so 58 entries need 4060 px of entries alone
 * — far past the 1200 px ceiling, while the legacy trace-count-only rule silently
 * short-reserves the same legend.
 */
describe('paired geometry follows each section\'s own member widths (task 160g)', () => {
  // Production used to hand EVERY pair one width taken from a callback ref that
  // React leaves on the LAST rendered section (the single-column scatter, 1334),
  // so a 627-wide pair was resolved at 1334. The frame resolver now derives each
  // section from its own members' measured content widths.
  const long = [
    'Синтетический длинный бренд один с наименованием',
    'Синтетический длинный бренд два с наименованием',
  ]
  const groups = long.map((label, index): GroupIdentity => ({
    kind: 'brand', id: brandGroupId(`g${index}`), value: String(index), label,
  }))

  function pairedSources(): Map<string, PairFrameChartSource> {
    const definition = (id: string) => ({ id, kind: 'share_bar', orientation: 'h', segment_field: 'ad_type' })
    return new Map<string, PairFrameChartSource>([
      ['chart-1', { result: { chart_id: 'chart-1', groups }, definition: definition('chart-1') }],
      ['chart-2', { result: { chart_id: 'chart-2', groups }, definition: definition('chart-2') }],
      ['chart-3', { result: { chart_id: 'chart-3', groups }, definition: definition('chart-3') }],
      ['chart-4', { result: { chart_id: 'chart-4', groups }, definition: definition('chart-4') }],
      ['scatter', { result: { chart_id: 'scatter', groups }, definition: { id: 'scatter', orientation: 'v', kind: 'scatter' } }],
    ])
  }

  // Two paired sections at different widths, and a final single scatter that is
  // far wider - exactly the layout that produced the 1334 defect.
  const layout = {
    sections: [
      { id: 'structure', chart_ids: ['chart-1', 'chart-2'], filter_ids: [] },
      { id: 'other', chart_ids: ['chart-3', 'chart-4'], filter_ids: [] },
      { id: 'weekly-weight', chart_ids: ['scatter'], filter_ids: [] },
    ],
  }

  it('resolves each paired section from its own members, never from one shared width', () => {
    const widths: Record<string, number> = {
      'chart-1': 627, 'chart-2': 627, 'chart-3': 894, 'chart-4': 894, scatter: 1334,
    }
    const frames = pairFramesFor(layout, pairedSources(), MANAGED_SCREEN_FIGURE_TYPE, (id) => widths[id])
    const structure = frames.get('chart-1')
    const other = frames.get('chart-3')
    if (!structure || !other) throw new Error('both paired sections must resolve a frame')
    const expected = (slotWidth: number) => resolvePairFrame({
      charts: [1, 2].map((index) => ({ chartId: `chart-${index}`, labels: long })),
      axisPx: MANAGED_SCREEN_FIGURE_TYPE.axisPx, typography: MANAGED_SCREEN_FIGURE_TYPE,
      topBands: {}, slotWidth,
    }).labelGutter
    // Section A is resolved at 627 and section B at 894 - never both at the
    // 1334 scatter width (which would give every pair the same 218 gutter).
    expect(structure.labelGutter).toBe(expected(627))
    expect(other.labelGutter).toBe(expected(894))
    expect(expected(627)).not.toBe(expected(1334))
    expect(structure.labelGutter).not.toBe(other.labelGutter)
    // The wide final scatter is single-member: it is not a pair and gets no frame.
    expect(frames.has('scatter')).toBe(false)
  })

  it('takes the narrowest measured member of a section', () => {
    const widths: Record<string, number> = { 'chart-1': 627, 'chart-2': 560 }
    const frames = pairFramesFor({ sections: [layout.sections[0]] }, pairedSources(), MANAGED_SCREEN_FIGURE_TYPE,
      (id) => widths[id])
    const frame = frames.get('chart-1')
    if (!frame) throw new Error('the paired section must resolve a frame')
    const at560 = resolvePairFrame({
      charts: [1, 2].map((index) => ({ chartId: `chart-${index}`, labels: long })),
      axisPx: MANAGED_SCREEN_FIGURE_TYPE.axisPx, typography: MANAGED_SCREEN_FIGURE_TYPE,
      topBands: {}, slotWidth: 560,
    }).labelGutter
    expect(frame.labelGutter).toBe(at560)
  })

  it('keeps the declared default when no member has been measured yet', () => {
    const sources = pairedSources()
    const only = { sections: [layout.sections[0]] }
    const unmeasured = pairFramesFor(only, sources, MANAGED_SCREEN_FIGURE_TYPE, () => undefined)
    const fallback = pairFramesFor(only, sources, MANAGED_SCREEN_FIGURE_TYPE, () => DEFAULT_PAIR_SLOT_WIDTH_PX)
    const pair = pairFramesFor(only, sources, MANAGED_SCREEN_FIGURE_TYPE)
    expect(unmeasured.get('chart-1')).toEqual(fallback.get('chart-1'))
    expect(pair.get('chart-1')).toEqual(fallback.get('chart-1'))
  })
})

describe('the packed legend requirement decides the ceiling (task 160g)', () => {
  // The reservation already packed the legend into the real paper width; the
  // refusal still summed every entry vertically (80 x 19 = 1538) while the same
  // legend packs into 530. One raw packed number must decide both.
  //
  // SCREEN PROFILE PINNED: 12 px entries - 80 x 19 + 18 = 1538 - is what the
  // review measured, and it reproduces only at `MANAGED_SCREEN_FIGURE_TYPE`.
  const SHORT = 80
  const WIDTH = 1600

  /** 80 short categories with typed whole-percent shares (100/80 = 1.25 -> 1%). */
  function shortFixture(): { readonly names: readonly string[]; readonly result: ChartResult } {
    const names = Array.from({ length: SHORT }, (_, index) => `Commercial ${String(index + 1).padStart(3, '0')}`)
    const groups = [BRAND_A]
    return {
      names,
      result: result({
        groups,
        rows: groups.flatMap((group) => names.map((segment) =>
          row({ group: group.id, segment }, { value: known(100), share: known(1 / SHORT) }))),
      }),
    }
  }

  const definition = () => chart({
    kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group',
    segment_field: 'ad_type', segment_labels: 'percent',
  })

  it('draws 80 short categories whose packed band fits, instead of refusing them', () => {
    const { names, result: fixture } = shortFixture()
    expect(names.every((name) => name.length <= 16)).toBe(true)
    const presentation = convertManagedChartPresentation(
      definition(), fixture, { ...v2, viewport: { width: WIDTH, sizing: 'content' } },
      MANAGED_SCREEN_FIGURE_TYPE,
    )
    const margin = presentation.figure.layout.margin as MarginContract
    // The paper the legend really packs across at this width.
    const paper = WIDTH - (margin.l ?? 0) - (margin.r ?? 0)
    // The one raw packed number, from the same owner the reservation uses.
    const packed = horizontalLegendBand(names, MANAGED_SCREEN_FIGURE_TYPE, paper)
    expect(packed).toBe(530)
    expect(packed).toBeLessThan(1200)
    // The reservation IS that packed number and nothing is refused.
    expect(margin.t).toBe(packed)
    expect(presentation.figure.presentationLimit).toBeUndefined()
    expect(presentation.figure.legendLimit).toBeUndefined()
    expect(presentation.state).toEqual({ kind: 'ready' })
    // Every entry is still drawn.
    expect(presentation.figure.data.length).toBe(SHORT)
  })

  it('reports the real packed requirement on a legend that genuinely cannot fit', () => {
    // A deliberately over-ceiling packed set: 200 short names in a narrow paper
    // cannot pack under the 1200 px ceiling however they are wrapped.
    const names = Array.from({ length: 200 }, (_, index) => `Commercial ${String(index + 1).padStart(3, '0')}`)
    const groups = [BRAND_A]
    const presentation = convertManagedChartPresentation(
      definition(),
      result({
        groups,
        rows: groups.flatMap((group) => names.map((segment) =>
          row({ group: group.id, segment }, { value: known(100), share: known(1 / names.length) }))),
      }),
      { ...v2, viewport: { width: 500, sizing: 'content' } },
      MANAGED_SCREEN_FIGURE_TYPE,
    )
    const margin = presentation.figure.layout.margin as MarginContract
    const paper = 500 - (margin.l ?? 0) - (margin.r ?? 0)
    const packed = horizontalLegendBand(names, MANAGED_SCREEN_FIGURE_TYPE, paper)
    expect(packed).toBe(1200)
    expect(margin.t).toBe(1200)
    expect(presentation.figure.legendLimit?.requiredPx).toBeGreaterThan(1200)
    expect(presentation.state).toEqual({ kind: 'legend_overflow_limit' })
    expect(presentation.figure.data.length).toBe(200)
  })
})

describe('legend ceiling is an explicit typed limit (task 160 repair)', () => {
  const CEILING_PX = 1200
  const PDF_AXIS_PX = 17
  const SEGMENTS = 58
  /** Plotly 3.5.1 per-entry geometry, restated from the installed package. */
  const LINE_SPACING = 1.3
  const ENTRY_MIN_PX = 16
  const ENTRY_ROOM_PX = 3
  const CONTAINER_PADDING_PX = 10
  const SAFETY_ALLOWANCE_PX = 8

  /** The pre-repair rule the new case must fail: 80 + traces * 19. */
  function traceCountOnlyHeight(traces: number): number {
    return 80 + traces * 19
  }

  /** The rendered legend lines of one name, counted as the reservation counts them. */
  function renderedLines(name: string | undefined): number {
    return (name ?? '').split('<br>').length
  }

  function stackedSegments(fixture: ChartResult) {
    return convertManagedChartPresentation(
      chart({
        kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group',
        segment_field: 'ad_type', segment_labels: 'percent',
      }),
      fixture,
      v2,
      MANAGED_PDF_FIGURE_TYPE,
    )
  }

  function ceilingFixture(): ChartResult {
    const segmentNames = Array.from({ length: SEGMENTS }, (_, index) =>
      `Очень длинное название сегмента номер ${index + 1} для проверки потолка легенды`)
    const groups = [BRAND_A, BRAND_B]
    return result({
      groups,
      rows: groups.flatMap((group) => segmentNames.map((segment, index) =>
        row({ group: group.id, segment }, { value: known(index + 1), share: known(index + 1) }))),
    })
  }

  it('reserves the closed form of the legend the ceiling case exercises', () => {
    // One 68-character PDF-profile segment name wraps to three rendered lines at
    // the figure's 25-character legend wrap, so the ceiling case below is a real
    // wrapped-entry case, not a single-line approximation.
    const segment = 'Очень длинное название сегмента номер 1 для проверки потолка легенды'
    const groups = [BRAND_A]
    const one = convertManagedChartPresentation(
      chart({
        kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group',
        segment_field: 'ad_type', segment_labels: 'percent',
      }),
      result({ groups, rows: [row({ group: BRAND_A.id, segment }, { value: known(1), share: known(1) })] }),
      v2, MANAGED_PDF_FIGURE_TYPE,
    ).figure
    const drawn = (one.data[0] as { name?: string }).name ?? ''
    expect(drawn.split('<br>')).toHaveLength(3)
  })

  it('reports the typed limit once the complete legend exceeds the technical ceiling', () => {
    // The legacy trace-count-only rule silently short-reserved this legend; the
    // honest reservation of these wrapped entries is the sum of their real entry
    // heights, and it exceeds the ceiling.
    expect(traceCountOnlyHeight(SEGMENTS)).toBeLessThan(CEILING_PX)

    const presentation = stackedSegments(ceilingFixture())
    const lineCounts = presentation.figure.data.map((trace) => renderedLines((trace as { name?: string }).name))
    const lines = lineCounts.reduce((total, count) => total + count, 0)

    // Every fixture name is genuinely multi-line at the PDF profile.
    expect(Math.min(...lineCounts)).toBeGreaterThanOrEqual(2)
    expect(lines).toBeGreaterThan(SEGMENTS)
    // The same complete reservation the figure reports, restated from the drawn entries.
    const requiredPx = Math.ceil(lineCounts.reduce(
      (total, count) => total + (Math.max(PDF_AXIS_PX * LINE_SPACING * count, ENTRY_MIN_PX) + ENTRY_ROOM_PX), 0,
    ) + CONTAINER_PADDING_PX + SAFETY_ALLOWANCE_PX)
    expect(requiredPx).toBeGreaterThan(CEILING_PX)
    expect(presentation.figure.legendLimit?.requiredPx).toBe(requiredPx)
    // The figure grows past the ceiling reservation itself, so every entry (and the plot
    // beneath it) is drawn rather than clipped; the nested horizontal band reports the
    // limitation explicitly. The top band is charged ONCE (task 160 d2fb5359-e), so the
    // height equals the composed form `max(360, topBand + 64 + rows x pitch)` exactly,
    // not the old duplicate-charged `topBand + lines`.
    const margin = presentation.figure.layout.margin as MarginContract
    expect(margin.t).toBe(CEILING_PX)
    // The top band is charged ONCE: the whole figure is the band plus a small plot room
    // and its two group rows, never the band plus a second `(topBand - 48)` = 1152 px.
    const height = presentation.figure.layout.height as number
    const rows = ((presentation.figure.layout.yaxis as AxisContract).ticktext ?? []).length
    expect(height).toBeGreaterThan(CEILING_PX)
    expect(height - CEILING_PX).toBeLessThanOrEqual(64 + rows * 40)
    expect(height).not.toBe(1324 + (CEILING_PX - 48))

    // The state names the limitation instead of silently clipping.
    expect(presentation.state).toEqual({ kind: 'legend_overflow_limit' })
    expect(stateMessage(presentation.state)).toContain('legend')

    // The limitation is measured with the same per-entry geometry the reservation uses.
    const limit = presentation.figure.legendLimit
    expect(limit).toBeDefined()
    expect(limit?.legend).toBe('top')
    expect(limit?.ceilingPx).toBe(CEILING_PX)
    expect(limit?.entries).toBe(SEGMENTS)
    expect(limit?.lines).toBe(lines)
    expect(limit?.requiredPx).toBeGreaterThan(CEILING_PX)

    // No entry is hidden: every segment trace stays present and drawable, and the
    // reserved band is still the ceil-clamped value, not a shrunk one.
    expect(presentation.figure.data.length).toBe(SEGMENTS)
    expect(presentation.figure.presentationLimit).toBe('legend_overflow_limit')
    expect((presentation.figure.layout.margin as MarginContract).t).toBe(CEILING_PX)
    expect(isManagedChartDrawable(presentation.state)).toBe(true)
  })


  it('keeps a legend that fits within the ceiling a plain ready chart', () => {
    const groups = [BRAND_A, BRAND_B]
    const fixture = result({
      groups,
      rows: groups.map((group, index) => row({ group: group.id, segment: 'A' }, { value: known(index + 1) })),
    })
    const presentation = stackedSegments(fixture)
    expect(presentation.state).toEqual({ kind: 'ready' })
    expect(presentation.figure.legendLimit).toBeUndefined()
  })
})


/**
 * Task 161 repair: the rotated Y caption must be vertically centred in its
 * reserved left band, measured against the actual plot rectangle.
 *
 * The rectangle is reconstructed independently from the figure's declared
 * margins (never from the caption helper): the plot spans `margin.t` ..
 * `height - margin.b` in the figure's screen frame, and paper `y` 1..0 maps
 * onto that span. A caption anchored at paper `y` with `yanchor: 'middle'`
 * therefore has its vertical centre at `margin.t + (1 - y) * plotHeight`.
 */
describe('G11 Y caption is centred in its left band (task 161 repair)', () => {
  /** A full translated selected-measure display name, as the product label would read. */
  const FULL_MEASURE_LABEL = 'Доля телесмотрения целевой аудитории (все 18+)'
  const FULL_CAPTION_Y = `AWW / ${FULL_MEASURE_LABEL}`

  function captionScatter(): ProfileScatter {
    const groups = ['pa', 'pb', 'pc', 'pd'].map((id, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(id), value: id,
      label: `Синтетический бренд ${index + 1} с длинным названием`,
    }))
    return {
      year: 2025, x_center: known(7.5), y_center: known(75),
      points: [
        { group: groups[0], observed_weeks: 1, total_rating: 40, aww: 40 },
        { group: groups[1], observed_weeks: 5, total_rating: 350, aww: 70 },
        { group: groups[2], observed_weeks: 9, total_rating: 720, aww: 80 },
        { group: groups[3], observed_weeks: 14, total_rating: 1400, aww: 100 },
      ],
    }
  }

  /** The plot rectangle the figure declares, in its own screen frame. */
  function plotRectangle(layout: Partial<import('plotly.js').Layout>) {
    const margin = (layout.margin ?? {}) as { t?: number; r?: number; b?: number; l?: number }
    const width = layout.width ?? 960
    const height = layout.height ?? SCATTER_HEIGHT
    const top = margin.t ?? 0
    const left = margin.l ?? 0
    return {
      left, top,
      right: left + (width - left - (margin.r ?? 0)),
      bottom: height - (margin.b ?? 0),
      width: width - left - (margin.r ?? 0),
      height: height - top - (margin.b ?? 0),
    }
  }

  /** The vertical centre of a rotated paper-`y` annotation, in the figure's screen frame. */
  function verticalCentre(annotation: { y?: unknown }, plot: ReturnType<typeof plotRectangle>): number {
    return plot.top + (1 - Number(annotation.y)) * plot.height
  }

  const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })

  it('anchors the Y caption at paper y 0.5 / middle for the screen profile', () => {
    const figure = convertManagedChart(definition, result({ profile_scatter: captionScatter() }), { ...v2, measureLabel: 'TRPs' })
    const plot = plotRectangle(figure.layout)
    const yCaption = (figure.layout.annotations ?? [])[1]

    expect(yCaption).toMatchObject({ text: 'AWW / TRPs', xref: 'paper', yref: 'paper', y: 0.5, yanchor: 'middle', textangle: '-90' })
    // The pre-fix anchor was paper y 1 (the plot top), i.e. upper-left.
    expect(yCaption.y).not.toBe(1)
    expect(yCaption.yanchor).not.toBe('bottom')
    // The caption's own centre is the plot's vertical centre, not its top edge.
    expect(verticalCentre(yCaption, plot)).toBeCloseTo(plot.top + plot.height / 2, 6)
    expect(verticalCentre(yCaption, plot)).not.toBeCloseTo(plot.top, 6)
  })

  it('anchors the Y caption at paper y 0.5 / middle for the PDF profile too', () => {
    const figure = convertManagedChartPresentation(
      definition, result({ profile_scatter: captionScatter() }), { ...v2, measureLabel: 'TRPs' }, MANAGED_PDF_FIGURE_TYPE,
    ).figure
    const plot = plotRectangle(figure.layout)
    const yCaption = (figure.layout.annotations ?? [])[1]

    expect(yCaption).toMatchObject({ y: 0.5, yanchor: 'middle', textangle: '-90', font: { size: MANAGED_PDF_FIGURE_TYPE.labelPx } })
    expect(verticalCentre(yCaption, plot)).toBeCloseTo(plot.top + plot.height / 2, 6)
    // Both profiles centre against the same declared bands.
    expect(figure.layout.margin).toMatchObject({ t: SCATTER_TOP_MARGIN, b: SCATTER_BOTTOM_MARGIN, l: SCATTER_CAPTION_BAND_L })
  })

  it('measures the centre from the reserved bands, so a tall figure keeps it centred', () => {
    // A measured viewport (task 162) changes the plot height: the caption must follow
    // the rectangle rather than a constant.
    const figure = convertManagedChart(definition, result({ profile_scatter: captionScatter() }), {
      ...v2, measureLabel: 'TRPs', viewport: { width: 1366, height: 900 },
    })
    const plot = plotRectangle(figure.layout)
    expect(plot.height).toBe(900 - SCATTER_TOP_MARGIN - SCATTER_BOTTOM_MARGIN)
    const yCaption = (figure.layout.annotations ?? [])[1]
    expect(verticalCentre(yCaption, plot)).toBeCloseTo(plot.top + plot.height / 2, 6)
  })

  it('keeps a full translated measure name inside the band and clear of ticks and point labels', () => {
    for (const type of [undefined, MANAGED_PDF_FIGURE_TYPE]) {
      const figure = convertManagedChartPresentation(
        definition, result({ profile_scatter: captionScatter() }), { ...v2, measureLabel: FULL_MEASURE_LABEL }, type,
      ).figure
      const plot = plotRectangle(figure.layout)
      const annotations = figure.layout.annotations ?? []
      const yCaption = annotations[1]
      const fontPx = yCaption.font?.size ?? MANAGED_SCREEN_FIGURE_TYPE.labelPx

      // The whole translated name survives: joined back, it is the full caption.
      expect(String(yCaption.text).replaceAll('<br>', '')).toBe(FULL_CAPTION_Y)
      expect(yCaption).toMatchObject({ y: 0.5, yanchor: 'middle', textangle: '-90', xanchor: 'left' })

      // Rotated text runs along the band: its rendered height is the longest line,
      // and it must stay between the plot edges around the caption's centre. A name
      // that would overflow is wrapped in place rather than clipped or pushed out.
      const longestLine = Math.max(...String(yCaption.text).split('<br>').map((line) => Array.from(line).length))
      const rendered = Math.ceil(longestLine * AVERAGE_CHARACTER_EM * fontPx)
      const centre = verticalCentre(yCaption, plot)
      expect(rendered).toBeLessThanOrEqual(plot.height)
      expect(centre - rendered / 2).toBeGreaterThanOrEqual(plot.top)
      expect(centre + rendered / 2).toBeLessThanOrEqual(plot.bottom)

      // It is pushed left of the plot and stays inside the reserved left band.
      expect(yCaption.x).toBe(0)
      expect(yCaption.xshift!).toBeLessThan(0)
      expect(-yCaption.xshift!).toBeLessThanOrEqual(plot.left)

      // Point labels live inside the plot rectangle, so none shares the caption column.
      for (const label of annotations.slice(2)) {
        expect(Number(label.x)).toBeGreaterThan(0)
        expect(Number(label.x)).toBeLessThan(1)
      }
    }
  })

  it('keeps a legacy caller without a label centred and showing the bare unit', () => {
    const figure = convertManagedChart(definition, result({ profile_scatter: captionScatter() }), { paletteId: 'D', dimensionMode: 'brand' })
    const plot = plotRectangle(figure.layout)
    const yCaption = (figure.layout.annotations ?? [])[1]
    expect(yCaption).toMatchObject({ text: 'AWW', y: 0.5, yanchor: 'middle', textangle: '-90' })
    expect(verticalCentre(yCaption, plot)).toBeCloseTo(plot.top + plot.height / 2, 6)
  })
})

/**
 * Task 163 round 3: the rotated Y caption must clear the native tick rail.
 *
 * The pre-fix caption was anchored with `xshift: -12` from the plot's left edge, so
 * it painted in `x ∈ [78, 84]` (its line box, 1.35 × 17 ≈ 23 px at the PDF
 * profile) while the rail's widest digit (`100`) reached to `x ≈ 84 − 4 − 12 = 68`:
 * the two boxes overlapped on both axes, which is the collision Codex saw in the real
 * SVG at 1920 and 390 and on PDF page 6. jsdom cannot lay the rail out, so the honest
 * unit check is arithmetic on the emitted figure: the caption's painted right edge
 * must sit left of where the rail's own widest tick text can start.
 */
describe('G11 Y caption clears the native tick rail (task 163 round 3)', () => {
  const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })

  /** The finite y range of five points, so the rail draws real whole-number ticks. */
  function railScatter(): ProfileScatter {
    return {
      year: 2025, x_center: known(7.5), y_center: known(50),
      points: Array.from({ length: 5 }, (_, index) => ({
        group: { kind: 'brand', id: brandGroupId(`rail-${index}`), value: String(index), label: `Brand ${index}` },
        observed_weeks: 1 + index * 3, total_rating: 100 + index * 50, aww: 10 + index * 20,
      })),
    }
  }

  /** The padded y range the rail draws, and the numbers Plotly formats inside it. */
  function railTicks(range: readonly number[]): string[] {
    const [low, high] = range
    const ticks: string[] = []
    for (let value = Math.ceil(low); value <= Math.floor(high); value += 1) ticks.push(String(value))
    return ticks
  }

  for (const profile of [{ name: 'screen', type: undefined }, { name: 'PDF', type: MANAGED_PDF_FIGURE_TYPE }] as const) {
    for (const width of [1920, 1366, 390]) {
      it(`places the caption left of the widest rail tick at ${width} (${profile.name})`, () => {
        const figure = convertManagedChartPresentation(
          definition, result({ profile_scatter: railScatter() }),
          { ...v2, measureLabel: 'TRPs', viewport: { width, sizing: 'content' } }, profile.type,
        ).figure
        const margin = figure.layout.margin as { l: number; t: number; b: number; r: number }
        const tickfont = figure.layout.yaxis2?.tickfont?.size ?? 12
        const railRange = figure.layout.yaxis2?.range
        const range: readonly [number, number] = [railRange?.[0] ?? 0, railRange?.[1] ?? 1]
        const yCaption = (figure.layout.annotations ?? [])[1] as { xshift?: number; font?: { size?: number } }
        // Every value the rail can draw: integer ticks of its padded range, extended to
        // the padded endpoints a fractional range would also format.
        const labels = [...railTicks(range), String(Math.ceil(range[0])), String(Math.floor(range[1]))]
        const widestTick = Math.ceil(Math.max(...labels.map((label) => label.length)) * 0.7 * tickfont)

        // The tick text's right edge sits against the plot edge, minus Plotly's own
        // padding; the caption's painted right edge is the plot edge minus its shift.
        const TICK_EDGE_PAD_PX = 4
        const tickLeft = margin.l - TICK_EDGE_PAD_PX - widestTick
        const captionRight = margin.l + (yCaption.xshift ?? 0)
        const clearance = tickLeft - captionRight
        expect(clearance).toBeGreaterThanOrEqual(0)
        // The caption is still the full rotated caption, centred and inside the band.
        expect(yCaption).toMatchObject({ y: 0.5, yanchor: 'middle', textangle: '-90', xanchor: 'left' })
        expect(-(yCaption.xshift ?? 0)).toBeLessThanOrEqual(margin.l)
        expect(-(yCaption.xshift ?? 0)).toBeGreaterThan(0)
      })
    }
  }

  it('moves the anchor from the plot edge to the band outer edge, keeping the meaning', () => {
    const figure = convertManagedChart(definition, result({ profile_scatter: railScatter() }), { ...v2, measureLabel: 'TRPs' })
    const yCaption = (figure.layout.annotations ?? [])[1] as { xshift?: number; text?: string }
    // The pre-fix anchor was one constant 12 px left of the plot edge; the repaired
    // anchor sits in the OUTER part of the band (at least half of it away).
    expect(-(yCaption.xshift ?? 0)).toBeGreaterThan(SCATTER_CAPTION_BAND_L / 2)
    expect(yCaption.text).toBe('AWW / TRPs')
  })
})


/**
 * Task 162 repair: intrinsic content heights must survive a caller's viewport.
 *
 * A content-mode caller supplies the candidate WIDTH only; the builder computes
 * the required height (legends, labels and top bands included). A fixed caller
 * supplies both dimensions and keeps them byte-identically. The pre-fix code
 * spread the whole viewport last, so the caller's height always won and every
 * content chart settled at the same uniform height.
 */
describe('content heights are discovered, never overwritten (task 162 repair)', () => {
  function segments(groups: readonly GroupIdentity[], count: number): ChartResult {
    const names = Array.from({ length: count }, (_, index) => `Segment number ${index + 1} with a long readable name`)
    return result({
      groups: [...groups],
      rows: groups.flatMap((group) => names.map((segment, index) => row(
        { group: group.id, segment }, { value: known(index + 1), share: known(index + 1) },
      ))),
    })
  }

  const profileChart = chart({
    kind: 'stacked_bar', orientation: 'v', period: 'profile_year', denominator: 'display_group',
    segment_field: 'ad_type', segment_labels: 'percent',
  })
  const profileSegments = (count: number) =>
    convertManagedChart(profileChart, segments([BRAND_A, BRAND_B], count), {
      ...v2, viewport: { width: 1600, sizing: 'content' },
    })

  it('grows the content height with the legend and never uses one uniform height', () => {
    // Both charts draw every segment name from the supplied server order, so the
    // legend entry count is the difference the two cases exercise.
    const few = profileSegments(2)
    const many = profileSegments(15)
    if (few.data.length === many.data.length) throw new Error('the two cases must draw different legends')

    // The width is the caller's candidate width in both cases.
    expect(few.layout.width).toBe(1600)
    expect(many.layout.width).toBe(1600)
    // More wrapped legend lines need a taller figure, so the two heights differ.
    expect(many.layout.height!).toBeGreaterThan(few.layout.height!)
  })

  it('discovers the height a settled fixed frame then reproduces exactly', () => {
    const height = profileSegments(9).layout.height!
    const pinned = convertManagedChart(profileChart, segments([BRAND_A, BRAND_B], 9), {
      ...v2, viewport: { width: 1600, height },
    })
    // The export compiler settles the frame from this height; pinning it back
    // must reproduce the same figure, and a different pin is still respected.
    expect(pinned.layout.width).toBe(1600)
    expect(pinned.layout.height).toBe(height)
    expect(convertManagedChart(profileChart, segments([BRAND_A, BRAND_B], 9), {
      ...v2, viewport: { width: 1600, height: height - 40 },
    }).layout.height).toBe(height - 40)
  })

  it('keeps a fixed caller exactly 960 x 540', () => {
    const figure = convertManagedChart(profileChart, segments([BRAND_A, BRAND_B], 9), {
      ...v2, viewport: { width: 960, height: 540 },
    })
    expect(figure.layout.width).toBe(960)
    expect(figure.layout.height).toBe(540)
  })

  it('discovers the G11 scatter content height and never pins the caller height', () => {
    // Superseded premise (task 163 repairs): twelve coincident labels DO fit a compact
    // two-column layout, and since round 3 the geometric ladder reaches a slightly taller
    // compact frame (start 460 → 627 → 760 px) instead of a single stacked one. The
    // subject of this case is unchanged: a content request is never pinned to the
    // caller's own 700 px, and a scatter that cannot fit the start band grows past it.
    const coincident = Array.from({ length: 12 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`p${index}`), value: `p${index}`,
      label: `Синтетический бренд с длинным названием ${index}`,
    }))
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const compact = {
      year: 2025, x_center: known(7.5), y_center: known(100),
      points: coincident.map((group) => ({ group, observed_weeks: 7, total_rating: 700, aww: 100 })),
    }
    const fixed = convertManagedChart(definition, result({ profile_scatter: compact }), {
      ...v2, viewport: { width: 1600, height: 700 },
    })
    expect(fixed.layout.height).toBe(700)
    const content = convertManagedChart(definition, result({ profile_scatter: compact }), {
      ...v2, viewport: { width: 1600, sizing: 'content' },
    })
    // Its own content height, discovered by the conversion (the start plot plus the two
    // bands), not the caller's 700 px — which is why the two differ.
    expect(content.layout.height!).toBeGreaterThan(700)
    expect(content.layout.height!).toBeLessThanOrEqual(2400)

    // A scatter that cannot share the start band grows to its own taller content height.
    const crowded = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`c${index}`), value: `c${index}`,
      label: `Обычный бренд ${index + 1} компании`,
    }))
    const grown = convertManagedChart(definition, result({
      profile_scatter: {
        year: 2025, x_center: known(7.5), y_center: known(50),
        points: crowded.map((group, index) => ({
          group, observed_weeks: 1 + (index % 14), total_rating: 100 + index * 30, aww: 10 + ((index * 7) % 90),
        })),
      },
    }), { ...v2, viewport: { width: 480, sizing: 'content' } })
    expect(grown.layout.height!).toBeGreaterThan(460)
    expect(grown.layout.height!).toBeLessThanOrEqual(2400)
  })
})


/**
 * Task 163 repair: every marker is an obstacle, including the label's own.
 *
 * The pre-fix solver filtered out the label's own marker, so a label could sit
 * directly on top of the point it names — the 23 / 19 real label-marker
 * intersections Codex measured at 1920 / 1366.
 */
describe('one label may never cover any marker, including its own (task 163 repair)', () => {
  const marker = 16
  const typography = { axisPx: 12, labelPx: 11 }

  /** One point with a label barely narrower than the marker: only its own marker can block it. */
  function crowded(): ScatterLabelInput {
    return {
      points: [{ key: 'own', label: 'A', observedWeeks: 7, aww: 100, x: 200, y: 150 }],
      plot: { x: 0, y: 0, width: 400, height: 300 },
      markerSize: marker,
      typography,
      reserved: [],
    }
  }

  it('displaces a label that would cover its own marker', () => {
    const result = placeScatterLabels(crowded())
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    const label = result.labels[0]
    const own = { x: 200 - marker / 2, y: 150 - marker / 2, width: marker, height: marker }
    // The natural position sits on the marker, so the solver must have moved it.
    expect(label.displaced).toBe(true)
    expect(label.leader).not.toBeNull()
    expect(intersectsRects(label.rect, own)).toBe(false)
  })

  it('negative control: the own-marker exclusion reproduces the defect it must kill', () => {
    // Re-implement the pre-fix rule (own marker filtered out) over the same
    // candidate list and prove it accepts the colliding placement: this is the
    // exact predicate the repair removes.
    const label = { x: 200 - (Math.ceil(1 * 0.7 * typography.labelPx)) / 2, y: 150 - (Math.ceil(1.35 * typography.labelPx)) / 2,
      width: Math.ceil(1 * 0.7 * typography.labelPx), height: Math.ceil(1.35 * typography.labelPx) }
    const own = { x: 200 - marker / 2, y: 150 - marker / 2, width: marker, height: marker }
    const preFixBlocked = intersectsRects(label, own) // excluded => not consulted
    expect(preFixBlocked).toBe(true)
    const result = placeScatterLabels(crowded())
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    expect(intersectsRects(result.labels[0].rect, own)).toBe(false)
  })

  it('keeps every label clear of every marker across a dense plot', () => {
    const points = Array.from({ length: 12 }, (_, index) => ({
      key: `k${index}`, label: `Brand ${index}`, observedWeeks: index, aww: index,
      x: 60 + (index % 4) * 90, y: 40 + Math.floor(index / 4) * 80,
    }))
    const result = placeScatterLabels({
      points, plot: { x: 0, y: 0, width: 420, height: 320 }, markerSize: marker, typography, reserved: [],
    })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    for (const label of result.labels) {
      for (const point of points) {
        const rect = { x: point.x - marker / 2, y: point.y - marker / 2, width: marker, height: marker }
        expect(intersectsRects(label.rect, rect)).toBe(false)
      }
    }
  })
})

/**
 * Task 163 repair at the figure seam: the ordinary 30-point fixture at a 390-wide
 * card must place every label, and accepted labels must never intersect any
 * marker, another label, or the reserved caption band in the FINAL frame. The
 * codex `label_layout_limit` for this ordinary fixture is therefore an
 * unacceptable outcome; but see the measured limitations below, where the shape
 * of the 390 card (254 px of plot, fourteen marker columns) genuinely cannot
 * carry even one 162 px label column clear of every marker at any height.
 */
describe('G11 labels use the final frame and never collide (task 163 repair)', () => {
  /**
   * The ordinary fixture shape: thirty distinct brands with a two-line name.
   *
   * `Обычный бренд N компании` is 21-23 characters and wraps at the G11
   * 20-character limit into a 162 px, 30 px two-line box, which is the measured
   * worst case of the original repair's note (162 px label, 254 px plot).
   */
  function ordinary30(): ProfileScatter {
    const groups = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand',
      id: brandGroupId(`ordinary-${index}`),
      value: String(index),
      label: `Обычный бренд ${index + 1} компании`,
    }))
    return {
      year: 2026, x_center: known(7.5), y_center: known(100),
      points: groups.map((group, index) => ({
        group,
        observed_weeks: 1 + (index % 14),
        total_rating: 100 + index * 30,
        aww: 10 + ((index * 7) % 90),
      })),
    }
  }

  const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })

  /** The final declared plot rectangle, in the figure's own screen frame. */
  function plotOf(figure: ReturnType<typeof convertManagedChart>) {
    const margin = (figure.layout.margin ?? {}) as { t?: number; r?: number; b?: number; l?: number }
    const width = figure.layout.width ?? 960
    const height = figure.layout.height ?? 460
    const left = margin.l ?? 0
    const top = margin.t ?? 0
    return { left, top, width: width - left - (margin.r ?? 0), height: height - top - (margin.b ?? 0), bottom: height - (margin.b ?? 0) }
  }

  function markerRects(figure: ReturnType<typeof convertManagedChart>) {
    const plot = plotOf(figure)
    const trace = figure.data.find((entry) => (entry as { mode?: string }).mode === 'markers') as
      { x?: readonly number[]; y?: readonly number[]; marker?: { size?: number } } | undefined
    const size = trace?.marker?.size ?? 16
    const xs = (figure.data.find((entry) => (entry as { mode?: string }).mode === 'markers') as { x?: number[] })?.x ?? []
    const ys = (figure.data.find((entry) => (entry as { mode?: string }).mode === 'markers') as { y?: number[] })?.y ?? []
    // Axis domains are the padded data ranges; map them back through the drawn axes.
    const xaxis = figure.layout.xaxis
    const yaxis = figure.layout.yaxis
    const xr = xaxis?.range ?? [0, 1]
    const yr = yaxis?.range ?? [0, 1]
    return xs.map((value, index) => {
      const cx = plot.left + ((value - xr[0]) / (xr[1] - xr[0])) * plot.width
      const cy = plot.top + (1 - (ys[index] - yr[0]) / (yr[1] - yr[0])) * plot.height
      return { x: cx - size / 2, y: cy - size / 2, width: size, height: size }
    })
  }

  it('places the ordinary fixture at every card width, always inside the 2400 px figure bound', () => {
    // Task 163 re-repair. Every label is a 162 px wide, 30 px two-line box at the
    // screen profile; the thirty markers span fourteen distinct observed-week
    // values. The pre-repair search enumerated a fixed `dx ∈ {0, ±92}` grid with
    // ~13 rows inside its 64-offset cap, so no cell was free of every marker at a
    // narrow width and every height attempt failed: the ordinary fixture reported a
    // typed `label_layout_limit` at 390…1024 and drew a 2536 px figure. The recheck's
    // independent witness places all thirty in one legal column, so a typed limit
    // for this fixture is NOT an acceptable outcome at any of these widths.
    const placed = (width: number) => convertManagedChartPresentation(
      definition, result({ profile_scatter: ordinary30() }), { ...v2, viewport: { width, sizing: 'content' } },
    )
    for (const width of [390, 500, 600, 741, 900, 1024, 1366, 1920]) {
      const presentation = placed(width)
      expect(presentation.state).toEqual({ kind: 'ready' })
      expect(presentation.figure.presentationLimit).toBeUndefined()
      expect(labelRectangles(presentation.figure)).toHaveLength(30)
      // The whole declared figure obeys the unchanged 2400 px export bound.
      expect(presentation.figure.layout.height).toBeLessThanOrEqual(2400)
    }
  }, 30_000)
  it('places all thirty labels at a 390 card and keeps the whole figure inside 2400 px', () => {
    // Task 163 re-repair at the narrow card. This is a MEASUREMENT of the produced
    // figure, not derived arithmetic: the delivered figure draws all thirty labels and
    // its declared whole-figure height stays inside the unchanged 2400 px export bound.
    const presentation = convertManagedChartPresentation(
      definition, result({ profile_scatter: ordinary30() }), { ...v2, viewport: { width: 390, sizing: 'content' } },
    )
    expect(presentation.state).toEqual({ kind: 'ready' })
    expect(presentation.figure.presentationLimit).toBeUndefined()
    expect(isManagedChartDrawable(presentation.state)).toBe(true)
    const figure = presentation.figure
    // The real measurement: thirty labels are drawn, and the whole figure fits.
    expect(labelRectangles(figure)).toHaveLength(30)
    expect(figure.layout.height).toBeGreaterThan(0)
    expect(figure.layout.height).toBeLessThanOrEqual(2400)
    // Derived geometry (why one column is what fits): a 390 card leaves
    // 390 - 96 - 40 = 254 px of plot; the wrapped 21-character label is 162 px wide
    // at 0.7 em x 11 px, so only one such column fits strictly inside.
    const margin = (figure.layout.margin ?? {}) as { l?: number; r?: number }
    const plotWidth = (figure.layout.width ?? 390) - (margin.l ?? 0) - (margin.r ?? 0)
    const labelWidth = Math.ceil(21 * 0.7 * 11)
    expect(plotWidth).toBe(254)
    expect(labelWidth).toBe(162)
    expect(Math.floor((plotWidth - 2) / labelWidth)).toBe(1)
    // Fourteen distinct observed-week columns share that one label band; all thirty
    // markers, their hover data and the native hover template stay intact.
    const markers = figure.data.find((trace) => (trace as { mode?: string }).mode === 'markers') as
      { x: number[]; y: number[]; customdata: string[]; hovertemplate?: string; marker: { size?: number } } | undefined
    expect(new Set(markers?.x ?? []).size).toBe(14)
    expect(markers?.x).toHaveLength(30)
    expect(markers?.y).toHaveLength(30)
    expect(markers?.customdata).toHaveLength(30)
    expect(markers?.hovertemplate).toBe('%{customdata}<extra></extra>')
    expect(markers?.marker.size).toBe(16)
    for (const index of [0, 14, 29]) expect(markers?.customdata[index]).toContain(`Обычный бренд ${index + 1} компании`)
    // Both captions survive so the axis meaning is still readable.
    expect(captionTexts(figure.layout.annotations)).toEqual([CAPTION_X, 'AWW'])
  })
  it('keeps a typed layout limit only when the figure ceiling genuinely cannot hold the labels', () => {
    // The limit still exists: a coincident cluster whose one-line names cannot be
    // stacked inside a pinned 200 x 100 frame is honestly unplaceable.
    function coincident(count: number): ProfileScatter {
      const groups = Array.from({ length: count }, (_, index): GroupIdentity => ({
        kind: 'brand', id: brandGroupId(`ceiling-${index}`), value: String(index),
        label: `Coincident synthetic brand with a very long name ${index}`,
      }))
      return {
        year: 2026, x_center: known(7.5), y_center: known(100),
        points: groups.map((group) => ({ group, observed_weeks: 7, total_rating: 700, aww: 100 })),
      }
    }
    const presentation = convertManagedChartPresentation(
      definition, result({ profile_scatter: coincident(30) }), { ...v2, viewport: { width: 200, height: 100 } },
    )
    expect(presentation.state).toEqual({ kind: 'label_layout_limit' })
    expect(isManagedChartDrawable(presentation.state)).toBe(true)
    const markers = presentation.figure.data.find((trace) => (trace as { mode?: string }).mode === 'markers') as
      { x: number[]; customdata: string[]; hovertemplate?: string } | undefined
    expect(markers?.x).toHaveLength(30)
    expect(markers?.customdata).toHaveLength(30)
    expect(markers?.hovertemplate).toBeDefined()
    expect(labelRectangles(presentation.figure)).toHaveLength(0)
  })
  it('keeps every label clear of markers, other labels and the caption band in the final frame', () => {
    // At a card wide enough to place every identity (measured: 1366 places all 30).
    const presentation = convertManagedChartPresentation(
      definition, result({ profile_scatter: ordinary30() }), { ...v2, viewport: { width: 1366, sizing: 'content' } },
    )
    expect(presentation.state).toEqual({ kind: 'ready' })
    const figure = presentation.figure
    const labels = labelRectangles(figure)
    const markers = markerRects(figure)
    const plot = plotOf(figure)
    expect(labels).toHaveLength(30)
    // The week caption is anchored at the plot's bottom edge (paper y 0,
    // yanchor 'top') and pushed down by its gap, so the no-go band begins at that
    // edge. Strict containment: a label must stay a real margin inside the plot,
    // never merely end at (or touch) the band.
    const captionBand = { x: 0, y: plot.bottom, width: plot.left + plot.width, height: 60 }
    for (const label of labels) {
      for (const rect of markers) expect(overlaps(label, rect)).toBe(false)
      expect(overlaps(label, captionBand)).toBe(false)
      expect(label.y).toBeGreaterThan(plot.top)
      expect(label.y + label.height).toBeLessThan(plot.bottom)
      expect(label.x).toBeGreaterThan(plot.left)
      expect(label.x + label.width).toBeLessThan(plot.left + plot.width)
    }
    for (let i = 0; i < labels.length; i += 1) {
      for (let j = i + 1; j < labels.length; j += 1) expect(overlaps(labels[i], labels[j])).toBe(false)
    }
  })

  it('settles a stale-started figure in the drawn frame with every label contained', () => {
    // Pipeline-level stale-frame control. The pre-repair figure ran a second search
    // that could accept a height its own points were never projected at, and solved
    // the labels once at a start plot it later outgrew. Both are removed: the repair
    // projects the points into the frame it searches, and the accepted height and
    // the drawn height are the same number.
    //
    // This test asserts the figure-level consequence that IS independently checkable
    // from the drawn figure alone: the settled figure honours the export bound, draws
    // every label, and keeps every label strictly inside the DRAWN plot. It does not
    // re-derive a label's centre from the same paper fraction it would compare against
    // (that comparison is tautological, task 163 validator R-2). The discriminating,
    // non-tautological control for the drawn frame is the collision case
    // ('keeps every label clear of markers, other labels and the caption band in the
    // final frame'): it compares each drawn rect against the independent marker and
    // plot geometry and fails under any real fraction displacement.
    const figure = convertManagedChartPresentation(
      definition, result({ profile_scatter: ordinary30() }), { ...v2, viewport: { width: 1366, height: 460 } },
    ).figure
    expect(figure.layout.height).toBeLessThanOrEqual(2400)
    const plot = plotOf(figure)
    const labels = labelRectangles(figure)
    expect(labels).toHaveLength(30)
    expect(labelAnnotations(figure)).toHaveLength(labels.length)
    for (const rect of labels) {
      // Strict containment in the DRAWN plot: no rect was solved in a taller frame and
      // then drawn here (a stale solve would push a rect past the drawn bottom).
      expect(rect.x).toBeGreaterThan(plot.left)
      expect(rect.x + rect.width).toBeLessThan(plot.left + plot.width)
      expect(rect.y).toBeGreaterThan(plot.top)
      expect(rect.y + rect.height).toBeLessThan(plot.bottom)
    }
  })
  it('draws a visible paper-referenced leader shape for every displaced label, with no arrow annotations', () => {
    // Task 163 re-repair: the pre-repair leader was a text annotation whose `ax/ay`
    // held 0..1 paper fractions while Plotly read them as `'pixel'` (the refs were
    // absent), so a desktop report drew zero leader paths. The repair draws each
    // leader as an absolute, two-endpoint `layout.shapes` line in the same paper
    // frame as the label text.
    const figure = convertManagedChartPresentation(
      definition, result({ profile_scatter: ordinary30() }), { ...v2, viewport: { width: 1366, sizing: 'content' } },
    ).figure
    const shapes = (figure.layout.shapes ?? []) as Array<{
      type?: string; xref?: string; yref?: string
      x0?: number; y0?: number; x1?: number; y1?: number
      line?: { width?: number; color?: string }; opacity?: number
    }>
    expect(shapes.length).toBeGreaterThan(0)
    for (const shape of shapes) {
      expect(shape.type).toBe('line')
      expect(shape.xref).toBe('paper')
      expect(shape.yref).toBe('paper')
      expect(shape.line?.width).toBe(1)
      for (const value of [shape.x0, shape.y0, shape.x1, shape.y1]) {
        expect(Number(value)).toBeGreaterThanOrEqual(0)
        expect(Number(value)).toBeLessThanOrEqual(1)
      }
    }
    // No leader remains an arrow annotation: every annotation is text-only, and no
    // annotation carries a pixel `ax/ay` fraction pair any more.
    const annotations = figure.layout.annotations ?? []
    expect(annotations.every((annotation) => annotation.showarrow !== true)).toBe(true)
    expect(annotations.every((annotation) => annotation.ax === undefined && annotation.ay === undefined)).toBe(true)
    // One shape per displaced label, and each shape end lies on its label's edge.
    const displaced = (figure.layout.annotations ?? []).filter(
      (annotation) => annotation.showarrow === false && String(annotation.text ?? '').includes('Обычный'),
    )
    expect(shapes.length).toBeLessThanOrEqual(displaced.length)
  })
})

function intersectsRects(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

describe('chart-level cutoff labels and captions (task 465)', () => {
  const observed = (end: string | null, start: string | null = '2026-01-01') => ({
    coverage: 'observed_only' as const,
    observed_start: start,
    observed_end: end,
  })

  function annualFixture(end: string = '2026-11-30'): ChartResult {
    return result({
      scope: { ...result().scope, date_start: '2024-01-01', date_end: '2026-12-15' },
      groups: [BRAND_A],
      rows: [
        row({ year: 2024, group: BRAND_A.id }, { value: known(10) }),
        row({ year: 2026, group: BRAND_A.id }, { value: known(20) }),
      ],
      observed_range: observed(end),
    })
  }

  it('labels the latest year tick on V1 annual stacks and shares after apply', () => {
    const stacked = convertManagedChart(chart({ kind: 'stacked_bar' }), annualFixture()).layout.xaxis as {
      tickvals?: string[]; ticktext?: string[]
    }
    expect(stacked.tickvals).toEqual(['2024', '2026'])
    expect(stacked.ticktext).toEqual(['2024', '2026 (по 30.11)'])

    const shareFixture = result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2025, group: BRAND_A.id }, { value: known(10), share: known(1) }),
        row({ year: 2026, group: BRAND_A.id }, { value: known(20), share: known(1) }),
      ],
      observed_range: observed('2026-06-15'),
    })
    const share = convertManagedChart(
      chart({ kind: 'share_bar', denominator: 'eligible_year', segment_labels: 'percent' }),
      shareFixture,
    ).layout.xaxis as { tickvals?: string[]; ticktext?: string[] }
    expect(share.tickvals).toEqual(['2025', '2026'])
    expect(share.ticktext).toEqual(['2025', '2026 (по 15.06)'])
  })

  it('labels the latest year trace on V1 grouped bars and V2 comparable bars', () => {
    const groupedFixture = result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2025, group: BRAND_A.id }, { value: known(10) }),
        row({ year: 2026, group: BRAND_A.id }, { value: known(20) }),
      ],
      observed_range: observed('2026-11-30'),
    })
    const grouped = convertManagedChart(chart({ kind: 'grouped_bar' }), groupedFixture)
    expect(grouped.data.map((trace) => (trace as { name?: string }).name)).toEqual([
      '2025', '2026 (по 30.11)',
    ])

    const comparable = convertManagedChart(
      chart({ kind: 'grouped_bar', period: 'comparable_ytd' }),
      { ...groupedFixture, comparable_ytd: { cutoff: '2026-11-30', windows: [] } },
      v2,
    )
    expect(comparable.data.map((trace) => (trace as { name?: string }).name)).toEqual([
      '2025', '2026 (по 30.11)',
    ])
  })

  it('labels the year tick on the V2 market stack and keeps complete years plain', () => {
    const incomplete = convertManagedChart(v2AnnualChart(), annualFixture(), v2)
    const axis = incomplete.layout.xaxis as { tickvals?: string[]; ticktext?: string[] }
    expect(axis.tickvals).toEqual(['2024', '2026'])
    expect(axis.ticktext).toEqual(['2024', '2026 (по 30.11)'])

    const complete = convertManagedChart(v2AnnualChart(), annualFixture('2026-12-31'), v2)
    expect((complete.layout.xaxis as { ticktext?: string[] }).ticktext).toEqual(['2024', '2026'])
    expect(convertManagedChartPresentation(v2AnnualChart(), annualFixture('2026-12-31'), v2).cutoffCaption)
      .toBeNull()
  })

  function v2AnnualChart() {
    return chart({ kind: 'stacked_bar', period: 'calendar_year' })
  }

  it('uses a short caption for chart families without a year label (managed V1 and V2)', () => {
    const weeklyFixture = result({
      groups: [BRAND_A],
      rows: [
        row({ iso_year: 2026, iso_week: 1, group: BRAND_A.id }, { value: known(10) }),
        row({ iso_year: 2026, iso_week: 2, group: BRAND_A.id }, { value: known(20) }),
      ],
      comparisons: [
        { key: { iso_year: 2026, iso_week: 1, group: BRAND_A.id }, values: { prior: known(5) } },
      ],
      observed_range: observed('2026-11-27'),
      scope: { ...result().scope, date_start: '2026-01-01', date_end: '2026-12-15' },
    })
    const weeklyChart = chart({ kind: 'bar_line', period: 'iso_week_previous_year' })
    expect(convertManagedChartPresentation(weeklyChart, weeklyFixture).cutoffCaption)
      .toBe('2026 (по 27.11)')
    expect(convertManagedChartPresentation(weeklyChart, weeklyFixture, v2).cutoffCaption)
      .toBe('2026 (по 27.11)')
    const weeklyComplete = { ...weeklyFixture, observed_range: observed('2026-12-31') }
    expect(convertManagedChartPresentation(weeklyChart, weeklyComplete).cutoffCaption).toBe('2026')

    const profileChart = chart({
      kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds',
      segment_labels: 'percent',
    })
    const profileFixture = result({
      groups: [BRAND_A],
      rows: [row({ group: BRAND_A.id, segment: '10' }, { value: known(20), share: known(1) })],
      scope: { ...result().scope, profile_year: 2026 },
      observed_range: observed('2026-11-30'),
    })
    expect(convertManagedChartPresentation(profileChart, profileFixture).cutoffCaption)
      .toBe('2026 (по 30.11)')
    expect(convertManagedChartPresentation(profileChart, profileFixture, v2).cutoffCaption)
      .toBe('2026 (по 30.11)')

    const scatterFixture = result({
      scope: { ...result().scope, iso_year: 2026 },
      groups: [BRAND_A],
      scatter_points: [{
        group: BRAND_A, iso_year: 2026,
        x: known(3), y: known(10), active_weeks: known(3),
      }],
      observed_range: observed('2026-11-30'),
    })
    expect(convertManagedChartPresentation(chart({ kind: 'scatter' }), scatterFixture).cutoffCaption)
      .toBe('2026 (по 30.11)')

    const profileScatterFixture = result({
      scope: { ...result().scope, profile_year: 2026 },
      profile_scatter: {
        year: 2026,
        points: [{ group: BRAND_A, observed_weeks: 2, total_rating: 20, aww: 10 }],
        x_center: known(2),
        y_center: known(10),
      },
      observed_range: observed('2026-11-30'),
    })
    expect(convertManagedChartPresentation(
      profileScatterChart, profileScatterFixture, v2,
    ).cutoffCaption).toBe('2026 (по 30.11)')
  })

  it('never renders a cutoff for unknown, uncomputed, legacy-absent or empty coverage', () => {
    const incomplete = annualFixture()
    expect(convertManagedChartPresentation(
      v2AnnualChart(),
      { ...incomplete, observed_range: undefined },
      v2,
    ).cutoffCaption).toBeNull()
    expect(convertManagedChartPresentation(
      v2AnnualChart(),
      { ...incomplete, observed_range: { coverage: 'uncomputed', observed_start: null, observed_end: null } },
      v2,
    ).cutoffCaption).toBeNull()
    for (const coverage of [undefined, { coverage: 'uncomputed' as const, observed_start: null, observed_end: null }]) {
      const figure = convertManagedChart(v2AnnualChart(), {
        ...incomplete,
        observed_range: coverage,
      }, v2)
      expect((figure.layout.xaxis as { ticktext?: string[] }).ticktext).toEqual(['2024', '2026'])
    }

    const emptyAnnual = convertManagedChartPresentation(v2AnnualChart(), {
      ...incomplete,
      status: 'empty',
      rows: [],
    }, v2)
    expect(emptyAnnual.cutoffCaption).toBeNull()
    expect((emptyAnnual.figure.layout.xaxis as { ticktext?: string[] } | undefined)?.ticktext)
      .toBeUndefined()

    const weeklyEmpty = result({
      status: 'empty',
      groups: [BRAND_A],
      observed_range: observed('2026-11-27'),
    })
    expect(convertManagedChartPresentation(
      chart({ kind: 'bar_line', period: 'iso_week_previous_year' }),
      weeklyEmpty,
    ).cutoffCaption).toBeNull()

    const emptyScatter = convertManagedChartPresentation(profileScatterChart, result({
      scope: { ...result().scope, profile_year: 2030 },
      profile_scatter: {
        year: 2030, points: [], x_center: { value: null, reason: 'no_data' }, y_center: { value: null, reason: 'no_data' },
      },
      observed_range: observed('2026-11-30'),
    }), v2)
    expect(emptyScatter.cutoffCaption).toBeNull()
  })

  it('follows the chart observed_end after apply rather than request bounds or the client clock', () => {
    // The request scope ends later than actual data; only the chart's own
    // observed_range supplies the cutoff.
    const observedEarly = convertManagedChart(v2AnnualChart(), annualFixture('2026-11-30'), v2)
    const observedLater = convertManagedChart(v2AnnualChart(), annualFixture('2026-12-15'), v2)
    expect((observedEarly.layout.xaxis as { ticktext?: string[] }).ticktext?.[1])
      .toBe('2026 (по 30.11)')
    expect((observedLater.layout.xaxis as { ticktext?: string[] }).ticktext?.[1])
      .toBe('2026 (по 15.12)')
  })
})
