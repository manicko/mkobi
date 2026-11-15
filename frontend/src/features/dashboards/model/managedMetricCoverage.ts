/**
 * Per-measure observation coverage presentation for one managed chart result.
 *
 * The API already reports which measures were observed (task 127): each chart
 * result may carry {@link MeasureCoverage}, where `unavailable_reason` is
 * `no_data` when no fact observed the selected measure, `observed` counts the
 * facts that carried a numeric value, and `observed_facts` counts the facts the
 * chart read. This module turns exactly that response data into the three
 * states a reader must be able to tell apart — complete, partial and
 * unavailable — and keeps a visible observed zero distinct from an unavailable
 * measure.
 *
 * It is the single derivation both the chart card chrome and the callable export
 * projection read (Agent-First parity, rule 18): the card renders
 * {@link describeMeasureCoverage} and the export snapshot freezes it, so an
 * artifact can never describe a state the screen did not show. It is a pure
 * callable over the accepted result — no request, no DOM, no clock.
 *
 * This is deliberately NOT the date-range {@link CoverageMetadata} line the card
 * already renders: that line reports the observed eligible date range and says
 * nothing about how much of the measure was observed.
 *
 * An older response carries no `metric_coverage` at all. It stays
 * {@link classifyMeasureCoverage | absent}, so the card and the artifact keep
 * exactly the presentation they had before coverage existed.
 */

import type {
  ChartResult,
  MeasureCoverage,
  TypedValue,
} from '../../../shared/types/managedDashboard.types'
import type { DashboardQueryValueReason } from '../../../shared/types/enums'

/**
 * The three visible metric-coverage states, the neutral "observed but not
 * classified on its own" fallback, and the legacy absence.
 *
 * `available` is reported only when the coverage exists and at least one
 * measure was observed, but the chart body itself decides completeness through
 * {@link classifyMeasureCoverage}: `complete`/`partial` are the classified
 * states a rendered chart carries.
 */
export type MeasureCoverageState =
  | { kind: 'absent' }
  | { kind: 'unavailable'; observed: 0 }
  | { kind: 'available' }
  | { kind: 'partial' }
  | { kind: 'complete' }

/**
 * The tone the card and the artifact give a coverage state.
 *
 * `missing` warns that the measure has no observation at all and must never be
 * read as zero; `partial` warns that the value covers only part of the facts;
 * `observed_zero` marks a measured zero; `complete` and `available` are neutral.
 */
export type MeasureCoverageTone = 'missing' | 'partial' | 'observed_zero' | 'complete' | 'available'

/** One coverage statement shared by the card affordance and the export. */
export interface MeasureCoverageStatement {
  /** The short visible label, for example `Partial coverage`. */
  label: string
  /** The tone a caller paints the statement with. */
  tone: MeasureCoverageTone
  /** The complete sentence the reader (and the artifact) sees. */
  text: string
}

/** The short text the artifact context states for a coverage state. */
export function coverageNote(state: MeasureCoverageState): string | null {
  switch (state.kind) {
    case 'absent':
      return null
    case 'unavailable':
      return 'No observations'
    case 'available':
      return 'Available'
    case 'partial':
      return 'Partial coverage'
    case 'complete':
      return 'Complete coverage'
  }
}

/**
 * Classify one accepted chart result's metric coverage.
 *
 * The classification reads only the accepted response. A result with no
 * `metric_coverage`, or with an empty measure map, predates stored coverage and
 * is `absent`; a result whose measures were never observed is `unavailable`; a
 * result whose every measure observed all of its facts is `complete`; anything
 * in between is `partial`.
 */
export function classifyMeasureCoverage(result: ChartResult): MeasureCoverageState {
  const coverage: MeasureCoverage | undefined = result.metric_coverage
  if (!coverage) return { kind: 'absent' }
  const observed = Object.values(coverage.measures)
  if (observed.length === 0) return { kind: 'absent' }
  if (observed.every((measure) => !measure.available)) return { kind: 'unavailable', observed: 0 }
  if (observed.every((measure) => measure.available && measure.observed >= coverage.observed_facts)) {
    return { kind: 'complete' }
  }
  return { kind: 'partial' }
}

/** The neutral state for a chart whose observed coverage is not drawn. */
export function availableCoverage(): MeasureCoverageState {
  return { kind: 'available' }
}

/**
 * The facts one measure could have observed.
 *
 * A chart reports one fact count for the whole chart, so a measure's own
 * observation is compared with it; a measure observed more often than the chart
 * read facts is never reported against fewer facts than it observed.
 */
function factsFor(coverage: MeasureCoverage, observed: number): number {
  return Math.max(coverage.observed_facts, observed)
}

/**
 * The visible coverage statement for one accepted chart result, or `null` when
 * the response is legacy and the card/artifact must stay exactly as before.
 *
 * The statement names the measure observation, never the chart's fact count: a
 * chart that read ten facts but observed the measure three times is
 * `Partial: 3 of 10 facts observed`.
 */
export function describeMeasureCoverage(result: ChartResult): MeasureCoverageStatement | null {
  const state = classifyMeasureCoverage(result)
  const coverage = result.metric_coverage
  if (state.kind === 'absent' || !coverage) return null
  if (state.kind === 'unavailable') {
    return Object.freeze({
      label: 'No observations',
      tone: 'missing',
      text: 'No observations: the measure was not observed, which is not zero',
    })
  }
  if (state.kind === 'available') {
    return Object.freeze({ label: 'Available', tone: 'available', text: 'Available' })
  }
  const measures = Object.values(coverage.measures)
  const observed = Math.min(...measures.map((measure) => measure.observed))
  const facts = factsFor(coverage, observed)
  const base = `${state.kind === 'complete' ? 'Complete' : 'Partial'}: ${observed} of ${facts} facts observed`
  const missing = coverage.missing_dimension_facts > 0
    ? `; ${coverage.missing_dimension_facts} facts lack the chart dimension`
    : ''
  return Object.freeze({
    label: state.kind === 'complete' ? 'Complete coverage' : 'Partial coverage',
    tone: state.kind === 'complete' ? 'complete' : 'partial',
    text: `${base}${missing}`,
  })
}

/** The observed count the chart recorded for one measure, or `null` when unobserved. */
function observedCount(coverage: MeasureCoverage, measureId: string): number | null {
  const measure = coverage.measures[measureId]
  return measure && measure.available ? measure.observed : null
}

/**
 * A visible observed-zero statement for a chart that displays a zero.
 *
 * A zero the reader sees is only evidence when coverage names the measure as
 * observed: `RtgPerSum: 0 observed over 10 facts`. An unavailable measure is
 * never described as a zero, and a legacy response says nothing at all.
 */
export function measureCoverageNote(
  result: ChartResult,
  displayed: Readonly<Record<string, TypedValue>>,
): MeasureCoverageStatement | null {
  const coverage = result.metric_coverage
  if (!coverage || classifyMeasureCoverage(result).kind === 'unavailable') return null
  for (const [measureId, value] of Object.entries(displayed)) {
    if (value.value !== 0 || value.reason !== null) continue
    const observed = observedCount(coverage, measureId)
    if (observed === null) continue
    const facts = factsFor(coverage, observed)
    const share = observed === facts ? '' : ` of ${facts} facts`
    return Object.freeze({
      label: 'Observed zero',
      tone: 'observed_zero',
      text: `${measureId}: 0 observed${share}`,
    })
  }
  return null
}

/** The unavailable reason a chart reports for its selected measure, when any. */
export function metricUnavailableReason(result: ChartResult): DashboardQueryValueReason | null {
  return result.metric_coverage?.unavailable_reason ?? null
}
