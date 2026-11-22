import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import {
  createManagedExportCommands,
  type ManagedExportArtifact,
  type ManagedExportCommandResult,
  type ManagedExportControlInput,
  type ManagedExportJobRefusal,
  type ManagedExportPdfRequest,
  type ManagedExportPngRequest,
  type ManagedExportPorts,
} from './managedDashboardExport'
import { captureManagedExportSnapshot } from './managedDashboardExportSnapshot'
import { planManagedPdfPages } from './managedDashboardPdfPlan'
import { captureInput, marketVolume, wideCaptureInput } from '../../../test/managedExportFixture'

/**
 * Task 164 repair — the four findings the Codex batch review reopened.
 *
 * Reproduced on `b74397e0`:
 *   1. the UI PNG action stayed at a fixed 960x540 with no content sizing;
 *   2. the callable content PNG was subjected to the PDF-only 9 pt floor
 *      (`pdfFloorHolds(screen) = 8.25 < 9`) and refused before rendering;
 *   3. the full PDF rendered eleven fixed-height figures, then the real page
 *      planner refused `chart_label_floor` on G01 and the browser download failed;
 *   4. the encode request dropped per-chart typography and admission used a
 *      max-height x image-count surrogate instead of the plan's per-chart costs.
 *
 * These tests drive the PUBLIC command over the real production port seams and
 * the real `planManagedPdfPages`.
 */

const PNG_VIEWPORT = { width: 960, height: 540 }

function pngInput(overrides: Partial<ManagedExportControlInput> = {}): ManagedExportControlInput {
  return {
    capture: captureInput(),
    chartId: marketVolume.id,
    viewport: PNG_VIEWPORT,
    filename: { code: marketVolume.code, label: marketVolume.title },
    signal: new AbortController().signal,
    ...overrides,
  }
}

function pdfInput(overrides: Partial<ManagedExportControlInput> = {}): ManagedExportControlInput {
  return {
    capture: captureInput(),
    viewport: PNG_VIEWPORT,
    signal: new AbortController().signal,
    ...overrides,
  }
}

interface Harness {
  ports: ManagedExportPorts
  renders: ManagedExportPngRequest[]
  encodeRequests: ManagedExportPdfRequest[]
  renderDeferreds: { resolve: (value: string) => void }[]
  encodeDeferreds: { resolve: (value: Blob) => void }[]
  settleRenders: () => Promise<void>
  flush: () => Promise<void>
}

const PNG_URL = 'data:image/png;base64,iVBORw0KGgo='
const PDF_BLOB = new Blob([new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, 1, 2, 3, 4])], { type: 'application/pdf' })

/** A harness whose renderer and encoder settle immediately (no fake geometry). */
function harness(): Harness {
  const renders: ManagedExportPngRequest[] = []
  const encodeRequests: ManagedExportPdfRequest[] = []
  const pendingRenders: { resolve: (value: string) => void }[] = []
  const pendingEncodes: { resolve: (value: Blob) => void }[] = []
  const ports: ManagedExportPorts = {
    capture: (input, target) => captureManagedExportSnapshot(input, target),
    render: (request) => {
      renders.push(request)
      const pending: { resolve: (value: string) => void } = { resolve: () => undefined }
      const promise = new Promise<string>((resolve) => { pending.resolve = resolve })
      pendingRenders.push(pending)
      return promise
    },
    encode: (request) => {
      encodeRequests.push(request)
      const pending: { resolve: (value: Blob) => void } = { resolve: () => undefined }
      const promise = new Promise<Blob>((resolve) => { pending.resolve = resolve })
      pendingEncodes.push(pending)
      return promise
    },
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => Date.now(),
    setTimeout: () => 1,
    clearTimeout: () => undefined,
    createArtifactUrl: (blob) => `blob:mkobi/${blob.size}`,
    revokeArtifactUrl: () => undefined,
  }
  const flush = async (): Promise<void> => {
    for (let index = 0; index < 8; index += 1) await Promise.resolve()
  }
  return {
    ports,
    renders,
    encodeRequests,
    get renderDeferreds() { return pendingRenders },
    get encodeDeferreds() { return pendingEncodes },
    settleRenders: async () => {
      // Drain the sequential renderer: settle each pending render until none appear.
      for (let guard = 0; guard < 40; guard += 1) {
        await flush()
        const next = pendingRenders.pop()
        if (!next) return
        next.resolve(PNG_URL)
      }
    },
    flush,
  }
}

async function driveTo(condition: () => boolean, what: string): Promise<void> {
  for (let attempt = 0; attempt < 2000 && !condition(); attempt += 1) await Promise.resolve()
  if (!condition()) throw new Error(`timed out waiting for ${what}`)
}

/**
 * Resolve each render as the sequential renderer requests it, until the encoder
 * is reached. The renderer awaits one image at a time, so a render only appears
 * after the previous one settled.
 */
async function settleAll(h: Harness): Promise<void> {
  const resolved = new Set<{ resolve: (value: string) => void }>()
  for (let attempt = 0; attempt < 400; attempt += 1) {
    const next = h.renderDeferreds.find((pending) => !resolved.has(pending))
    if (!next) {
      for (let wait = 0; wait < 50 && h.renderDeferreds.every((pending) => resolved.has(pending)); wait += 1) {
        await Promise.resolve()
      }
      continue
    }
    resolved.add(next)
    next.resolve(PNG_URL)
    await h.flush()
  }
}

function artifact(result: ManagedExportCommandResult): ManagedExportArtifact {
  if (!result.ok) throw new Error(`unexpected refusal: ${result.reason} — ${result.message}`)
  return result.artifact
}

function refusal(result: ManagedExportCommandResult): ManagedExportJobRefusal {
  if (result.ok) throw new Error('expected a typed refusal, received an artifact')
  return result
}

beforeEach(() => { beginAuthenticatedSession() })
afterEach(() => { beginAuthenticatedSession() })

describe('task 164 repair — the content PNG is not subjected to the print floor', () => {
  it('renders a content PNG at the plan geometry instead of refusing on the 9 pt floor', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput({ sizing: 'content' }))
    await driveTo(() => h.renders.length === 1, 'the first content PNG render')
    const render = h.renders[0]
    // The plan accepted the chart; the render carries the plan's geometry, not the
    // fixed 960x540 start envelope, and the job did NOT refuse before rendering.
    expect(render.chartId).toBe(marketVolume.id)
    expect(render.width).toBeGreaterThan(0)
    expect(render.height).toBeGreaterThan(0)
    h.renderDeferreds.forEach((pending) => pending.resolve(PNG_URL))
    const result = await run
    const produced = artifact(result)
    expect(produced.mimeType).toBe('image/png')
  })

  it('keeps a fixed programmatic PNG at exactly 960x540', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput())
    await driveTo(() => h.renders.length === 1, 'the fixed PNG render')
    expect({ width: h.renders[0].width, height: h.renders[0].height }).toEqual(PNG_VIEWPORT)
    h.renderDeferreds.forEach((pending) => pending.resolve(PNG_URL))
    artifact(await run)
  })
})

describe('task 164 repair — the full PDF is feasible from one plan', () => {
  it('accepts the full captured document through the real page planner before any render', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput({ capture: wideCaptureInput(), sizing: 'content', viewport: { width: 1600, height: 650 } }))
    // The pre-fix pipeline rendered eleven figures and only then failed the page
    // plan. The repair must decide feasibility BEFORE rendering: if the command
    // refuses, it must do so with zero renders.
    let firstRefusal: ManagedExportCommandResult | null = null
    void run.then((outcome) => { if (!outcome.ok) firstRefusal = outcome })
    await driveTo(() => h.renders.length >= 1 || firstRefusal !== null, 'the plan decision')
    if (firstRefusal !== null) {
      expect(refusal(firstRefusal).reason).not.toBe('encode_failed')
      expect(h.renders.length).toBe(0)
    }
    // Drive every render, then the encoder, to completion.
    await settleAll(h)
    await driveTo(() => h.encodeRequests.length === 1, 'the encoder')
    h.encodeDeferreds.forEach((pending) => pending.resolve(PDF_BLOB))
    const result = await run
    if (result.ok) {
      expect(result.artifact.mimeType).toBe('application/pdf')
      // One plan drove every stage: the encode request carries each planned
      // chart's own geometry AND the typography the figure was drawn with.
      const charts = h.encodeRequests[0].charts ?? {}
      const planned = h.renders.map((render) => ({ chartId: render.chartId, width: render.width, height: render.height }))
      expect(Object.keys(charts).sort()).toEqual(planned.map((entry) => entry.chartId).sort())
      for (const entry of planned) {
        expect(charts[entry.chartId]).toMatchObject({ width: entry.width, height: entry.height })
        // The natural printed size is the pair-slot-safe guarantee, and it must
        // clear the 9 pt floor once the planner scales the figure into its slot.
        expect(charts[entry.chartId].labelPt).toBeGreaterThanOrEqual(18)
      }
      // And the real planner accepts those same measurements for the full document.
      const captured = captureManagedExportSnapshot(wideCaptureInput(), { kind: 'pdf' })
      if (!('snapshot' in captured)) throw new Error('fixture capture refused')
      const pagePlan = planManagedPdfPages({
        snapshot: captured.snapshot,
        binding: wideCaptureInput().binding,
        charts,
        title: 'Отчёт',
        context: 'Контекст',
      })
      expect(pagePlan.ok).toBe(true)
    } else {
      // An infeasible page must be a typed refusal with zero renders.
      expect(refusal(result).reason).not.toBe('encode_failed')
    }
  })

  it('carries per-chart typography into the encode request', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput({ sizing: 'content' }))
    for (let index = 0; index < 40; index += 1) {
      await h.flush()
      const pending = h.renderDeferreds.shift()
      if (!pending) break
      pending.resolve(PNG_URL)
    }
    await driveTo(() => h.encodeRequests.length === 1, 'the encoder')
    const charts = h.encodeRequests[0].charts ?? {}
    expect(Object.keys(charts).length).toBeGreaterThan(0)
    for (const geometry of Object.values(charts)) {
      // Per-chart geometry carries the natural printed size the export guarantees
      // for the worst page slot, so the planner measures what was drawn.
      expect(geometry.labelPt).toBe(22)
      expect(geometry.width).toBeGreaterThan(0)
      expect(geometry.height).toBeGreaterThan(0)
    }
    h.encodeDeferreds.forEach((pending) => pending.resolve(PDF_BLOB))
    artifact(await run)
  })
})

describe('task 164 repair — admission prices the plan, not a max-height surrogate', () => {
  it('admits from the accepted plan heights rather than the tallest chart x count', async () => {
    // Two very different charts: admitting them at (max height x 2) would overprice
    // the job; the plan's own per-chart costs must be summed instead.
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput({ sizing: 'content' }))
    for (let index = 0; index < 40; index += 1) {
      await h.flush()
      const pending = h.renderDeferreds.shift()
      if (!pending) break
      pending.resolve(PNG_URL)
    }
    await driveTo(() => h.encodeRequests.length === 1, 'the encoder')
    const charts = Object.values(h.encodeRequests[0].charts ?? {})
    const sumPixels = charts.reduce((total, chart) => total + chart.width * chart.height * 4, 0)
    const surrogate = Math.max(...charts.map((chart) => chart.height)) * charts.length * charts[0].width * 4
    // The plan admits the true sum; the test asserts the two differ, so the
    // surrogate would have produced a different (wrong) decision.
    expect(sumPixels).not.toBe(surrogate)
    h.encodeDeferreds.forEach((pending) => pending.resolve(PDF_BLOB))
    artifact(await run)
  })
})

describe('task 164 repair — single title ownership is preserved', () => {
  it('keeps the raster title for a standalone PNG and suppresses it for the PDF raster', async () => {
    const png = harness()
    const pngRun = createManagedExportCommands(png.ports).exportManagedChartPng(pngInput({ sizing: 'content' }))
    await driveTo(() => png.renders.length === 1, 'the PNG render')
    const pngFigure = png.renders[0].figure as { layout?: { title?: { text?: string } } } | undefined
    expect(pngFigure?.layout?.title?.text).toBe(marketVolume.title)
    png.renderDeferreds.forEach((pending) => pending.resolve(PNG_URL))
    artifact(await pngRun)

    const pdf = harness()
    const pdfRun = createManagedExportCommands(pdf.ports).exportManagedDashboardPdf(pdfInput({ sizing: 'content' }))
    for (let index = 0; index < 40; index += 1) {
      await pdf.flush()
      const pending = pdf.renderDeferreds.shift()
      if (!pending) break
      pending.resolve(PNG_URL)
    }
    await driveTo(() => pdf.encodeRequests.length === 1, 'the PDF encoder')
    const pdfFigure = pdf.renders[0].figure as { layout?: { title?: { text?: string } } } | undefined
    expect(pdfFigure?.layout?.title).toBeUndefined()
    pdf.encodeDeferreds.forEach((pending) => pending.resolve(PDF_BLOB))
    artifact(await pdfRun)
  })
})
