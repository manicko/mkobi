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

export function formatPercent(fraction: number): string {
  return `${toPercent(fraction).toFixed(1)}%`
}

export function formatDurationAverage(seconds: number): string {
  return `Av ${seconds.toFixed(1)} s`
}

export function formatAbsoluteLabel(value: number): string {
  return String(Number(value.toPrecision(6)))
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
