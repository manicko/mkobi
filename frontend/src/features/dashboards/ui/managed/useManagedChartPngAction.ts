/**
 * The V2 chart PNG action: a thin, callable hook over 005's export command
 * (task 008).
 *
 * This module owns **no export logic**. It decides only whether the action may
 * be offered, and, when clicked, hands 005's `exportManagedChartPng` the
 * already-accepted capture and then performs the two browser-only steps the
 * command deliberately leaves to its caller: create a download URL for the
 * released artifact and dispose of every URL on every path.
 *
 * Contract (plan 26 DV2-4B L645, task 008):
 *
 * - **One callable.** A click issues exactly one `exportManagedChartPng` call.
 *   The busy guard is 005's own reservation — surfaced through
 *   {@link UseManagedChartPngActionResult.busy}, never re-implemented here.
 * - **Drawability.** The action is offered only for a marked V2 chart whose
 *   shared {@link classifyManagedChart} state is drawable **and whose own
 *   position is a chart, not a placeholder** in the accepted snapshot. A
 *   nondrawable, empty, limited or V1/unmanaged chart has no action at all.
 * - **PNG correctness.** 005's render port is wired below to 007's renderer and
 *   every rendered image is passed through 006, so `artifact.blob` is the
 *   metadata-bearing image and is exactly the bytes downloaded here.
 * - **Stale refusal.** A typed refusal is surfaced; a deferred stale completion
 *   never starts a download.
 * - **URL lifetime.** The command's artifact URL and the download's object URL
 *   are each released exactly once on success, on a failed download and on
 *   unmount (which also aborts the in-flight command).
 * - **No analytical request.** Nothing here touches the query layer.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { getAuthenticatedSessionAuthority } from '../../../../shared/auth/tokenStore'
import type { PackageChartDefinition, DashboardPackageBinding } from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import type { ManagedV2FigureInput } from '../charts/managedChartPalette'
import { classifyManagedChart, isManagedChartDrawable } from '../charts/managedChartConversion'
import {
  createManagedChartExportRenderer,
  type ManagedChartExportRenderer,
  type ManagedPlotlyImageApi,
} from '../charts/managedChartExportRenderer'
import {
  createManagedExportCommands,
  type ManagedExportCaptureInput,
  type ManagedExportCommandResult,
  type ManagedExportCommands,
  type ManagedExportJobRefusal,
  type ManagedExportPdfRequest,
  type ManagedExportPorts,
} from '../../model/managedDashboardExport'
import { captureManagedExportSnapshot, type ManagedExportSnapshotV1 } from '../../model/managedDashboardExportSnapshot'
import { insertManagedPngSnapshotMetadata } from '../../model/managedPngMetadata'
import {
  ManagedPdfRefusalError,
  createManagedDashboardPdfEncoder,
  type ManagedDashboardPdfEncoder,
} from './managedDashboardPdf'
import { managedDashboardPdfGeometry } from './managedDashboardPdfPlan'

/**
 * The logical output size of one chart PNG: the approved card shape.
 *
 * In the dashboard UI this is the content plan's STARTING envelope, not a fixed
 * height override (task 164 repair): the action opts into content sizing, so a
 * chart whose legend or labels need more room grows from this shape instead of
 * being clipped. A programmatic caller that omits `sizing` keeps this exact size.
 */
export const MANAGED_CHART_PNG_VIEWPORT = Object.freeze({ width: 960, height: 540 })

/** The advisory window of full renderers/actions a dashboard mounts at once. */
export const MANAGED_CHART_PNG_ACTION_LIMIT = 12

/** The browser-only work the hook performs around the command. */
export interface ManagedChartPngActionPorts {
  /** Create a downloadable object URL for the artifact blob. */
  createObjectURL: (blob: Blob) => string
  /** Dispose of a download object URL created above; safe to call more than once. */
  revokeObjectURL: (url: string) => void
  /** The document a transient download anchor is attached to. */
  document: {
    createElement: (tag: 'a') => HTMLAnchorElement
    body: { appendChild: (node: HTMLAnchorElement) => void }
  }
}

/**
 * The one production renderer.
 *
 * Created lazily so a card mount never imports the Plotly image adapter; the
 * instance is shared because 007's own in-flight guard is per instance.
 */
const renderer: { current: ManagedChartExportRenderer | null } = { current: null }

function chartExportRenderer(loadPlotly?: () => Promise<ManagedPlotlyImageApi>): ManagedChartExportRenderer {
  if (!renderer.current) {
    renderer.current = createManagedChartExportRenderer(loadPlotly ? { loadPlotly } : {})
  }
  return renderer.current
}

/**
 * The production PDF encoder seam: 005's request plus the job's captured binding.
 *
 * 005's public `encode` port stays `(request) => Promise<Blob>`: its request
 * deliberately carries no binding, because the binding is per-dashboard and is
 * known only at capture time. The port factory therefore receives this wider
 * private shape and closes the gap inside itself, so nothing about the shared
 * contract — or the serialized snapshot — changes.
 */
export type ProductionPdfEncoder = (
  request: ManagedExportPdfRequest,
  binding: DashboardPackageBinding,
) => Promise<Blob>

/**
 * Create the production command set over one renderer and one PDF encoder.
 *
 * `render` is 007's adapter followed by 006's writer, so the data URL 005
 * byte-checks — and therefore the artifact it releases — already carries
 * `mkobi.export.snapshot.v1`. `encode` is 010's encoder, so a dashboard PDF is
 * encoded from the same accepted snapshot and the same in-memory images as a
 * chart PNG (011). Both commands share the one reservation 005 creates below,
 * which is what makes a running PNG block the PDF and a running PDF block every
 * PNG.
 *
 * 005's `capture` port receives no PNG request, so the frozen projection is
 * remembered from the capture call and read by every `render` call of that job.
 * The **trusted binding** is remembered the same way and handed to the encoder:
 * 010 cannot plan a document without it, and 005's request never carries it.
 *
 * Both lifetimes are **the job, replaced by the next capture**, not one call:
 * 005 admits one job at a time through its shared reservation, and every job
 * begins with its own `capture`, so a render or an encode always reads the
 * projection and binding its own job froze. A dashboard PDF renders one image per
 * drawable figure (eleven on the live layout) and encodes afterwards, so both
 * values must outlive every call of the job. `boundary()` still enforces
 * authority and staleness around every render; work that no capture preceded —
 * impossible through the command, possible only on a bare port — keeps failing
 * loudly rather than borrowing someone else's projection.
 */
export function createProductionPorts(
  exportRenderer: ManagedChartExportRenderer,
  encodePdf: ProductionPdfEncoder,
): ManagedExportPorts {
  let captured: { snapshot: ManagedExportSnapshotV1; binding: DashboardPackageBinding } | null = null
  return {
    capture: (input, target) => {
      const result = captureManagedExportSnapshot(input, target)
      captured = result.ok ? { snapshot: result.snapshot, binding: input.binding } : null
      return result
    },
    render: async (request) => {
      const snapshot = captured?.snapshot
      if (!snapshot) throw new Error('The export snapshot was not frozen for this render.')
      // The command compiles the figure at the request's own profile (screen for a
      // PNG, PDF profile for the dashboard document), so the adapter never picks
      // the size itself (task 038).
      const rendered = await exportRenderer.renderPng(request.figure, {
        width: request.width,
        height: request.height,
        scale: request.scale,
        figureType: request.figureType,
      })
      const embedded = insertManagedPngSnapshotMetadata(rendered, snapshot)
      if (!embedded.ok) throw new Error(embedded.message)
      return embedded.dataUrl
    },
    encode: async (request) => {
      const binding = captured?.binding
      if (!binding) throw new Error('The export binding was not captured for this encode.')
      return encodePdf(request, binding)
    },
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => Date.now(),
    setTimeout: (fn, ms) => globalThis.setTimeout(fn, ms),
    clearTimeout: (handle) => globalThis.clearTimeout(handle as number),
    createArtifactUrl: (blob) => URL.createObjectURL(blob),
    revokeArtifactUrl: (url) => URL.revokeObjectURL(url),
  }
}

/**
 * The one production PDF encoder.
 *
 * Created lazily so a dashboard mount never loads it; `pdfmake`'s own two
 * chunks are loaded on the first encode that needs them (010).
 */
const pdfEncoder: { current: ManagedDashboardPdfEncoder | null } = { current: null }

function dashboardPdfEncoder(): ManagedDashboardPdfEncoder {
  pdfEncoder.current ??= createManagedDashboardPdfEncoder()
  return pdfEncoder.current
}

/**
 * The encode port for the dashboard PDF.
 *
 * 010's encoder plans from the request's own frozen snapshot **and** the trusted
 * binding when no plan is supplied. 005's request carries neither the binding nor
 * the measured geometry, so the port supplies both: the binding its own job
 * captured, and the geometry derived from the PDF typography profile — the same
 * numbers 011 preflighted against, never a second measurement (task 038). Omitting
 * the binding made `planFromSnapshot` return `null`, so every dashboard PDF ended
 * as `plan_refused` → `encode_failed`.
 */
/**
 * The production PDF port: forwards the command's planned per-chart geometry to
 * the encoder (task 164 G-1). Exported with an injectable encoder so the
 * production boundary itself is testable headlessly.
 */
export function dashboardPdfPort(encoder: ManagedDashboardPdfEncoder = dashboardPdfEncoder()): ProductionPdfEncoder {
  return (request, binding) => {
    // Forward the command's planned per-chart geometry (task 164 G-1): the raster
    // was rendered at exactly these sizes, so placement must use them. Only a
    // caller that supplied none falls back to the pre-task measured geometry,
    // keyed by the frozen snapshot's own drawable positions.
    const geometry = request.charts ?? managedDashboardPdfGeometry(request.snapshot)
    return encoder.encode({ ...request, binding, charts: geometry }).then(
      (outcome) => {
        if (outcome.ok) return outcome.blob
        throw new ManagedPdfRefusalError(outcome)
      },
    )
  }
}

let production: ManagedExportCommands | null = null

/**
 * The command surface every card and the dashboard header share.
 *
 * One instance per module means 005's reservation is global: a PNG running for
 * one chart and a dashboard PDF can never overlap. `ports` replaces the whole
 * production port set (headless tests and a caller that owns its own renderer).
 */
export function createManagedChartPngCommands(options: { ports?: () => ManagedExportPorts } = {}): ManagedExportCommands {
  const ports = options.ports ? options.ports() : createProductionPorts(chartExportRenderer(), dashboardPdfPort())
  return createManagedExportCommands(ports)
}

/** The shared production commands, so 005's reservation is global. */
export function managedChartPngCommands(): ManagedExportCommands {
  production ??= createManagedChartPngCommands()
  return production
}

/** The production browser ports. */
export const MANAGED_CHART_PNG_BROWSER_PORTS: ManagedChartPngActionPorts = Object.freeze({
  createObjectURL: (blob: Blob) => URL.createObjectURL(blob),
  revokeObjectURL: (url: string) => { URL.revokeObjectURL(url) },
  document: Object.freeze({
    createElement: (tag: 'a') => document.createElement(tag),
    body: Object.freeze({ appendChild: (node: HTMLAnchorElement) => { document.body.appendChild(node) } }),
  }),
})

export interface UseManagedChartPngActionResult {
  /** Whether the card may render the action at all. */
  available: boolean
  /** Whether the shared export reservation is currently held. */
  busy: boolean
  /** Whether one PNG request is running for this card. */
  pending: boolean
  /** The last typed refusal, or `null` after a success. */
  refusal: ManagedExportJobRefusal | null
  /** The visible refusal text, or `null`. */
  message: string | null
  /** Issue exactly one PNG export; resolves when the card settled. */
  exportPng: () => Promise<void>
}

export interface UseManagedChartPngActionInput {
  chart: PackageChartDefinition
  result: ChartResult
  /** The V2 figure input; absent means V1/unmanaged, so there is no action. */
  v2: ManagedV2FigureInput | undefined
  /**
   * Stable reader of the accepted capture source, read on press. Its identity
   * stays stable across year commits and unrelated renders.
   */
  readExportCapture: () => ManagedExportCaptureInput | null
  /** Whether the host currently has a coherent accepted capture source. */
  exportCaptureReady: boolean
  /** The installed callable command surface (005); defaults to production. */
  commands?: ManagedExportCommands
  /** The browser-only ports. */
  ports?: ManagedChartPngActionPorts
  /** The declared position index, when the host streams a window. */
  index?: number
  /** The action window; defaults to {@link MANAGED_CHART_PNG_ACTION_LIMIT}. */
  limit?: number
}

/**
 * Whether the shared classification says this result has a drawable figure.
 *
 * The palette is irrelevant to drawability — the classifier reads the result
 * and the declaration only — so the figure input only proves the chart is
 * marked as a V2 chart.
 */
export function isManagedChartPngExportable(
  chart: PackageChartDefinition,
  result: ChartResult,
  v2: ManagedV2FigureInput | undefined,
): boolean {
  return v2 !== undefined && isManagedChartDrawable(classifyManagedChart(result, chart))
}

/** Admit the action window for one declared position. */
export function isManagedChartPngActionInWindow(
  index: number | undefined,
  limit: number = MANAGED_CHART_PNG_ACTION_LIMIT,
): boolean {
  return index === undefined || (Number.isInteger(index) && index >= 0 && index < limit)
}

/**
 * Mount the V2 chart PNG action for one card.
 *
 * The returned `exportPng` is the action's only entry point, so a click, a
 * keyboard activation and a programmatic caller all run the same one-command
 * path.
 */
export function useManagedChartPngAction(input: UseManagedChartPngActionInput): UseManagedChartPngActionResult {
  const { chart, result, v2, readExportCapture, exportCaptureReady, index, limit } = input
  const commands = input.commands ?? managedChartPngCommands()
  const ports = input.ports ?? MANAGED_CHART_PNG_BROWSER_PORTS
  const [pending, setPending] = useState(false)
  const [refusal, setRefusal] = useState<ManagedExportJobRefusal | null>(null)
  const controller = useRef<AbortController | null>(null)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      controller.current?.abort()
      controller.current = null
    }
  }, [])

  const exportable = isManagedChartPngExportable(chart, result, v2)
  const busy = commands.isBusy()
  const available = exportable && exportCaptureReady &&
    isManagedChartPngActionInWindow(index, limit) && (!busy || pending)

  const exportPng = useCallback(async (): Promise<void> => {
    if (!available || pending) return
    const capture = readExportCapture()
    if (capture === null) return
    const abort = new AbortController()
    controller.current = abort
    setPending(true)
    setRefusal(null)

    let outcome: ManagedExportCommandResult
    try {
      outcome = await commands.exportManagedChartPng({
        capture,
        viewport: { ...MANAGED_CHART_PNG_VIEWPORT },
        sizing: 'content',
        chartId: chart.id,
        filename: { code: chart.code, label: chart.title },
        signal: abort.signal,
      })
    } catch {
      // 005 already maps its own failures to typed refusals; a throw here can
      // only be an injected port misbehaving, and it still must not wedge the card.
      if (mounted.current) {
        setRefusal(internalRefusal('The chart image could not be prepared. Try again.'))
        setPending(false)
      }
      return
    } finally {
      if (controller.current === abort) controller.current = null
    }
    if (!mounted.current) {
      // The card unmounted during deferred work: never start a download. The
      // artifact still carries a released URL, so dispose it here too —
      // `releaseArtifactUrl` is idempotent (005), so an already-aborted job's
      // own cleanup cannot double-release.
      if (outcome.ok) commands.releaseArtifactUrl(outcome.artifact.url)
      return
    }
    if (!outcome.ok) {
      setRefusal(outcome)
      setPending(false)
      return
    }

    try {
      downloadArtifact(outcome, ports)
    } catch {
      setRefusal(internalRefusal('The chart image could not be downloaded. Try again.'))
    } finally {
      commands.releaseArtifactUrl(outcome.artifact.url)
    }
    setPending(false)
  }, [available, readExportCapture, chart.code, chart.id, chart.title, commands, pending, ports])

  return {
    available,
    busy,
    pending,
    refusal,
    message: refusal ? refusal.message : null,
    exportPng,
  }
}

/**
 * Write the released artifact through the browser's download flow.
 *
 * The artifact blob is already the metadata-bearing PNG 006 produced, so the
 * downloaded bytes are exactly the released bytes. A fresh object URL is
 * created for the transient anchor and revoked in `finally`, whatever happens.
 */
function downloadArtifact(
  outcome: Extract<ManagedExportCommandResult, { ok: true }>,
  ports: ManagedChartPngActionPorts,
): void {
  const url = ports.createObjectURL(outcome.artifact.blob)
  const anchor = ports.document.createElement('a')
  try {
    anchor.href = url
    anchor.download = outcome.artifact.filename
    ports.document.body.appendChild(anchor)
    anchor.click()
  } finally {
    anchor.remove()
    ports.revokeObjectURL(url)
  }
}

/** A typed refusal for a failure that happened after the command released bytes. */
function internalRefusal(message: string): ManagedExportJobRefusal {
  return Object.freeze({ ok: false as const, reason: 'internal' as const, chartIds: Object.freeze([]), message })
}
