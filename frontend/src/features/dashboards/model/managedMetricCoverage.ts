/**
 * Per-measure observation coverage presentation for one managed chart result.
 *
 * The API already reports which measures were observed (task 127): a chart
 * result may carry {@link MeasureCoverage}. All of its counts are **source
 * facts** — the unit the stored `__mkobi_coverage` uses — so two source facts
 * that land on the same `(year, group)` key count twice. `observed_facts` is the
 * chart's source-fact population, `applicable_facts` the part its own dimension
 * renders, `measured_facts` the part the reduction read, and
 * `measures[m].observed` the facts that carried measure `m`.
 *
 * This module turns exactly that response data into the states a reader must
 * tell apart — complete, source-blank (silent) and unavailable (never a zero) —
 * and keeps a visible observed zero distinct from an unavailable measure.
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
 * The states are total and disjoint:
 *
 * - a legacy store, a window of only legacy rows, or a window with no rows at
 *   all carries **no** `metric_coverage` object, and is
 *   {@link classifyMeasureCoverage | absent} — the card and the artifact keep
 *   exactly the presentation they had before coverage existed;
 * - any present object is the covered contract (`strict: true`), so an empty
 *   window in a covered store is still covered: it reports `observed_facts = 0`
 *   and `unavailable_reason = 'no_data'`, which renders the no-data state, never
 *   a zero and never a fallback to legacy rendering;
 * - a chart that observed fewer facts than it renders is a **source-blank gap**:
 *   the result serves every fact the filters select and the chart's dimension
 *   places, and the unobserved facts are the source's own blanks. It produces no
 *   chip and no sentence (the maintainer's 2026-12-10 ruling), and it is never
 *   relabelled `complete` — a `Complete: 17050 of 17196 facts observed` note in a
 *   versioned artifact would contradict its own numbers.
 */

import type {
  ChartResult,
  MeasureCoverage,
  TypedValue,
} from '../../../shared/types/managedDashboard.types'
import type { DashboardQueryValueReason } from '../../../shared/types/enums'

/**
 * The visible metric-coverage states: the covered/silent split, the
 * never-observed state, the legacy absence and the retained legacy artifact word.
 */
export type MeasureCoverageState =
  | { kind: 'absent' }
  | { kind: 'unavailable'; observed: 0 }
  | { kind: 'source_gap' }
  | { kind: 'complete' }
  /**
   * Retained for a v2 export artifact written before the global completeness
   * ruling. The classifier never produces it any more; a stored artifact that
   * carries it must stay readable and must never be rewritten.
   */
  | { kind: 'partial' }

/**
 * The tone the card and the artifact give a coverage state.
 *
 * `missing` warns that the measure has no observation at all and must never be
 * read as zero; `observed_zero` marks a measured zero; `complete` is neutral.
 * `partial` is retained only for the legacy `partial` artifact state: the
 * current derivation emits no partial warning, because a source-blank deficit is
 * not a defect the reader must act on.
 */
export type MeasureCoverageTone = 'missing' | 'partial' | 'observed_zero' | 'complete'

/** One coverage statement shared by the card affordance and the export. */
export interface MeasureCoverageStatement {
  /** The short visible label, for example `No observations`. */
  label: string
  /** The tone a caller paints the statement with. */
  tone: MeasureCoverageTone
  /** The complete sentence the reader (and the artifact) sees. */
  text: string
}

/**
 * A coverage object is annotatable only with a real applicable-fact denominator.
 *
 * A transitional response from an earlier API build may omit `applicable_facts`;
 * without a real denominator the object cannot be annotated, so it is omitted
 * rather than inferred complete or rendered against an `undefined` count.
 */
function hasApplicableFacts(coverage: MeasureCoverage): boolean {
  return Number.isFinite(coverage.applicable_facts) && coverage.applicable_facts >= 0
}

/**
 * Classify one accepted chart result's metric coverage.
 *
 * The classification reads only the accepted response:
 *
 * - no `metric_coverage`, or an empty measure map, is `absent` — a legacy
 *   payload keeps its exact shape and the reader falls back to the value alone;
 * - a present object with no applicable-fact denominator
 *   ({@link hasApplicableFacts} is false) is `absent` — an older transitional
 *   object cannot be annotated, so it is omitted exactly like legacy and is
 *   never inferred complete and never rendered as `NaN`;
 * - a present object whose selected measure no fact observed
 *   (`unavailable_reason === 'no_data'`, or every measure unavailable) is
 *   `unavailable`, even when `observed_facts` is 0 in an otherwise covered store;
 * - every present measure observed all of the facts the chart's own dimension
 *   renders is `complete`;
 * - a chart that observed fewer facts than it renders is `source_gap`: the
 *   result still serves every fact in scope, and the deficit is source-absent
 *   (the source cell was blank), so the chart says nothing on screen. Its
 *   `partial` predecessor is deliberately not produced: the deficit is not a
 *   warning the reader must act on, and it must not be relabelled `complete`
 *   either, because that would freeze a `Complete: N of M` sentence whose own
 *   numbers contradict it into a versioned artifact.
 */
export function classifyMeasureCoverage(result: ChartResult): MeasureCoverageState {
  const coverage: MeasureCoverage | undefined = result.metric_coverage
  if (!coverage) return { kind: 'absent' }
  const observed = Object.values(coverage.measures)
  if (observed.length === 0) return { kind: 'absent' }
  if (!hasApplicableFacts(coverage)) return { kind: 'absent' }
  if (coverage.unavailable_reason === 'no_data') return { kind: 'unavailable', observed: 0 }
  if (observed.every((measure) => !measure.available)) return { kind: 'unavailable', observed: 0 }
  if (observed.every((measure) => measure.available && measure.observed >= coverage.applicable_facts)) {
    return { kind: 'complete' }
  }
  return { kind: 'source_gap' }
}

/**
 * The rated-week clause of a coverage statement, or `''` when none applies.
 *
 * A non-scatter chart reports `null` weeks and gains no clause at all. A finite
 * count is rendered as its own unit with correct number agreement — `1 rated
 * week`, `2 rated weeks`, `0 rated weeks` — because the count is weeks, not
 * facts, and "1 rated weeks" would read as a different quantity.
 */
function ratedWeeksClause(weeks: number | null): string {
  if (weeks === null || !Number.isFinite(weeks)) return ''
  return `; ${weeks} rated ${weeks === 1 ? 'week' : 'weeks'}`
}

/**
 * The denominator of "N of M facts observed", never below the observation.
 *
 * `applicable_facts` is the facts the chart's **own dimension** renders, so a
 * chart that legitimately cannot place some facts (a blank duration, for
 * example) is measured against what it can show rather than against the whole
 * scope. Using `observed_facts` there would misstate such a chart's coverage even
 * when every fact it can render was observed; the facts the dimension leaves out
 * are reported on their own as `missing_dimension_facts`. A measure observed more
 * often than the dimension renders facts is never reported against fewer facts
 * than it observed.
 */
function factsFor(coverage: MeasureCoverage, observed: number): number {
  return Math.max(coverage.applicable_facts, observed)
}

/**
 * The coverage statement for one accepted chart result, or `null` when there is
 * nothing to say.
 *
 * `null` covers three different situations on purpose: a legacy response (the
 * card/artifact stays exactly as before), a source-blank gap (the chart serves
 * every fact in scope and the missing observations are the source's own, so no
 * warning belongs on screen), and the retained legacy artifact state. Only a
 * measure no fact ever observed is stated (`No observations`, never a zero) and
 * only a fully observed chart states its complete-coverage note, which the card
 * never warns with but the export artifact may carry.
 *
 * The formatter renders the source-fact observation against the facts the chart's
 * dimension renders, so a complete chart's frozen note reads
 * `Complete: 10 of 10 facts observed`. Facts the dimension cannot place stay
 * machine-readable in the payload (`missing_dimension_facts`) instead of becoming
 * a claim.
 */
export function describeMeasureCoverage(result: ChartResult): MeasureCoverageStatement | null {
  const state = classifyMeasureCoverage(result)
  const coverage = result.metric_coverage
  if (state.kind === 'absent' || state.kind === 'source_gap' || state.kind === 'partial' || !coverage) {
    return null
  }
  if (state.kind === 'unavailable') {
    return Object.freeze({
      label: 'No observations',
      tone: 'missing',
      text: 'No observations: the measure was not observed, which is not zero',
    })
  }
  const measures = Object.values(coverage.measures)
  const observed = Math.min(...measures.map((measure) => measure.observed))
  const facts = factsFor(coverage, observed)
  const base = `Complete: ${observed} of ${facts} facts observed`
  const missing = coverage.missing_dimension_facts > 0
    ? `; ${coverage.missing_dimension_facts} facts lack the chart dimension`
    : ''
  const weeks = ratedWeeksClause(coverage.ratio_observed_weeks)
  return Object.freeze({
    label: 'Complete coverage',
    tone: 'complete',
    text: `${base}${missing}${weeks}`,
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
 * observed: `RtgPerSum: 0 observed of 10 facts`. An unavailable measure is never
 * described as a zero, a legacy response says nothing at all, and a transitional
 * object with no applicable-fact denominator says nothing rather than rendering
 * a `NaN` denominator.
 */
export function measureCoverageNote(
  result: ChartResult,
  displayed: Readonly<Record<string, TypedValue>>,
): MeasureCoverageStatement | null {
  const coverage = result.metric_coverage
  const state = classifyMeasureCoverage(result)
  if (!coverage || state.kind === 'unavailable' || state.kind === 'absent') return null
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
