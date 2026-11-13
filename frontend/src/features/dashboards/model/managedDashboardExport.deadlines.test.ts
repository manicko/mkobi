/**
 * Boundary contract for the managed export job deadline (task 112).
 *
 * The production port supplies `now: () => Date.now()`, an absolute epoch clock,
 * while every deadline is a *duration*. Every deadline check must therefore
 * compare elapsed time since the job was admitted — never the raw clock value.
 * These cases run on an epoch-valued clock precisely so a check that mixes the
 * two units cannot pass: with `now ≈ 1.7e12`, `now >= 120_000` is always true,
 * and a job that compares its start against the ceiling refuses before it
 * renders anything.
 *
 * The seam is the one the sibling command suite uses: a fake renderer and an
 * injected clock. Assertions are on the branch, the stage and the figure, never
 * on wall-clock milliseconds. No browser, no Plotly, no pdfmake.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import {
  WIDE_DRAWABLE_CHARTS,
  captureInput,
  marketVolume,
  wideCaptureInput,
} from '../../../test/managedExportFixture'
import {
  captureManagedExportSnapshot,
  type ManagedExportCaptureInput,
  type ManagedExportCaptureTarget,
} from './managedDashboardExportSnapshot'
import {
  MANAGED_EXPORT_JOBS,
  createManagedExportCommands,
  type ManagedExportCommandResult,
  type ManagedExportControlInput,
  type ManagedExportJobRefusal,
  type ManagedExportPngRequest,
  type ManagedExportPorts,
} from './managedDashboardExport'

const SUITE_TIMEOUT_MS = 8_000

/**
 * A realistic absolute epoch, not `0`.
 *
 * Starting the fake clock here reproduces the production clock's magnitude, so
 * a raw-clock comparison against a millisecond duration fails in the suite
 * instead of only in the browser.
 */
const EPOCH_START = 1_760_000_000_000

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

function pngDataUrl(bytes: readonly number[]): string {
  const binary: string[] = []
  for (let index = 0; index < bytes.length; index += 1) binary.push(String.fromCharCode(bytes[index]))
  return `data:image/png;base64,${btoa(binary.join(''))}`
}

const PNG_URL = pngDataUrl([...PNG_MAGIC, 1, 2, 3, 4])
const VIEWPORT = { width: 960, height: 540 } as const

/** Flush the microtask chain that follows each adapter call. */
async function flush(times = 8): Promise<void> {
  for (let index = 0; index < times; index += 1) await Promise.resolve()
}

interface Harness {
  ports: ManagedExportPorts
  renders: ManagedExportPngRequest[]
  renderDeferreds: Deferred<string>[]
  advance: (ms: number) => void
  flush: (times?: number) => Promise<void>
}

/** A harness whose clock starts at a real epoch value, exactly like `Date.now()`. */
function harness(): Harness {
  const renders: ManagedExportPngRequest[] = []
  const renderDeferreds: Deferred<string>[] = []
  let now = EPOCH_START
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
    encode: () => Promise.reject(new Error('the deadline suite never encodes')),
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => now,
    setTimeout: (fn, ms) => {
      const id = nextTimer++
      timers.set(id, { at: now + ms, fn })
      return id
    },
    clearTimeout: (id) => { timers.delete(id as number) },
    createArtifactUrl: (blob) => `blob:mkobi/${blob.size}`,
    revokeArtifactUrl: () => undefined,
  }

  return {
    ports,
    renders,
    renderDeferreds,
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

/** A whole-dashboard document over the live layout's eleven declared positions. */
function widePdfInput(): ManagedExportControlInput {
  return { capture: wideCaptureInput(), viewport: VIEWPORT, signal: new AbortController().signal }
}

function refusal(result: ManagedExportCommandResult): ManagedExportJobRefusal {
  if (result.ok) throw new Error('expected a typed refusal, received an artifact')
  return result
}

/** Advance microtasks until `predicate` holds, bounded so a stall fails loudly. */
async function driveUntil(predicate: () => boolean, what: string): Promise<void> {
  for (let attempt = 0; attempt < 500 && !predicate(); attempt += 1) await flush(1)
  if (!predicate()) throw new Error(`timed out waiting for ${what}`)
}

describe('managed export deadlines on an absolute clock', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('admits a single chart PNG instead of refusing it before any render', async () => {
    // The production clock is an epoch value far larger than every deadline.
    // A job admitted now must reach the renderer; it may only be stopped by the
    // image budget expiring later.
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput())

    await driveUntil(() => h.renderDeferreds.length === 1, 'the first render')
    expect(h.renders).toHaveLength(1)

    h.advance(MANAGED_EXPORT_JOBS.png)
    const stopped = refusal(await run)

    expect(stopped.reason).toBe('timeout')
    expect(stopped.stage).toBe('render')
    expect(stopped.figureIndex).toBe(0)
    expect(stopped.deadline).toBe('per_call')
    // The slot stays held by the in-flight render until it settles.
    expect(commands.isBusy()).toBe(true)
    h.renderDeferreds[0].resolve(PNG_URL)
    await h.flush()
    expect(commands.isBusy()).toBe(false)
  })

  it('stops a sequential dashboard PDF at the cumulative ceiling and names the first stalled figure', async () => {
    // Each figure costs 12 s — genuinely inside the 15-second image budget — and
    // ten figures add up to the 120-second ceiling. This is the shape the live
    // 11-figure dashboard has: sequential renders that individually fit the
    // image bound and collectively reach the job bound. The loop must stop at
    // the ceiling, name the figure it stopped on, and never render it.
    //
    // A render's cost is the time it is in flight, so the clock advances before
    // the render settles.
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedDashboardPdf(widePdfInput())

    for (let index = 0; index < WIDE_DRAWABLE_CHARTS; index += 1) {
      await driveUntil(() => h.renderDeferreds.length > index, `render ${index}`)
      h.advance(12_000)
      h.renderDeferreds[index].resolve(PNG_URL)
      await h.flush()
    }

    const stopped = refusal(await run)

    // The tenth figure is still in flight when the ceiling is reached, so the
    // stop is attributed to that figure (index 9) and the loop never starts an
    // eleventh.
    expect(stopped.reason).toBe('timeout')
    expect(stopped.stage).toBe('render')
    expect(stopped.figureIndex).toBe(WIDE_DRAWABLE_CHARTS - 1)
    expect(stopped.deadline).toBe('job_total')
    expect(h.renders).toHaveLength(WIDE_DRAWABLE_CHARTS)
  })

  it('keeps the slot until the in-flight render settles after a per-call stop', async () => {
    const h = harness()
    const commands = createManagedExportCommands(h.ports)
    const run = commands.exportManagedChartPng(pngInput())
    await driveUntil(() => h.renderDeferreds.length === 1, 'the first render')

    h.advance(MANAGED_EXPORT_JOBS.png)
    expect(refusal(await run).deadline).toBe('per_call')
    expect(commands.isBusy()).toBe(true)
    expect(refusal(await commands.exportManagedChartPng(pngInput())).reason).toBe('busy')

    h.renderDeferreds[0].resolve(PNG_URL)
    await h.flush()
    expect(commands.isBusy()).toBe(false)
  })
})
