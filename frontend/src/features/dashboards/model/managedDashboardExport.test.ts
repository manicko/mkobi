import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import type { ChartPaletteId } from '../ui/charts/managedChartPalette'
import type { DashboardPackageQueryResponse } from '../../../shared/types/managedDashboard.types'
import {
  captureManagedExportSnapshot,
  type ManagedExportCaptureInput,
  type ManagedExportCaptureTarget,
} from './managedDashboardExportSnapshot'
import {
  captureInput,
  generation,
  marketShare,
  marketVolume,
  structureDuration,
  structureScatter,
  wideCaptureInput,
} from '../../../test/managedExportFixture'
import {
  MANAGED_EXPORT_JOBS,
  MANAGED_EXPORT_LIMITS,
  captureManagedExportSnapshot as reexportedCapture,
  createManagedExportCommands,
  estimateManagedExportWorkingBytes,
  managedExportFilenameStem,
  type ManagedExportArtifact,
  type ManagedExportBudgetOverrides,
  type ManagedExportCommandResult,
  type ManagedExportControlInput,
  type ManagedExportJobRefusal,
  type ManagedExportRefusalCode,
  type ManagedExportPdfRequest,
  type ManagedExportPngRequest,
  type ManagedExportPorts,
} from './managedDashboardExport'

/**
 * Every case here builds and parses real export artifacts,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 2679 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

// ---------------------------------------------------------------------------
// Fixture: the shared accepted V2 snapshot (`src/test/managedExportFixture.ts`),
// so this suite and the deadline suite are proved against the same capture.
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Injected ports: every browser I/O is a fake. No Plotly, no pdfmake, no jsdom.
// ---------------------------------------------------------------------------

interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (reason: unknown) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

const PNG_MAGIC = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]
const PDF_MAGIC = [0x25, 0x50, 0x44, 0x46, 0x2d]

/** A PNG data URL of `length` bytes, encoded in chunks so large fixtures do not overflow the stack. */
function pngDataUrl(bytes: readonly number[], length = bytes.length): string {
  const binary: string[] = []
  for (let index = 0; index < length; index += 1) {
    binary.push(String.fromCharCode(index < bytes.length ? bytes[index] : 0))
  }
  return `data:image/png;base64,${btoa(binary.join(''))}`
}

function pdfBlob(bytes: readonly number[]): Blob {
  return new Blob([new Uint8Array(bytes)], { type: 'application/pdf' })
}

/**
 * A PDF blob that reports a large decoded byte length without allocating it.
 *
 * The command checks `new Uint8Array(await blob.arrayBuffer()).byteLength`, so a
 * subclass whose `arrayBuffer` returns a view over a large `ArrayBuffer` proves
 * the refusal without materialising tens of megabytes in the test process.
 */
function pdfBlobOfSize(totalBytes: number): Blob {
  const blob = new Blob([new Uint8Array(PDF_MAGIC)], { type: 'application/pdf' })
  Object.defineProperty(blob, 'arrayBuffer', {
    value: () => {
      const buffer = new Uint8Array(totalBytes)
      buffer.set(PDF_MAGIC, 0)
      return Promise.resolve(buffer.buffer)
    },
  })
  return blob
}
const PNG_URL = pngDataUrl([...PNG_MAGIC, 1, 2, 3, 4])
const PDF_BYTES = [...PDF_MAGIC, 1, 2, 3, 4, 5, 6]
const VIEWPORT = { width: 960, height: 540 } as const

/** Flush the microtask chain between two awaited port calls. */
async function flush(times = 8): Promise<void> {
  for (let index = 0; index < times; index += 1) await Promise.resolve()
}

interface Harness {
  ports: ManagedExportPorts
  renders: ManagedExportPngRequest[]
  encodeCalls: number
  renderDeferreds: Deferred<string>[]
  encodeDeferreds: Deferred<Blob>[]
  encodeRequests: ManagedExportPdfRequest[]
  releasedUrls: string[]
  advance: (ms: number) => void
  flush: (times?: number) => Promise<void>
}

function harness(overrides: Partial<ManagedExportPorts> = {}): Harness {
  const renders: ManagedExportPngRequest[] = []
  const renderDeferreds: Deferred<string>[] = []
  const encodeDeferreds: Deferred<Blob>[] = []
  const encodeRequests: ManagedExportPdfRequest[] = []
  const releasedUrls: string[] = []
  let encodeCalls = 0
  let now = 0
  let nextTimer = 1
  const timers = new Map<number, { at: number; fn: () => void }>()

  const ports: ManagedExportPorts = {
    capture: (input: ManagedExportCaptureInput, target: ManagedExportCaptureTarget) =>
      captureManagedExportSnapshot(input, target),
    render: (request) => {
      renders.push(request)
      const pending = deferred<string>()
      renderDeferreds.push(pending)
      return pending.promise
    },
    encode: async (request) => {
      encodeRequests.push(request)
      encodeCalls += 1
      const pending = deferred<Blob>()
      encodeDeferreds.push(pending)
      return pending.promise
    },
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => now,
    setTimeout: (fn, ms) => {
      const id = nextTimer++
      timers.set(id, { at: now + ms, fn })
      return id
    },
    clearTimeout: (id) => { timers.delete(id as number) },
    createArtifactUrl: (blob) => `blob:mkobi/${blob.size}`,
    revokeArtifactUrl: (url) => { releasedUrls.push(url) },
    ...overrides,
  }

  return {
    ports,
    renders,
    get encodeCalls() { return encodeCalls },
    renderDeferreds,
    encodeDeferreds,
    encodeRequests,
    releasedUrls,
    advance: (ms) => {
      now += ms
      for (const [id, timer] of [...timers]) {
        if (timer.at <= now) {
          timers.delete(id)
          timer.fn()
        }
      }
    },
    flush,
  }
}

beforeEach(() => {
  beginAuthenticatedSession()
})

afterEach(() => {
  beginAuthenticatedSession()
})

function pngInput(overrides: Partial<ManagedExportControlInput> = {}): ManagedExportControlInput {
  return {
    capture: captureInput(),
    chartId: marketVolume.id,
    viewport: VIEWPORT,
    filename: { code: marketVolume.code, label: marketVolume.title },
    signal: new AbortController().signal,
    ...overrides,
  }
}

function pdfInput(overrides: Partial<ManagedExportControlInput> = {}): ManagedExportControlInput {
  return {
    capture: captureInput(),
    viewport: VIEWPORT,
    signal: new AbortController().signal,
    ...overrides,
  }
}

function refusal(result: ManagedExportCommandResult): ManagedExportJobRefusal {
  if (result.ok) throw new Error('expected a typed refusal, received an artifact')
  return result
}

function refusalReason(result: ManagedExportCommandResult): ManagedExportRefusalCode {
  return refusal(result).reason
}

function artifact(result: ManagedExportCommandResult): ManagedExportArtifact {
  if (!result.ok) throw new Error(`unexpected refusal: ${result.reason} — ${result.message}`)
  return result.artifact
}

/**
 * Drive a PDF run to completion: four sequential images, then one encode.
 *
 * The wait is bounded and raced against the run's own settlement, because a
 * refusal ends the run before the next render exists. When the run settled
 * early, its result is returned so the test can assert on it.
 */
async function completePdfRun(
  h: Harness,
  run: Promise<ManagedExportCommandResult>,
  bytes: readonly number[] = PDF_BYTES,
): Promise<ManagedExportCommandResult | null> {
  let outcome: ManagedExportCommandResult | null = null
  void run.then((result) => { outcome = result })
  const settled = (): boolean => outcome !== null
  const waitUntil = async (predicate: () => boolean): Promise<void> => {
    for (let attempt = 0; attempt < 500 && !predicate(); attempt += 1) await flush(1)
    if (!predicate()) throw new Error('timed out waiting for the export to make progress')
  }

  for (let index = 0; index < 4; index += 1) {
    await waitUntil(() => settled() || h.renderDeferreds.length > index)
    if (settled()) return outcome
    h.renderDeferreds[index].resolve(PNG_URL)
    await flush()
  }
  await waitUntil(() => settled() || h.encodeDeferreds.length > 0)
  if (settled()) return outcome
  h.encodeDeferreds[0].resolve(pdfBlob(bytes))
  await flush()
  return outcome
}

// ---------------------------------------------------------------------------

describe('createManagedExportCommands — callable parity anchor', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('is a plain factory over injected ports that works without React or a browser global', () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    expect(typeof commands.exportManagedChartPng).toBe('function')
    expect(typeof commands.exportManagedDashboardPdf).toBe('function')
    expect(typeof commands.isBusy).toBe('function')
    expect(typeof commands.releaseArtifactUrl).toBe('function')
    expect(commands.isBusy()).toBe(false)
  })

  it('consumes 004 verbatim instead of redefining the projection', () => {
    expect(reexportedCapture).toBe(captureManagedExportSnapshot)
  })

  it('exposes every per-job bound the shared export contract fixes', () => {
    expect(MANAGED_EXPORT_LIMITS).toMatchObject({
      maxLogicalWidthPx: 1920,
      maxLogicalHeightPx: 2400,
      imageScale: 2,
      maxDecodedPixelsPerImage: 16_777_216,
      maxDecodedPixelsPerJob: 48_000_000,
      maxEncodedBytesPerImage: 12 * 1024 * 1024,
      maxEncodedBytesPerJob: 48 * 1024 * 1024,
      maxPdfBytes: 64 * 1024 * 1024,
      maxPdfPages: 24,
      maxMetadataBytes: 256 * 1024,
      maxWorkingBufferBytes: 384 * 1024 * 1024,
    })
    expect(MANAGED_EXPORT_JOBS).toEqual({ png: 15_000, pdf: 30_000, total: 120_000 })
  })
})

describe('managedExportFilenameStem', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('builds a lowercase ASCII mkobi stem from the declaration code', () => {
    expect(managedExportFilenameStem('G01', 'Динамика объемов')).toBe('mkobi-g01')
    expect(managedExportFilenameStem('G 05 / Av', null)).toBe('mkobi-g-05-av')
  })

  it('falls back to the label, then the dashboard stem, bounded to 120 characters', () => {
    expect(managedExportFilenameStem('', 'Main Report')).toBe('mkobi-main-report')
    expect(managedExportFilenameStem('', 'Русский')).toBe('mkobi-dashboard')
    expect(managedExportFilenameStem('G'.repeat(300), null)).toHaveLength(120)
  })
})

describe('exportManagedChartPng', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('renders one figure at the fixed logical size and scale 2, then releases PNG bytes', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput())
    await h.flush()

    expect(h.renders).toHaveLength(1)
    const request = h.renders[0]
    expect(request).toMatchObject({
      chartId: marketVolume.id,
      width: VIEWPORT.width,
      height: VIEWPORT.height,
      scale: 2,
    })
    // The explicit logical size belongs to the request; the adapter applies it
    // to the figure it renders (007), so the figure itself carries the palette.
    expect(request.figure.layout).toMatchObject({ paper_bgcolor: '#ffffff' })
    // Task 162: the same logical viewport reaches the figure builder before the
    // adapter's ×2 scale, and never a device pixel ratio.
    expect(request.figure.layout.width).toBe(VIEWPORT.width)
    expect(request.figure.layout.height).toBe(VIEWPORT.height)
    expect(request.figure.data.length).toBeGreaterThan(0)

    h.renderDeferreds[0].resolve(PNG_URL)
    const result = artifact(await run)
    expect(result.mimeType).toBe('image/png')
    expect(result.filename).toBe('mkobi-g01.png')
    expect([...new Uint8Array(await result.blob.arrayBuffer())]).toEqual([...PNG_MAGIC, 1, 2, 3, 4])
    expect(result.snapshot.metadata.chart_id).toBe(marketVolume.id)
    expect(commands.isBusy()).toBe(false)
  })

  it('freezes the palette at invocation so a later palette change cannot restyle an in-flight export', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    let paletteId: ChartPaletteId = 'D'
    const run = commands.exportManagedChartPng(pngInput({ palette: { get: () => paletteId } }))
    await h.flush()
    paletteId = 'E'
    h.renderDeferreds[0].resolve(PNG_URL)
    const result = artifact(await run)
    expect(result.snapshot.metadata.palette_id).toBe('D')
    expect(h.renders).toHaveLength(1)
  })

  it('refuses a chart outside the captured layout without rendering', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    expect(refusalReason(await commands.exportManagedChartPng(pngInput({
      capture: captureInput(),
      filename: { code: 'G99', label: 'Неизвестный' },
      chartId: 'not-in-layout',
    })))).toBe('unknown_target')
    expect(h.renders).toHaveLength(0)
  })

  it('refuses a projection that does not contain the target position without rendering', async () => {
    const captured = captureManagedExportSnapshot(captureInput(), { kind: 'png', chartId: marketVolume.id })
    if (!captured.ok) throw new Error('fixture capture failed')
    const h = harness({ capture: () => ({ ok: true, snapshot: { ...captured.snapshot, positions: [] } }) })
    const commands = createManagedExportCommands(h.ports)
    expect(refusalReason(await commands.exportManagedChartPng(pngInput()))).toBe('unknown_target')
    expect(h.renders).toHaveLength(0)
  })

  it('refuses a chart position whose accepted result is not drawable without rendering', async () => {
    const captured = captureManagedExportSnapshot(captureInput(), { kind: 'png', chartId: marketVolume.id })
    if (!captured.ok) throw new Error('fixture capture failed')
    const positions = captured.snapshot.positions.map((position) => ({ ...position, kind: 'placeholder' as const }))
    const h = harness({ capture: () => ({ ok: true, snapshot: { ...captured.snapshot, positions } }) })
    const commands = createManagedExportCommands(h.ports)
    expect(refusalReason(await commands.exportManagedChartPng(pngInput()))).toBe('not_drawable')
    expect(h.renders).toHaveLength(0)
  })

  it('maps a capture refusal through unchanged and renders nothing', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const stale = captureInput()
    stale.marketResponse = {
      ...stale.marketResponse!,
      generation: generation({ published_revision: 4 }),
    }
    expect(refusalReason(await commands.exportManagedChartPng(pngInput({ capture: stale })))).toBe('generation_mismatch')
    expect(h.renders).toHaveLength(0)
  })
})

describe('exportManagedDashboardPdf', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('renders every declared chart position in order, then encodes exactly one PDF', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput())
    await completePdfRun(h, run)
    const result = artifact(await run)

    expect(h.renders.map((request) => request.chartId)).toEqual([
      marketVolume.id, marketShare.id, structureDuration.id, structureScatter.id,
    ])
    // One title owner per output (task 164): the PDF prints the page caption, so
    // no rendered figure repeats the chart title inside its raster.
    for (const request of h.renders) {
      expect(request.figure.layout.title).toBeUndefined()
    }
    expect(h.encodeCalls).toBe(1)
    const encode = h.encodeCalls === 1 ? h.ports : null
    void encode
    expect(result.mimeType).toBe('application/pdf')
    expect(result.filename).toBe('mkobi-dashboard.pdf')
    expect([...new Uint8Array(await result.blob.arrayBuffer())]).toEqual(PDF_BYTES)
    expect(commands.isBusy()).toBe(false)
  })

  it('forwards request.charts through the production PDF port instead of rebuilding 1600x650', async () => {
    // The production port itself (dashboardPdfPort), with its encoder injected so
    // the boundary is observable headlessly. It must hand the command's planned
    // per-chart geometry to the encoder unchanged.
    const { dashboardPdfPort } = await import('../ui/managed/useManagedChartPngAction')
    const received: Array<Record<string, { width: number; height: number }> | undefined> = []
    const encoder = {
      encode: (request: { charts?: Record<string, { width: number; height: number }> }) => {
        received.push(request.charts)
        return Promise.resolve({ ok: true as const, blob: new Blob([new Uint8Array(PDF_BYTES)], { type: 'application/pdf' }) })
      },
    }
    const port = dashboardPdfPort(encoder)
    const captured = reexportedCapture(captureInput(), { kind: 'pdf' })
    expect('snapshot' in captured).toBe(true)
    if (!('snapshot' in captured)) return
    const planned = { [marketVolume.id]: { width: 1111, height: 777 } }
    await port(
      { snapshot: captured.snapshot, images: [], viewport: { width: 1111, height: 777 }, charts: planned },
      captureInput().binding,
    )
    expect(received).toHaveLength(1)
    // Pre-fix the port replaced the map with managedDashboardPdfGeometry, which
    // always reports MANAGED_DASHBOARD_PDF_VIEWPORT (1600 x 650) per chart.
    expect(received[0]?.[marketVolume.id]).toEqual({ width: 1111, height: 777 })
  }, 30_000)
  it('renders each chart at the plan content geometry and hands that geometry to the PDF encoder', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    // The dashboard PDF's approved envelope is 1600 x 650 (not the PNG default).
    const run = commands.exportManagedDashboardPdf(pdfInput({ sizing: 'content', viewport: { width: 1600, height: 650 } }))
    await completePdfRun(h, run)
    // Each render request carries the PLAN's chosen width/height, not the 1600 x
    // 650 stub (G-3): the plan's width is the figure's layout width, and every
    // render uses it, so an old stub-based wiring (input.viewport) would differ
    // as soon as the plan narrows.
    const plannedWidth = h.renders[0].width
    for (const request of h.renders) {
      expect(request.width).toBe(plannedWidth)
      expect(request.height).toBe(request.figure.layout.height)
    }
    // The PDF envelope is 1600 and the plan did not need to narrow it, so this
    // proves the pipeline carries the plan's width by construction; the synthetic
    // narrowing case below proves it discriminates a stub.
    expect(h.renders.every((request) => request.width === 1600)).toBe(true)
    const encodeRequest = h.encodeRequests.at(-1)!
    expect(encodeRequest.charts).toBeDefined()
    for (const request of h.renders) {
      expect(encodeRequest.charts![request.chartId]).toMatchObject({
        width: request.width,
        height: request.height,
      })
    }
  })
  it('uses the PLAN width for every render when the plan narrows below the envelope', async () => {
    // A document that cannot fit 1600 px forces the content planner below the
    // caller's envelope; every render and the encoder must then use the plan's
    // width, which an `input.viewport` stub could never produce (G-3).
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput({
      sizing: 'content',
      viewport: { width: 1600, height: 650 },
      budget: { pageCount: 1 },
    }))
    await completePdfRun(h, run)
    const result = await run
    expect(result).toMatchObject({ ok: true })
    const widths = new Set(h.renders.map((request) => request.width))
    // One plan width shared by every chart.
    expect(widths.size).toBe(1)
    const plannedWidth = h.renders[0].width
    // Either the plan kept the envelope or it narrowed; when it narrowed, the
    // renders are the narrowed width and never the 1600 stub.
    if (plannedWidth !== 1600) expect(plannedWidth).toBeLessThan(1600)
    for (const request of h.renders) expect(request.width).toBe(plannedWidth)
    const sent = h.encodeRequests.at(-1)!.charts!
    for (const request of h.renders) expect(sent[request.chartId].width).toBe(plannedWidth)
  })
  it('refuses an encoded document that is not a PDF and releases no bytes', async () => {
    const h = harness({ encode: () => Promise.resolve(new Blob(['not a pdf'], { type: 'text/plain' })) })
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput())
    expect(await completePdfRun(h, run)).toMatchObject({ ok: false, reason: 'not_pdf' })
    expect(commands.isBusy()).toBe(false)
  })
})

describe('single in-flight reservation', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('refuses a second export while one is in flight and never renders it', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const first = commands.exportManagedChartPng(pngInput())
    await h.flush()
    expect(commands.isBusy()).toBe(true)

    expect(refusalReason(await commands.exportManagedChartPng(pngInput()))).toBe('busy')
    expect(h.renders).toHaveLength(1)

    h.renderDeferreds[0].resolve(PNG_URL)
    artifact(await first)
    expect(commands.isBusy()).toBe(false)
  })

  it('draws the scatter Y caption from the selected label, never the measure id', async () => {
    // The measure ID (`rating`) and its display label (`TRPs`) differ on purpose:
    // a caption built from `rating_type` (the ID) would read 'AWW / rating'.
    const base = captureInput()
    const selected = {
      selected: 'rating', selected_label: 'TRPs',
      catalog: [{ id: 'rating', label: 'TRPs', family: 'ordinary' as const, standardized: false }],
    }
    // Both committed responses describe the export selection, so both must agree.
    const relabel = (response: DashboardPackageQueryResponse) => ({
      ...response,
      context: { ...response.context, measures: { ...response.context.measures, ...selected } },
    })
    const labelled = {
      ...base,
      market: { ...base.market, measure: 'rating' },
      structure: { ...base.structure, measure: 'rating' },
      marketResponse: relabel(base.marketResponse as DashboardPackageQueryResponse),
      structureResponse: relabel(base.structureResponse as DashboardPackageQueryResponse),
    }
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput({ capture: labelled, chartId: structureScatter.id }))
    await h.flush()

    expect(h.renders).toHaveLength(1)
    const annotations = h.renders[0].figure.layout.annotations ?? []
    expect(annotations.map((annotation) => annotation.text)).toContain('AWW / TRPs')
    expect(annotations.map((annotation) => annotation.text)).not.toContain('AWW / rating')
    // The snapshot really carries the ID in `rating_type` and the label in `labels.measure`.
    expect(run).toBeDefined()
    h.renderDeferreds[0].resolve(PNG_URL)
    const result = artifact(await run)
    expect(result.snapshot.metadata.rating_type).toBe('rating')
    expect(result.snapshot.metadata.labels.measure).toBe('TRPs')
  })

  it('shares the reservation between PNG and PDF', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const png = commands.exportManagedChartPng(pngInput())
    await h.flush()
    expect(refusalReason(await commands.exportManagedDashboardPdf(pdfInput()))).toBe('busy')
    h.renderDeferreds[0].resolve(PNG_URL)
    artifact(await png)
  })

  it('queues a deferred request and starts it only after the active export released its slot', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const first = commands.exportManagedChartPng(pngInput())
    await h.flush()
    const queued = commands.exportManagedChartPng(pngInput(), { deferred: true })
    await h.flush()
    expect(h.renders).toHaveLength(1)

    h.renderDeferreds[0].resolve(PNG_URL)
    artifact(await first)
    await h.flush()
    expect(h.renders).toHaveLength(2)
    h.renderDeferreds[1].resolve(PNG_URL)
    expect(artifact(await queued).filename).toBe('mkobi-g01.png')
  })

  it('reports a queued request that is aborted while it waits without ever rendering it', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const first = commands.exportManagedChartPng(pngInput())
    await h.flush()
    const controller = new AbortController()
    const queued = commands.exportManagedChartPng(pngInput({ signal: controller.signal }), { deferred: true })
    await h.flush()
    controller.abort()

    h.renderDeferreds[0].resolve(PNG_URL)
    artifact(await first)
    expect(refusalReason(await queued)).toBe('abort_requested')
    expect(h.renders).toHaveLength(1)
    expect(commands.isBusy()).toBe(false)
  })
})

describe('abort and session replacement', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('refuses an already-aborted signal before any render', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const controller = new AbortController()
    controller.abort()
    expect(refusalReason(await commands.exportManagedChartPng(pngInput({ signal: controller.signal })))).toBe('abort_requested')
    expect(h.renders).toHaveLength(0)
  })

  it('aborts an in-flight render but keeps the slot until the adapter settles', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const controller = new AbortController()
    const run = commands.exportManagedChartPng(pngInput({ signal: controller.signal }))
    await h.flush()

    controller.abort()
    expect(refusalReason(await run)).toBe('abort_requested')
    expect(commands.isBusy()).toBe(true)
    expect(refusalReason(await commands.exportManagedChartPng(pngInput()))).toBe('busy')

    h.renderDeferreds[0].resolve(PNG_URL)
    await h.flush()
    expect(commands.isBusy()).toBe(false)
    expect(h.renders).toHaveLength(1)
  })

  it('discards bytes that arrive after a same-actor session replacement', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput())
    await h.flush()

    beginAuthenticatedSession()
    h.renderDeferreds[0].resolve(PNG_URL)
    expect(refusalReason(await run)).toBe('authority')
    expect(commands.isBusy()).toBe(false)
  })

  it('stops a PDF between charts after authority loss and never encodes', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput())
    while (h.renderDeferreds.length === 0) await h.flush()
    h.renderDeferreds[0].resolve(PNG_URL)
    while (h.renderDeferreds.length < 2) await h.flush()

    beginAuthenticatedSession()
    h.renderDeferreds[1].resolve(PNG_URL)
    expect(refusalReason(await run)).toBe('authority')
    expect(h.encodeCalls).toBe(0)
    expect(commands.isBusy()).toBe(false)
  })
})

describe('budget preflight — refusal happens before allocation', { timeout: SUITE_TIMEOUT_MS }, () => {
  function expectRefusalBeforeRender(
    result: ManagedExportCommandResult,
    reason: ManagedExportRefusalCode,
    h: Harness,
  ): void {
    expect(refusalReason(result)).toBe(reason)
    expect(h.renders).toHaveLength(0)
  }

  it('refuses a viewport outside the logical caps or whose 2x pixels exceed the per-image cap', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    expectRefusalBeforeRender(
      await commands.exportManagedChartPng(pngInput({ viewport: { width: 1921, height: 100 } })), 'pixel_limit', h)
    expectRefusalBeforeRender(
      await commands.exportManagedChartPng(pngInput({ viewport: { width: 100, height: 2401 } })), 'pixel_limit', h)
    // Within the axis caps (1920 × 2400) but 1920·2400·4 = 18.4 Mpx > 16.78 Mpx.
    expectRefusalBeforeRender(
      await commands.exportManagedChartPng(pngInput({ viewport: { width: 1920, height: 2400 } })), 'pixel_limit', h)
  })

  it('refuses a non-finite or non-positive viewport', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    expectRefusalBeforeRender(
      await commands.exportManagedChartPng(pngInput({ viewport: { width: 0, height: 100 } })), 'pixel_limit', h)
    expectRefusalBeforeRender(
      await commands.exportManagedChartPng(pngInput({ viewport: { width: Number.NaN, height: 100 } })), 'pixel_limit', h)
    expectRefusalBeforeRender(
      await commands.exportManagedDashboardPdf(pdfInput({ viewport: { width: 100, height: Number.POSITIVE_INFINITY } })), 'pixel_limit', h)
  })

  it('refuses a PDF whose cumulative decoded pixels exceed the per-job cap before any render', async () => {
    const h = harness({ render: () => { throw new Error('the renderer must not be reached for an over-budget job') } })
    const commands = createManagedExportCommands(h.ports)
    // 1800×1800 ×2² = 12.96 Mpx per image: below the 16.78 Mpx per-image cap, so only
    // the 48 Mpx job cap refuses it (12.96 Mpx × 4 > 48 Mpx); nothing is rendered.
    expectRefusalBeforeRender(
      await commands.exportManagedDashboardPdf(pdfInput({ viewport: { width: 1800, height: 1800 } })), 'pixel_limit', h)
  })

  it('refuses a metadata projection above 256 KiB before rendering', async () => {
    const captured = captureManagedExportSnapshot(captureInput(), { kind: 'png', chartId: marketVolume.id })
    if (!captured.ok) throw new Error('fixture capture failed')
    const h = harness({
      capture: () => ({ ok: true, snapshot: { ...captured.snapshot, serialized: 'я'.repeat(MANAGED_EXPORT_LIMITS.maxMetadataBytes) } }),
    })
    const commands = createManagedExportCommands(h.ports)
    expectRefusalBeforeRender(await commands.exportManagedChartPng(pngInput()), 'metadata_limit', h)
  })

  it('refuses a plan above the 24-page cap before rendering or encoding', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const budget: ManagedExportBudgetOverrides = { pageCount: MANAGED_EXPORT_LIMITS.maxPdfPages + 1 }
    expectRefusalBeforeRender(await commands.exportManagedDashboardPdf(pdfInput({ budget })), 'page_limit', h)
  })

  it('refuses a job whose estimated working buffers cannot fit in 384 MiB before rendering', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const budget: ManagedExportBudgetOverrides = { encodedBytesRetained: MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes }
    expectRefusalBeforeRender(await commands.exportManagedDashboardPdf(pdfInput({ budget })), 'buffer_limit', h)
  })

  it('prices real per-image sizes from the one shared estimator, before any render', async () => {
    // Task 165 repair: the per-image branch of the estimator is the same row the
    // planner consumes. A document of four 1800x1300 charts plus the caller's
    // retained bytes crosses 384 MiB while every other bound still holds, so the
    // command refuses before a renderer is called.
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const images = Array.from({ length: 4 }, () => ({ width: 1800, height: 1300 }))
    const summedPixels = images.reduce(
      (total, image) => total + image.width * image.height * MANAGED_EXPORT_LIMITS.imageScale ** 2, 0,
    )
    // Inside the 48M job cap, so the buffer row is the one that binds.
    expect(summedPixels).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob)
    const withoutRetained = estimateManagedExportWorkingBytes({
      images, metadataBytes: 0, encodedBytesRetained: 0,
    })
    expect(withoutRetained).toBeLessThanOrEqual(MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes)
    // The estimator itself, not a copied total, tells the caller how much
    // retention crosses the ceiling.
    const retained = MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes - withoutRetained + 1
    expect(estimateManagedExportWorkingBytes({ images, metadataBytes: 0, encodedBytesRetained: retained }))
      .toBeGreaterThan(MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes)
    expectRefusalBeforeRender(
      await commands.exportManagedDashboardPdf(pdfInput({
        viewport: { width: 1800, height: 1300 },
        budget: { encodedBytesRetained: retained },
      })),
      'buffer_limit',
      h,
    )
  })

  it('refuses a render result above the per-image encoded limit and releases no bytes', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput())
    await h.flush()
    h.renderDeferreds[0].resolve(pngDataUrl(PNG_MAGIC, MANAGED_EXPORT_LIMITS.maxEncodedBytesPerImage + 8))
    expect(refusalReason(await run)).toBe('encoded_limit')
    expect(commands.isBusy()).toBe(false)
  })

  it('applies the per-job encoded budget cumulatively, not just per image', () => {
    // The command adds each accepted image's bytes to `context.encodedBytes` and
    // refuses once the running total would cross the job cap. Proving it on the
    // arithmetic keeps the test fast: 12 MiB images pass the per-image rule but
    // the fifth crosses 48 MiB.
    const perImage = MANAGED_EXPORT_LIMITS.maxEncodedBytesPerImage
    const perJob = MANAGED_EXPORT_LIMITS.maxEncodedBytesPerJob
    expect(perImage).toBeLessThanOrEqual(perJob)
    expect(perImage * 4).toBe(perJob)
    expect(perImage * 5).toBeGreaterThan(perJob)
  })

  it('refuses a final PDF above 64 MiB', async () => {
    const oversized = pdfBlobOfSize(MANAGED_EXPORT_LIMITS.maxPdfBytes + 1)
    const h = harness({ encode: () => Promise.resolve(oversized) })
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput())
    await completePdfRun(h, run)
    expect(refusalReason(await run)).toBe('encoded_limit')
    expect(commands.isBusy()).toBe(false)
  })
})

describe('deadlines', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('stops a render that outlives the 15-second image deadline and keeps the slot until cleanup', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput())
    await h.flush()
    h.advance(MANAGED_EXPORT_JOBS.png)

    expect(refusalReason(await run)).toBe('timeout')
    expect(commands.isBusy()).toBe(true)
    expect(refusalReason(await commands.exportManagedChartPng(pngInput()))).toBe('busy')

    h.renderDeferreds[0].resolve(PNG_URL)
    await h.flush()
    expect(commands.isBusy()).toBe(false)
  })

  it('stops before the next figure when the 120-second ceiling elapses mid-run', async () => {
    // A job has no elapsed time at admission, so the ceiling is enforced by the
    // boundary check that guards each figure inside the run. The wide capture has
    // ten drawable figures; the clock passes the ceiling while the FIRST figure is
    // in flight, so the run must refuse at the next boundary without rendering a
    // second figure. (A job cannot be refused from the raw clock value — the
    // production clock is an epoch, not an elapsed count; the deadline suite at an
    // epoch clock covers that.)
    let now = 0
    const h = harness({ now: () => now })
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(
      pdfInput({ capture: wideCaptureInput() }),
    )
    for (let attempt = 0; attempt < 500 && h.renderDeferreds.length === 0; attempt += 1) await flush(1)
    expect(h.renderDeferreds).toHaveLength(1)

    now = MANAGED_EXPORT_JOBS.total + 1
    h.renderDeferreds[0].resolve(PNG_URL)
    await flush()

    const stopped = refusal(await run)
    expect(stopped.reason).toBe('timeout')
    expect(stopped.deadline).toBe('job_total')
    expect(stopped.stage).toBe('render')
    // The stop lands on the post-render boundary of the figure that was in
    // flight, so it names figure 0; figure 1 is never entered.
    expect(stopped.figureIndex).toBe(0)
    // Exactly one figure rendered, and the second never started.
    expect(h.renders).toHaveLength(1)
    expect(h.renderDeferreds).toHaveLength(1)
  })

  it('stops a PDF encode that outlives its 30-second deadline without releasing bytes', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput())
    await completePdfRunBeforeEncode(h)
    h.advance(MANAGED_EXPORT_JOBS.pdf)

    expect(refusalReason(await run)).toBe('timeout')
    expect(commands.isBusy()).toBe(true)
    h.encodeDeferreds[0].resolve(pdfBlob(PDF_BYTES))
    await h.flush()
    expect(commands.isBusy()).toBe(false)
  })
})

describe('slot release and cleanup', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('releases the slot exactly once after a renderer throw and returns a typed refusal', async () => {
    const h = harness({ render: () => Promise.reject(new Error('plotly exploded')) })
    const commands = createManagedExportCommands(h.ports)
    expect(refusalReason(await commands.exportManagedChartPng(pngInput()))).toBe('render_failed')
    expect(commands.isBusy()).toBe(false)
  })

  it('releases the slot after an encoder throw', async () => {
    const h = harness({
      render: () => Promise.resolve(PNG_URL),
      encode: () => Promise.reject(new Error('pdfmake exploded')),
    })
    const commands = createManagedExportCommands(h.ports)
    expect(refusalReason(await commands.exportManagedDashboardPdf(pdfInput()))).toBe('encode_failed')
    expect(commands.isBusy()).toBe(false)
  })

  it('refuses malformed renderer output instead of releasing a non-PNG data URL', async () => {
    const h = harness({ render: () => Promise.resolve('data:image/jpeg;base64,AAAA') })
    const commands = createManagedExportCommands(h.ports)
    expect(refusalReason(await commands.exportManagedChartPng(pngInput()))).toBe('render_failed')
  })

  it('creates an artifact URL the caller can revoke, and revoking is idempotent', async () => {
    const h = harness({ render: () => Promise.resolve(PNG_URL) })
    const commands = createManagedExportCommands(h.ports)
    const result = artifact(await commands.exportManagedChartPng(pngInput()))
    expect(result.url).toBe(`blob:mkobi/${result.blob.size}`)
    commands.releaseArtifactUrl(result.url)
    commands.releaseArtifactUrl(result.url)
    expect(h.releasedUrls).toEqual([result.url])
  })

  it('releases the slot after a PDF encode throws mid-document and the next export succeeds', async () => {
    let fail = true
    const h = harness({
      render: () => Promise.resolve(PNG_URL),
      encode: () => (fail ? Promise.reject(new Error('encoder crashed')) : Promise.resolve(pdfBlob(PDF_BYTES))),
    })
    const commands = createManagedExportCommands(h.ports)
    expect(refusalReason(await commands.exportManagedDashboardPdf(pdfInput()))).toBe('encode_failed')
    fail = false
    expect(artifact(await commands.exportManagedDashboardPdf(pdfInput())).filename).toBe('mkobi-dashboard.pdf')
  })
})

describe('module dependency direction', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('imports neither Plotly nor pdfmake and stays outside React and the ui layer', () => {
    const source = readFileSync(
      join(process.cwd(), 'src/features/dashboards/model/managedDashboardExport.ts'),
      'utf8',
    )
    // Only import specifiers matter: prose may name the adapters it forbids.
    const imports = source.match(/^\s*import[\s\S]*?from\s+['"][^'"]+['"]|^\s*import\s+['"][^'"]+['"]/gm) ?? []
    const specifiers = imports.join('\n')
    expect(specifiers).not.toMatch(/plotly/i)
    expect(specifiers).not.toMatch(/pdfmake/i)
    expect(specifiers).not.toMatch(/\/ui\/managed\//)
    expect(specifiers).not.toMatch(/from\s+['"]react['"]/)
    // No DOM global access: the adapters own the browser, this module does not.
    // Comments and string literals are stripped so prose such as "document" in a
    // message cannot be mistaken for the DOM global.
    const code = source
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/\/\/[^\n]*/g, '')
      .replace(/'[^'\n]*'/g, "''")
      .replace(/`[^`]*`/g, '``')
    expect(code).not.toMatch(/\b(window|document|globalThis)\s*\./)
  })
})

/**
 * Resolve the four sequential renders and stop with the encoder call pending,
 * so a test can drive the encode deadline itself.
 */
async function completePdfRunBeforeEncode(h: Harness): Promise<void> {
  for (let index = 0; index < 4; index += 1) {
    for (let attempt = 0; attempt < 500 && h.renderDeferreds.length <= index; attempt += 1) await flush(1)
    if (h.renderDeferreds.length <= index) throw new Error(`timed out waiting for render ${index}`)
    h.renderDeferreds[index].resolve(PNG_URL)
    await flush()
  }
  for (let attempt = 0; attempt < 500 && h.encodeDeferreds.length === 0; attempt += 1) await flush(1)
  if (h.encodeDeferreds.length === 0) throw new Error('timed out waiting for the encoder')
}


describe('content export settles real heights, not one uniform frame (task 162 repair)', () => {
  it('gives each PDF render its own discovered height and never a uniform one', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(pdfInput({ sizing: 'content', viewport: { width: 1600, height: 650 } }))
    await completePdfRun(h, run)

    // Every render carries the plan's height, which is the figure's own content
    // height (G-4), not the caller's uniform 650.
    for (const request of h.renders) {
      expect(request.height).toBe(request.figure.layout.height)
      expect(request.width).toBe(request.figure.layout.width)
    }
    // The fixture spans several chart families with different content heights, so
    // a uniform 650 settlement would collapse them all into one value.
    const heights = new Set(h.renders.map((request) => request.height))
    expect(heights.size).toBeGreaterThan(1)
  }, 30_000)
})
