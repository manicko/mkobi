import { describe, it, expect } from 'vitest'
import type { ChartResult, MeasureCoverage } from '../../../../shared/types/managedDashboard.types'
import {
  classifyMeasureCoverage,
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

  it('states nothing for the shape an options-only (uncomputed) read carries', () => {
    // An options-only response has no charts, so it carries no metric coverage,
    // and the query coverage it reports as `uncomputed` is deliberately not this
    // module's input: no statement and no zero line is produced from either.
    const uncomputedEnvelope = {
      coverage: {
        coverage: 'uncomputed' as const,
        observed_start: null,
        observed_end: null,
        observed_date_count: 0,
        observed_gaps: false,
      },
      charts: [] as ChartResult[],
    }
    expect(uncomputedEnvelope.charts).toHaveLength(0)
    const unstated = result()
    expect(classifyMeasureCoverage(unstated)).toEqual({ kind: 'absent' })
    expect(describeMeasureCoverage(unstated)).toBeNull()
    expect(measureCoverageNote(unstated, { value: { value: 0, reason: null } })).toBeNull()
  })

  it('reports an empty measures map as absent rather than complete', () => {
    expect(classifyMeasureCoverage(result({ metric_coverage: coverage({ measures: {} }) }))).toEqual({ kind: 'absent' })
  })
})

describe('classifyMeasureCoverage — the covered states', () => {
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

  it('names a source-blank gap as a silent source_gap, never a warning sentence', () => {
    const chart = result({
      metric_coverage: coverage({ measures: { RtgPerSum: { observed: 7, available: true } } }),
    })
    // The result is served: every fact the chart renders is in it, and three
    // facts' source cells were blank. The gap is source-absent, so it
    // produces no chip and no sentence — and never a false "Complete:" note.
    expect(classifyMeasureCoverage(chart)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(chart)).toBeNull()
    // The machine-readable counts are untouched by the removal of the label.
    expect(chart.metric_coverage?.measures.RtgPerSum.observed).toBe(7)
    expect(chart.metric_coverage?.applicable_facts).toBe(10)
  })

  it('appends the rated-week count to a complete statement, and nothing when the count is null', () => {
    // A complete chart states completeness of the facts it renders; when the API
    // also reports rated weeks, they follow as their own unit. A non-scatter chart
    // carries `null` weeks and gains no suffix at all.
    const described = describeMeasureCoverage(result({
      metric_coverage: coverage({ ratio_observed_weeks: 5 }),
    }))
    expect(described?.label).toBe('Complete coverage')
    expect(described?.text).toBe('Complete: 10 of 10 facts observed; 5 rated weeks')
    expect(describeMeasureCoverage(result({ metric_coverage: coverage() }))?.text)
      .toBe('Complete: 10 of 10 facts observed')
  })
  it('agrees in number for 0, 1 and 2 rated weeks and omits the clause when null', () => {
    const withWeeks = (weeks: number | null) => describeMeasureCoverage(result({
      metric_coverage: coverage({ ratio_observed_weeks: weeks }),
    }))?.text
    expect(withWeeks(1)).toBe('Complete: 10 of 10 facts observed; 1 rated week')
    expect(withWeeks(2)).toBe('Complete: 10 of 10 facts observed; 2 rated weeks')
    expect(withWeeks(0)).toBe('Complete: 10 of 10 facts observed; 0 rated weeks')
    expect(withWeeks(null)).toBe('Complete: 10 of 10 facts observed')
  })

  it('states a selected chart scope truthfully, where numerator and denominator share one population', () => {
    // A brand selection: the API scopes `observed_facts` to the selected entities
    // (b0756a93), so the sentence paired a numerator and denominator from one
    // population. Two selected entities, three facts between them, two observed.
    // Under the global completeness ruling the pair is still truthful, but it is
    // no longer rendered: the deficit is source-absent, so the chart is silent.
    const chart = result({
      metric_coverage: coverage({
        observed_facts: 3,
        applicable_facts: 3,
        measured_facts: 2,
        ratio_observed_weeks: 2,
        measures: { RtgPerSum: { observed: 2, available: true } },
      }),
    })
    expect(classifyMeasureCoverage(chart)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(chart)).toBeNull()
    // The scoped pair — the source facts, the observation and the rated weeks —
    // stays exactly as the payload states it.
    expect(chart.metric_coverage?.observed_facts).toBe(3)
    expect(chart.metric_coverage?.measures.RtgPerSum.observed).toBe(2)
    expect(chart.metric_coverage?.ratio_observed_weeks).toBe(2)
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
    // Two measures observed 3 and 4 of 10 applicable facts each. The chart is
    // silent, so the smallest actual observation can never be mis-rendered as
    // the population: nothing is rendered at all, and the payload keeps both
    // per-measure counts.
    const chart = result({
      metric_coverage: coverage({
        measures: {
          a: { observed: 3, available: true },
          b: { observed: 4, available: true },
        },
      }),
    })
    expect(classifyMeasureCoverage(chart)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(chart)).toBeNull()
    expect(chart.metric_coverage?.measures.a.observed).toBe(3)
    expect(chart.metric_coverage?.measures.b.observed).toBe(4)
  })

  it('keeps fact coverage and rated-week coverage as distinct units', () => {
    // Four of ten applicable facts and a finite rated-week count that differs
    // from both: both counts stay in the payload, and neither is rendered.
    const chart = result({
      metric_coverage: coverage({
        observed_facts: 10,
        applicable_facts: 10,
        measured_facts: 10,
        ratio_observed_weeks: 3,
        measures: { RtgPerSum: { observed: 4, available: true } },
      }),
    })
    expect(classifyMeasureCoverage(chart)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(chart)).toBeNull()
    expect(chart.metric_coverage?.measures.RtgPerSum.observed).toBe(4)
    expect(chart.metric_coverage?.ratio_observed_weeks).toBe(3)
  })
})

describe('classifyMeasureCoverage — the real source-blank witnesses stay silent', () => {
  /** One witness object at its captured literal counts, gap implied. */
  function witness(observedFacts: number, observed: number) {
    return result({
      metric_coverage: coverage({
        observed_facts: observedFacts,
        applicable_facts: observedFacts,
        measured_facts: observedFacts,
        measures: { RtgPerSum: { observed, available: true } },
      }),
    })
  }

  it('keeps G01 `17,050 of 17,196` silent', () => {
    const g01 = witness(17_196, 17_050)
    expect(classifyMeasureCoverage(g01)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(g01)).toBeNull()
  })

  it('keeps G07 `5,506 of 5,652` silent', () => {
    const g07 = witness(5_652, 5_506)
    expect(classifyMeasureCoverage(g07)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(g07)).toBeNull()
  })

  it('keeps the G03 comparable-YTD counter-case `16,778 of 16,856` (gap 78) silent', () => {
    // G03's gap is 78, not G01's 146, because 68 of the blank facts fall in the
    // excluded 6–31 December tail. The state is decided by the counts, not by an
    // equal gap, and both gates are silent: the equality of the 146s was never
    // what produced the sentence.
    const g03 = witness(16_856, 16_778)
    expect(classifyMeasureCoverage(g03)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(g03)).toBeNull()
    expect(16_856 - 16_778).toBe(78)
    expect(17_196 - 17_050).toBe(146)
  })

  it('keeps `missing_dimension_facts` machine-readable on a silent chart', () => {
    // A system-imposed omission is a different question from a source gap and
    // has no screen of its own once the warning sentence is gone. It must
    // survive in the payload the snapshot freezes verbatim, so a reader can
    // still tell "the source never measured it" from "the dimension cannot
    // place it".
    const chart = result({
      metric_coverage: coverage({
        observed_facts: 12,
        applicable_facts: 10,
        measured_facts: 10,
        missing_dimension_facts: 2,
        measures: { RtgPerSum: { observed: 7, available: true } },
      }),
    })
    expect(classifyMeasureCoverage(chart)).toEqual({ kind: 'source_gap' })
    expect(describeMeasureCoverage(chart)).toBeNull()
    expect(chart.metric_coverage?.missing_dimension_facts).toBe(2)
  })
})

describe('measureCoverageNote — the observed zero row stays distinct from unavailable', () => {
  it('describes a visible observed zero on a complete chart', () => {
    const note = measureCoverageNote(result({ metric_coverage: coverage() }), {
      RtgPerSum: { value: 0, reason: null },
    })
    expect(note).toEqual({ label: 'Observed zero', tone: 'observed_zero', text: 'RtgPerSum: 0 observed' })
  })

  it('keeps the observed zero note on a source-gap chart instead of silently dropping it', () => {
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
})

describe('classifyMeasureCoverage — a transitional object with no applicable-fact denominator', () => {
  /**
   * An earlier API build may serialise a coverage object without
   * `applicable_facts`. It cannot be annotated, so it is omitted exactly like a
   * legacy response — never inferred complete and never rendered as `NaN`.
   */
  function transitional(): ChartResult {
    return result({
      metric_coverage: {
        observed_facts: 3,
        measured_facts: 1,
        missing_dimension_facts: 0,
        ratio_observed_weeks: null,
        measures: { RtgPerSum: { observed: 2, available: true } },
      } as unknown as MeasureCoverage,
    })
  }

  it('classifies a transitional object as absent, not as NaN or complete', () => {
    expect(classifyMeasureCoverage(transitional())).toEqual({ kind: 'absent' })
    expect(describeMeasureCoverage(transitional())).toBeNull()
    expect(measureCoverageNote(transitional(), { RtgPerSum: { value: 0, reason: null } })).toBeNull()
  })

  it('never renders NaN in any returned text for a transitional object', () => {
    const described = describeMeasureCoverage(transitional())
    const zero = measureCoverageNote(transitional(), { RtgPerSum: { value: 0, reason: null } })
    expect(described?.text ?? '').not.toContain('NaN')
    expect(zero?.text ?? '').not.toContain('NaN')
  })
})
