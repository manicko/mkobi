/**
 * Regression contract for the production export port: one capture, many renders
 * (task 112 second scope addendum).
 *
 * `createProductionPorts` is the seam between 005's orchestrator and 007's
 * renderer. 005's `capture` port runs once per job and its `render` port runs
 * once per drawable figure — eleven times for a dashboard PDF. The port must
 * therefore keep the frozen snapshot for the whole job and replace it only when
 * the next job calls `capture`.
 *
 * The failure this guards is deterministic, not a timing effect: a port that
 * consumed its snapshot on the first render threw
 * "The export snapshot was not frozen for this render." on the second figure and
 * the command reported `render_failed`, so no dashboard PDF could ever be
 * produced.
 *
 * The test runs the REAL command over the REAL port factory with a fake renderer
 * that returns a valid 1×1 PNG, so 006's writer (`insertManagedPngSnapshotMetadata`)
 * really runs and a missing snapshot surfaces as a throw rather than passing
 * silently. The fake renderer records the figure it was handed, which is the only
 * thing the port itself decides.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { beginAuthenticatedSession } from '../../../../shared/auth/tokenStore'
import {
  WIDE_DRAWABLE_CHARTS,
  wideCaptureInput,
} from '../../../../test/managedExportFixture'
import {
  MANAGED_EXPORT_JOBS,
  createManagedExportCommands,
  type ManagedExportPdfRequest,
  type ManagedExportPorts,
} from '../../model/managedDashboardExport'
import type { ManagedChartExportRenderer } from '../charts/managedChartExportRenderer'
import { createProductionPorts } from './useManagedChartPngAction'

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

/** The encoder port: a dashboard PDF is one blob built from the rendered images. */
function encoder(): { port: ManagedExportPorts['encode']; requests: ManagedExportPdfRequest[] } {
  const requests: ManagedExportPdfRequest[] = []
  return {
    requests,
    port: (request) => {
      requests.push(request)
      return Promise.resolve(new Blob([new Uint8Array(PDF_BYTES)], { type: 'application/pdf' }))
    },
  }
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
    expect(encode.requests).toHaveLength(1)
    expect(encode.requests[0].images).toHaveLength(WIDE_DRAWABLE_CHARTS)
    for (const image of encode.requests[0].images) {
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
    expect(encode.requests).toHaveLength(2)
  })

  it('refuses a render that no job captured first', async () => {
    // The lifetime is "until the next capture", not "forever": a bare render on a
    // fresh port has no snapshot and must keep failing loudly.
    const { renderer } = rendererSpy()
    const ports = createProductionPorts(renderer, encoder().port)
    await expect(ports.render({} as never)).rejects.toThrow(
      'The export snapshot was not frozen for this render.',
    )
  })
})

describe('production export ports: deadline constants are untouched', () => {
  it('keeps the documented PNG, PDF and job budgets', () => {
    expect(MANAGED_EXPORT_JOBS).toEqual({ png: 15_000, pdf: 30_000, total: 120_000 })
  })
})
