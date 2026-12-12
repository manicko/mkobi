/**
 * The export snapshot must carry exactly the metric coverage the card shows.
 *
 * Every case drives the real `captureManagedExportSnapshot` over the shared
 * accepted V2 capture and then reads the exact string both artifact encoders
 * embed. Nothing here inspects a private helper: the assertions are on the
 * frozen projection an independent reader would parse out of a PNG `iTXt`
 * chunk or a PDF `info` entry.
 */

import { describe, it, expect } from 'vitest'
import type { ChartResult, MeasureCoverage } from '../../../../shared/types/managedDashboard.types'
import {
  captureManagedExportSnapshot,
  MANAGED_EXPORT_SNAPSHOT_KEY,
  MANAGED_EXPORT_SNAPSHOT_KEY_V1,
  MANAGED_EXPORT_SNAPSHOT_VERSION,
  parseManagedExportSnapshotMetadata,
} from '../managedDashboardExportSnapshot'
import {
  captureInput,
  chartResult,
  marketVolume,
  requests,
  response,
  withScope,
} from '../../../../test/managedExportFixture'
import {
  classifyMeasureCoverage,
  describeMeasureCoverage,
} from '../managedMetricCoverage'
import { managedPdfSnapshotContext } from '../managedDashboardPdfPlan'

/** A complete covered object: every source fact rendered and observed. */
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

function pdfCapture(chartCoverage: MeasureCoverage | undefined) {
  const { market, structure } = requests()
  const marketCharts: ChartResult[] = (market.chart_ids ?? []).map((chartId) =>
    chartResult(chartId, chartId === marketVolume.id && chartCoverage ? { metric_coverage: chartCoverage } : {}),
  )
  const base = captureInput()
  return captureManagedExportSnapshot({
    ...base,
    marketResponse: withScope(response(market.chart_ids ?? [], { charts: marketCharts }), market),
    structureResponse: withScope(response(structure.chart_ids ?? []), structure),
  }, { kind: 'pdf' })
}

function pngCapture(chartCoverage: MeasureCoverage | undefined) {
  const { market, structure } = requests()
  const base = captureInput()
  return captureManagedExportSnapshot({
    ...base,
    marketResponse: withScope(response(market.chart_ids ?? [], {
      charts: (market.chart_ids ?? []).map((chartId) =>
        chartResult(chartId, chartId === marketVolume.id && chartCoverage ? { metric_coverage: chartCoverage } : {}),
      ),
    }), market),
    structureResponse: withScope(response(structure.chart_ids ?? []), structure),
  }, { kind: 'png', chartId: marketVolume.id })
}

/** A capture whose volume chart draws an observed zero and carries `chartCoverage`. */
function zeroDrawingCapture(chartCoverage: MeasureCoverage | undefined, rows: ChartResult['rows']) {
  const { market, structure } = requests()
  const base = captureInput()
  return captureManagedExportSnapshot({
    ...base,
    marketResponse: withScope(response(market.chart_ids ?? [], {
      charts: (market.chart_ids ?? []).map((chartId) =>
        chartResult(chartId, chartId === marketVolume.id && chartCoverage
          ? { metric_coverage: chartCoverage, rows }
          : {}),
      ),
    }), market),
    structureResponse: withScope(response(structure.chart_ids ?? []), structure),
  }, { kind: 'png', chartId: marketVolume.id })
}

/** A returned row whose drawn value is an observed zero. */
const OBSERVED_ZERO_ROWS: ChartResult['rows'] = [{
  key: { year: 2026, group: 'brand:A' },
  values: { value: { value: 0, reason: null }, share: { value: 0, reason: null } },
}]
/** The projection an independent reader parses out of the embedded string. */
function embedded(result: ReturnType<typeof captureManagedExportSnapshot>) {
  if (!result.ok) throw new Error(`unexpected refusal: ${result.reason}`)
  return {
    snapshot: result.snapshot,
    metadata: JSON.parse(result.snapshot.serialized) as {
      version: number
      chart_id?: string
      charts?: { chart_id: string; state: string; note: string | null }[]
      coverage?: unknown
    },
  }
}

/** The declared layout every capture carries, in declared order. */
const DECLARED = [
  { chart_id: 'annual-brand-volume', state: 'absent', note: null },
  { chart_id: 'annual-brand-share', state: 'absent', note: null },
  { chart_id: 'duration-mix', state: 'absent', note: null },
  { chart_id: 'weekly-weight-scatter', state: 'absent', note: null },
]

/** The declared projection with one chart's coverage replaced. */
function declaredWith(chartId: string, state: string, note: string | null) {
  return DECLARED.map((entry) => (entry.chart_id === chartId ? { ...entry, state, note } : entry))
}

/** The exact shared statement text for a `no_data` measure. */
const NO_OBSERVATIONS_TEXT = 'No observations: the measure was not observed, which is not zero'

describe('export snapshot — metric coverage projection', () => {
  it('keeps the stored snapshot key readable at v2 while the version moves with it', () => {
    // The branch rule: coverage is embedded, so version and key move together.
    expect(MANAGED_EXPORT_SNAPSHOT_VERSION).toBe(2)
    expect(MANAGED_EXPORT_SNAPSHOT_KEY).toBe('mkobi.export.snapshot.v2')
    expect(MANAGED_EXPORT_SNAPSHOT_KEY_V1).toBe('mkobi.export.snapshot.v1')
  })

  it('embeds the card state of every chart in the serialized projection', () => {
    const { metadata, snapshot } = embedded(pdfCapture(coverage({ measures: { RtgPerSum: { observed: 4, available: true } } })))
    expect(metadata.version).toBe(2)
    expect(metadata.charts).toEqual(declaredWith(marketVolume.id, 'source_gap', null))
    expect(metadata.charts?.every((entry) => Object.keys(entry).sort().join() === 'chart_id,note,state')).toBe(true)
    // The frozen results still carry the raw response evidence unchanged.
    expect(snapshot.results[marketVolume.id].metric_coverage).toEqual(
      coverage({ measures: { RtgPerSum: { observed: 4, available: true } } }),
    )
  })

  it('lists each chart coverage state in declared order, including a complete one', () => {
    const { metadata } = embedded(pdfCapture(coverage()))
    expect(metadata.charts).toEqual(declaredWith(marketVolume.id, 'complete', 'Complete: 10 of 10 facts observed'))
  })

  it('names an unavailable measure as unobserved, never as a zero', () => {
    const unavailable = coverage({
      observed_facts: 0,
      applicable_facts: 0,
      measured_facts: 0,
      measures: { RtgPerSum: { observed: 0, available: false } },
      unavailable_reason: 'no_data',
    })
    const { metadata } = embedded(pdfCapture(unavailable))
    expect(metadata.charts).toEqual(declaredWith(marketVolume.id, 'unavailable', NO_OBSERVATIONS_TEXT))
    expect(JSON.stringify(metadata)).not.toContain('"note":"0"')
  })

  it('carries no zero-valued coverage statement for an uncomputed query coverage', () => {
    // An options-only read reports its query coverage as `uncomputed`. The
    // projection must never turn that into a line: it reads a chart's metric
    // coverage and the request's own dates, never the response's query-coverage
    // counters, so the same capture is byte-identical either way.
    const computed = captureInput()
    const uncomputed = captureInput()
    const uncomputedCoverage = {
      coverage: 'uncomputed' as const,
      observed_start: null,
      observed_end: null,
      observed_date_count: 0,
      observed_gaps: false,
    }
    const uncomputedInput = uncomputed.marketResponse
      ? { ...uncomputed, marketResponse: { ...uncomputed.marketResponse, coverage: uncomputedCoverage } }
      : uncomputed
    const computedResult = embedded(captureManagedExportSnapshot(computed, { kind: 'pdf' }))
    const uncomputedResult = embedded(captureManagedExportSnapshot(uncomputedInput, { kind: 'pdf' }))
    expect(uncomputedResult.snapshot.serialized).toBe(computedResult.snapshot.serialized)
    expect(uncomputedResult.metadata.charts).toEqual(DECLARED)
    const context = managedPdfSnapshotContext(uncomputedResult.snapshot)
    expect(context).not.toMatch(/0 dates/i)
    expect(context).not.toMatch(/no observed dates/i)
    expect(context).not.toMatch(/uncomputed/i)
  })

  it('exports an empty window over a covered store as unobserved, never as an absent fallback', () => {
    // `observed_facts === 0` with `no_data` is the covered/empty case: the
    // artifact states the no-data entry rather than dropping the coverage.
    const emptyWindow = coverage({
      observed_facts: 0,
      applicable_facts: 0,
      measured_facts: 0,
      measures: { RtgPerSum: { observed: 0, available: false } },
      unavailable_reason: 'no_data',
    })
    const { metadata, snapshot } = embedded(pngCapture(emptyWindow))
    expect(snapshot.results[marketVolume.id].metric_coverage?.strict).toBe(true)
    expect(metadata.charts).toEqual([{ chart_id: marketVolume.id, state: 'unavailable', note: NO_OBSERVATIONS_TEXT }])
  })

  it('carries the same silent coverage state in a single-chart PNG projection', () => {
    const { metadata } = embedded(pngCapture(coverage({ measures: { RtgPerSum: { observed: 4, available: true } } })))
    expect(metadata.charts).toEqual([{ chart_id: marketVolume.id, state: 'source_gap', note: null }])
  })

  it('freezes a note-less projection while keeping the rated-week count in the raw result', () => {
    // A scatter-shaped coverage: ten applicable facts, four observed and three
    // rated weeks. Both counts remain machine-readable in the frozen result, and
    // neither becomes a warning sentence in the artifact.
    const scatterShaped = coverage({
      observed_facts: 10,
      applicable_facts: 10,
      measured_facts: 10,
      ratio_observed_weeks: 3,
      measures: { RtgPerSum: { observed: 4, available: true } },
    })
    const { metadata, snapshot } = embedded(pngCapture(scatterShaped))
    const projection = metadata.charts?.find((entry) => entry.chart_id === marketVolume.id)
    expect(projection?.state).toBe('source_gap')
    expect(projection?.note).toBeNull()
    expect(snapshot.results[marketVolume.id].metric_coverage?.ratio_observed_weeks).toBe(3)
    expect(snapshot.results[marketVolume.id].metric_coverage?.measures.RtgPerSum.observed).toBe(4)
    expect(projection?.note).toBe(describeMeasureCoverage(snapshot.results[marketVolume.id])?.text ?? null)
  })

  it('omits the rated-week clause when the chart reports no week count', () => {
    // A non-scatter chart carries `ratio_observed_weeks: null`; nothing is
    // inventing a week count, because nothing is printed at all.
    const { metadata } = embedded(pngCapture(coverage({ measures: { RtgPerSum: { observed: 4, available: true } } })))
    const projection = metadata.charts?.find((entry) => entry.chart_id === marketVolume.id)
    expect(projection?.note).toBeNull()
    expect(JSON.stringify(metadata)).not.toContain('weeks')
  })

  it('freezes an observed zero under complete coverage as complete, never as unobserved', () => {
    // The chart draws `0` and the response recorded that zero as observed. The
    // artifact must state the facts sentence, not `No observations`, and nothing
    // in the serialized metadata may read the zero as an absence of measurement.
    const { metadata, snapshot } = embedded(zeroDrawingCapture(coverage(), OBSERVED_ZERO_ROWS))
    const projection = metadata.charts?.find((entry) => entry.chart_id === marketVolume.id)
    expect(projection).toEqual({ chart_id: marketVolume.id, state: 'complete', note: 'Complete: 10 of 10 facts observed' })
    expect(projection?.state).not.toBe('unavailable')
    const serialized = snapshot.serialized
    // The zero stays a measured value in the frozen result: the raw evidence the
    // artifact carries still reports the measure as observed, never as no data.
    expect(snapshot.results[marketVolume.id].rows[0].values.value).toEqual({ value: 0, reason: null })
    expect(snapshot.results[marketVolume.id].metric_coverage?.unavailable_reason).toBeNull()
    expect(serialized).toContain('"note":"Complete: 10 of 10 facts observed"')
    expect(serialized).not.toContain('No observations')
    expect(serialized).not.toContain('NaN')
  })

  it('keeps an observed-zero chart silent when only part of the facts was observed', () => {
    const gap = coverage({ measures: { RtgPerSum: { observed: 4, available: true } } })
    const { metadata } = embedded(zeroDrawingCapture(gap, OBSERVED_ZERO_ROWS))
    expect(metadata.charts?.find((entry) => entry.chart_id === marketVolume.id))
      .toEqual({ chart_id: marketVolume.id, state: 'source_gap', note: null })
  })

  it('states the singular rated week at the export seam', () => {
    const oneWeek = coverage({ ratio_observed_weeks: 1 })
    const { metadata } = embedded(pngCapture(oneWeek))
    expect(metadata.charts).toEqual([
      { chart_id: marketVolume.id, state: 'complete', note: 'Complete: 10 of 10 facts observed; 1 rated week' },
    ])
  })
  it('projects the exact state the shared classifier reports, so the artifact cannot disagree with the screen', () => {
    const cases = [
      coverage(),
      coverage({ measures: { RtgPerSum: { observed: 4, available: true } } }),
      coverage({ observed_facts: 0, applicable_facts: 0, measured_facts: 0, measures: { RtgPerSum: { observed: 0, available: false } }, unavailable_reason: 'no_data' }),
    ]
    for (const chartCoverage of cases) {
      const { metadata, snapshot } = embedded(pdfCapture(chartCoverage))
      const state = classifyMeasureCoverage(snapshot.results[marketVolume.id])
      const projection = metadata.charts?.find((entry) => entry.chart_id === marketVolume.id)
      expect(projection?.state).toBe(state.kind)
      // The frozen note is exactly the shared formatter text the card shows.
      expect(projection?.note).toBe(describeMeasureCoverage(snapshot.results[marketVolume.id])?.text ?? null)
    }
  })

  it('keeps a legacy response without metric_coverage as an absent coverage entry', () => {
    const { metadata, snapshot } = embedded(pdfCapture(undefined))
    expect(snapshot.results[marketVolume.id].metric_coverage).toBeUndefined()
    expect(metadata.charts).toEqual(DECLARED)
  })
})

describe('stored snapshot compatibility', () => {
  it('round-trips a v2 artifact metadata with its coverage entries', () => {
    const { snapshot } = embedded(pdfCapture(coverage({ measures: { RtgPerSum: { observed: 4, available: true } } })))
    const stored = parseManagedExportSnapshotMetadata(snapshot.serialized)
    expect(stored?.version).toBe(2)
    expect(stored?.legacy).toBe(false)
    expect(stored?.charts).toEqual(declaredWith(marketVolume.id, 'source_gap', null))
  })

  it('still reads an already-stored v2 artifact whose note was the older short word', () => {
    // A v2 artifact written before the note carried the shared statement text
    // stores a short state word. The reader must not reject or rewrite it.
    const storedV2 = JSON.stringify({
      version: 2,
      dimension_mode: 'brand',
      charts: [
        { chart_id: 'annual-brand-volume', state: 'partial', note: 'Partial coverage' },
        { chart_id: 'annual-brand-share', state: 'unavailable', note: 'No observations' },
        { chart_id: 'duration-mix', state: 'absent', note: null },
      ],
    })
    const stored = parseManagedExportSnapshotMetadata(storedV2)
    expect(stored?.version).toBe(2)
    expect(stored?.legacy).toBe(false)
    expect(stored?.charts).toEqual([
      { chart_id: 'annual-brand-volume', state: 'partial', note: 'Partial coverage' },
      { chart_id: 'annual-brand-share', state: 'unavailable', note: 'No observations' },
      { chart_id: 'duration-mix', state: 'absent', note: null },
    ])
  })

  it('reads a stored v1 artifact as legacy coverage instead of throwing', () => {
    const v1 = JSON.stringify({ version: 1, dimension_mode: 'brand', labels: { measure: 'Рейтинг' } })
    const stored = parseManagedExportSnapshotMetadata(v1)
    expect(stored).toEqual({ version: 1, legacy: true, charts: [] })
    // A v1 artifact states no chart state, so nothing is invented from it.
    expect(stored?.charts).toHaveLength(0)
  })

  it('reports a malformed stored payload as unreadable, never as an exception', () => {
    expect(parseManagedExportSnapshotMetadata('not json')).toBeNull()
    expect(parseManagedExportSnapshotMetadata('null')).toBeNull()
    expect(parseManagedExportSnapshotMetadata(JSON.stringify({ version: 2, charts: 'nope' }))).toBeNull()
    expect(parseManagedExportSnapshotMetadata(JSON.stringify({ version: 2, charts: [{ chart_id: 1 }] }))).toBeNull()
  })

  it('projects a transitional coverage object that omits applicable_facts as absent, keeping v2 readable', () => {
    // An earlier API build serialised a coverage object with no
    // `applicable_facts`. The capture must project it as an absent entry (never
    // complete, never a `NaN` note), and a stored v2 snapshot carrying that entry
    // must still round-trip through the shared reader.
    const transitional = {
      observed_facts: 3,
      measured_facts: 1,
      missing_dimension_facts: 0,
      ratio_observed_weeks: null,
      measures: { RtgPerSum: { observed: 2, available: true } },
    } as unknown as MeasureCoverage
    const { metadata, snapshot } = embedded(pdfCapture(transitional))
    expect(metadata.version).toBe(2)
    expect(metadata.charts).toEqual(declaredWith(marketVolume.id, 'absent', null))
    expect(JSON.stringify(metadata)).not.toContain('NaN')

    const stored = parseManagedExportSnapshotMetadata(snapshot.serialized)
    expect(stored?.version).toBe(2)
    expect(stored?.legacy).toBe(false)
    expect(stored?.charts).toEqual(declaredWith(marketVolume.id, 'absent', null))
  })
})
