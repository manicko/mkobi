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
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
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
} from '../../model/managedDashboardExport'
import { captureManagedExportSnapshot, type ManagedExportSnapshotV1 } from '../../model/managedDashboardExportSnapshot'
import { insertManagedPngSnapshotMetadata } from '../../model/managedPngMetadata'

/**
 * The logical output size of one chart PNG.
 *
 * Viewport-independent (plan 26 L642): the renderer draws at this explicit size
 * and 2× scale, never at the current graph size or zoom.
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
 * Create the production command set over one renderer.
 *
 * `render` is 007's adapter followed by 006's writer, so the data URL 005
 * byte-checks — and therefore the artifact it releases — already carries
 * `mkobi.export.snapshot.v1`. The PDF encoder is not wired by this task, so its
 * port refuses explicitly instead of silently producing a partial document.
 *
 * 005's `capture` port receives no PNG request, so the frozen projection is
 * remembered from the capture call and consumed by the `render` call that
 * belongs to the same job. The two run in order inside one job's synchronous
 * prologue, and the value is cleared before any await.
 */
function createProductionCommands(exportRenderer: ManagedChartExportRenderer): ManagedExportCommands {
  let pending: ManagedExportSnapshotV1 | null = null
  return createManagedExportCommands({
    capture: (input, target) => {
      const result = captureManagedExportSnapshot(input, target)
      pending = result.ok ? result.snapshot : null
      return result
    },
    render: async (request) => {
      if (request.chartId === '') throw new Error('The dashboard PDF is not wired by the chart PNG action.')
      const snapshot = pending
      pending = null
      if (!snapshot) throw new Error('The export snapshot was not frozen for this render.')
      const rendered = await exportRenderer.renderPng(request.figure, {
        width: request.width,
        height: request.height,
        scale: request.scale,
      })
      const embedded = insertManagedPngSnapshotMetadata(rendered, snapshot)
      if (!embedded.ok) throw new Error(embedded.message)
      return embedded.dataUrl
    },
    encode: () => {
      throw new Error('The dashboard PDF encoder is not wired by the chart PNG action.')
    },
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => Date.now(),
    setTimeout: (fn, ms) => globalThis.setTimeout(fn, ms),
    clearTimeout: (handle) => globalThis.clearTimeout(handle as number),
    createArtifactUrl: (blob) => URL.createObjectURL(blob),
    revokeArtifactUrl: (url) => URL.revokeObjectURL(url),
  })
}

let production: ManagedExportCommands | null = null

/** The command surface every card shares, so 005's reservation is global. */
export function managedChartPngCommands(): ManagedExportCommands {
  production ??= createProductionCommands(chartExportRenderer())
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
   * The accepted capture source; absent means the host has no coherent,
   * current snapshot, so there is no action.
   */
  capture: ManagedExportCaptureInput | null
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
  const { chart, result, v2, capture, index, limit } = input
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
  const available = exportable && capture !== null &&
    isManagedChartPngActionInWindow(index, limit) && (!busy || pending)

  const exportPng = useCallback(async (): Promise<void> => {
    if (!available || !capture || pending) return
    const abort = new AbortController()
    controller.current = abort
    setPending(true)
    setRefusal(null)

    let outcome: ManagedExportCommandResult
    try {
      outcome = await commands.exportManagedChartPng({
        capture,
        viewport: { ...MANAGED_CHART_PNG_VIEWPORT },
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
  }, [available, capture, chart.code, chart.id, chart.title, commands, pending, ports])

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
