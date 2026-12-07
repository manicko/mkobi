/**
 * Task 250 — the dense managed dashboard exports a readable, bounded document.
 *
 * Phase 1 recorded the pre-fix boundary on the RECONSTRUCTED 209-brand capture:
 * `exportManagedDashboardPdf` returned `{ ok: false, reason: 'render_failed' }`
 * with **zero** render-port calls, before any `Plotly.toImage`, because the
 * pre-render readability gate cannot place a 209-brand figure at the 9 pt floor.
 * The reconstruction source is `.ai/tmp/250/reconstructed-capture-209.json`
 * (SHA-256 `0c1de5101a2a30d190f60e3ef655caa1b55590836eda2b4aed83332ad654c445`);
 * the committed test fixture is the deterministic builder in
 * `managedExportDenseCapture.ts`, which reproduces the same density shape.
 *
 * These tests drive the PUBLIC command over the real orchestrator, compiler and
 * page planner with only the render/encode ports faked, exactly as
 * `managedDashboardExport.onePlan.test.ts` does.
 */
import { beforeEach, describe, expect, it } from 'vitest'
import { getAuthenticatedSessionAuthority, beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import type { ChartResult } from '../../../shared/types/managedDashboard.types'
import { POOLED_OTHERS_GROUP_ID } from '../../../shared/types/managedDashboard.types'
import type { PackageChartDefinition } from '../../../shared/types/api.types'
import type { ManagedExportCaptureInput, ManagedExportSnapshotV1 } from './managedDashboardExportSnapshot'
import { captureManagedExportSnapshot } from './managedDashboardExportSnapshot'
import {
  createManagedExportCommands,
  type ManagedExportCommandResult,
  type ManagedExportJobRefusal,
  type ManagedExportPdfRequest,
  type ManagedExportPngRequest,
  type ManagedExportPorts,
} from './managedDashboardExport'
import { managedPdfImageHeightCeilingPx } from './managedExportRenderPlan'
import {
  CAPTION_CSS_PX_TO_PT,
  MANAGED_PDF_FIGURE_TYPE,
} from './managedExportGeometryPolicy'
import { convertManagedChartPresentation } from '../ui/charts/managedChartConversion'
import {
  MANAGED_PDF_DOCUMENT_TITLE,
  MANAGED_PDF_TYPE,
  managedFigureSmallestTextPx,
  managedPdfSnapshotContext,
  planManagedPdfPages,
} from './managedDashboardPdfPlan'
import { REAL_CHART_IDS, REAL_SECTIONS, realDenseCapture } from '../../../test/managedExportRealFixture'
import {
  DENSE_BRAND_COUNT,
  DENSE_DATE_COUNT,
  DENSE_WEEKLY_ROWS,
  denseManagedCapture,
} from '../../../test/managedExportDenseCapture'

const VIEWPORT = { width: 1600, height: 650 }
const PNG_URL = 'data:image/png;base64,iVBORw0KGgo='
const PDF_BLOB = new Blob([new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, 1, 2, 3, 4])], { type: 'application/pdf' })

/** The ten families that cannot clear the ceiling at the dense population. */
const BOUNDED_CHARTS = [
  'annual-brand-volume', 'annual-brand-share', 'weekly-brand-comparison',
  'duration-mix', 'ad-type-mix', 'distribution-mix', 'prime-mix', 'position-mix',
  'channel-mix', 'weekly-weight-scatter',
] as const

interface Harness {
  ports: ManagedExportPorts
  renders: ManagedExportPngRequest[]
  encodeRequests: ManagedExportPdfRequest[]
}

function harness(): Harness {
  const renders: ManagedExportPngRequest[] = []
  const encodeRequests: ManagedExportPdfRequest[] = []
  const ports: ManagedExportPorts = {
    capture: (input, target) => captureManagedExportSnapshot(input, target),
    render: (request) => { renders.push(request); return Promise.resolve(PNG_URL) },
    encode: (request) => { encodeRequests.push(request); return Promise.resolve(PDF_BLOB) },
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => Date.now(),
    setTimeout: () => 1,
    clearTimeout: () => undefined,
    createArtifactUrl: (blob) => `blob:mkobi/${blob.size}`,
    revokeArtifactUrl: () => undefined,
  }
  return { ports, renders, encodeRequests }
}

function refusal(result: ManagedExportCommandResult): ManagedExportJobRefusal {
  if (result.ok) throw new Error('expected a typed refusal, received an artifact')
  return result
}

async function exportPdf(capture: ManagedExportCaptureInput): Promise<Harness & { result: ManagedExportCommandResult }> {
  const h = harness()
  const result = await createManagedExportCommands(h.ports).exportManagedDashboardPdf({
    capture, viewport: VIEWPORT, sizing: 'content', signal: new AbortController().signal,
  })
  return { ...h, result }
}

function headingOf(capture: ManagedExportCaptureInput, sectionId: string): string | null {
  return capture.binding.snapshot.layout.sections.find((section) => section.id === sectionId)?.heading ?? null
}

function definitionOf(capture: ManagedExportCaptureInput, chartId: string): PackageChartDefinition {
  const definition = capture.binding.snapshot.charts.find((chart) => chart.id === chartId)
  if (!definition) throw new Error(`no definition for ${chartId}`)
  return definition
}

/**
 * The production truncation, mirrored so the maximality check can compile N and
 * N+1 through the REAL compiler: the first `shown` groups in the chart's own
 * order, their rows, and their group-keyed annotations. A group-less total is
 * omitted (it describes the full population).
 */
function truncatedResult(result: ChartResult, shown: number): ChartResult {
  const groups = result.groups.slice(0, shown)
  const ids = new Set(groups.map((group) => group.id))
  return {
    ...result,
    groups,
    rows: result.rows.filter((row) => typeof row.key.group === 'string' && ids.has(row.key.group)),
    annotations: result.annotations.filter((annotation) =>
      typeof annotation.dimensions.group === 'string' && ids.has(annotation.dimensions.group)),
  }
}

/** The settled height a figure compiles to at `width`, with the real seam. */
function compiledHeight(
  capture: ManagedExportCaptureInput,
  snapshot: ManagedExportSnapshotV1,
  chartId: string,
  result: ChartResult,
  width: number,
): { height: number; presentationLimit: string | undefined } {
  const definition = definitionOf(capture, chartId)
  const input = {
    paletteId: snapshot.metadata.palette_id,
    dimensionMode: snapshot.metadata.dimension_mode,
    measureLabel: snapshot.metadata.labels?.measure ?? null,
  }
  const first = convertManagedChartPresentation(
    definition, result, { ...input, viewport: { width, sizing: 'content' } },
    MANAGED_PDF_FIGURE_TYPE, { omitTitle: true },
  ).figure
  const settled = Math.max(1, Math.round(first.layout.height ?? 650))
  const figure = convertManagedChartPresentation(
    definition, result, { ...input, viewport: { width, height: settled } },
    MANAGED_PDF_FIGURE_TYPE, { omitTitle: true },
  ).figure
  return {
    height: Math.max(1, Math.round(figure.layout.height ?? settled)),
    presentationLimit: first.presentationLimit,
  }
}

function shownFromCaption(label: string, cloud: boolean): number {
  const pattern = cloud
    ? / — Labels for top (\d+) of \d+ brands \((\d+) unlabelled\)$/
    : / — Top (\d+) of \d+ brands \((\d+) not shown\)$/
  const match = pattern.exec(label)
  if (!match) throw new Error(`no populated note in ${label}`)
  return Number(match[1])
}

beforeEach(() => { beginAuthenticatedSession() })

describe('task 250 — bounded population for a dense managed dashboard', () => {
  it('renders one readable image per family and states the retained population', async () => {
    const capture = denseManagedCapture()
    const projection = captureManagedExportSnapshot(capture, { kind: 'pdf' })
    if (!('snapshot' in projection)) throw new Error('the dense capture was refused')

    // The builder reproduces the controlled upload's density shape.
    expect(DENSE_BRAND_COUNT).toBe(209)
    expect(DENSE_WEEKLY_ROWS).toBe(233)
    expect(DENSE_DATE_COUNT).toBe(12)

    const { result, renders, encodeRequests } = await exportPdf(capture)
    if (!result.ok) throw new Error(`dense export refused: ${result.reason} — ${result.message}`)

    const chartIds = projection.snapshot.positions.filter((p) => p.kind === 'chart').map((p) => p.chartId)
    expect(renders.map((render) => render.chartId)).toEqual(chartIds)
    expect(renders).toHaveLength(11)
    expect(encodeRequests).toHaveLength(1)
    expect(encodeRequests[0].images).toHaveLength(renders.length)

    const snapshot = encodeRequests[0].snapshot
    for (const render of renders) {
      const position = projection.snapshot.positions.find((p) => p.chartId === render.chartId)
      const heading = headingOf(capture, position?.sectionId ?? '')
      const ceiling = managedPdfImageHeightCeilingPx(position?.label ?? '', heading, MANAGED_PDF_FIGURE_TYPE)
      expect(render.height).toBeLessThanOrEqual(ceiling)
    }

    // Every bounded family states the true retained count, and the retained
    // ChartResult holds exactly those groups in the chart's original order —
    // never a pooled "Others" or any other invented aggregate.
    for (const chartId of BOUNDED_CHARTS) {
      const original = projection.snapshot.results[chartId]
      const bounded = snapshot.results[chartId]
      const label = snapshot.positions.find((p) => p.chartId === chartId)?.label ?? ''
      const cloud = chartId === 'weekly-weight-scatter'
      const shown = shownFromCaption(label, cloud)
      expect(shown).toBeGreaterThan(0)
      expect(shown).toBeLessThan(DENSE_BRAND_COUNT)

      if (cloud) {
        // Every point is retained; only the drawn labels are limited.
        expect(bounded.profile_scatter?.points).toHaveLength(DENSE_BRAND_COUNT)
        expect(bounded.groups).toHaveLength(DENSE_BRAND_COUNT)
        expect(label).toContain(`(${DENSE_BRAND_COUNT - shown} unlabelled)`)
        expect(label).not.toContain('not shown')
        continue
      }
      expect(bounded.groups).toHaveLength(shown)
      expect(bounded.groups.map((group) => group.id))
        .toEqual(original.groups.slice(0, shown).map((group) => group.id))
      expect(bounded.groups.some((group) => group.id === POOLED_OTHERS_GROUP_ID)).toBe(false)
      expect(label).toContain(`(${DENSE_BRAND_COUNT - shown} not shown)`)
    }
    // The family that already fits keeps its declared caption, verbatim.
    const yearPosition = projection.snapshot.positions.find((p) => p.chartId === 'brand-year-comparison')
    expect(snapshot.positions.find((p) => p.chartId === 'brand-year-comparison')?.label).toBe(yearPosition?.label)

    // The REAL page planner places the bounded document inside the frozen cap,
    // and every placed image keeps the 9 pt floor at its own real scale.
    const plan = planManagedPdfPages({
      snapshot,
      binding: capture.binding,
      charts: encodeRequests[0].charts ?? {},
      title: MANAGED_PDF_DOCUMENT_TITLE,
      context: managedPdfSnapshotContext(snapshot),
    })
    if (!plan.ok) throw new Error(`the real page plan refused ${plan.reason}: ${plan.chartCodes.join(',')}`)
    expect(plan.pageCount).toBeLessThanOrEqual(24)
    const placed = plan.pages.flatMap((page) => page.blocks.filter((block) => block.kind === 'chart'))
    expect(placed).toHaveLength(renders.length)
    for (const block of placed) {
      if (block.kind !== 'chart') continue
      const image = block.image
      const ratio = Math.min(
        image.availableWidthPt / image.sourceWidth,
        image.availableHeightPt / image.sourceHeight,
      )
      expect(image.scaledLabelPt).toBeCloseTo(
        managedFigureSmallestTextPx(MANAGED_PDF_FIGURE_TYPE) * CAPTION_CSS_PX_TO_PT * ratio, 9,
      )
      expect(image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
    }
  })

  it('reports the MAXIMAL readable population: N fits and N+1 does not', async () => {
    const capture = denseManagedCapture()
    const projection = captureManagedExportSnapshot(capture, { kind: 'pdf' })
    if (!('snapshot' in projection)) throw new Error('the dense capture was refused')
    const { renders, encodeRequests } = await exportPdf(capture)
    const snapshot = encodeRequests[0].snapshot

    // One legend/trace family and one row-per-brand family.
    for (const chartId of ['annual-brand-volume', 'duration-mix']) {
      const position = projection.snapshot.positions.find((p) => p.chartId === chartId)
      const label = snapshot.positions.find((p) => p.chartId === chartId)?.label ?? ''
      const shown = shownFromCaption(label, false)
      const ceiling = managedPdfImageHeightCeilingPx(
        position?.label ?? '', headingOf(capture, position?.sectionId ?? ''), MANAGED_PDF_FIGURE_TYPE,
      )
      const width = renders.find((render) => render.chartId === chartId)?.width
      if (width === undefined) throw new Error(`no render width for ${chartId}`)
      const original = projection.snapshot.results[chartId]

      const atN = compiledHeight(capture, projection.snapshot, chartId, truncatedResult(original, shown), width)
      expect(atN.presentationLimit).toBeUndefined()
      expect(atN.height).toBeLessThanOrEqual(ceiling)

      expect(shown + 1).toBeLessThan(DENSE_BRAND_COUNT)
      const atNPlusOne = compiledHeight(capture, projection.snapshot, chartId, truncatedResult(original, shown + 1), width)
      // N+1 must NOT be readable: either it is taller than the ceiling, or the
      // complete-label layout is refused. This stops a future refactor from
      // silently under-claiming the population.
      expect(atNPlusOne.height > ceiling || atNPlusOne.presentationLimit !== undefined).toBe(true)
    }
  })

  it('keeps the 30-brand document unchanged: no population note below the ceiling', async () => {
    const capture = realDenseCapture()
    const projection = captureManagedExportSnapshot(capture, { kind: 'pdf' })
    if (!('snapshot' in projection)) throw new Error('the baseline capture was refused')

    const { result, renders, encodeRequests } = await exportPdf(capture)
    if (!result.ok) throw new Error(`baseline export refused: ${result.reason} — ${result.message}`)

    expect(renders.map((render) => render.chartId)).toEqual([...REAL_CHART_IDS])
    expect(renders).toHaveLength(11)

    const snapshot = encodeRequests[0].snapshot
    for (const position of projection.snapshot.positions) {
      const bounded = snapshot.positions.find((entry) => entry.chartId === position.chartId)
      expect(bounded?.label).toBe(position.label)
      expect(position.label).not.toContain(' of 209 brands')
    }
    expect(renders.every((render) => render.figure.data !== undefined)).toBe(true)
  })

  it('refuses a family whose smallest population cannot fit with the readability reason', async () => {
    const base = realDenseCapture()
    const section = base.binding.snapshot.layout.sections[0]
    // A heading long enough to consume the whole page leaves zero room for any
    // image: even a one-brand population cannot clear the floor.
    const padded = { ...section, heading: (REAL_SECTIONS[0].heading ?? '') + ' ' + 'wide heading '.repeat(400) }
    const capture: ManagedExportCaptureInput = {
      ...base,
      binding: {
        ...base.binding,
        snapshot: {
          ...base.binding.snapshot,
          layout: {
            ...base.binding.snapshot.layout,
            sections: [padded, ...base.binding.snapshot.layout.sections.slice(1)],
          },
        },
      },
    }

    const { result, renders, encodeRequests } = await exportPdf(capture)
    expect(refusal(result).reason).toBe('readability_limit')
    expect(refusal(result).message).toContain('too large to print legibly')
    expect(renders).toHaveLength(0)
    expect(encodeRequests).toHaveLength(0)
  })
})
