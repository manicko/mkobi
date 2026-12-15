import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type {
  ChartObservedRange,
  ChartResult,
  TypedValue,
} from '../../../../shared/types/managedDashboard.types'
import {
  DashboardQueryCoverage,
  DashboardQueryValueReason,
} from '../../../../shared/types/enums'

/** The shared high-contrast stroke for the prior-year weekly comparison line. */
export const COMPARISON_LINE_COLOR = '#000000'

export const UNAVAILABLE_REASON_TEXT: Record<DashboardQueryValueReason, string> = {
  [DashboardQueryValueReason.NO_DATA]: 'no data observed',
  [DashboardQueryValueReason.NO_CURRENT_DATA]: 'no current-period data',
  [DashboardQueryValueReason.NO_PRIOR_DATA]: 'no prior-period data',
  [DashboardQueryValueReason.ZERO_DENOMINATOR]: 'zero denominator',
  [DashboardQueryValueReason.NO_QUALIFYING_WEEKS]: 'no qualifying weeks',
  [DashboardQueryValueReason.NO_DEFINED_AWW]: 'no defined average weekly weight',
  [DashboardQueryValueReason.MISSING_ISO_WEEK]: 'missing ISO week',
  [DashboardQueryValueReason.OUTPUT_LIMIT]: 'output limit reached',
}

export function numericValue(value: TypedValue | undefined): number | null {
  if (!value || value.value === null || !Number.isFinite(value.value)) return null
  return value.value
}

export function toPercent(fraction: number): number {
  return fraction * 100
}

/** The chart-measure digit-group separator: U+202F NARROW NO-BREAK SPACE. */
export const DIGIT_GROUP_SEPARATOR = '\u202F'

const DIGIT_GROUPING = /\B(?=(\d{3})+(?!\d))/g

function groupDigits(digits: string): string {
  return digits.replace(DIGIT_GROUPING, DIGIT_GROUP_SEPARATOR)
}

/**
 * Round one displayed amount to a grouped whole number.
 *
 * Nearest integer, ties away from zero (`Math.round` rounds a half up, so the
 * magnitude is rounded and the sign restored), with a normalized zero so a
 * negative fraction never renders as `-0`. Plain decimal digits, never exponent
 * notation — `String` switches to exponent form past 1e20 — so an ordinary
 * large amount stays readable. Integer digits are grouped with U+202F after
 * the sign so the value is consistent across locale and never wraps.
 */
export function wholeNumber(value: number): string {
  const rounded = Math.sign(value) * Math.round(Math.abs(value)) + 0
  if (rounded === 0) return '0'
  // Whole numbers are exact up to 1e20; past that the fractional part is already zero.
  const digits = Math.abs(rounded) < 1e21 ? String(rounded) : BigInt(rounded).toString()
  const sign = digits.startsWith('-') ? '-' : ''
  const magnitude = sign ? digits.slice(1) : digits
  return `${sign}${groupDigits(magnitude)}`
}

/** Whole percentage points with the shared unit suffix. */
export function formatPercentPoints(points: number): string {
  return `${wholeNumber(points)}%`
}

/** A decimal share fraction as whole percentage points, the fraction converted first. */
export function formatPercent(fraction: number): string {
  return formatPercentPoints(toPercent(fraction))
}

export function formatDurationAverage(seconds: number): string {
  return `Av ${wholeNumber(seconds)} s`
}

export function formatAbsoluteLabel(value: number): string {
  return wholeNumber(value)
}

/** Explicit numeric ticks carrying shared-formatted text, never locale-dependent. */
export interface NumericAxisTicks {
  readonly tickmode: 'array'
  readonly tickvals: number[]
  readonly ticktext: string[]
}

/**
 * A whole-number tick step for a span, so every formatter label is distinct.
 *
 * The step is never below one because displayed chart measures are whole
 * numbers; the 2.5 factor is only usable once it multiplies a magnitude of at
 * least ten and therefore remains an integer.
 */
function wholeTickStep(span: number, targetCount: number): number {
  const raw = span / Math.max(1, targetCount)
  if (!Number.isFinite(raw) || raw <= 1) return 1
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const normalized = raw / magnitude
  const factors = magnitude >= 10 ? [1, 2, 2.5, 5, 10] : [1, 2, 5, 10]
  const factor = factors.find((candidate) => normalized <= candidate) ?? 10
  return Math.max(1, Math.round(magnitude * factor))
}

/**
 * Explicit ticks inside a numeric range, formatted by the shared display policy.
 *
 * Plotly's own tick formatters either abbreviate (`~s`) or use a locale
 * separator; generating the values and their text here keeps every visible
 * numeric axis on one unit-aware, locale-free format. Ticks stay within the
 * supplied range so a fixed-range axis clips none and an autoranged axis only
 * shows what its own padding includes.
 */
export function numericAxisTicks(
  minimum: number,
  maximum: number,
  format: (value: number) => string,
  targetCount = 5,
): NumericAxisTicks {
  const low = Math.min(minimum, maximum)
  const high = Math.max(minimum, maximum)
  if (!Number.isFinite(low) || !Number.isFinite(high)) {
    return { tickmode: 'array', tickvals: [], ticktext: [] }
  }
  if (low === high) {
    return { tickmode: 'array', tickvals: [low], ticktext: [format(low)] }
  }
  const step = wholeTickStep(high - low, targetCount)
  const first = Math.ceil(low / step - 1e-9) * step
  const last = Math.floor(high / step + 1e-9) * step
  const tickvals: number[] = []
  for (let value = first; value <= last + step * 1e-9 && tickvals.length < 100; value += step) {
    tickvals.push(Math.abs(value) < 1e-9 ? 0 : value)
  }
  if (tickvals.length === 0) {
    const middle = Math.min(high, Math.max(low, Math.round((low + high) / 2)))
    tickvals.push(middle)
  }
  return { tickmode: 'array', tickvals, ticktext: tickvals.map((value) => format(value)) }
}

/** Ticks for an absolute-measure axis over its plotted values. */
export function amountAxisTicks(
  values: readonly number[],
  includeZero = false,
): NumericAxisTicks | null {
  const finite = values.filter((value) => Number.isFinite(value))
  if (includeZero) finite.push(0)
  if (finite.length === 0) return null
  let minimum = finite[0]
  let maximum = finite[0]
  for (const value of finite) {
    minimum = Math.min(minimum, value)
    maximum = Math.max(maximum, value)
  }
  return numericAxisTicks(minimum, maximum, formatAbsoluteLabel)
}

/** The fixed 0-100% ticks for a percentage axis. */
export function percentAxisTicks(): NumericAxisTicks {
  return numericAxisTicks(0, 100, formatPercentPoints)
}

const YEAR_CUTOFF_SHAPE = /^(\d{4})-(\d{2})-(\d{2})$/

function daysInMonth(year: number, month: number): number {
  if (month === 2) {
    const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0
    return leap ? 29 : 28
  }
  return [4, 6, 9, 11].includes(month) ? 30 : 31
}

/**
 * The visible year label for one chart year from its inclusive observed end.
 *
 * The date is parsed from the accepted ``YYYY-MM-DD`` text without a ``Date``
 * and without consulting the client clock: the observed end must belong to the
 * displayed year. A complete civil year (December 31 of that year) stays the
 * plain ``YYYY``; an incomplete year shows ``YYYY (по DD.MM)`` with the exact
 * Cyrillic ``по`` and zero-padded day and month. Missing, malformed or
 * year-mismatched bounds yield ``null`` rather than a fabricated date.
 */
export function formatYearCutoff(
  year: number,
  observedEnd: string | null | undefined,
): string | null {
  if (observedEnd == null) return null
  const match = YEAR_CUTOFF_SHAPE.exec(observedEnd)
  if (!match) return null
  const [, yearText, monthText, dayText] = match
  const observedYear = Number(yearText)
  const month = Number(monthText)
  const day = Number(dayText)
  if (observedYear !== year) return null
  if (month < 1 || month > 12) return null
  if (day < 1 || day > daysInMonth(observedYear, month)) return null
  if (month === 12 && day === 31) return String(year)
  return `${year} (\u043F\u043E ${dayText}.${monthText})`
}

/**
 * The cutoff label for a chart's latest displayed year.
 *
 * Only an explicitly computed ``observed_range`` can produce a label; an
 * absent (legacy) or ``UNCOMPUTED`` range never yields a date.
 */
export function chartCutoffLabel(
  observedRange: ChartObservedRange | null | undefined,
  latestYear: number | null | undefined,
): string | null {
  if (latestYear == null || !Number.isFinite(latestYear)) return null
  if (!observedRange || observedRange.coverage !== DashboardQueryCoverage.OBSERVED_ONLY) {
    return null
  }
  return formatYearCutoff(latestYear, observedRange.observed_end)
}

/** The latest displayed year in a chart result, or ``null`` when none is shown. */
export function latestShownYear(
  chart: PackageChartDefinition,
  result: ChartResult,
): number | null {
  const years: number[] = []
  const add = (value: unknown): void => {
    if (value == null || value === '') return
    const numeric = typeof value === 'number' ? value : Number(value)
    if (Number.isFinite(numeric)) years.push(numeric)
  }
  if (chart.period === 'profile_year') {
    add(result.scope.profile_year)
    add(result.profile_scatter?.year)
  } else if (chart.period === 'iso_week_previous_year') {
    add(result.scope.iso_year)
  } else {
    add(result.scope.profile_year)
    add(result.scope.iso_year)
  }
  for (const row of result.rows) {
    add(row.key.year)
    add(row.key.iso_year)
  }
  for (const point of result.scatter_points) add(point.iso_year)
  for (const comparison of result.comparisons) add(comparison.key.iso_year)
  return years.length > 0 ? Math.max(...years) : null
}

const MILLISECONDS_PER_DAY = 86_400_000
const CIVIL_DATE_SHAPE = /^\d{4}-\d{2}-\d{2}$/

function padTwoDigits(value: number): string {
  return String(value).padStart(2, '0')
}

/**
 * The UTC Monday that starts one ISO week.
 *
 * ISO week 1 is the week containing January 4, so its Monday is January 4 moved
 * back to that week's Monday; every later week is seven days on. Every step runs
 * in UTC, so neither the host timezone nor daylight saving can move the day —
 * the local-getter civil helpers (`parseCivilDate`/`formatCivilDate`) must never
 * be used for an axis label.
 */
export function isoWeekStartUtc(isoYear: number, isoWeek: number): Date {
  const januaryFourth = Date.UTC(isoYear, 0, 4)
  // `getUTCDay` is Sunday 0, so map Sunday to ISO day 7 (Monday is 1).
  const isoDay = new Date(januaryFourth).getUTCDay() || 7
  const firstMonday = Date.UTC(isoYear, 0, 4 - (isoDay - 1))
  return new Date(firstMonday + (isoWeek - 1) * 7 * MILLISECONDS_PER_DAY)
}

/** A UTC instant's civil day as `DD/MM/YYYY`, the weekly axis label format. */
export function ddMmYyyyUtc(date: Date): string {
  return `${padTwoDigits(date.getUTCDate())}/${padTwoDigits(date.getUTCMonth() + 1)}/${date.getUTCFullYear()}`
}

/**
 * The `DD/MM/YYYY` text of a civil ISO date string (`YYYY-MM-DD`), or `null`
 * when the value is not a complete civil date.
 *
 * The weekly scope supplies each week's canonical Monday as text, so the day is
 * reassembled from its own digits — no `Date` is constructed and no timezone can
 * shift the label.
 */
export function civilDateToDdMmYyyy(civilDate: string): string | null {
  if (!CIVIL_DATE_SHAPE.test(civilDate)) return null
  const [year, month, day] = civilDate.split('-')
  return `${day}/${month}/${year}`
}

/** Escape a resource-supplied label before it reaches Plotly text or hover. */
export function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}
