/**
 * The real, heading-equipped eleven-family dashboard as the export command sees it.
 *
 * Task 160 c7097885: the previous dense fixture set `heading: null`, so a
 * nine-page "success" was never the production document. This module rebuilds the
 * real captured dashboard — eight declared sections including the two production
 * headings, eleven chart positions in their real order with the real captions and
 * segment membership — so an integration test can hand it to the PUBLIC command.
 *
 * The headings and family membership are taken verbatim from the review evidence
 * (`.ai/tmp/codex-review-c7097885-20261124/section-heading-fit.json`). Result
 * shapes follow the shared `managedExportFixture` helpers; only the population
 * (thirty ordinary brands), the layout and the scopes are lifted from the capture.
 */
import { brandGroupId } from '../shared/types/managedDashboard.types'
import type { ChartResult, GroupIdentity } from '../shared/types/managedDashboard.types'
import { DashboardQueryAnnotationKind } from '../shared/types/enums'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
} from '../shared/types/api.types'
import type { ManagedExportCaptureInput } from '../features/dashboards/model/managedDashboardExportSnapshot'
import { captureInput, chart, chartResult } from './managedExportFixture'

export interface RealSection {
  readonly id: string
  readonly heading: string | null
  readonly chartIds: readonly string[]
}

/** The declared sections of the real dashboard, headings verbatim. */
export const REAL_SECTIONS: readonly RealSection[] = [
  { id: 'overview', heading: '01 · Рынок и динамика', chartIds: ['annual-brand-volume', 'annual-brand-share'] },
  { id: 'annual-comparison', heading: null, chartIds: ['brand-year-comparison'] },
  { id: 'weekly-comparison', heading: null, chartIds: ['weekly-brand-comparison'] },
  { id: 'duration-and-ad-type', heading: '02 · Структура размещения', chartIds: ['duration-mix', 'ad-type-mix'] },
  { id: 'distribution-and-prime', heading: null, chartIds: ['distribution-mix', 'prime-mix'] },
  { id: 'position', heading: null, chartIds: ['position-mix'] },
  { id: 'channel', heading: null, chartIds: ['channel-mix'] },
  { id: 'weekly-weight', heading: null, chartIds: ['weekly-weight-scatter'] },
]

/** Every declared family, in the real layout's order. */
export const REAL_CHART_IDS: readonly string[] = REAL_SECTIONS.flatMap((section) => section.chartIds)

const MARKET_IDS = ['annual-brand-volume', 'annual-brand-share', 'brand-year-comparison', 'weekly-brand-comparison'] as const
const STRUCTURE_IDS = ['duration-mix', 'ad-type-mix', 'distribution-mix', 'prime-mix', 'position-mix', 'channel-mix', 'weekly-weight-scatter'] as const

/** The real chart definitions, with the production captions and family shapes. */
const REAL_CHARTS: readonly PackageChartDefinition[] = [
  chart({ id: 'annual-brand-volume', code: 'G01', title: 'Динамика объемов', kind: 'stacked_bar', period: 'calendar_year', denominator: 'none', show_totals: true }),
  chart({ id: 'annual-brand-share', code: 'G02', title: 'Динамика доли', kind: 'share_bar', period: 'calendar_year', denominator: 'eligible_year', segment_labels: 'percent' }),
  chart({ id: 'brand-year-comparison', code: 'G03', title: 'YTD объемы', kind: 'grouped_bar', period: 'comparable_ytd', denominator: 'none' }),
  chart({ id: 'weekly-brand-comparison', code: 'G04', title: 'Недельная динамика', kind: 'bar_line', period: 'iso_week_previous_year', denominator: 'none', show_totals: true }),
  chart({ id: 'duration-mix', code: 'G05', title: 'Хронометражи', kind: 'stacked_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent', show_duration_average: true }),
  chart({ id: 'ad-type-mix', code: 'G06', title: 'Тип ролика', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent' }),
  chart({ id: 'distribution-mix', code: 'G07', title: 'Распространение', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'distribution', segment_labels: 'percent' }),
  chart({ id: 'prime-mix', code: 'G08', title: 'Прайм-тайм', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'prime_status', segment_labels: 'percent' }),
  chart({ id: 'position-mix', code: 'G09', title: 'Позиция в рекламном блоке', kind: 'share_bar', orientation: 'h', period: 'profile_year', denominator: 'display_group', segment_field: 'position', segment_labels: 'percent' }),
  chart({ id: 'channel-mix', code: 'G10', title: 'Распределение по телеканалам', kind: 'share_bar', period: 'profile_year', denominator: 'display_group', segment_field: 'channel', segment_labels: 'percent' }),
  chart({ id: 'weekly-weight-scatter', code: 'G11', title: 'Недельные веса YTD vs YA', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' }),
]

const DURATION_SEGMENTS = ['10', '20', '30'] as const
const SHARE_SEGMENTS = ['Segment A', 'Segment B', 'Segment C'] as const
const STRUCTURE_YEAR = 2026

function denseBrands(): GroupIdentity[] {
  return Array.from({ length: 30 }, (_, index): GroupIdentity => ({
    kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
  }))
}

function known(value: number): { value: number; reason: null } {
  return { value, reason: null }
}

/**
 * The real capture, complete enough for the export command's own identity checks,
 * resource admission and page plan.
 *
 * Each accepted scoped response keeps the template's echoed entity scope and only
 * replaces its charts, so the capture's own scope echo (`audienceMatches`) still
 * holds. Chart membership follows the declared layout: the annual and weekly
 * comparison families the market scope, every profile family the structure scope.
 */
export function realDenseCapture(): ManagedExportCaptureInput {
  const template = captureInput()
  const marketResponse = template.marketResponse
  const structureResponse = template.structureResponse
  if (!marketResponse || !structureResponse) throw new Error('the shared fixture carries both scoped responses')
  const market = template.market
  const structure = template.structure
  if (!market) throw new Error('the shared fixture carries its market request')
  if (!structure) throw new Error('the shared fixture carries its structure request')

  const brands = denseBrands()
  const annualYears = [2024, 2025, 2026]
  const annualRows = brands.flatMap((group) => annualYears.map((year) => ({
    key: { year, group: group.id },
    values: { value: known(100 + year - 2024), share: known(0.5) },
  })))
  // The YTD comparison window carries the current and the prior year.
  const ytdRows = annualRows.filter((entry) => Number(entry.key.year) >= 2025)
  const annualShareRows = brands.map((group) => ({
    key: { year: 2026, group: group.id },
    values: { value: known(100), share: known(1 / brands.length) },
  }))
  const weeklyRows = brands.slice(0, 2).flatMap((group) => [1, 2, 3, 4].map((isoWeek) => ({
    key: { iso_year: 2026, iso_week: isoWeek, group: group.id },
    values: { value: known(50) },
  })))
  const scatterPoints = brands.map((group, index) => ({
    group, observed_weeks: 1 + (index % 14), total_rating: 100 + index * 30, aww: 10 + ((index * 7) % 90),
  }))
  // The accepted weekly scope: its weeks and dates are the response's own evidence.
  const weeklyScope = chartResult('weekly-brand-comparison').scope
  const profileScope = {
    audience: structureResponse.charts[0]?.scope.audience ?? 'Adults 18+',
    category: null, advertisers: [], date_start: null, date_end: null,
    profile_year: STRUCTURE_YEAR, iso_year: null, iso_week_start: null, iso_week_end: null,
    current_partial_week: false, active_week_threshold: null, weekly_periods: [],
    prior_date_start: null, prior_date_end: null, prior_reason: null,
  }
  const segmentRows = (segments: readonly string[]) => brands.flatMap((group) => segments.map((segment) => ({
    key: { group: group.id, segment, year: STRUCTURE_YEAR },
    values: { value: known(1), share: known(1 / segments.length) },
  })))
  // G05 plots the duration itself, so its absolute value is the segment's seconds.
  const durationRows = brands.flatMap((group) => DURATION_SEGMENTS.map((segment) => ({
    key: { group: group.id, segment, year: STRUCTURE_YEAR },
    values: { value: known(Number(segment)), share: known(1 / DURATION_SEGMENTS.length) },
  })))
  // G10 keys its segments by channel, so the channel share bar keeps one per group.
  const channelRows = brands.map((group) => ({
    key: { group: group.id, segment: group.id, year: STRUCTURE_YEAR },
    values: { value: known(1), share: known(1 / brands.length) },
  }))
  const resultFor = (id: string): ChartResult => {
    const base = chartResult(id)
    switch (id) {
      case 'annual-brand-volume':
        return {
          ...base, groups: brands, rows: annualRows,
          annotations: annualYears.map((year) => ({
            key: `stack:year:${year}`, kind: DashboardQueryAnnotationKind.STACK_TOTAL,
            dimensions: { year }, value: known(100),
          })),
        }
      case 'annual-brand-share':
        return { ...base, groups: brands, rows: annualShareRows }
      case 'brand-year-comparison':
        return { ...base, groups: brands, rows: ytdRows, comparable_ytd: { cutoff: '2026-01-31', windows: [] } }
      case 'weekly-brand-comparison':
        return { ...base, scope: weeklyScope, groups: brands.slice(0, 2), rows: weeklyRows }
      case 'weekly-weight-scatter':
        return {
          ...base,
          scope: profileScope,
          groups: brands,
          profile_scatter: { year: STRUCTURE_YEAR, x_center: known(7.5), y_center: known(100), points: scatterPoints },
        }
      case 'channel-mix':
        return { ...base, scope: profileScope, groups: brands, rows: channelRows, segment_order: brands.map((group) => group.id) }
      case 'duration-mix':
        return {
          ...base,
          scope: profileScope,
          groups: brands,
          rows: durationRows,
          segment_order: [...DURATION_SEGMENTS],
          annotations: brands.map((group) => ({
            key: group.id, kind: DashboardQueryAnnotationKind.DURATION_AVERAGE,
            dimensions: { group: group.id }, value: known(20),
          })),
        }
      default:
        return { ...base, scope: profileScope, groups: brands, rows: segmentRows(SHARE_SEGMENTS), segment_order: [...SHARE_SEGMENTS] }
    }
  }

  const definition: DashboardPackageDefinition = {
    ...template.binding.snapshot,
    charts: [...REAL_CHARTS],
    layout: {
      top_filter_ids: [],
      sections: REAL_SECTIONS.map((section) => ({
        id: section.id, chart_ids: [...section.chartIds], filter_ids: [], heading: section.heading,
      })),
      stack_on_narrow_screens: true,
    },
  }
  const binding: DashboardPackageBinding = { ...template.binding, snapshot: definition }
  return {
    ...template,
    binding,
    market: { ...market, chart_ids: [...MARKET_IDS] },
    structure: { ...structure, chart_ids: [...STRUCTURE_IDS] },
    // The responses differ from the accepted pair only in the charts the real
    // layout asks for; their echoed entity scopes are the accepted ones.
    marketResponse: { ...marketResponse, charts: MARKET_IDS.map((id) => resultFor(id)) },
    structureResponse: { ...structureResponse, charts: STRUCTURE_IDS.map((id) => resultFor(id)) },
  }
}
