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
  coverageNote,
  describeMeasureCoverage,
} from '../managedMetricCoverage'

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
    expect(metadata.charts).toEqual(declaredWith(marketVolume.id, 'partial', 'Partial coverage'))
    expect(metadata.charts?.every((entry) => Object.keys(entry).sort().join() === 'chart_id,note,state')).toBe(true)
    // The frozen results still carry the raw response evidence unchanged.
    expect(snapshot.results[marketVolume.id].metric_coverage).toEqual(
      coverage({ measures: { RtgPerSum: { observed: 4, available: true } } }),
    )
  })

  it('lists each chart coverage state in declared order, including a complete one', () => {
    const { metadata } = embedded(pdfCapture(coverage()))
    expect(metadata.charts).toEqual(declaredWith(marketVolume.id, 'complete', 'Complete coverage'))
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
    expect(metadata.charts).toEqual(declaredWith(marketVolume.id, 'unavailable', 'No observations'))
    expect(JSON.stringify(metadata)).not.toContain('"note":"0"')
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
    expect(metadata.charts).toEqual([{ chart_id: marketVolume.id, state: 'unavailable', note: 'No observations' }])
  })

  it('carries the same coverage statement in a single-chart PNG projection', () => {
    const { metadata } = embedded(pngCapture(coverage({ measures: { RtgPerSum: { observed: 4, available: true } } })))
    expect(metadata.charts).toEqual([{ chart_id: marketVolume.id, state: 'partial', note: 'Partial coverage' }])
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
      expect(projection?.note).toBe(coverageNote(state))
      expect(describeMeasureCoverage(snapshot.results[marketVolume.id])?.label).toBe(projection?.note)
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
    expect(stored?.charts).toEqual(declaredWith(marketVolume.id, 'partial', 'Partial coverage'))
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
})