import { describe, it, expect } from 'vitest'
import type { ChartResult, MeasureCoverage } from '../../../../shared/types/managedDashboard.types'
import {
  classifyMeasureCoverage,
  coverageNote,
  describeMeasureCoverage,
  measureCoverageNote,
} from '../managedMetricCoverage'

function coverage(overrides: Partial<MeasureCoverage> = {}): MeasureCoverage {
  return {
    observed_facts: 10,
    missing_dimension_facts: 0,
    ratio_observed_weeks: null,
    measures: { RtgPerSum: { observed: 10, available: true } },
    unavailable_reason: null,
    ...overrides,
  }
}

function result(overrides: Partial<ChartResult> = {}): ChartResult {
  return {
    chart_id: 'c',
    status: 'complete',
    scope: {
      audience: 'Adults', category: null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: null,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [], rows: [], comparisons: [], annotations: [],
    scatter_points: [], scatter_summaries: [],
    true_row_count: 0, returned_row_count: 0, unavailable_reason: null,
    ...overrides,
  }
}

describe('classifyMeasureCoverage — incomplete input never claims coverage', () => {
  it('reports a legacy response without metric_coverage as absent, not complete', () => {
    expect(classifyMeasureCoverage(result())).toEqual({ kind: 'absent' })
    expect(describeMeasureCoverage(result())).toBeNull()
    expect(measureCoverageNote(result(), {})).toBeNull()
  })

  it('reports an empty measures map as absent rather than complete', () => {
    expect(classifyMeasureCoverage(result({ metric_coverage: coverage({ measures: {} }) }))).toEqual({ kind: 'absent' })
  })
})

describe('classifyMeasureCoverage — the three states', () => {
  it('marks an all-missing chart unavailable, never zero', () => {
    const state = classifyMeasureCoverage(result({
      metric_coverage: coverage({
        observed_facts: 0,
        measures: { RtgPerSum: { observed: 0, available: false } },
        unavailable_reason: 'no_data',
      }),
    }))
    expect(state).toEqual({ kind: 'unavailable', observed: 0 })
    const described = describeMeasureCoverage(result({
      metric_coverage: coverage({
        observed_facts: 0,
        measures: { RtgPerSum: { observed: 0, available: false } },
        unavailable_reason: 'no_data',
      }),
    }))
    expect(described?.label).toBe('No observations')
    expect(described?.tone).toBe('missing')
    expect(described?.text).toContain('not zero')
  })

  it('marks a mixed chart partial with the observed share of dimension facts', () => {
    const described = describeMeasureCoverage(result({
      metric_coverage: coverage({ measures: { RtgPerSum: { observed: 7, available: true } } }),
    }))
    expect(described).toEqual({ label: 'Partial coverage', tone: 'partial', text: 'Partial: 7 of 10 facts observed' })
  })

  it('marks a fully observed chart complete with no warning tone', () => {
    const described = describeMeasureCoverage(result({ metric_coverage: coverage() }))
    expect(described).toEqual({ label: 'Complete coverage', tone: 'complete', text: 'Complete: 10 of 10 facts observed' })
    expect(classifyMeasureCoverage(result({ metric_coverage: coverage() }))).toEqual({ kind: 'complete' })
  })

  it('treats a missing chart dimension as a reduction, not as partial measure coverage', () => {
    const described = describeMeasureCoverage(result({
      metric_coverage: coverage({
        observed_facts: 10,
        missing_dimension_facts: 2,
        measures: { RtgPerSum: { observed: 10, available: true } },
      }),
    }))
    expect(described?.label).toBe('Complete coverage')
    expect(described?.tone).toBe('complete')
    expect(described?.text).toBe('Complete: 10 of 10 facts observed; 2 facts lack the chart dimension')
  })

  it('never reports the observed-fact count as the measure observation', () => {
    // Two measures observed 3 and 4 of 10 facts each: the chart is partial and
    // the text names the smallest actual observation, never `observed_facts`.
    const described = describeMeasureCoverage(result({
      metric_coverage: coverage({
        observed_facts: 10,
        measures: {
          a: { observed: 3, available: true },
          b: { observed: 4, available: true },
        },
      }),
    }))
    expect(described?.tone).toBe('partial')
    expect(described?.text).toBe('Partial: 3 of 10 facts observed')
  })
})

describe('measureCoverageNote — the observed zero row stays distinct from unavailable', () => {
  it('describes a visible observed zero on a complete chart', () => {
    const note = measureCoverageNote(result({ metric_coverage: coverage() }), {
      RtgPerSum: { value: 0, reason: null },
    })
    expect(note).toEqual({ label: 'Observed zero', tone: 'observed_zero', text: 'RtgPerSum: 0 observed' })
  })

  it('keeps the observed zero note on a partial chart instead of silently dropping it', () => {
    const note = measureCoverageNote(
      result({ metric_coverage: coverage({ measures: { RtgPerSum: { observed: 4, available: true } } }) }),
      { RtgPerSum: { value: 0, reason: null } },
    )
    expect(note?.label).toBe('Observed zero')
    expect(note?.text).toBe('RtgPerSum: 0 observed of 10 facts')
  })

  it('has no zero note for an unavailable measure, which is never a zero', () => {
    const note = measureCoverageNote(
      result({
        metric_coverage: coverage({
          observed_facts: 0,
          measures: { RtgPerSum: { observed: 0, available: false } },
          unavailable_reason: 'no_data',
        }),
      }),
      { RtgPerSum: { value: 0, reason: null } },
    )
    expect(note).toBeNull()
  })

  it('has no zero note when the measure carries no displayed zero', () => {
    const note = measureCoverageNote(result({ metric_coverage: coverage() }), {
      RtgPerSum: { value: 1379, reason: null },
    })
    expect(note).toBeNull()
  })

  it('has no zero note for a legacy response at all', () => {
    expect(measureCoverageNote(result(), { RtgPerSum: { value: 0, reason: null } })).toBeNull()
  })

  it('exposes the shared short coverage line for both the card and the export', () => {
    expect(coverageNote({ kind: 'available' })).toBe('Available')
    expect(coverageNote({ kind: 'absent' })).toBeNull()
    expect(coverageNote({ kind: 'complete' })).toBe('Complete coverage')
  })
})
