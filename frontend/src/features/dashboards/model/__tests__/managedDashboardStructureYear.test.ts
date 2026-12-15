import { describe, expect, it } from 'vitest'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
} from '../../../../shared/types/managedDashboard.types'
import {
  availableStructureYears,
  resolveActiveStructureYear,
  structureResponseForYear,
} from '../managedDashboardStructureYear'

function chart(chartId: string, year: number | null, returned = 1): ChartResult {
  return {
    chart_id: chartId,
    status: 'complete',
    scope: {
      audience: 'A',
      category: null,
      advertisers: [],
      date_start: year === null ? null : `${year}-01-01`,
      date_end: year === null ? null : `${year}-12-31`,
      profile_year: year,
      iso_year: null,
      iso_week_start: null,
      iso_week_end: null,
      current_partial_week: false,
      active_week_threshold: null,
      weekly_periods: [],
      prior_date_start: null,
      prior_date_end: null,
      prior_reason: null,
    },
    groups: [],
    rows: [],
    comparisons: [],
    annotations: [],
    scatter_points: [],
    scatter_summaries: [],
    true_row_count: returned,
    returned_row_count: returned,
    unavailable_reason: null,
  }
}

function response(years: number[], charts: ChartResult[]): DashboardPackageQueryResponse {
  return {
    generation: {
      dashboard_id: 'dash',
      package_key: 'theiss',
      schema_version: 1,
      version: '1.0.0',
      definition_revision: 1,
      data_contract_fingerprint: 'dcf',
      fingerprint: 'fp',
      published_revision: 1,
      reset_epoch: 0,
    },
    context: {
      measures: {
        selected: 'rtg',
        selected_label: 'Rating',
        family: 'ordinary',
        standardized: false,
        catalog: [],
      },
      controls: [],
      business_timezone: 'Europe/Podgorica',
      reference_date: '2026-01-31',
    },
    charts,
    options: [],
    coverage: {
      coverage: 'observed_only',
      observed_start: null,
      observed_end: null,
      observed_date_count: 0,
      observed_gaps: false,
    },
    total_returned_rows: charts.reduce((sum, entry) => sum + entry.returned_row_count, 0),
    output_limit_reached: charts.some((entry) => entry.status === 'output_limit'),
    entity_scope: { dimension_mode: 'brand', category_ids: [], entity_ids: [] },
    profile_years: years,
  }
}

describe('managedDashboardStructureYear', () => {
  it('reads the accepted profile years and treats absence as no years', () => {
    const accepted = response([2025, 2026], [])
    expect(availableStructureYears(accepted)).toEqual([2025, 2026])
    expect(availableStructureYears({ ...accepted, profile_years: null })).toEqual([])
    expect(availableStructureYears({ ...accepted, profile_years: undefined })).toEqual([])
    expect(availableStructureYears(null)).toEqual([])
  })

  it('resolves an explicit available year, otherwise the latest available year', () => {
    expect(resolveActiveStructureYear(2025, [2024, 2025, 2026])).toBe(2025)
    expect(resolveActiveStructureYear(2027, [2024, 2025, 2026])).toBe(2026)
    expect(resolveActiveStructureYear(null, [2024, 2025, 2026])).toBe(2026)
    expect(resolveActiveStructureYear(undefined, [2024, 2025, 2026])).toBe(2026)
    expect(resolveActiveStructureYear(2025, [])).toBeNull()
    expect(resolveActiveStructureYear(2025, [2024, 2026])).toBe(2026)
  })

  it('projects one year onto the same ChartResult objects and recomputes totals/limit', () => {
    const charts = [
      { ...chart('a', 2025, 2) },
      { ...chart('a', 2026, 3) },
      { ...chart('b', 2025, 1), status: 'output_limit' as const, unavailable_reason: 'output_limit' as const, true_row_count: 4, returned_row_count: 0 },
      { ...chart('b', 2026, 5) },
    ]
    const accepted = response([2025, 2026], charts)
    const year2025 = structureResponseForYear(accepted, 2025)
    expect(year2025.charts).toEqual([charts[0], charts[2]])
    expect(year2025.charts[0]).toBe(charts[0])
    expect(year2025.charts[1]).toBe(charts[2])
    expect(year2025.total_returned_rows).toBe(2)
    expect(year2025.output_limit_reached).toBe(true)
    expect(year2025.generation).toBe(accepted.generation)
    expect(year2025.context).toBe(accepted.context)
    expect(year2025.options).toBe(accepted.options)
    expect(year2025.coverage).toBe(accepted.coverage)
    expect(year2025.entity_scope).toBe(accepted.entity_scope)
    expect(year2025.profile_years).toBe(accepted.profile_years)

    const year2026 = structureResponseForYear(accepted, 2026)
    expect(year2026.charts).toEqual([charts[1], charts[3]])
    expect(year2026.charts[0]).toBe(charts[1])
    expect(year2026.total_returned_rows).toBe(8)
    expect(year2026.output_limit_reached).toBe(false)
  })

  it('selects null-year entries for an unbounded empty response', () => {
    const entries = [chart('a', null, 0), chart('b', null, 0)]
    const accepted = response([], entries)
    const projected = structureResponseForYear(accepted, null)
    expect(projected.charts).toEqual(entries)
    expect(projected.charts[0]).toBe(entries[0])
    expect(projected.total_returned_rows).toBe(0)
    expect(projected.output_limit_reached).toBe(false)
  })

  it('memoizes the wrapper per accepted response and presented year', () => {
    const accepted = response([2025, 2026], [chart('a', 2025), chart('a', 2026)])
    const first = structureResponseForYear(accepted, 2025)
    const again = structureResponseForYear(accepted, 2025)
    const other = structureResponseForYear(accepted, 2026)
    expect(again).toBe(first)
    expect(again.charts).toBe(first.charts)
    expect(other).not.toBe(first)
    expect(other.charts[0]).toBe(accepted.charts[1])
  })
})
