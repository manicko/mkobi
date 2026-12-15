/**
 * The V2 dashboard PDF action: a thin, callable hook over 005's export command
 * (task 011, plan 26 §DV2-4C).
 *
 * This module owns **no export logic**. 005's `exportManagedDashboardPdf`
 * orchestrates capture, admission, sequential rendering, encoding and release;
 * this layer decides only whether the action may be offered, supplies the one
 * input 005 cannot derive (the logical size and the page budget), and performs
 * the two browser-only steps the command leaves to its caller: create a download
 * URL for the released artifact and dispose of every URL on every path.
 *
 * Contract (plan 26 L670, task 011):
 *
 * - **One callable.** A press issues exactly one `exportManagedDashboardPdf`
 *   call with the accepted capture, the unified {@link MANAGED_DASHBOARD_PDF_VIEWPORT}
 *   and the resolved page count. A headless caller drives the same command.
 * - **Coherent all-eleven only.** The action is offered only for an exact
 *   declared result set: each declared position present exactly once in 004's
 *   frozen snapshot and no `OUTPUT_LIMIT` anywhere. The same check refuses
 *   before 005 runs, so an incoherent envelope can never produce a partial
 *   document. A non-drawable position is not a gap: it stays in the snapshot and
 *   010 draws it as a labelled status card (Tech Lead ruling #2).
 * - **One viewport.** Figures are rendered at the exact logical size 010's
 *   encoder assumes ({@link MANAGED_PDF_VIEWPORT}), imported rather than
 *   restated, so the encoder's 9pt label ratio is measured against the real
 *   image (Tech Lead ruling #3).
 * - **One reservation.** The PNG/PDF mutual exclusion is 005's single
 *   in-flight guard, surfaced through {@link UseManagedDashboardPdfActionResult.busy};
 *   the dashboard and chart actions share one production command set, so a
 *   running PNG blocks the PDF and a running PDF blocks every PNG (Tech Lead
 *   ruling #4).
 * - **Stale completion.** A typed refusal is surfaced, and a completion that
 *   arrives after unmount is discarded without a download; the artifact URL is
 *   released exactly once on success, on a failed download and on unmount
 *   (Tech Lead ruling #5).
 * - **No analytical request.** Nothing here touches the query layer.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { DashboardPackageBinding } from '../../../../shared/types/api.types'
import {
  type ManagedExportArtifact,
  type ManagedExportCaptureInput,
  type ManagedExportCommandResult,
  type ManagedExportCommands,
  type ManagedExportJobRefusal,
  type ManagedExportSnapshotV1,
} from '../../model/managedDashboardExport'
import { inspectManagedExportCapture } from '../../model/managedDashboardExportSnapshot'
import type { ManagedPdfPagePlan, ManagedPdfPlanResult } from '../../model/managedDashboardPdfPlan'
import {
  MANAGED_DASHBOARD_PDF_VIEWPORT,
  planManagedDashboardPdf,
} from './managedDashboardPdfPlan'
import { resolveFigureCaptions } from './managedDashboardLayoutState'
import { managedChartPngCommands, type ManagedChartPngActionPorts } from './useManagedChartPngAction'

/** The header control's accessible name. */
export const MANAGED_DASHBOARD_PDF_ACTION_LABEL = 'Export dashboard as PDF'

/**
 * Why an envelope is not a coherent whole-dashboard export.
 *
 * `incomplete`, `duplicate` and `output_limit` are the incompatible envelopes
 * task 011 names; `layout` covers a trusted binding with no declared charts;
 * `readability` is 009 refusing to place a figure at the label floor.
 */
export type ManagedDashboardPdfBlockReason = 'incomplete' | 'duplicate' | 'output_limit' | 'layout' | 'readability'

/** A pre-flight refusal of the accepted envelope; no command was issued. */
export interface ManagedDashboardPdfBlock {
  reason: ManagedDashboardPdfBlockReason
  /** The chart ids concerned, empty when the whole layout is unusable. */
  chartIds: readonly string[]
  message: string
}

const BLOCK_MESSAGES: Record<ManagedDashboardPdfBlockReason, string> = {
  incomplete: 'Some charts are missing from the current results, so the dashboard PDF cannot be exported.',
  duplicate: 'A chart appears more than once in the current results, so the dashboard PDF cannot be exported.',
  output_limit: 'Some charts exceed the display limit. Refine the selection before exporting the dashboard PDF.',
  layout: 'This dashboard has no chart layout to export.',
  // Replaced by 009's own refusal text whenever the planner refuses.
  readability: 'The dashboard charts cannot be placed at a readable size, so the PDF was not produced.',
}

function block(
  reason: ManagedDashboardPdfBlockReason,
  chartIds: readonly string[] = [],
  message: string = BLOCK_MESSAGES[reason],
): ManagedDashboardPdfBlock {
  return Object.freeze({ reason, chartIds: Object.freeze([...chartIds]), message })
}

/**
 * Whether 004's frozen snapshot carries exactly the declared positions, once each.
 *
 * A missing, duplicated or over-limit position makes the envelope incoherent,
 * and an incoherent envelope can never become a complete document. The check
 * runs before every command, so the refusal is the caller's and carries a
 * message the header can show.
 */
export function managedDashboardPdfBlock(
  binding: DashboardPackageBinding | null,
  snapshot: ManagedExportSnapshotV1 | null,
): ManagedDashboardPdfBlock | null {
  if (!binding || !snapshot) return null
  const declared = new Set(binding.snapshot.charts.map((chart) => chart.id))
  if (declared.size === 0) return block('layout')
  const seen = new Set<string>()
  const limited: string[] = []
  for (const position of snapshot.positions) {
    if (seen.has(position.chartId)) return block('duplicate', [position.chartId])
    seen.add(position.chartId)
    if (!declared.has(position.chartId)) return block('incomplete', [position.chartId])
    if (position.state.kind === 'output_limit') limited.push(position.chartId)
  }
  if (limited.length > 0) return block('output_limit', limited)
  const missing = [...declared].filter((chartId) => !seen.has(chartId))
  if (missing.length > 0) return block('incomplete', missing)
  return null
}

/** The browser-only work the hook performs around the command. */
export type ManagedDashboardPdfActionPorts = ManagedChartPngActionPorts

/** The production browser ports, shared with the chart PNG action. */
export const MANAGED_DASHBOARD_PDF_BROWSER_PORTS: ManagedDashboardPdfActionPorts = Object.freeze({
  createObjectURL: (blob: Blob) => URL.createObjectURL(blob),
  revokeObjectURL: (url: string) => { URL.revokeObjectURL(url) },
  document: Object.freeze({
    createElement: (tag: 'a') => document.createElement(tag),
    body: Object.freeze({ appendChild: (node: HTMLAnchorElement) => { document.body.appendChild(node) } }),
  }),
})

export interface UseManagedDashboardPdfActionResult {
  /** Whether the header may render the action at all. */
  available: boolean
  /** Whether the shared export reservation is currently held. */
  busy: boolean
  /** Whether one PDF request is running from this dashboard. */
  pending: boolean
  /** Why the accepted envelope cannot be exported, or `null` when it can. */
  blocked: ManagedDashboardPdfBlock | null
  /** The last typed refusal, or `null` after a success. */
  refusal: ManagedExportJobRefusal | null
  /** The visible refusal text, or `null`. */
  message: string | null
  /** Issue exactly one dashboard PDF export; resolves when the action settled. */
  exportPdf: () => Promise<void>
}

export interface UseManagedDashboardPdfActionInput {
  /** The trusted binding whose declared layout defines the exported positions. */
  binding: DashboardPackageBinding | null
  /**
   * The accepted capture source; absent means the host has no coherent, current
   * snapshot, so there is no action. 004's frozen projection is read through the
   * command's own `capture` port, so the envelope checked here is exactly the
   * envelope the command will embed.
   */
  capture: ManagedExportCaptureInput | null
  /**
   * Replace 009's planner. Production never passes this; a headless caller that
   * already resolved a plan uses it, and so does a test that needs the action to
   * run past the frozen label floor.
   */
  planFor?: (binding: DashboardPackageBinding, snapshot: ManagedExportSnapshotV1) => ManagedPdfPlanResult
  /** The installed callable command surface (005); defaults to production. */
  commands?: ManagedExportCommands
  /** The browser-only ports. */
  ports?: ManagedDashboardPdfActionPorts
}

/**
 * The coherent acceptance of one capture source: its frozen snapshot and its
 * page plan, or the reason the action cannot be offered.
 */
interface PdfAcceptance {
  snapshot: ManagedExportSnapshotV1
  plan: ManagedPdfPagePlan
}

function acceptPdf(
  commands: ManagedExportCommands,
  binding: DashboardPackageBinding | null,
  capture: ManagedExportCaptureInput | null,
  planFor: (binding: DashboardPackageBinding, snapshot: ManagedExportSnapshotV1) => ManagedPdfPlanResult,
): PdfAcceptance | ManagedDashboardPdfBlock | null {
  if (!binding || !capture) return null
  const projected = commands.capture(capture, { kind: 'pdf' })
  if (!projected.ok) return block(reasonForRefusal(projected.reason), projected.chartIds, projected.message)
  const incoherent = managedDashboardPdfBlock(binding, projected.snapshot)
  if (incoherent) return incoherent
  const plan = planFor(binding, projected.snapshot)
  // 009's refusal is the caller's to report: the command would only repeat it as
  // `encode_failed` after rendering every figure for nothing.
  if (!plan.ok) return block(plan.reason === 'chart_label_floor' ? 'readability' : 'layout', plan.chartCodes, plan.message)
  return { snapshot: projected.snapshot, plan }
}

/** The cheap render-time pre-flight, shared with the frozen projection. */
function inspectPdfEnvelope(
  binding: DashboardPackageBinding | null,
  capture: ManagedExportCaptureInput | null,
): ManagedDashboardPdfBlock | null {
  if (!binding || !capture) return null
  if (binding.snapshot.charts.length === 0) return block('layout')
  const inspection = inspectManagedExportCapture(capture, { kind: 'pdf' })
  if (inspection.ok) return null
  return block(reasonForRefusal(inspection.reason), inspection.chartIds, inspection.message)
}

/** Map 004's projection refusal onto the action's own pre-flight vocabulary. */
function reasonForRefusal(reason: string): ManagedDashboardPdfBlockReason {
  switch (reason) {
    case 'missing':
    case 'unexpected':
      return 'incomplete'
    case 'duplicate':
      return 'duplicate'
    case 'output_limit':
      return 'output_limit'
    default:
      return 'layout'
  }
}

/**
 * Mount the V2 dashboard PDF action.
 *
 * The returned `exportPdf` is the action's only entry point, so a button, a
 * keyboard activation and a programmatic caller all run the same one-command
 * path over the same shared reservation.
 */
export function useManagedDashboardPdfAction(input: UseManagedDashboardPdfActionInput): UseManagedDashboardPdfActionResult {
  const { binding, capture, planFor } = input
  // One command set per module, never one per render: the shared reservation is
  // global, and re-creating the set here would also re-run `acceptance` (the
  // whole-document projection and its deep frozen snapshot) on every parent
  // render — hundreds of milliseconds on a full dashboard for a draft edit that
  // changed nothing (task 369 criterion 2).
  const commands = input.commands ?? managedChartPngCommands()
  const ports = input.ports ?? MANAGED_DASHBOARD_PDF_BROWSER_PORTS
  const [pending, setPending] = useState(false)
  const [refusal, setRefusal] = useState<ManagedExportJobRefusal | null>(null)
  const [pressBlock, setPressBlock] = useState<{
    binding: DashboardPackageBinding
    capture: ManagedExportCaptureInput
    block: ManagedDashboardPdfBlock
  } | null>(null)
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

  const planner = planFor ?? planManagedDashboardPdf
  // Render-time admission is the cheap shared inspection only: no frozen
  // snapshot and no planner run until the user actually issues the export.
  const renderBlock = useMemo(
    () => inspectPdfEnvelope(binding, capture),
    [binding, capture],
  )
  const activePressBlock = pressBlock !== null &&
    pressBlock.binding === binding && pressBlock.capture === capture
    ? pressBlock.block : null
  const blocked = renderBlock ?? activePressBlock
  const busy = commands.isBusy()
  const available = binding !== null && capture !== null &&
    renderBlock === null && activePressBlock === null && (!busy || pending)

  const exportPdf = useCallback(async (): Promise<void> => {
    if (!available || !capture || !binding || pending) return
    // Freeze/plan exactly once on invocation; a refusal discovered here becomes
    // the same blocked result and issues no command.
    const acceptance = acceptPdf(commands, binding, capture, planner)
    if (acceptance === null) return
    if ('reason' in acceptance) {
      setPressBlock({ binding, capture, block: acceptance })
      return
    }
    const abort = new AbortController()
    controller.current = abort
    setPending(true)
    setRefusal(null)

    let outcome: ManagedExportCommandResult
    try {
      outcome = await commands.exportManagedDashboardPdf({
        capture,
        // The dashboard PDF opts into the content sizing policy (task 164): the
        // approved viewport is the starting envelope, and the shared render plan
        // may narrow the width so the whole document fits the unchanged limits
        // with complete labels. The figures, render requests and page placement
        // all consume that one plan.
        viewport: { width: MANAGED_DASHBOARD_PDF_VIEWPORT.width, height: MANAGED_DASHBOARD_PDF_VIEWPORT.height },
        sizing: 'content',
        // The product caption copy (task 161 V2), from the committed resource.
        captions: resolveFigureCaptions(binding.package_key),
        signal: abort.signal,
        budget: { pageCount: acceptance.plan.pageCount },
      })
    } catch {
      // 005 maps its own failures to typed refusals; a throw here can only be an
      // injected port misbehaving, and it still must not wedge the header.
      if (mounted.current) {
        setRefusal(internalRefusal())
        setPending(false)
      }
      return
    } finally {
      if (controller.current === abort) controller.current = null
    }
    if (!mounted.current) {
      // Unmounted during deferred work: never start a download. The artifact's
      // released URL is disposed through the idempotent release (005).
      if (outcome.ok) commands.releaseArtifactUrl(outcome.artifact.url)
      return
    }
    if (!outcome.ok) {
      setRefusal(outcome)
      setPending(false)
      return
    }

    try {
      downloadArtifact(outcome.artifact, ports)
    } catch {
      setRefusal(internalRefusal())
    } finally {
      commands.releaseArtifactUrl(outcome.artifact.url)
    }
    setPending(false)
  }, [available, binding, capture, commands, pending, planner, ports])

  return {
    available,
    busy,
    pending,
    blocked,
    refusal,
    message: refusal ? refusal.message : null,
    exportPdf,
  }
}

/**
 * Write the released artifact through the browser's download flow.
 *
 * A fresh object URL is created for the transient anchor and revoked in
 * `finally`, whatever happens; the artifact's own URL stays the caller's.
 */
function downloadArtifact(artifact: ManagedExportArtifact, ports: ManagedDashboardPdfActionPorts): void {
  const url = ports.createObjectURL(artifact.blob)
  const anchor = ports.document.createElement('a')
  try {
    anchor.href = url
    anchor.download = artifact.filename
    ports.document.body.appendChild(anchor)
    anchor.click()
  } finally {
    anchor.remove()
    ports.revokeObjectURL(url)
  }
}

/** A typed refusal for a failure that happened after the command released bytes. */
function internalRefusal(): ManagedExportJobRefusal {
  return Object.freeze({
    ok: false as const,
    reason: 'internal' as const,
    chartIds: Object.freeze([]),
    message: 'The dashboard PDF could not be downloaded. Try again.',
  })
}

