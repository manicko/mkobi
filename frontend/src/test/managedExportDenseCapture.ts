/**
 * A deterministic, programmatic 209-brand dense managed dashboard.
 *
 * The regression for task 250 needs a capture dense enough that nine of the
 * eleven families cannot clear the page planner's 9 pt ceiling. Committing the
 * 1.33 MB serialized capture was rejected as unreviewable: this module builds
 * the same *shape* — 209 distinct brands in the chart's presented order, 233
 * weekly observations across 12 ISO weeks, a repeated brand, and long brand
 * names so legend wrapping is realistic — from the existing `managedExportFixture`
 * helpers and the real eleven-family layout in `managedExportRealFixture`.
 *
 * Every value is a pure function of its index, so the fixture is byte-identical
 * across runs and the derived population per family is stable. The population is
 * deliberately not the measured CSV population: the tests assert the *property*
 * (largest readable population, no fabricated groups), never a copied N.
 */
import { brandGroupId } from '../shared/types/managedDashboard.types'
import type { ChartResult, GroupIdentity, TypedRow } from '../shared/types/managedDashboard.types'
import { DashboardQueryAnnotationKind } from '../shared/types/enums'
import type { ManagedExportCaptureInput } from '../features/dashboards/model/managedDashboardExportSnapshot'
import { realDenseCapture } from './managedExportRealFixture'

/** The dense population, matching the controlled upload's brand count. */
export const DENSE_BRAND_COUNT = 209
/** The controlled upload's aggregated weekly observation count. */
export const DENSE_WEEKLY_ROWS = 233
/** The controlled upload's research-date count. */
export const DENSE_DATE_COUNT = 12

const ANNUAL_YEARS = [2024, 2025, 2026] as const
const DURATION_SEGMENTS = ['10', '20', '30'] as const
const SHARE_SEGMENTS = ['Segment A', 'Segment B', 'Segment C'] as const

const NAME_STEMS = [
  'Северная звезда',
  'Глобальная медиа группа',
  'Объединённые бренды',
  'Национальная сеть',
  'Первый региональный канал',
  'Стратегические коммуникации',
] as const

/** A long, deterministic, distinct brand name; long enough to wrap in a legend. */
export function denseBrandName(index: number): string {
  const stem = NAME_STEMS[index % NAME_STEMS.length]
  const letter = String.fromCharCode(0x410 + (index % 32))
  return `${stem} «${letter}${letter.toLowerCase()}» ${index + 1}`
}

function denseBrands(): GroupIdentity[] {
  return Array.from({ length: DENSE_BRAND_COUNT }, (_, index): GroupIdentity => ({
    kind: 'brand',
    id: brandGroupId(denseBrandName(index)),
    value: String(index),
    label: denseBrandName(index),
  }))
}

function known(value: number): { value: number; reason: null } {
  return { value, reason: null }
}

/** One deterministic weekly observation per (brand, week) pair, totalling 233. */
export function denseWeeklyObservations(): { brandIndex: number; week: number }[] {
  const observations: { brandIndex: number; week: number }[] = []
  // The repeated brand spans ten weeks; three brands span three; nine span two;
  // the rest are observed once. 10 + 3×3 + 9×2 + 196 = 233 across 12 weeks.
  for (let week = 0; week < 10; week += 1) observations.push({ brandIndex: 0, week })
  for (const brandIndex of [1, 2, 3]) for (const week of [10, 11, 0]) observations.push({ brandIndex, week })
  for (let brandIndex = 4; brandIndex <= 12; brandIndex += 1) {
    for (const week of [10, 11]) observations.push({ brandIndex, week })
  }
  for (let brandIndex = 13; brandIndex < DENSE_BRAND_COUNT; brandIndex += 1) {
    observations.push({ brandIndex, week: 0 })
  }
  return observations
}

function annualRows(brands: readonly GroupIdentity[]): TypedRow[] {
  return brands.flatMap((group, index) => ANNUAL_YEARS.map((year) => ({
    key: { year, group: group.id },
    values: {
      value: known(100 + (year - 2024) * 10 + (index % 37)),
      share: known(1 / brands.length),
    },
  })))
}

/** Every non-scatter family's dense rows, keyed by the chart id it belongs to. */
function rowsFor(
  chartId: string,
  brands: readonly GroupIdentity[],
  annual: readonly TypedRow[],
): { rows: TypedRow[]; annotations?: ChartResult['annotations'] } | null {
  switch (chartId) {
    case 'annual-brand-volume':
      return {
        rows: [...annual],
        annotations: ANNUAL_YEARS.map((year) => ({
          key: `stack:year:${year}`,
          kind: DashboardQueryAnnotationKind.STACK_TOTAL,
          dimensions: { year },
          value: known(brands.length * (100 + (year - 2024) * 10)),
        })),
      }
    case 'annual-brand-share':
      return {
        rows: brands.map((group) => ({
          key: { year: ANNUAL_YEARS[ANNUAL_YEARS.length - 1], group: group.id },
          values: { value: known(100), share: known(1 / brands.length) },
        })),
      }
    case 'brand-year-comparison':
      return { rows: annual.filter((row) => Number(row.key.year) >= 2025) }
    case 'weekly-brand-comparison':
      return {
        rows: denseWeeklyObservations().map(({ brandIndex, week }) => ({
          key: { iso_year: 2026, iso_week: week + 1, group: brands[brandIndex].id },
          values: { value: known(40 + ((brandIndex * 7 + week * 11) % 60) + 1) },
        })),
      }
    case 'duration-mix':
      return {
        rows: brands.flatMap((group) => DURATION_SEGMENTS.map((segment) => ({
          key: { group: group.id, segment, year: ANNUAL_YEARS[ANNUAL_YEARS.length - 1] },
          values: { value: known(Number(segment)), share: known(1 / DURATION_SEGMENTS.length) },
        }))),
        annotations: brands.map((group) => ({
          key: group.id, kind: DashboardQueryAnnotationKind.DURATION_AVERAGE,
          dimensions: { group: group.id }, value: known(20),
        })),
      }
    case 'channel-mix':
      return {
        rows: brands.map((group) => ({
          key: { group: group.id, segment: group.id, year: ANNUAL_YEARS[ANNUAL_YEARS.length - 1] },
          values: { value: known(1), share: known(1 / brands.length) },
        })),
      }
    default:
      return {
        rows: brands.flatMap((group, index) => SHARE_SEGMENTS.map((segment, segmentIndex) => ({
          key: { group: group.id, segment, year: ANNUAL_YEARS[ANNUAL_YEARS.length - 1] },
          values: { value: known(1 + ((index + segmentIndex) % 5)), share: known(1 / SHARE_SEGMENTS.length) },
        }))),
      }
  }
}

function denseResult(
  template: ChartResult,
  brands: readonly GroupIdentity[],
  annual: readonly TypedRow[],
): ChartResult {
  if (template.chart_id === 'weekly-weight-scatter') {
    return {
      ...template,
      groups: [...brands],
      profile_scatter: {
        year: ANNUAL_YEARS[ANNUAL_YEARS.length - 1],
        x_center: known(7.5),
        y_center: known(100),
        points: brands.map((group, index) => ({
          group,
          observed_weeks: 1 + (index % 14),
          total_rating: 100 + index * 13,
          aww: 10 + ((index * 7) % 90),
        })),
      },
    }
  }
  const dense = rowsFor(template.chart_id, brands, annual)
  if (dense === null) return { ...template, groups: [...brands] }
  const segmentOrder = template.chart_id === 'channel-mix'
    ? brands.map((group) => group.id)
    : template.chart_id === 'duration-mix'
      ? [...DURATION_SEGMENTS]
      : template.chart_id === 'annual-brand-volume' || template.chart_id === 'annual-brand-share'
        || template.chart_id === 'brand-year-comparison' || template.chart_id === 'weekly-brand-comparison'
        ? undefined
        : [...SHARE_SEGMENTS]
  return {
    ...template,
    groups: [...brands],
    rows: dense.rows,
    ...(dense.annotations === undefined ? {} : { annotations: dense.annotations }),
    ...(segmentOrder === undefined ? {} : { segment_order: segmentOrder }),
  }
}

/**
 * Build the dense capture deterministically over the real eleven-family layout.
 *
 * The scopes, chart definitions, sections, headings and identity are the real
 * fixture's; only the population, its rows, annotations and scatter points are
 * rebuilt at 209 brands.
 */
export function denseManagedCapture(): ManagedExportCaptureInput {
  const base = realDenseCapture()
  const { marketResponse, structureResponse } = base
  if (!marketResponse || !structureResponse) throw new Error('the real fixture carries both scoped responses')

  const brands = denseBrands()
  const annual = annualRows(brands)
  const rebuild = (charts: ChartResult[]): ChartResult[] =>
    charts.map((template) => denseResult(template, brands, annual))

  return {
    ...base,
    marketResponse: { ...marketResponse, charts: rebuild(marketResponse.charts) },
    structureResponse: { ...structureResponse, charts: rebuild(structureResponse.charts) },
  }
}

