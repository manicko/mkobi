import { describe, it, expect, vi } from 'vitest'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type { ChartResult, GroupIdentity, TypedRow } from '../../../../shared/types/managedDashboard.types'
import { brandGroupId } from '../../../../shared/types/managedDashboard.types'
import {
  COMPARISON_LINE_COLOR,
  chartCutoffLabel,
  formatAbsoluteLabel,
  formatDurationAverage,
  formatPercent,
  formatYearCutoff,
  toPercent,
} from './managedChartPlotValues'
import { convertManagedChart } from './managedChartConversion'
import { convertManagedV2Figure } from './managedChartV2Figure'
import { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE } from './managedChartFigureType'
import type { ManagedV2FigureInput } from './managedChartPalette'

const KNOWN = (value: number | null) => ({ value, reason: null }) as const

/** One trace of a compiled V2 figure, at the fields this suite asserts. */
interface TraceProbe {
  readonly name?: string
  readonly x?: ReadonlyArray<number | null>
  readonly y?: ReadonlyArray<number | string | null>
  readonly text?: ReadonlyArray<string>
  readonly customdata?: ReadonlyArray<string>
}

function tracesOf(figure: ReturnType<typeof convertManagedChart>): ReadonlyArray<TraceProbe> {
  return figure.data as unknown as ReadonlyArray<TraceProbe>
}

describe('shared weekly comparison line token', () => {
  it('uses the high-contrast black stroke chosen for weekly comparisons', () => {
    expect(COMPARISON_LINE_COLOR).toBe('#000000')
  })
})

describe('formatPercent rounds percentage points after converting the fraction', () => {
  it('matches the whole-number acceptance examples', () => {
    expect(formatPercent(0.033)).toBe('3%')
    expect(formatPercent(0.035)).toBe('4%')
    expect(formatPercent(1)).toBe('100%')
    expect(formatPercent(0.5)).toBe('50%')
    expect(formatPercent(0.34231)).toBe('34%')
    expect(formatPercent(-0.34231)).toBe('-34%')
  })

  it('groups large whole percentage points with the shared separator', () => {
    expect(formatPercent(12345.6)).toBe('1\u202F234\u202F560%')
  })

  it('rounds percentage points, never the fraction first', () => {
    // Rounding the fraction to 0.03 first would display 3%, and to 0.04 would display 4%.
    expect(formatPercent(0.033)).toBe('3%')
    expect(formatPercent(0.035)).toBe('4%')
    // 0.0035 is 0.35 percentage points: a fraction-first rounding would show 0%.
    expect(formatPercent(0.0035)).toBe('0%')
    // 0.0049 is 0.49 percentage points: below half a point.
    expect(formatPercent(0.0049)).toBe('0%')
    // 0.005 is 0.5 percentage points: ties away from zero.
    expect(formatPercent(0.005)).toBe('1%')
    // A non-terminating fraction still rounds its percentage points.
    expect(formatPercent(2 / 7)).toBe('29%')
    expect(toPercent(2 / 7)).toBeCloseTo(28.571, 3)
  })

  it('never renders a negative zero', () => {
    expect(formatPercent(0)).toBe('0%')
    expect(formatPercent(-0)).toBe('0%')
    expect(formatPercent(-0.0001)).toBe('0%')
  })
})

describe('formatAbsoluteLabel rounds and groups whole numbers', () => {
  it('matches the whole-number acceptance examples', () => {
    expect(formatAbsoluteLabel(3.3)).toBe('3')
    expect(formatAbsoluteLabel(3.5)).toBe('4')
    expect(formatAbsoluteLabel(-3.5)).toBe('-4')
    expect(formatAbsoluteLabel(20.5)).toBe('21')
  })

  it('groups digits with U+202F NARROW NO-BREAK SPACE', () => {
    expect(formatAbsoluteLabel(12345.6)).toBe('12\u202F346')
    expect(formatAbsoluteLabel(-12345.6)).toBe('-12\u202F346')
    expect(formatAbsoluteLabel(999.4)).toBe('999')
    expect(formatAbsoluteLabel(999.5)).toBe('1\u202F000')
    expect(formatAbsoluteLabel(-999.5)).toBe('-1\u202F000')
    expect(formatAbsoluteLabel(1_234_567_890)).toBe('1\u202F234\u202F567\u202F890')
  })

  it('normalizes a negative zero to a plain zero', () => {
    expect(formatAbsoluteLabel(0)).toBe('0')
    expect(formatAbsoluteLabel(-0)).toBe('0')
    expect(formatAbsoluteLabel(-0.2)).toBe('0')
    expect(formatAbsoluteLabel(-0.4)).toBe('0')
    expect(formatAbsoluteLabel(-0.4999)).toBe('0')
  })

  it('keeps large ordinary values in grouped plain decimal, never scientific notation', () => {
    expect(formatAbsoluteLabel(1_234_567_890)).toBe('1\u202F234\u202F567\u202F890')
    expect(formatAbsoluteLabel(999_999)).toBe('999\u202F999')
    expect(formatAbsoluteLabel(123_456_789_012)).toBe('123\u202F456\u202F789\u202F012')
    expect(formatAbsoluteLabel(123_456_789_012)).not.toMatch(/e/i)
    expect(formatAbsoluteLabel(1e15)).toBe('1\u202F000\u202F000\u202F000\u202F000\u202F000')
    expect(formatAbsoluteLabel(1e15)).not.toMatch(/e/i)
    expect(formatAbsoluteLabel(1.44e25)).toBe('14\u202F399\u202F999\u202F999\u202F999\u202F999\u202F328\u202F911\u202F360')
  })
})

describe('formatDurationAverage rounds seconds and keeps its text unit', () => {
  it('matches the whole-number acceptance examples', () => {
    expect(formatDurationAverage(20.0)).toBe('Av 20 s')
    expect(formatDurationAverage(20.5)).toBe('Av 21 s')
    expect(formatDurationAverage(17.5)).toBe('Av 18 s')
  })

  it('groups large durations with the shared separator', () => {
    expect(formatDurationAverage(12345.6)).toBe('Av 12\u202F346 s')
    expect(formatDurationAverage(-12345.6)).toBe('Av -12\u202F346 s')
  })

  it('never renders a negative zero and keeps the unit', () => {
    expect(formatDurationAverage(0)).toBe('Av 0 s')
    expect(formatDurationAverage(-0)).toBe('Av 0 s')
    expect(formatDurationAverage(-0.2)).toBe('Av 0 s')
    expect(formatDurationAverage(-3.5)).toBe('Av -4 s')
  })
})

const BRAND_A: GroupIdentity = { kind: 'brand', value: 'A', id: brandGroupId('A'), label: 'A' }
const BRAND_B: GroupIdentity = { kind: 'brand', value: 'B', id: brandGroupId('B'), label: 'B' }
const V2: ManagedV2FigureInput = { paletteId: 'D', dimensionMode: 'brand' }

function chart(overrides: Partial<PackageChartDefinition> = {}): PackageChartDefinition {
  return {
    id: 'c', code: 'X', title: 'Chart', kind: 'share_bar', orientation: 'v',
    period: 'profile_year', dimensions: [], measure_ids: [], denominator: 'display_group',
    segment_labels: 'percent', ...overrides,
  }
}

function result(overrides: Partial<ChartResult> = {}): ChartResult {
  return {
    chart_id: 'c', status: 'complete',
    scope: {
      audience: null, category: null, advertisers: [], date_start: null, date_end: null,
      profile_year: null, iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null, weekly_periods: [],
      prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [], rows: [], comparisons: [], annotations: [], scatter_points: [],
    scatter_summaries: [], true_row_count: 0, returned_row_count: 0, unavailable_reason: null,
    ...overrides,
  }
}

function row(key: Record<string, string | number>, values: TypedRow['values']): TypedRow {
  return { key, values }
}

/**
 * A real shared V2 figure: a two-group percentage stack, one group carrying a
 * genuine observed zero (11 of 13 weeks, 0 s) and one an observed nonzero value.
 */
function observedZeroFixture(): ChartResult {
  return result({
    groups: [BRAND_A, BRAND_B],
    rows: [
      row({ group: BRAND_A.id, segment: '10' }, { value: KNOWN(11), share: KNOWN(11 / 13) }),
      row({ group: BRAND_A.id, segment: '20' }, { value: KNOWN(2), share: KNOWN(2 / 13) }),
      row({ group: BRAND_B.id, segment: '10' }, { value: KNOWN(0), share: KNOWN(0) }),
      row({ group: BRAND_B.id, segment: '20' }, { value: KNOWN(0), share: KNOWN(0) }),
    ],
    segment_order: ['10', '20'],
  })
}

describe('the shared V2 boundary keeps analytical data while formatting only its text', () => {
  it('leaves trace coordinates and source values untouched while formatting labels and hover', () => {
    const fixture = observedZeroFixture()
    const before = structuredClone(fixture)
    const figure = convertManagedChart(chart({ orientation: 'h' }), fixture, V2)

    // The input result is never mutated.
    expect(fixture).toEqual(before)

    const [first, second] = tracesOf(figure)
    // Bar lengths are the scaled analytical shares, not the rounded labels.
    expect(first.x).toEqual([(11 / 13) * 100, 0])
    expect(first.customdata).toEqual([
      'A · 10<br>Value 11<br>Share 85%',
      'B · 10<br>Value 0<br>Share 0%',
    ])
    expect(second.x).toEqual([(2 / 13) * 100, 0])

    // A genuine observed zero is a real 0 in the trace and a formatted zero in hover.
    expect(first.x?.[1]).toBe(0)
    expect(Object.is(first.x?.[1], -0)).toBe(false)
    expect(first.customdata?.[1]).toContain('Value 0')
    expect(first.customdata?.[1]).toContain('Share 0%')
  })

  it('independently rounds each segment of one group to whole percentage points', () => {
    const figure = convertManagedChart(chart({ orientation: 'h' }), observedZeroFixture(), V2)
    const [first, second] = tracesOf(figure)
    const texts = [first.text?.[0], second.text?.[0]]
    // 11/13 = 84.6% -> 85%, 2/13 = 15.4% -> 15%: each segment rounds on its own.
    expect(texts).toEqual(['85%', '15%'])
    const summed = (texts as string[]).reduce((sum, text) => sum + Number(text.replace('%', '')), 0)
    expect(Number.isInteger(summed)).toBe(true)
    // The analytical bar total is untouched by the display rounding: never redistributed.
    expect((first.x?.[0] ?? 0) + (second.x?.[0] ?? 0)).toBeCloseTo(100, 10)
    // A genuine observed zero stays a real zero label, never a blank or a missing state.
    expect(first.text?.[1]).toBe('0%')
    expect(second.text?.[1]).toBe('0%')
  })

  it('emits the same whole-number text at the screen and PDF typography profiles', () => {
    const fixture = observedZeroFixture()
    const screen = convertManagedV2Figure(chart(), fixture, V2, MANAGED_SCREEN_FIGURE_TYPE)
    const pdf = convertManagedV2Figure(chart(), fixture, V2, MANAGED_PDF_FIGURE_TYPE)

    const texts = (figure: typeof screen) => (figure.data as unknown as ReadonlyArray<{
      text?: ReadonlyArray<string>
      x?: ReadonlyArray<number | null>
      y?: ReadonlyArray<string>
    }>).map((trace) => ({ text: trace.text, x: trace.x, y: trace.y }))

    // Identical whole-number text and identical numeric arrays: only the font sizes move.
    expect(texts(pdf)).toEqual(texts(screen))
    for (const trace of texts(pdf)) for (const text of trace.text ?? []) expect(text).toMatch(/^\d+%$/)
    expect((pdf.data as unknown as ReadonlyArray<{ textfont?: { size?: number } }>)[0].textfont?.size)
      .toBe(MANAGED_PDF_FIGURE_TYPE.labelPx)
  })

  it('keeps the supplied API group order, including descending volume and aligned pairs', () => {
    const fixture = result({
      groups: [BRAND_A, BRAND_B],
      rows: [
        row({ group: BRAND_A.id, segment: '10' }, { value: KNOWN(11), share: KNOWN(11 / 13) }),
        row({ group: BRAND_A.id, segment: '20' }, { value: KNOWN(2), share: KNOWN(2 / 13) }),
        row({ group: BRAND_B.id, segment: '10' }, { value: KNOWN(0), share: KNOWN(0) }),
        row({ group: BRAND_B.id, segment: '20' }, { value: KNOWN(0), share: KNOWN(0) }),
      ],
      // Descending volume: A (13) then B (0), as the API returned it.
      segment_order: ['20', '10'],
    })
    const figure = convertManagedChart(chart({ orientation: 'h' }), fixture, V2)
    const traces = tracesOf(figure)
    // Group order follows the API: A then B for every segment trace.
    expect(traces.map((trace) => trace.y)).toEqual([[BRAND_A.id, BRAND_B.id], [BRAND_A.id, BRAND_B.id]])
    // Aligned pairs: both segments of one group sit on the same two row baselines.
    expect((figure.layout.yaxis as { categoryarray?: ReadonlyArray<string> }).categoryarray)
      .toEqual([BRAND_A.id, BRAND_B.id])
  })

  it('keeps an unavailable share a blank label with its typed reason in hover, never a zero', () => {
    const fixture = result({
      groups: [BRAND_A],
      rows: [
        row({ group: BRAND_A.id, segment: '10' }, { value: KNOWN(9), share: { value: null, reason: 'zero_denominator' } }),
        row({ group: BRAND_A.id, segment: '20' }, { value: KNOWN(4), share: KNOWN(1) }),
      ],
      segment_order: ['10', '20'],
    })
    const figure = convertManagedChart(chart(), fixture, V2)
    const trace = tracesOf(figure).find((candidate) => candidate.name === '10')
    if (!trace) throw new Error('the unavailable segment produced no trace')
    expect(trace.text).toEqual([''])
    expect(trace.customdata).toEqual(['A · 10<br>Value 9<br>Share zero denominator'])
    // A vertical stack keeps its categories on x; the gap is a blank label and no zero width.
    expect(trace.text).toEqual([''])
  })
})

describe('chart-level cutoff label (task 465)', () => {
  it('formats the inclusive cutoff with the exact Cyrillic copy and ASCII spaces', () => {
    const label = formatYearCutoff(2026, '2026-11-30')
    expect(label).toBe('2026 (по 30.11)')
    // Pin the code points: U+043F U+043E Cyrillic "по", ASCII spaces/parentheses/dot.
    expect(Array.from(label ?? '').map((char) => char.charCodeAt(0))).toEqual([
      0x32, 0x30, 0x32, 0x36, 0x20, 0x28, 0x043f, 0x043e, 0x20, 0x33, 0x30, 0x2e, 0x31, 0x31, 0x29,
    ])
  })

  it('shows a complete year as plain YYYY and zero-pads day and month', () => {
    expect(formatYearCutoff(2026, '2026-12-31')).toBe('2026')
    expect(formatYearCutoff(2026, '2026-01-05')).toBe('2026 (по 05.01)')
    expect(formatYearCutoff(2025, '2025-09-09')).toBe('2025 (по 09.09)')
  })

  it('never invents a date from missing, malformed or mismatched coverage', () => {
    expect(formatYearCutoff(2026, null)).toBeNull()
    expect(formatYearCutoff(2026, '')).toBeNull()
    expect(formatYearCutoff(2026, '2026-1-5')).toBeNull()
    expect(formatYearCutoff(2026, 'not-a-date')).toBeNull()
    expect(formatYearCutoff(2026, '2025-12-31')).toBeNull()
  })

  it('reads the chart-level observed range only under its computed state', () => {
    expect(chartCutoffLabel(
      { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-11-30' },
      2026,
    )).toBe('2026 (по 30.11)')
    expect(chartCutoffLabel(
      { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-12-31' },
      2026,
    )).toBe('2026')
    // UNCOMPUTED is never read as a range, even defensively if it carried a date.
    expect(chartCutoffLabel(
      { coverage: 'uncomputed', observed_start: null, observed_end: '2026-11-30' },
      2026,
    )).toBeNull()
    expect(chartCutoffLabel(
      { coverage: 'observed_only', observed_start: null, observed_end: null },
      2026,
    )).toBeNull()
    expect(chartCutoffLabel(undefined, 2026)).toBeNull()
    expect(chartCutoffLabel(
      { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-11-30' },
      null,
    )).toBeNull()
  })

  it('does not infer a cutoff from the client clock', () => {
    vi.useFakeTimers()
    try {
      vi.setSystemTime(new Date('2031-04-05T23:59:59Z'))
      expect(formatYearCutoff(2026, '2026-11-30')).toBe('2026 (по 30.11)')
      expect(chartCutoffLabel(
        { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-11-30' },
        2026,
      )).toBe('2026 (по 30.11)')
    } finally {
      vi.useRealTimers()
    }
  })
})
