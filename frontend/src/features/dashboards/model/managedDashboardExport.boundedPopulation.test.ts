/**
 * Task 250 — the dense managed dashboard exports a readable, bounded document.
 *
 * Phase 1 recorded the pre-fix boundary on this same RECONSTRUCTED capture
 * (`frontend/src/test/managedExportDenseCapture.json`, SHA-256
 * `0c1de5101a2a30d190f60e3ef655caa1b55590836eda2b4aed83332ad654c445`):
 * `exportManagedDashboardPdf` returned `{ ok: false, reason: 'render_failed' }`
 * with **zero** render-port calls, before any `Plotly.toImage`, because the
 * pre-render readability gate cannot place a 209-brand figure at the 9 pt floor.
 *
 * These tests drive the PUBLIC command over the real orchestrator, compiler and
 * page planner with only the render/encode ports faked, exactly as
 * `managedDashboardExport.onePlan.test.ts` does. The fix renders one image per
 * family over the largest population that clears the derived page ceiling and
 * states the retained population in the caption.
 */
import { readFileSync } from 'node:fs'
import { beforeEach, describe, expect, it } from 'vitest'
import { getAuthenticatedSessionAuthority, beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import type { ManagedExportCaptureInput } from './managedDashboardExportSnapshot'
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
import {
  MANAGED_PDF_DOCUMENT_TITLE,
  MANAGED_PDF_TYPE,
  managedFigureSmallestTextPx,
  managedPdfSnapshotContext,
  planManagedPdfPages,
} from './managedDashboardPdfPlan'
import { REAL_CHART_IDS, REAL_SECTIONS, realDenseCapture } from '../../../test/managedExportRealFixture'

const FIXTURE = 'src/test/managedExportDenseCapture.json'
const VIEWPORT = { width: 1600, height: 650 }
const PNG_URL = 'data:image/png;base64,iVBORw0KGgo='
const PDF_BLOB = new Blob([new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, 1, 2, 3, 4])], { type: 'application/pdf' })

/** The reconstructed 209-brand capture, admitted under the current test session. */
function denseCapture(): ManagedExportCaptureInput {
  const capture = JSON.parse(readFileSync(FIXTURE, 'utf8')) as ManagedExportCaptureInput
  capture.actorId ||= 'actor-1'
  // A static fixture keeps the session revision it was recorded under; admit it
  // under the live test session exactly as the generator does for the artifact.
  capture.sessionRevision = getAuthenticatedSessionAuthority().revision
  return capture
}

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

/** The declared section heading of a chart, or `null` when its row has none. */
function headingOf(capture: ManagedExportCaptureInput, sectionId: string): string | null {
  return capture.binding.snapshot.layout.sections.find((section) => section.id === sectionId)?.heading ?? null
}

beforeEach(() => { beginAuthenticatedSession() })

describe('task 250 — bounded population for a dense managed dashboard', () => {
  it('renders one readable image per family and states the retained population', async () => {
    const capture = denseCapture()
    const projection = captureManagedExportSnapshot(capture, { kind: 'pdf' })
    if (!('snapshot' in projection)) throw new Error('the dense capture was refused')

    const { result, renders, encodeRequests } = await exportPdf(capture)
    if (!result.ok) throw new Error(`dense export refused: ${result.reason} — ${result.message}`)

    // ONE image per declared family, in declared order.
    const chartIds = projection.snapshot.positions.filter((p) => p.kind === 'chart').map((p) => p.chartId)
    expect(renders.map((render) => render.chartId)).toEqual(chartIds)
    expect(renders).toHaveLength(11)
    expect(encodeRequests).toHaveLength(1)
    expect(encodeRequests[0].images).toHaveLength(renders.length)

    // Every image is at or below the ceiling derived from the page planner's own
    // numbers for that chart's section heading.
    for (const render of renders) {
      const position = projection.snapshot.positions.find((p) => p.chartId === render.chartId)
      const heading = headingOf(capture, position?.sectionId ?? '')
      const ceiling = managedPdfImageHeightCeilingPx(position?.label ?? '', heading, MANAGED_PDF_FIGURE_TYPE)
      expect(render.height).toBeLessThanOrEqual(ceiling)
    }

    // The derived population per family is the largest that clears that ceiling;
    // it is stated in the caption, with exactly what is omitted.
    const expected: Record<string, number> = {
      'annual-brand-volume': 36,
      'annual-brand-share': 37,
      'weekly-brand-comparison': 37,
      'duration-mix': 30,
      'ad-type-mix': 30,
      'distribution-mix': 31,
      'prime-mix': 31,
      'position-mix': 31,
      'weekly-weight-scatter': 31,
    }
    const snapshot = encodeRequests[0].snapshot
    for (const [chartId, shown] of Object.entries(expected)) {
      const label = snapshot.positions.find((p) => p.chartId === chartId)?.label ?? ''
      const hidden = 209 - shown
      if (chartId === 'weekly-weight-scatter') {
        expect(label).toContain(`Labels for top ${shown} of 209 brands (${hidden} unlabelled)`)
      } else {
        expect(label).toContain(`Top ${shown} of 209 brands (${hidden} not shown)`)
      }
    }
    // Unbounded families keep their exact declared caption.
    for (const chartId of ['brand-year-comparison', 'channel-mix']) {
      const original = projection.snapshot.positions.find((p) => p.chartId === chartId)?.label
      expect(snapshot.positions.find((p) => p.chartId === chartId)?.label).toBe(original)
    }

    // The REAL page planner places the bounded document inside the frozen 24-page
    // cap, and every placed image keeps the 9 pt floor at its own real scale.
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

  it('keeps the 30-brand document unchanged: no population note below the ceiling', async () => {
    const capture = realDenseCapture()
    const projection = captureManagedExportSnapshot(capture, { kind: 'pdf' })
    if (!('snapshot' in projection)) throw new Error('the baseline capture was refused')

    const { result, renders, encodeRequests } = await exportPdf(capture)
    if (!result.ok) throw new Error(`baseline export refused: ${result.reason} — ${result.message}`)

    expect(renders.map((render) => render.chartId)).toEqual([...REAL_CHART_IDS])
    expect(renders).toHaveLength(11)

    // Every chart already clears its ceiling, so every caption is the declared
    // label verbatim — no note, no truncation.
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
    const padded = { ...section, heading: REAL_SECTIONS[0].heading + ' ' + 'wide heading '.repeat(400) }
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
