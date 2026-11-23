/**
 * Regression contract for the production export port (task 112 addenda).
 *
 * `createProductionPorts` is the seam between 005's orchestrator, 007's renderer
 * and 010's PDF encoder.
 *
 * **Snapshot lifetime.** 005's `capture` port runs once per job while `render`
 * runs once per drawable figure — eleven times for a dashboard PDF — so the port
 * keeps the frozen snapshot for the whole job and replaces it only when the next
 * job calls `capture`. A port that consumed it on the first render threw
 * "The export snapshot was not frozen for this render." and the command reported
 * `render_failed`.
 *
 * **Binding handoff.** 010's encoder refuses a request without a trusted binding
 * (`plan_refused` → `encode_failed`), and 005's request deliberately carries no
 * binding: it is per-dashboard and known only at capture time. The port therefore
 * remembers the captured binding on the same lifetime and hands it to the encoder
 * beside the unchanged request, never inside it.
 *
 * The test runs the REAL command over the REAL port factory with a fake renderer
 * that returns a valid 1×1 PNG, so 006's writer (`insertManagedPngSnapshotMetadata`)
 * really runs and a missing snapshot surfaces as a throw rather than passing
 * silently. The fake encoder records exactly what the port hands it.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { beginAuthenticatedSession } from '../../../../shared/auth/tokenStore'
import type { DashboardPackageBinding } from '../../../../shared/types/api.types'
import {
  WIDE_DRAWABLE_CHARTS,
  chartResult,
  marketVolume,
  wideCaptureInput,
} from '../../../../test/managedExportFixture'
import {
  MANAGED_EXPORT_JOBS,
  createManagedExportCommands,
  type ManagedExportCaptureInput,
  type ManagedExportPdfRequest,
} from '../../model/managedDashboardExport'
import { planManagedExportRender } from '../../model/managedExportRenderPlan'
import { convertManagedChartPresentation } from '../charts/managedChartConversion'
import {
  createManagedChartExportRenderer,
  type ManagedChartExportRenderer,
  type ManagedChartFigure,
  type ManagedPlotlyImageApi,
} from '../charts/managedChartExportRenderer'
import { MANAGED_PDF_FIGURE_TYPE } from '../charts/managedChartFigureType'
import { createProductionPorts, type ProductionPdfEncoder } from './useManagedChartPngAction'

/**
 * A real 1×1 PNG. 006's writer validates the signature, the chunk table and
 * `IEND`, then inserts the snapshot iTXt chunk — so this must be genuine PNG
 * bytes, not a placeholder data URL.
 */
const RENDERED_PNG =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

const PDF_BYTES = [0x25, 0x50, 0x44, 0x46, 0x2d] // %PDF-
const VIEWPORT = { width: 960, height: 540 } as const

interface RendererSpy {
  renderer: ManagedChartExportRenderer
  figures: { traceCount: number }[]
}

/** A renderer that returns a valid PNG and records the figure it was handed. */
function rendererSpy(): RendererSpy {
  const figures: { traceCount: number }[] = []
  const renderer: ManagedChartExportRenderer = {
    renderPng: (figure) => {
      figures.push({ traceCount: Array.isArray(figure.data) ? figure.data.length : 0 })
      return Promise.resolve(RENDERED_PNG)
    },
    isBusy: () => false,
  }
  return { renderer, figures }
}

/**
 * The encode seam: one record per encode, carrying the request the command sent
 * and the binding the port handed over.
 *
 * The real encoder requires a binding; the double enforces the same contract, so
 * a port that stops handing it over fails here exactly as 010 fails in production
 * (`plan_refused` → `encode_failed`) instead of silently encoding without it.
 */
interface EncodeRecord {
  request: ManagedExportPdfRequest
  binding: DashboardPackageBinding
}

function encoder(): { port: ProductionPdfEncoder; records: EncodeRecord[] } {
  const records: EncodeRecord[] = []
  const port: ProductionPdfEncoder = (request, binding) => {
    if (!binding) throw new Error('The dashboard layout cannot be placed on readable export pages.')
    records.push({ request, binding })
    return Promise.resolve(new Blob([new Uint8Array(PDF_BYTES)], { type: 'application/pdf' }))
  }
  return { port, records }
}

async function flush(times = 8): Promise<void> {
  for (let index = 0; index < times; index += 1) await Promise.resolve()
}

beforeEach(() => {
  beginAuthenticatedSession()
})

afterEach(() => {
  beginAuthenticatedSession()
})

/** Drive a run until the promise settles; every adapter here resolves or throws. */
async function settle<T>(promise: Promise<T>): Promise<T> {
  let done = false
  let value: T | undefined
  let failure: unknown
  promise.then(
    (result) => { done = true; value = result },
    (error: unknown) => { done = true; failure = error },
  )
  for (let attempt = 0; attempt < 2_000 && !done; attempt += 1) await flush(1)
  if (!done) throw new Error('the export command did not settle')
  // The command reports failures as typed refusals rather than rejections, so a
  // rejection here means a port threw; fail with its message, never a stringified
  // object.
  if (failure !== undefined) {
    const message = failure instanceof Error ? failure.message : 'the export command rejected'
    throw new Error(message)
  }
  return value as T
}

/**
 * The message a promise rejects with, or a failure if it resolved.
 *
 * Guard cases assert this exact string instead of `toThrow(matcher)`: several
 * distinct failures can share a substring, and a case that passes on the wrong
 * error is worse than no case. Returning the message also lets the assertion name
 * what actually happened.
 */
async function rejectionMessage(promise: Promise<unknown>): Promise<string> {
  try {
    await promise
  } catch (error) {
    return error instanceof Error ? error.message : `non-Error rejection: ${String(error)}`
  }
  throw new Error('expected the port to reject, but it resolved')
}

describe('production export ports: one capture serves every render of a job', () => {
  it('keeps the frozen snapshot for every figure of a dashboard PDF', async () => {
    const { renderer, figures } = rendererSpy()
    const encode = encoder()
    const commands = createManagedExportCommands(createProductionPorts(renderer, encode.port))

    const result = await settle(commands.exportManagedDashboardPdf({
      capture: wideCaptureInput(),
      viewport: VIEWPORT,
      signal: new AbortController().signal,
    }))

    // Before the fix the second render threw, so this surfaced as `render_failed`.
    if (!result.ok) throw new Error(`dashboard PDF refused: ${result.reason} — ${result.message}`)
    expect(result.artifact.mimeType).toBe('application/pdf')

    // One render per drawable figure, each carrying that figure's own traces.
    expect(figures.length).toBe(WIDE_DRAWABLE_CHARTS)
    expect(figures.every((figure) => figure.traceCount > 0)).toBe(true)

    // The encoder received every rendered image, all metadata-bearing.
    expect(encode.records).toHaveLength(1)
    expect(encode.records[0].request.images).toHaveLength(WIDE_DRAWABLE_CHARTS)
    for (const image of encode.records[0].request.images) {
      expect(image.dataUrl.startsWith('data:image/png;base64,')).toBe(true)
    }
  })

  it('replaces the snapshot when the next job captures its own', async () => {
    // Two sequential jobs on one port set: the second capture must win, so a job
    // can never render with the previous job's projection.
    const { renderer } = rendererSpy()
    const encode = encoder()
    const ports = createProductionPorts(renderer, encode.port)
    const commands = createManagedExportCommands(ports)

    const first = await settle(commands.exportManagedDashboardPdf({
      capture: wideCaptureInput(),
      viewport: VIEWPORT,
      signal: new AbortController().signal,
    }))
    const second = await settle(commands.exportManagedDashboardPdf({
      capture: wideCaptureInput(),
      viewport: VIEWPORT,
      signal: new AbortController().signal,
    }))

    expect(first.ok && second.ok).toBe(true)
    expect(encode.records).toHaveLength(2)
  })

  it('refuses a render that no job captured first', async () => {
    // The lifetime is "until the next capture", not "forever": a bare render on a
    // fresh port has no snapshot and must keep failing loudly. The message is
    // asserted exactly, so the case cannot pass on some other failure — the
    // single-shot port threw this string for a *consumed* snapshot, a different
    // condition from "never captured".
    const { renderer } = rendererSpy()
    const ports = createProductionPorts(renderer, encoder().port)

    expect(await rejectionMessage(ports.render({} as never))).toBe(
      'The export snapshot was not frozen for this render.',
    )
  })
})

describe('production export ports: the captured binding reaches the PDF encoder', () => {
  it('hands the encoder the binding its own job captured', async () => {
    // 010's encoder refuses (`plan_refused`, surfaced as `encode_failed`) whenever
    // the request carries no trusted binding, and 005's request deliberately does
    // not: the binding is per-dashboard and only known at capture time. The port
    // must therefore remember it and pass it alongside the unchanged request.
    const { renderer } = rendererSpy()
    const encode = encoder()
    const commands = createManagedExportCommands(createProductionPorts(renderer, encode.port))
    const capture = wideCaptureInput()

    const result = await settle(commands.exportManagedDashboardPdf({
      capture,
      viewport: VIEWPORT,
      signal: new AbortController().signal,
    }))

    if (!result.ok) throw new Error(`dashboard PDF refused: ${result.reason} — ${result.message}`)
    expect(encode.records).toHaveLength(1)
    // The exact captured binding, not a copy the port rebuilt.
    expect(encode.records[0].binding).toBe(capture.binding)
    // 005's request contract is untouched: no binding was added to it.
    expect('binding' in encode.records[0].request).toBe(false)
  })

  it('replaces the binding when the next job captures its own', async () => {
    // Two jobs with different bindings on one port set: each encode must carry
    // its own job's binding, never the previous one.
    const { renderer } = rendererSpy()
    const encode = encoder()
    const ports = createProductionPorts(renderer, encode.port)
    const commands = createManagedExportCommands(ports)
    const firstCapture = wideCaptureInput()
    const secondCapture: ManagedExportCaptureInput = {
      ...wideCaptureInput(),
      binding: { ...firstCapture.binding, fingerprint: 'fp-second' },
    }

    const first = await settle(commands.exportManagedDashboardPdf({
      capture: firstCapture,
      viewport: VIEWPORT,
      signal: new AbortController().signal,
    }))
    const second = await settle(commands.exportManagedDashboardPdf({
      capture: secondCapture,
      viewport: VIEWPORT,
      signal: new AbortController().signal,
    }))

    expect(first.ok && second.ok).toBe(true)
    expect(encode.records).toHaveLength(2)
    expect(encode.records[0].binding).toBe(firstCapture.binding)
    expect(encode.records[1].binding).toBe(secondCapture.binding)
    expect(encode.records[1].binding?.fingerprint).toBe('fp-second')
  })

  it('remembers the binding until the next capture, like the snapshot', async () => {
    // Rendering a PNG consumes one render but must not consume the binding: a
    // later PDF encode of the same job still receives it.
    const { renderer } = rendererSpy()
    const encode = encoder()
    const ports = createProductionPorts(renderer, encode.port)
    const capture = wideCaptureInput()
    const captured = ports.capture(capture, { kind: 'pdf' })
    expect(captured.ok).toBe(true)

    const result = await settle(createManagedExportCommands(ports).exportManagedDashboardPdf({
      capture,
      viewport: VIEWPORT,
      signal: new AbortController().signal,
    }))

    expect(result.ok).toBe(true)
    expect(encode.records[0].binding).toBe(capture.binding)
  })

  it('refuses an encode that no job captured first', async () => {
    // The capture-scoped guard, the same shape as the snapshot guard: a bare
    // encode on a fresh port must fail loudly instead of encoding without a
    // trusted binding. Asserted exactly, and distinct from the render guard, so a
    // port that reused a consumed snapshot could not satisfy it.
    const { renderer } = rendererSpy()
    const ports = createProductionPorts(renderer, encoder().port)

    expect(
      await rejectionMessage(ports.encode({ snapshot: {} as never, images: [], viewport: VIEWPORT })),
    ).toBe('The export binding was not captured for this encode.')
  })
})

describe('production export ports: a detached raster cannot mutate a later chart plan', () => {
  /** One genuinely deep-frozen plan figure, produced by the real planner. */
  function frozenPlanFigure(chartId: string): ManagedChartFigure {
    const compiled = convertManagedChartPresentation(
      marketVolume, chartResult(marketVolume.id), { paletteId: 'D', dimensionMode: 'brand' }, MANAGED_PDF_FIGURE_TYPE,
    ).figure
    const plan = planManagedExportRender({ charts: [{ chartId, height: 540, figure: compiled }], policy: 'fixed', pages: 1 })
    if (plan.kind !== 'planned' || plan.charts[0].figure === null) throw new Error('the fixture must plan a drawable figure')
    return plan.charts[0].figure
  }

  it('writes into the first raster never reach the second chart frozen plan figure', async () => {
    // Two frozen plan figures, exactly the objects `runPdf` iterates sequentially.
    // The mutating Plotly port normalizes the figure it is handed; if the port ever
    // aliased the plan, the writes would reach a frozen figure and throw.
    const first = frozenPlanFigure('chart-1')
    const second = frozenPlanFigure('chart-2')
    const secondBefore = JSON.stringify(second)
    const rendered: ManagedChartFigure[] = []
    const api: ManagedPlotlyImageApi = {
      toImage(figure) {
        rendered.push(figure)
        const [trace] = figure.data as { y?: number[]; marker?: { color?: unknown } }[]
        const values = trace.y as number[]
        const marker = trace.marker as { color?: unknown }
        values[0] = 9999
        marker.color = '#000000'
        return Promise.resolve(RENDERED_PNG)
      },
    }
    const renderer = createManagedChartExportRenderer({ loadPlotly: () => Promise.resolve(api) })
    const ports = createProductionPorts(renderer, encoder().port)
    const capture = wideCaptureInput()
    expect(ports.capture(capture, { kind: 'pdf' }).ok).toBe(true)

    // Render each figure through the REAL port the command uses for a dashboard PDF.
    await expect(ports.render({ chartId: 'chart-1', figure: first, figureType: MANAGED_PDF_FIGURE_TYPE, width: 960, height: 540, scale: 2 }))
      .resolves.toMatch(/^data:image\/png;base64,/) 
    await expect(ports.render({ chartId: 'chart-2', figure: second, figureType: MANAGED_PDF_FIGURE_TYPE, width: 960, height: 540, scale: 2 }))
      .resolves.toMatch(/^data:image\/png;base64,/) 

    // Each render received its own detached copy; neither plan figure was mutated.
    expect(rendered).toHaveLength(2)
    expect(rendered[0]).not.toBe(rendered[1])
    expect(JSON.stringify(second)).toBe(secondBefore)
    expect(Object.isFrozen(second.data[0])).toBe(true)
    expect(Object.isFrozen(second.layout)).toBe(true)
    expect((second.data[0] as { y?: number[] }).y?.[0]).not.toBe(9999)
  })
})

describe('production export ports: deadline constants are untouched', () => {
  it('keeps the documented PNG, PDF and job budgets', () => {
    expect(MANAGED_EXPORT_JOBS).toEqual({ png: 15_000, pdf: 30_000, total: 120_000 })
  })
})
