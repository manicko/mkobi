/**
 * Pure client-side structure-year projection over one all-years response.
 *
 * A V2 structure read returns every available structure year in one response:
 * repeated ordinary `ChartResult`s, each distinguished by `scope.profile_year`,
 * plus the sorted `profile_years` list. The host keeps that raw accepted response
 * for retention, generation/context/options/coverage and query identity, and
 * projects the presented year through these pure functions. Every projection
 * keeps the selected `ChartResult` objects by identity and memoizes the wrapper
 * per `(response, presented year)` so year commits and unrelated renders do not
 * churn card or export-capture identities.
 */

import type {
  ChartResult,
  DashboardPackageQueryResponse,
} from '../../../shared/types/managedDashboard.types'

const NO_YEARS: readonly number[] = Object.freeze([])

const projections = new WeakMap<
  DashboardPackageQueryResponse,
  Map<number | null, DashboardPackageQueryResponse>
>()

/** The sorted available structure years an accepted response publishes. */
export function availableStructureYears(
  response: DashboardPackageQueryResponse | null | undefined,
): readonly number[] {
  const years = response?.profile_years
  return Array.isArray(years) ? years : NO_YEARS
}

/**
 * Resolve the presented structure year for an applied year and availability.
 *
 * An explicit civil year that exists in the available list wins. An unset year
 * or an unavailable explicit year resolves to the latest available year, and no
 * available years resolve to `null`.
 */
export function resolveActiveStructureYear(
  appliedYear: number | null | undefined,
  availableYears: readonly number[],
): number | null {
  if (availableYears.length === 0) return null
  if (
    typeof appliedYear === 'number' &&
    Number.isInteger(appliedYear) &&
    availableYears.includes(appliedYear)
  ) {
    return appliedYear
  }
  return availableYears.reduce((latest, year) => (year > latest ? year : latest))
}

/**
 * Shallow projection of one accepted all-years response onto one presented year.
 *
 * The selected `ChartResult` objects are the same references the raw response
 * carries (`scope.profile_year === year`; `null` selects the unbounded empty
 * year entries). Response totals and the output-limit flag are recomputed from
 * the selected entries; generation, context, options, coverage, entity scope
 * and `profile_years` stay the accepted response's values. The wrapper is
 * memoized on `(response, year)` so repeated calls keep the same identity.
 */
export function structureResponseForYear(
  response: DashboardPackageQueryResponse,
  year: number | null,
): DashboardPackageQueryResponse {
  let byYear = projections.get(response)
  if (byYear === undefined) {
    byYear = new Map()
    projections.set(response, byYear)
  }
  const cached = byYear.get(year)
  if (cached !== undefined) return cached
  const charts: ChartResult[] = response.charts.filter((chart) =>
    year === null
      ? chart.scope.profile_year === null
      : chart.scope.profile_year === year,
  )
  const projected: DashboardPackageQueryResponse = {
    ...response,
    charts,
    total_returned_rows: charts.reduce((total, chart) => total + chart.returned_row_count, 0),
    output_limit_reached: charts.some((chart) => chart.status === 'output_limit'),
  }
  byYear.set(year, projected)
  return projected
}
