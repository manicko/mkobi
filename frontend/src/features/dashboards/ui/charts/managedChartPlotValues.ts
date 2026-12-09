import type { TypedValue } from '../../../../shared/types/managedDashboard.types'
import { DashboardQueryValueReason } from '../../../../shared/types/enums'

export const COMPARISON_LINE_COLOR = '#7f7f7f'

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

/**
 * Round one displayed amount to a whole number.
 *
 * Nearest integer, ties away from zero (`Math.round` rounds a half up, so the
 * magnitude is rounded and the sign restored), with a normalized zero so a
 * negative fraction never renders as `-0`. Plain decimal digits, never exponent
 * notation — `String` switches to exponent form past 1e20 — so an ordinary
 * large amount stays readable.
 */
export function wholeNumber(value: number): string {
  const rounded = Math.sign(value) * Math.round(Math.abs(value)) + 0
  if (rounded === 0) return '0'
  // Whole numbers are exact up to 1e20; past that the fractional part is already zero.
  return Math.abs(rounded) < 1e21 ? String(rounded) : BigInt(rounded).toString()
}

/** A decimal share fraction as whole percentage points, the fraction converted first. */
export function formatPercent(fraction: number): string {
  return `${wholeNumber(toPercent(fraction))}%`
}

export function formatDurationAverage(seconds: number): string {
  return `Av ${wholeNumber(seconds)} s`
}

export function formatAbsoluteLabel(value: number): string {
  return wholeNumber(value)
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
