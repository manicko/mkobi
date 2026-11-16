import { describe, it, expect } from 'vitest'
import type { ChartResult, MeasureCoverage } from '../../../../shared/types/managedDashboard.types'
import {
  classifyMeasureCoverage,
  coverageNote,
  describeMeasureCoverage,
  measureCoverageNote,
} from '../managedMetricCoverage'

/**
 * A complete covered object: ten source facts in scope, all ten rendered by the
 * chart's dimension and all ten observed by `RtgPerSum`.
 */
function coverage(overrides: Partial<MeasureCoverage> = {}): MeasureCoverage {
  return {
    strict: true,
    observed_facts: 10,
    applicable_facts: 10,
    measured_facts: 10,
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

describe('classifyMeasureCoverage — legacy input never claims coverage', () => {
  it('reports a response without metric_coverage as absent, not complete', () => {
    expect(classifyMeasureCoverage(result())).toEqual({ kind: 'absent' })
    expect(describeMeasureCoverage(result())).toBeNull()
    expect(measureCoverageNote(result(), {})).toBeNull()
  })

  it('reports an empty measures map as absent rather than complete', () => {
    expect(classifyMeasureCoverage(result({ metric_coverage: coverage({ measures: {} }) }))).toEqual({ kind: 'absent' })
  })
})

describe('classifyMeasureCoverage — the three covered states', () => {
  it('marks an all-missing chart unavailable, never zero', () => {
    const unavailable = coverage({
      observed_facts: 0,
      applicable_facts: 0,
      measured_facts: 0,
      measures: { RtgPerSum: { observed: 0, available: false } },
      unavailable_reason: 'no_data',
    })
    expect(classifyMeasureCoverage(result({ metric_coverage: unavailable })))
      .toEqual({ kind: 'unavailable', observed: 0 })
    const described = describeMeasureCoverage(result({ metric_coverage: unavailable }))
    expect(described?.label).toBe('No observations')
    expect(described?.tone).toBe('missing')
    expect(described?.text).toContain('not zero')
  })

  it('renders no_data as unavailable even when observed_facts is zero in a covered store', () => {
    // An empty window over a covered store: the object is present, every count is
    // zero and the measure is NO_DATA. It must render the no-data state, never a
    // zero and never the legacy fallback.
    const emptyWindow = coverage({
      observed_facts: 0,
      applicable_facts: 0,
      measured_facts: 0,
      measures: { RtgPerSum: { observed: 0, available: false } },
      unavailable_reason: 'no_data',
    })
    const state = classifyMeasureCoverage(result({ metric_coverage: emptyWindow }))
    expect(state).toEqual({ kind: 'unavailable', observed: 0 })
    expect(state.kind).not.toBe('absent')
    const described = describeMeasureCoverage(result({ metric_coverage: emptyWindow }))
    expect(described).toEqual({
      label: 'No observations',
      tone: 'missing',
      text: 'No observations: the measure was not observed, which is not zero',
    })
    expect(coverageNote(state)).toBe('No observations')
  })

  it('reports no_data as unavailable even when observed_facts is non-zero', () => {
    // Facts exist, but none carried the selected measure: still unavailable.
    const state = classifyMeasureCoverage(result({
      metric_coverage: coverage({
        observed_facts: 7,
        applicable_facts: 7,
        measured_facts: 7,
        measures: { RtgPerSum: { observed: 0, available: false } },
        unavailable_reason: 'no_data',
      }),
    }))
    expect(state).toEqual({ kind: 'unavailable', observed: 0 })
  })

  it('marks a mixed chart partial against the applicable facts', () => {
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

  it('measures completeness against applicable facts, not the whole scope', () => {
    // Twelve source facts, ten renderable by the chart's dimension, all ten
    // observed: complete. Comparing against `observed_facts` would report it
    // permanently partial, and the two unrenderable facts are reported apart.
    const described = describeMeasureCoverage(result({
      metric_coverage: coverage({
        observed_facts: 12,
        applicable_facts: 10,
        measured_facts: 10,
        missing_dimension_facts: 2,
        measures: { RtgPerSum: { observed: 10, available: true } },
      }),
    }))
    expect(described?.label).toBe('Complete coverage')
    expect(described?.tone).toBe('complete')
    expect(described?.text).toBe('Complete: 10 of 10 facts observed; 2 facts lack the chart dimension')
    expect(classifyMeasureCoverage(result({
      metric_coverage: coverage({
        observed_facts: 12, applicable_facts: 10, measured_facts: 10,
        missing_dimension_facts: 2, measures: { RtgPerSum: { observed: 10, available: true } },
      }),
    }))).toEqual({ kind: 'complete' })
  })

  it('never reports the observed-fact count as the measure observation', () => {
    // Two measures observed 3 and 4 of 10 applicable facts each: the chart is
    // partial and the text names the smallest actual observation.
    const described = describeMeasureCoverage(result({
      metric_coverage: coverage({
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
          applicable_facts: 0,
          measured_facts: 0,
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
    expect(coverageNote({ kind: 'absent' })).toBeNull()
    expect(coverageNote({ kind: 'unavailable', observed: 0 })).toBe('No observations')
    expect(coverageNote({ kind: 'complete' })).toBe('Complete coverage')
    expect(coverageNote({ kind: 'partial' })).toBe('Partial coverage')
  })
})
