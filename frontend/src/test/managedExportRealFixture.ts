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

/**
 * The RECORDED compiled geometry of the real headed eleven-family PDF document.
 *
 * Task 165 `repair_4d8ce734`. The content-width search must not be proved against a
 * callback invented to make it pass, so this records what the export seam actually
 * compiles for {@link realDenseCapture()}: the seam compiles every family at the
 * candidate WIDTH in a `content` viewport, takes the settled `layout.height`, pins the
 * figure at that height, and the plan consumes the pinned height.
 *
 * The recording is RAW COMPILER OUTPUT: the summed height and the real PDF page verdict
 * were measured at every 1 px width from 1600 down to 1240 with the real compiler and
 * `planManagedPdfPages`. `managedExportRenderPlan.test.ts` re-measures both and fails if
 * {@link recordedTotal} or {@link recordedFloor} stops reproducing the raw series, so
 * the recording can never be tuned to make the planner suite pass.
 *
 * The measured series (width: total px) is:
 *
 *   1600-1565: 9173   1564: 9322   1563-1553: 9173   1552: 9322   ...
 *   1419-1409: 9173   1408: 9322   1407-1385: 9173   1384: 9322   1383-1373: 9173
 *   1372: 9322   1371-1363: 9173   1362-1361: 9322   1360: 9561   1359-1349: 9322
 *   1348: 9561   1347-1337: 9322   1336: 9561   1335-1325: 9322   1324: 9561
 *   1323-1313: 9322   1312: 9561   1311-1301: 9322   1300: 9561   1299-1289: 9322
 *   1288: 9561   1287-1277: 9322   1276: 9561   1275-1265: 9322   1264: 9561
 *   1263-1254: 9322   1253: 12322   1252: 12561   1251-1242: 12322   1241-1240: 12561
 *
 * and `planManagedPdfPages` accepts every width from 1254 up, refusing
 * `chart_label_floor` from 1253 down.
 *
 * Two measured properties are what the search policy must survive, and both are real:
 *
 *   - narrowing does NOT monotonically reduce the decoded cost. G11's scatter
 *     label strip re-anchors against the frame edge on a 12 px cadence, so isolated
 *     strokes need one extra 999 px band: 1287 totals 9322 px (47,989,656 decoded,
 *     feasible) while the wider 1288 totals 9561 px (49,258,272 decoded, over the
 *     48,000,000 job cap), and 1300/1312/1324 are strokes again. A search that only
 *     halves widths skips the feasible geometry beside a stroke;
 *   - below 1254 px the five profile families wrap their thirty segment labels into
 *     a second band and the document misses the PDF 9 pt floor.
 */
/** Every measured width, widest search start to the hopeless band. */
export const RECORDED_WIDTH_SET = Object.freeze({ from: 1600, to: 1240 })

/**
 * The measured single-width wrap strokes of {@link recordedTotal}, top to bottom.
 *
 * Above 1362 px G11's wide strip needs one extra band on these strokes only
 * (9173 -> 9322 px); below 1363 the same phenomenon needs 999 px, which takes the
 * document to 9561 px on the strokes `RECORDED_LOW_WRAP_STEPS`.
 */
const RECORDED_HIGH_WRAP_STEPS: readonly number[] = [
  1564, 1552, 1540, 1528, 1516, 1504, 1492, 1480, 1468, 1456, 1444, 1432, 1420, 1408, 1384, 1372,
]

const RECORDED_LOW_WRAP_STEPS: readonly number[] = [1360, 1348, 1336, 1324, 1312, 1300, 1288, 1276, 1264]

/** The measured widths from which G11's strip leaves its wide 611 px band. */
const COMPACT_G11_BELOW = 1363

/**
 * The measured widths whose profile legend is wrapped into a second band, and the
 * strokes inside it where G11 adds the last extra band (12322 -> 12561 px).
 */
const RECORDED_WRAPPED_BAND = Object.freeze({
  highest: 1253,
  strokes: [1252, 1241, 1240] as readonly number[],
})

/**
 * The summed content height of the eleven families at one measured width.
 *
 * Three base bands, each a different G11 label strip: 9173 px while G11 keeps its
 * wide 611 px strip, 9322 px once the strip re-anchors to 760 px, and 9561 px on
 * the strokes where it needs 999 px. At 1253 px and below the five profile families
 * wrap their thirty segment labels to 1630 px and the document joins the 12322 px
 * band (`RECORDED_WRAPPED_BAND` for its own strokes). The 1 px strokes are recorded
 * explicitly, never modelled.
 */
export function recordedTotal(width: number): number {
  if (width <= RECORDED_WRAPPED_BAND.highest) {
    return RECORDED_WRAPPED_BAND.strokes.includes(width) ? 12561 : 12322
  }
  if (width >= COMPACT_G11_BELOW) return RECORDED_HIGH_WRAP_STEPS.includes(width) ? 9322 : 9173
  return RECORDED_LOW_WRAP_STEPS.includes(width) ? 9561 : 9322
}

/** The decoded pixel charge of the document at one measured width. */
export function recordedDecoded(width: number): number {
  return width * recordedTotal(width) * 4
}

/**
 * Whether the real page planner places the whole document at a measured width.
 *
 * Measured: the profile legend wrap at 1253 px takes G05 below the 9 pt floor and
 * the planner refuses `chart_label_floor` for every width below 1254.
 */
export function recordedFloor(width: number): boolean {
  return width > 1253
}
