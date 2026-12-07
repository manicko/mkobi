/**
 * Callable export commands for the managed V2 dashboard, and the one shared
 * browser-work reservation behind them.
 *
 * This is the Agent-First parity anchor for the export slices: the PNG and PDF
 * actions wired in later tasks (008/011) call exactly these commands, and so does
 * a headless test. Nothing here imports React, Plotly or pdfmake — every piece of
 * browser I/O (renderer, encoder, clock, blob-URL factory, live session) is an
 * injected port, so the whole scheduling contract runs under Vitest.
 *
 * The module imports 004's {@link ManagedExportSnapshotV1} projection and never
 * re-declares it; {@link captureManagedExportSnapshot} is re-exported so callers
 * reach one coherent export surface.
 *
 * Scheduling contract (plan 26 §"Shared export contract", task 005):
 *
 * - **One in-flight job.** A reservation guards every export. A second request
 *   is refused as `busy` unless it asks to be `deferred`, in which case it waits
 *   in a strict FIFO queue and reports its own outcome when admitted.
 * - **Preflight before allocation.** Logical size, per-image and per-job decoded
 *   pixels, metadata bytes, page count and the 384 MiB working-buffer estimate
 *   are checked before the renderer is called. Actual output is checked again
 *   before any bytes are released.
 * - **Recheck at every await.** Live session revision, captured generation and
 *   query identity, abort signal and both deadlines are revalidated before the
 *   first adapter call, between awaited calls and immediately before release.
 * - **Hold the slot until cleanup.** After timeout, abort, authority loss or a
 *   throw the slot stays reserved until the adapter's own promise settles, so
 *   two browser renders can never overlap even when the adapter cannot
 *   interrupt.
 * - **No partial output.** Only a fully validated artifact leaves this module;
 *   every other path returns a typed {@link ManagedExportRefusal} without bytes.
 *
 * Plotly's rejected-render ghost div (research-007-010, Tech Lead ruling #2) is
 * accepted as *bounded* precisely because of the one-in-flight rule above: the
 * worst case is a single leaked `-5000px` host, never an unbounded pile of them.
 */

import type { AuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import type { DashboardQueryDimensionMode } from '../../../shared/types/enums'
import type { ChartResult } from '../../../shared/types/managedDashboard.types'
import type { DashboardPackageBinding, PackageChartDefinition } from '../../../shared/types/api.types'
import { managedDashboardContextSignature, managedGenerationSignature } from '../api/managedDashboardApi'
import {
  classifyManagedChart,
  convertManagedChartPresentation,
  isManagedChartDrawable,
  type ManagedChartFigure,
} from '../ui/charts/managedChartConversion'
import { MANAGED_PDF_FIGURE_TYPE, type ManagedFigureTypography, type ManagedFigureViewport } from '../ui/charts/managedChartFigureType'
import type { ChartPaletteId, ManagedV2FigureInput } from '../ui/charts/managedChartPalette'
import {
  MANAGED_PDF_DOCUMENT_TITLE,
  managedFigureSmallestTextPx,
  managedPdfSnapshotContext,
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
} from './managedDashboardPdfPlan'
import type { ManagedExportCaptureTarget } from './managedDashboardExportSnapshot'
import {
  boundManagedPopulation,
  planManagedExportRender,
  type ManagedPopulationDocument,
  type ManagedRenderPlan,
  type ManagedRenderSizingPolicy,
} from './managedExportRenderPlan'
import {
  MANAGED_EXPORT_FALLBACK_STEM,
  MANAGED_EXPORT_FILENAME_PREFIX,
  managedExportFilenameStem,
} from './managedExportFilename'
import {
  type ManagedExportCaptureInput,
  type ManagedExportCaptureResult,
  type ManagedExportRefusal,
  type ManagedExportRefusalReason,
  type ManagedExportSnapshotV1,
} from './managedDashboardExportSnapshot'

export {
  MANAGED_EXPORT_FALLBACK_STEM,
  MANAGED_EXPORT_FILENAME_PREFIX,
  MANAGED_EXPORT_MAX_STEM_LENGTH,
  managedExportFilename,
  managedExportFilenameStem,
} from './managedExportFilename'

export { captureManagedExportSnapshot } from './managedDashboardExportSnapshot'
export type {
  ManagedExportCaptureInput,
  ManagedExportCaptureResult,
  ManagedExportRefusal,
  ManagedExportRefusalReason,
  ManagedExportSnapshotV1,
} from './managedDashboardExportSnapshot'

/**
 * Admission bounds for one export job.
 *
 * The values live in the dependency-free {@link managedExportGeometryPolicy}
 * leaf so the pure render planner can share them without importing this command
 * module (task 165 repair: that import was a cycle). They are re-exported here
 * unchanged, so every existing consumer keeps its import site.
 */
export { MANAGED_EXPORT_LIMITS, estimateManagedExportWorkingBytes, figureTypeFor }
import {
  CAPTION_CSS_PX_TO_PT,
  MANAGED_EXPORT_LIMITS,
  estimateManagedExportWorkingBytes,
  figureTypeFor,
} from './managedExportGeometryPolicy'

/** Wall-clock deadlines in milliseconds. */
export const MANAGED_EXPORT_JOBS = Object.freeze({
  png: 15_000,
  pdf: 30_000,
  total: 120_000,
})

/** The palette source; read exactly once per command invocation. */
export interface ManagedExportPaletteSource {
  get: () => ChartPaletteId
}

/** The declaration labels a filename is derived from. */
export interface ManagedExportFilenameInput {
  code: string
  label: string | null
}

/** A caller-supplied logical output size. */
export interface ManagedExportViewport {
  width: number
  height: number
}

/**
 * One figure render request handed to the injected renderer port.
 *
 * `figure` is a figure converted from the captured result with the captured
 * palette, compiled at `figureType`; `width`/`height` are explicit logical
 * dimensions and `scale` is the fixed 2× output multiplier. The adapter owns
 * Plotly interop, fonts and its offscreen host; it must not mutate the figure.
 */
export interface ManagedExportPngRequest {
  chartId: string
  figure: ManagedChartFigure
  /** The typography profile `figure` was compiled with; the PNG keeps the screen profile. */
  figureType: ManagedFigureTypography
  width: number
  height: number
  scale: typeof MANAGED_EXPORT_LIMITS.imageScale
}

/** One encoded dashboard image inside a {@link ManagedExportPdfRequest}. */
export interface ManagedExportPdfImage {
  chartId: string
  dataUrl: string
}

/** One document encode request handed to the injected encoder port. */
export interface ManagedExportPdfRequest {
  snapshot: ManagedExportSnapshotV1
  /** Rendered PNG data URLs per chart id, in declared position order. */
  images: readonly ManagedExportPdfImage[]
  viewport: ManagedExportViewport
  /**
   * The per-chart logical geometry the images were rendered at (task 164). Present
   * only for a content plan, so PDF placement uses the raster's own size instead
   * of one fixed 1600 x 650 guess; absent keeps the pre-task placement.
   *
   * `typography` and `labelPt` are additive (task 164 repair): the pre-repair
   * request dropped them, so the planner re-derived the label size from the global
   * profile constant and could misplace a plan whose own typography differed.
   */
  charts?: Readonly<Record<string, {
    readonly width: number
    readonly height: number
    readonly typography?: ManagedFigureTypography
    readonly labelPt?: number
  }>>
}

/** Admission data an upstream page planner (009) may resolve for a PDF. */
export interface ManagedExportBudgetOverrides {
  /** The page count the plan resolved. */
  pageCount?: number
  /** Encoded image bytes the caller already retains outside this job. */
  encodedBytesRetained?: number
}

/** Everything a caller must hand the commands; all of it is already-accepted state. */
export interface ManagedExportControlInput {
  /** The accepted capture source (004's input shape). */
  capture: ManagedExportCaptureInput
  /** The intended logical output size. */
  viewport: ManagedExportViewport
  /** The chart to export for a PNG; ignored for a PDF. */
  chartId?: string
  /** The declaration labels a PNG filename is derived from. */
  filename?: ManagedExportFilenameInput
  /** The abort signal for this request. */
  signal: AbortSignal
  /** The palette source; defaults to the palette frozen inside the capture. */
  palette?: ManagedExportPaletteSource
  /** Optional admission data an upstream planner resolved. */
  budget?: ManagedExportBudgetOverrides
  /**
   * The product caption copy (task 161 V2). The caller supplies it from the
   * committed presentation resource so this layer never reads the UI copy.
   */
  captions?: ManagedV2FigureInput['captions']
  /**
   * The sizing policy (task 164). Omitted or `fixed` keeps today's explicit
   * viewport contract byte-for-byte; `content` treats `viewport.width` as a
   * starting envelope and lets the render plan narrow it to fit every limit.
   */
  sizing?: ManagedRenderSizingPolicy
}

/** How a command should behave when another export holds the reservation. */
export interface ManagedExportCommandOptions {
  /** Wait in the FIFO queue instead of refusing as `busy`. */
  deferred?: boolean
}

/**
 * Every adapter the commands call. A production wiring supplies the Plotly
 * renderer (007), the pdfmake encoder (010), the browser token store and
 * `Date.now`/`setTimeout`; a test supplies fakes.
 */
export interface ManagedExportPorts {
  /** 004's synchronous projection. */
  capture: (input: ManagedExportCaptureInput, target: ManagedExportCaptureTarget) => ManagedExportCaptureResult
  /** Render one figure to a PNG data URL (007's adapter). */
  render: (request: ManagedExportPngRequest) => Promise<string>
  /** Encode one dashboard PDF to a Blob (010's adapter). */
  encode: (request: ManagedExportPdfRequest) => Promise<Blob>
  /** The live authenticated session authority. */
  authority: () => AuthenticatedSessionAuthority
  /**
   * The clock the job deadlines are measured with.
   *
   * Production supplies `Date.now()`, an absolute epoch value, so this is a
   * time *source*, not an elapsed count: every deadline is compared against
   * `now() - context.start`, never against `now()` itself.
   *
   * `managedDashboardExport.deadlines.test.ts` injects a fake clock at an epoch
   * magnitude for exactly that reason: a raw-clock comparison would fail there.
   * The other suites start their fake clock at `0`, which is a valid elapsed
   * counter and cannot catch a unit mix-up on its own.
   */
  now: () => number
  /** Schedule a callback; returns a handle for `clearTimeout`. */
  setTimeout: (fn: () => void, ms: number) => unknown
  /** Cancel a scheduled callback. */
  clearTimeout: (handle: unknown) => void
  /** Create a downloadable URL for a released blob. */
  createArtifactUrl: (blob: Blob) => string
  /** Dispose an artifact URL (safe to call more than once). */
  revokeArtifactUrl: (url: string) => void
}

/** The released bytes of one export; the caller downloads and disposes `url`. */
export interface ManagedExportArtifact {
  blob: Blob
  mimeType: 'image/png' | 'application/pdf'
  filename: string
  url: string
  /** The frozen projection embedded in the bytes by the downstream encoder. */
  snapshot: ManagedExportSnapshotV1
}

export interface ManagedExportArtifactResult {
  ok: true
  artifact: ManagedExportArtifact
}

/** An artifact, or the typed refusal that replaced it. */
export type ManagedExportCommandResult = ManagedExportArtifactResult | ManagedExportJobRefusal

/** The callable export surface every caller (UI and headless) shares. */
export interface ManagedExportCommands {
  exportManagedChartPng: (
    input: ManagedExportControlInput,
    options?: ManagedExportCommandOptions,
  ) => Promise<ManagedExportCommandResult>
  exportManagedDashboardPdf: (
    input: ManagedExportControlInput,
    options?: ManagedExportCommandOptions,
  ) => Promise<ManagedExportCommandResult>
  /** Whether a job currently holds the reservation (including cleanup). */
  isBusy: () => boolean
  /** Dispose an artifact URL; safe to call more than once. */
  releaseArtifactUrl: (url: string) => void
  /**
   * 004's projection over an already-accepted capture source.
   *
   * Read-only and synchronous, so a UI action that needs the frozen snapshot
   * before it issues a command (011's page plan, card admission) reads exactly
   * the projection the command will embed — same 004 call, never a copy.
   */
  capture: (input: ManagedExportCaptureInput, target: ManagedExportCaptureTarget) => ManagedExportCaptureResult
}

export type ManagedExportJobKind = 'png' | 'pdf'

/**
 * The scheduling and budget refusals this module adds to 004's projection
 * refusals. `busy`, `abort_requested`, the four limits, the two deadlines and
 * the adapter failures are all "actionable refusals without bytes".
 */
export type ManagedExportJobRefusalReason =
  | 'busy'
  | 'abort_requested'
  | 'pixel_limit'
  | 'encoded_limit'
  | 'page_limit'
  | 'buffer_limit'
  | 'metadata_limit'
  | 'timeout'
  | 'render_failed'
  | 'readability_limit'
  | 'encode_failed'
  | 'not_pdf'
  | 'unknown_target'
  | 'not_drawable'
  | 'internal'

/** The orchestrator's reasons plus every projection reason 004 can return. */
export type ManagedExportRefusalCode = ManagedExportJobRefusalReason | ManagedExportRefusalReason

/** The phase of a job a deadline refusal was raised from. */
export type ManagedExportJobStage = 'render' | 'encode'

/**
 * Which bound ended a job.
 *
 * `per_call` is the adapter's own budget; `job_total` is the cumulative ceiling
 * every figure of one job shares. A timeout names exactly one of them, so a
 * starved figure can never be reported as a whole job that ran too long.
 */
export type ManagedExportJobDeadline = 'per_call' | 'job_total'

/** Where a job stopped, appended to a timeout refusal. */
export interface ManagedExportJobStageRefusal {
  /** The phase that was running when the bound fired. */
  stage: ManagedExportJobStage
  /** The zero-based render position; `0` for a single chart PNG. */
  figureIndex: number
  /** The bound that fired. */
  deadline: ManagedExportJobDeadline
}

/**
 * A refusal from any export path.
 *
 * 004's {@link ManagedExportRefusal} describes the projection reasons; the
 * orchestrator adds scheduling and budget reasons to the same shape, so a caller
 * matches one object and never learns which layer refused.
 *
 * A `timeout` additionally carries {@link ManagedExportJobStageRefusal}: the
 * human message stays the same for every bound, and the appended fields are what
 * identify the first stalled stage in evidence and tests.
 */
export type ManagedExportJobRefusal = Omit<ManagedExportRefusal, 'reason'> & {
  reason: ManagedExportRefusalCode
} & Partial<ManagedExportJobStageRefusal>

const JOB_REFUSAL_MESSAGES: Record<ManagedExportRefusalCode, string> = {
  busy: 'Another export is already being prepared. Wait for it to finish and try again.',
  abort_requested: 'The export was cancelled.',
  pixel_limit: 'The requested chart size exceeds the export limit. Try again with a smaller viewport.',
  encoded_limit: 'The export exceeded its size limit, so it was not produced.',
  page_limit: 'The dashboard needs more pages than an export may contain.',
  buffer_limit: 'The export would need more browser memory than it may use, so it was not started.',
  metadata_limit: 'The export description is too large to embed in the file.',
  timeout: 'The export took too long and was stopped.',
  render_failed: 'A chart could not be rendered for export.',
  readability_limit:
    'The selection is too large to print legibly, even after limiting each chart to its most relevant items. Refine the selection before exporting.',
  encode_failed: 'The export file could not be written.',
  not_pdf: 'The export did not produce a readable PDF document.',
  unknown_target: 'The requested chart is not part of this dashboard layout.',
  not_drawable: 'This chart has no drawable figure, so it cannot be exported as an image.',
  internal: 'The export could not be completed because its captured state was inconsistent.',
  authority: 'The signed-in session changed. Refresh the dashboard and try the export again.',
  generation_mismatch: 'The dashboard data changed while preparing the export. Refresh and try again.',
  scope_mismatch: 'The charts were not calculated for the current selection. Refresh and try again.',
  missing: 'Some charts are missing from the current results, so the export was cancelled.',
  duplicate: 'A chart appears more than once in the current results, so the export was cancelled.',
  unexpected: 'The current results include charts outside the requested set, so the export was cancelled.',
  output_limit: 'Some charts exceed the display limit. Refine the selection before exporting.',
  year_unresolved: 'No structure year is available for the current selection, so the export was cancelled.',
}

/**
 * Build the typed refusal for one reason.
 *
 * 004 owns the projection reasons (`authority`, `generation_mismatch`, …); the
 * orchestrator adds the scheduling and budget reasons. Both are the same
 * {@link ManagedExportRefusal} shape, so a caller never branches on the source.
 * A refusal 004 already produced is returned unchanged, so its own message is
 * never replaced.
 *
 * `stage` is appended only to a `timeout`: the message of every bound stays the
 * same, while the identity of the bound rides on the same frozen object.
 */
function jobRefusal(
  reason: ManagedExportRefusalCode,
  stage?: ManagedExportJobStageRefusal,
): ManagedExportJobRefusal {
  return Object.freeze({
    ok: false as const,
    reason,
    chartIds: Object.freeze([]),
    message: JOB_REFUSAL_MESSAGES[reason],
    ...(stage ?? {}),
  })
}

/**
 * A deadline refusal that names the bound which fired and the work it stopped.
 *
 * The cumulative ceiling and an adapter's own budget are different mechanisms
 * with different repairs, so they are never collapsed into one unlabelled
 * "too long" any more.
 */
function deadlineRefusal(
  stage: ManagedExportJobStage,
  figureIndex: number,
  deadline: ManagedExportJobDeadline,
): ManagedExportJobRefusal {
  return jobRefusal('timeout', { stage, figureIndex, deadline })
}

// ---------------------------------------------------------------------------
// Byte helpers
// ---------------------------------------------------------------------------

/** The base64 payload of a PNG data URL, or `null` if the value is malformed. */
function pngPayload(dataUrl: string): string | null {
  const separator = dataUrl.indexOf(',')
  if (separator < 0 || !/^data:image\/png;base64,/i.test(dataUrl)) return null
  return dataUrl.slice(separator + 1)
}

/** Decoded byte length of a base64 payload, computed without allocating it. */
function base64ByteLength(payload: string): number {
  const padding = payload.endsWith('==') ? 2 : payload.endsWith('=') ? 1 : 0
  return Math.floor((payload.length * 3) / 4) - padding
}


/** Decode a validated PNG data URL to the bytes the artifact must carry. */
function dataUrlToBytes(dataUrl: string): Uint8Array {
  const binary = atob(pngPayload(dataUrl) ?? '')
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes
}

function hasMagic(bytes: Uint8Array, magic: readonly number[]): boolean {
  if (bytes.length < magic.length) return false
  return magic.every((value, index) => bytes[index] === value)
}

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a] as const
const PDF_SIGNATURE = [0x25, 0x50, 0x44, 0x46, 0x2d] as const

// ---------------------------------------------------------------------------
// Deadlines
// ---------------------------------------------------------------------------

/** One deadline that flips once when its timer fires. */
interface Deadline {
  expired: boolean
  cancel: () => void
}


// ---------------------------------------------------------------------------
// Reservation
// ---------------------------------------------------------------------------

type QueueEntry = () => void

/**
 * One exclusive browser-work slot shared by every export.
 *
 * Admission is decided synchronously inside {@link ExportReservation.acquire},
 * so two commands invoked in the same tick can never both observe a free slot.
 * The queue is strict FIFO: a deferred request is admitted only when the active
 * job has fully settled and released the reservation.
 */
class ExportReservation {
  private active = false
  private readonly queue: QueueEntry[] = []

  isBusy(): boolean {
    return this.active
  }

  acquire(deferred: boolean): 'acquired' | 'queued' | 'busy' {
    if (!this.active) {
      this.active = true
      return 'acquired'
    }
    return deferred ? 'queued' : 'busy'
  }

  enqueue(entry: QueueEntry): void {
    this.queue.push(entry)
  }

  remove(entry: QueueEntry): void {
    const index = this.queue.indexOf(entry)
    if (index >= 0) this.queue.splice(index, 1)
  }

  /** Release the slot; a queued entry takes it over, otherwise the slot frees. */
  release(): void {
    const next = this.queue.shift()
    if (next) {
      next()
      return
    }
    this.active = false
  }
}

// ---------------------------------------------------------------------------
// Identity
// ---------------------------------------------------------------------------

interface CapturedIdentity {
  actorId: string
  sessionRevision: number
  generation: string
  market: string
  structure: string
}

function identityOf(input: ManagedExportControlInput): CapturedIdentity {
  const { capture } = input
  return {
    actorId: capture.actorId,
    sessionRevision: capture.sessionRevision,
    generation: managedGenerationSignature(capture.generation),
    market: managedDashboardContextSignature(capture.market),
    structure: managedDashboardContextSignature(capture.structure),
  }
}


interface CaptureOutcome {
  snapshot: ManagedExportSnapshotV1
  /** The palette to use for every figure of the job. */
  paletteId: ChartPaletteId
}

/**
 * Project the accepted state through 004, then freeze the palette.
 *
 * 004 already rejects a stale generation, scope or scope identity and reads the
 * live session, so its refusal is returned unchanged. The palette is read once
 * here (or taken from the explicit source) so a later palette change cannot
 * restyle an export that is already running. The snapshot's own query identity
 * must also match the caller's input, which guards a custom capture port.
 */
function capture(
  ports: ManagedExportPorts,
  input: ManagedExportControlInput,
  target: ManagedExportCaptureTarget,
): CaptureOutcome | ManagedExportJobRefusal {
  const result = ports.capture(input.capture, target)
  if (!result.ok) return result
  const { snapshot } = result
  const identity = identityOf(input)
  const frozen = snapshot.queryIdentity
  if (frozen.actor_id !== identity.actorId ||
      frozen.session_revision !== identity.sessionRevision ||
      frozen.generation !== identity.generation ||
      frozen.market !== identity.market ||
      frozen.structure !== identity.structure) {
    return jobRefusal('internal')
  }
  const paletteId = input.palette ? input.palette.get() : snapshot.metadata.palette_id
  return { snapshot, paletteId }
}

// ---------------------------------------------------------------------------
// Budget preflight
// ---------------------------------------------------------------------------

interface JobBudget {
  imageCount: number
  width: number
  height: number
  metadataBytes: number
  pageCount?: number
  encodedBytesRetained: number
}

/**
 * Everything that can be validated before the renderer is called.
 *
 * Logical size, per-image and per-job decoded pixels, metadata bytes, the page
 * cap and the working-buffer estimate all refuse here — never after an
 * allocation.
 */
export function preflightManagedExport(budget: JobBudget): ManagedExportJobRefusalReason | null {
  const { width, height } = budget
  if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) return 'pixel_limit'
  if (width > MANAGED_EXPORT_LIMITS.maxLogicalWidthPx || height > MANAGED_EXPORT_LIMITS.maxLogicalHeightPx) {
    return 'pixel_limit'
  }
  const perImage = width * height * MANAGED_EXPORT_LIMITS.imageScale ** 2
  if (perImage > MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerImage) return 'pixel_limit'
  if (perImage * budget.imageCount > MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob) return 'pixel_limit'
  if (budget.metadataBytes > MANAGED_EXPORT_LIMITS.maxMetadataBytes) return 'metadata_limit'
  if (budget.pageCount !== undefined && budget.pageCount > MANAGED_EXPORT_LIMITS.maxPdfPages) return 'page_limit'
  if (estimateManagedExportWorkingBytes(budget) > MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes) return 'buffer_limit'
  return null
}

// ---------------------------------------------------------------------------
// Figure conversion
// ---------------------------------------------------------------------------

/**
 * The declared chart contract a captured result belongs to.
 *
 * The projection freezes ids, codes, labels and the accepted result, but not the
 * full declaration. The declaration is therefore read from the trusted binding
 * the caller handed the command — never reconstructed — so kind, period,
 * orientation and segment policy are exactly the accepted ones.
 */
function chartDefinitionOf(binding: DashboardPackageBinding, chartId: string): PackageChartDefinition | null {
  return binding.snapshot.charts.find((chart) => chart.id === chartId) ?? null
}

/**
 * The single logical viewport a plan's render requests and PDF placement share.
 *
 * The callable boundary already carries one width/height pair, so a plan's
 * varying per-chart heights are collapsed here once: the plan's common width and
 * its tallest chart. Every consumer reads this value, so no stage re-derives it.
 */
export function managedExportViewportOf(plan: ManagedRenderPlan): ManagedExportViewport {
  const height = plan.charts.reduce((tallest, chart) => Math.max(tallest, chart.height), 0)
  return { width: plan.width, height: height || plan.totalLogicalHeight }
}

/**
 * The printed size, in points, of the text a figure drawn with `typography`
 * actually contains (task 164 repair).
 *
 * This is the one derivation candidate fit, preflight and the encoder share: the
 * figure's own smallest drawn font in CSS pixels, converted at 96 CSS px per inch.
 * The pre-repair export substituted an invented pair-slot constant (22 pt) here,
 * so the planner measured text that was never drawn. The page planner scales the
 * image into its slot and checks the 9 pt floor against this value, so a pair that
 * cannot keep its real text readable is now split, never claimed readable.
 */
function printedLabelPt(typography: ManagedFigureTypography): number {
  return managedFigureSmallestTextPx(typography) * CAPTION_CSS_PX_TO_PT
}

/**
 * Convert one declared position into the figure the renderer receives.
 *
 * Every figure uses the palette frozen for the job and the palette is never
 * re-read, so all figures of a document share one palette. The typography is the
 * job's own profile, so a dashboard PDF and a chart PNG draw the same chart
 * values, semantic colors and snapshot at their respective sizes. A position
 * without a drawable result has no figure and is never rendered.
 */
function figureFor(
  binding: DashboardPackageBinding,
  snapshot: ManagedExportSnapshotV1,
  position: ManagedExportSnapshotV1['positions'][number],
  paletteId: ChartPaletteId,
  dimensionMode: DashboardQueryDimensionMode,
  figureType: ManagedFigureTypography,
  viewport: ManagedExportViewport | ManagedFigureViewport,
  captions: ManagedExportControlInput['captions'],
): ManagedChartFigure | null {
  const result: ChartResult | undefined = snapshot.results[position.chartId]
  const definition = chartDefinitionOf(binding, position.chartId)
  if (position.kind !== 'chart' || !result || !definition) return null
  if (!isManagedChartDrawable(classifyManagedChart(result, definition))) return null
  // Presentation-only: the frozen snapshot already captured the selected
  // measure's display label (never the measure id). A snapshot without labels
  // keeps a valid figure with the unit standing alone.
  const measureLabel = snapshot.metadata.labels?.measure ?? null
  // The caller supplies the product caption copy (task 161 V2); a caller without
  // it keeps the figure's own safe fallback.
  // The logical viewport of the render request, before the adapter applies its
  // scale: geometry is planned in logical pixels, never device pixels.
  // The dashboard PDF prints each chart's title as its page caption, so the
  // raster must not repeat it; the standalone PNG keeps its in-image title.
  return convertManagedChartPresentation(
    definition, result, { paletteId, dimensionMode, measureLabel, captions, viewport }, figureType,
    { omitTitle: figureType === MANAGED_PDF_FIGURE_TYPE },
  ).figure
}

// ---------------------------------------------------------------------------
// Job execution
// ---------------------------------------------------------------------------

interface JobContext {
  ports: ManagedExportPorts
  input: ManagedExportControlInput
  /** Which job this is; it selects the figure typography profile. */
  kind: ManagedExportJobKind
  identity: CapturedIdentity
  /** The trusted binding the accepted results were calculated for. */
  binding: DashboardPackageBinding
  snapshot: ManagedExportSnapshotV1
  paletteId: ChartPaletteId
  dimensionMode: DashboardQueryDimensionMode
  /** The clock value when the job was admitted. */
  start: number
  /** Decoded bytes of every image this job has produced so far. */
  encodedBytes: number
  /** Adapter work still running; the slot is held until every one settles. */
  pending: Set<Promise<unknown>>
  /**
   * The planned geometry, when a content plan chose one (task 164). Each chart is
   * rendered and placed at exactly its own width and height; a fixed/omitted
   * caller has no map and keeps the caller's single explicit viewport.
   */
  planned?: ManagedRenderPlan
}

/** The remaining milliseconds of an adapter deadline, clipped to the job deadline. */
function remainingFor(context: JobContext, adapterMs: number): number {
  return Math.min(adapterMs, MANAGED_EXPORT_JOBS.total - (context.ports.now() - context.start))
}

/** Where a job currently stands; the stage a boundary check would stop. */
type ManagedExportJobPosition = Pick<ManagedExportJobStageRefusal, 'stage' | 'figureIndex'>

/**
 * The refusal that must end this job right now, or `null` to continue.
 *
 * Caller abort wins (the user asked to stop); an expired deadline stops the
 * job; a superseded live session or a different actor means any bytes produced
 * from now on are stale and must be discarded. Re-run before the first adapter
 * call, after every await and immediately before release.
 *
 * The position of the work in progress is supplied by the caller, because only
 * it knows which figure — or whether it was already encoding — the bound
 * stopped. The cumulative ceiling and the caller's own stop signal are reported
 * separately from an adapter's per-call budget: the ceiling is `job_total` and
 * an expired adapter budget is `per_call`.
 */
function boundary(
  context: JobContext,
  position: ManagedExportJobPosition,
  deadline: Deadline = { expired: false, cancel: () => undefined },
): ManagedExportJobRefusal | null {
  const { ports, identity, input } = context
  if (input.signal.aborted) return jobRefusal('abort_requested')
  if (deadline.expired) return deadlineRefusal(position.stage, position.figureIndex, 'per_call')
  if (ports.now() - context.start >= MANAGED_EXPORT_JOBS.total) {
    return deadlineRefusal(position.stage, position.figureIndex, 'job_total')
  }
  const live = ports.authority()
  if (live.revoked || live.revision !== identity.sessionRevision) return jobRefusal('authority')
  return null
}

/** The value a deadline race produces when the adapter has not finished. */
type Expired = { kind: 'expired' }

/**
 * Run `work` until it settles or the stop signal fires, whichever is first.
 *
 * A rejection from `work` propagates to the caller, which maps it to the right
 * adapter-failure reason; only a resolved value or a stop leaves this function.
 */
async function settleOrExpire<T>(
  work: Promise<T>,
  deadline: Promise<Expired>,
): Promise<{ kind: 'done'; value: T } | Expired> {
  return Promise.race([work.then((value) => ({ kind: 'done' as const, value })), deadline])
}

/** Await an adapter promise and swallow its outcome once the job already refused. */
async function ignoreOutcome<T>(work: Promise<T>): Promise<void> {
  try {
    await work
  } catch {
    // The adapter's outcome no longer matters: the job already refused.
  }
}

/**
 * Wait until every adapter promise registered by a stopped job has settled.
 *
 * New work can be registered while earlier work is still draining, so the loop
 * repeats until the set is empty. Failures are irrelevant here: the job's result
 * was already decided, and this only gates the reservation release.
 */
async function drain(pending: Set<Promise<unknown>>): Promise<void> {
  while (pending.size > 0) {
    await Promise.allSettled([...pending])
    if (pending.size === 0) return
    // Yield once so a finally-handler that removes the last entry can run.
    await Promise.resolve()
  }
}

/**
 * A stop signal for one adapter call: resolves when its deadline fires *or* the
 * caller aborts, whichever comes first.
 *
 * A single promise for both stop sources means the orchestrator waits on exactly
 * one channel and never polls; the adapter promise itself is still awaited by
 * the caller afterwards so the slot is held until the browser work settles.
 */
interface DeadlineSignal {
  promise: Promise<Expired>
  cancel: () => void
}

function deadlineSignal(ports: ManagedExportPorts, ms: number, signal: AbortSignal): DeadlineSignal {
  let resolve!: (value: Expired) => void
  let finished = false
  const promise = new Promise<Expired>((settle) => {
    resolve = (value) => {
      if (finished) return
      finished = true
      settle(value)
    }
  })
  const handle = ports.setTimeout(() => resolve({ kind: 'expired' }), Math.max(0, ms))
  const onAbort = (): void => resolve({ kind: 'expired' })
  signal.addEventListener('abort', onAbort, { once: true })
  if (signal.aborted) onAbort()
  return {
    promise,
    cancel: () => {
      signal.removeEventListener('abort', onAbort)
      ports.clearTimeout(handle)
    },
  }
}

interface RenderedImage {
  ok: true
  chartId: string
  dataUrl: string
  bytes: number
}

/**
 * Render one figure and validate its bytes before they may enter a document.
 *
 * Returns a typed refusal for malformed output, a missing PNG signature or an
 * over-limit image (per image and cumulative). On a deadline expiry the adapter
 * promise is still awaited before the refusal, so the caller can hold the
 * reservation until the browser work really finished.
 */
async function renderImage(
  context: JobContext,
  figure: ManagedChartFigure,
  chartId: string,
  figureIndex: number,
): Promise<RenderedImage | ManagedExportJobRefusal> {
  const position: ManagedExportJobPosition = { stage: 'render', figureIndex }
  const timer = deadlineSignal(context.ports, remainingFor(context, MANAGED_EXPORT_JOBS.png), context.input.signal)
  let work: Promise<string>
  try {
    // The planned size is the figure's own recompiled geometry (task 164).
    const viewport = chartViewport(context, chartId)
    work = context.ports.render({
      chartId,
      figure,
      figureType: compiledFigureType(context.kind),
      width: viewport.width,
      height: viewport.height,
      scale: MANAGED_EXPORT_LIMITS.imageScale,
    })
  } catch {
    timer.cancel()
    return jobRefusal('render_failed')
  }
  context.pending.add(work)
  const settled = work.finally(() => { context.pending.delete(work) })
  void ignoreOutcome(settled)
  const outcome = await settleOrExpire(work, timer.promise).catch(() => ({ kind: 'failed' as const }))
  timer.cancel()
  if (outcome.kind === 'failed') return jobRefusal('render_failed')
  // A stop returns the refusal now; the reservation waits for `pending`.
  if (outcome.kind === 'expired') return boundary(context, position) ?? deadlineRefusal('render', figureIndex, 'per_call')

  const afterRender = boundary(context, position)
  if (afterRender) return afterRender

  const dataUrl = outcome.value
  const payload = pngPayload(dataUrl)
  if (payload === null) return jobRefusal('render_failed')
  const bytes = base64ByteLength(payload)
  if (bytes > MANAGED_EXPORT_LIMITS.maxEncodedBytesPerImage) return jobRefusal('encoded_limit')
  if (context.encodedBytes + bytes > MANAGED_EXPORT_LIMITS.maxEncodedBytesPerJob) return jobRefusal('encoded_limit')
  try {
    if (!hasMagic(dataUrlToBytes(dataUrl), PNG_SIGNATURE)) return jobRefusal('render_failed')
  } catch {
    return jobRefusal('render_failed')
  }
  context.encodedBytes += bytes
  return { ok: true, chartId, dataUrl, bytes }
}

/** Every declared position that carries a result, in declared order. */
function drawablePositions(snapshot: ManagedExportSnapshotV1): ManagedExportSnapshotV1['positions'][number][] {
  return snapshot.positions.filter(
    (position) => position.kind === 'chart' && snapshot.results[position.chartId] !== undefined,
  )
}

/** The released artifact, with the projection it was produced from. */
function artifactFor(
  ports: ManagedExportPorts,
  snapshot: ManagedExportSnapshotV1,
  blob: Blob,
  mimeType: ManagedExportArtifact['mimeType'],
  filename: string,
): ManagedExportArtifact {
  return Object.freeze({ blob, mimeType, filename, url: ports.createArtifactUrl(blob), snapshot })
}

const PDF_FILENAME = `${MANAGED_EXPORT_FILENAME_PREFIX}${MANAGED_EXPORT_FALLBACK_STEM}.pdf` as const

/**
 * Render one figure to an exported PNG.
 *
 * A chart outside the captured layout refuses `unknown_target`; a position
 * without a drawable figure refuses `not_drawable`. Task 008 uses those two
 * refusals to decide whether the card action may be shown.
 */
async function runPng(context: JobContext): Promise<ManagedExportCommandResult> {
  const { input, snapshot } = context
  const position = input.chartId ? snapshot.positions.find((entry) => entry.chartId === input.chartId) : undefined
  if (!position) return jobRefusal('unknown_target')
  const figure = figureFor(
    context.binding, snapshot, position, context.paletteId, context.dimensionMode, compiledFigureType(context.kind), input.viewport,
    input.captions,
  )
  if (!figure) return jobRefusal('not_drawable')

  const beforeRender = boundary(context, { stage: 'render', figureIndex: 0 })
  if (beforeRender) return beforeRender
  const rendered = await renderImage(context, figure, position.chartId, 0)
  if (!('dataUrl' in rendered)) return rendered

  const beforeRelease = boundary(context, { stage: 'render', figureIndex: 0 })
  if (beforeRelease) return beforeRelease
  let bytes: Uint8Array
  try {
    bytes = dataUrlToBytes(rendered.dataUrl)
  } catch {
    return jobRefusal('render_failed')
  }
  if (!hasMagic(bytes, PNG_SIGNATURE)) return jobRefusal('render_failed')

  const stem = managedExportFilenameStem(input.filename?.code ?? position.code, input.filename?.label ?? position.label)
  const blob = new Blob([bytes.buffer as ArrayBuffer], { type: 'image/png' })
  return { ok: true, artifact: artifactFor(context.ports, snapshot, blob, 'image/png', `${stem}.png`) }
}

/**
 * Render every drawable position sequentially, then encode one dashboard PDF.
 *
 * Sequential rendering means only one Plotly host is ever alive, which is what
 * bounds the rejected-render ghost. Each image and the final document are
 * byte-checked; a non-drawable position stays in the snapshot as a labelled
 * placeholder the encoder renders as text, never as an empty chart.
 */
async function runPdf(context: JobContext): Promise<ManagedExportCommandResult> {
  const images: ManagedExportPdfImage[] = []
  const positions = drawablePositions(context.snapshot)
  for (const [figureIndex, position] of positions.entries()) {
    const stopped = boundary(context, { stage: 'render', figureIndex })
    if (stopped) return stopped
    // A content plan carries each chart's discovered geometry and the figure
    // compiled at it (task 162 repair): consume both, so a render can never fall
    // back to the caller's uniform frame. A fixed caller has no plan and keeps
    // compiling at its own viewport.
    const planned = context.planned?.charts.find((chart) => chart.chartId === position.chartId)
    const figure = planned?.figure ?? figureFor(
      context.binding, context.snapshot, position, context.paletteId, context.dimensionMode, compiledFigureType(context.kind), context.input.viewport,
      context.input.captions,
    )
    if (!figure) continue
    const rendered = await renderImage(context, figure, position.chartId, figureIndex)
    if (!('dataUrl' in rendered)) return rendered
    images.push({ chartId: rendered.chartId, dataUrl: rendered.dataUrl })
  }

  const beforeEncode = boundary(context, { stage: 'encode', figureIndex: positions.length })
  if (beforeEncode) return beforeEncode

  const timer = deadlineSignal(context.ports, remainingFor(context, MANAGED_EXPORT_JOBS.pdf), context.input.signal)
  let work: Promise<Blob>
  try {
    work = context.ports.encode({
      snapshot: context.snapshot,
      images,
      viewport: context.input.viewport,
      // The same per-chart geometry the renders used, so PDF placement cannot
      // drift from the raster it places (task 164 F-5).
      ...(context.planned ? { charts: plannedChartGeometry(context.planned) } : {}),
    })
  } catch {
    timer.cancel()
    return jobRefusal('encode_failed')
  }
  context.pending.add(work)
  void ignoreOutcome(work.finally(() => { context.pending.delete(work) }))
  const outcome = await settleOrExpire(work, timer.promise).catch(() => ({ kind: 'failed' as const }))
  timer.cancel()
  if (outcome.kind === 'failed') return jobRefusal('encode_failed')
  if (outcome.kind === 'expired') {
    return boundary(context, { stage: 'encode', figureIndex: positions.length }) ??
      deadlineRefusal('encode', positions.length, 'per_call')
  }

  const final = boundary(context, { stage: 'encode', figureIndex: positions.length })
  if (final) return final
  let bytes: Uint8Array
  try {
    bytes = new Uint8Array(await outcome.value.arrayBuffer())
  } catch {
    return jobRefusal('encode_failed')
  }
  if (!hasMagic(bytes, PDF_SIGNATURE)) return jobRefusal('not_pdf')
  if (bytes.byteLength > MANAGED_EXPORT_LIMITS.maxPdfBytes) return jobRefusal('encoded_limit')
  return {
    ok: true,
    artifact: artifactFor(context.ports, context.snapshot, outcome.value, 'application/pdf', PDF_FILENAME),
  }
}

// ---------------------------------------------------------------------------
// Admission and the factory
// ---------------------------------------------------------------------------

interface JobPlan {
  target: ManagedExportCaptureTarget
  imageCount: (snapshot: ManagedExportSnapshotV1) => number
  run: (context: JobContext) => Promise<ManagedExportCommandResult>
}

function planFor(kind: ManagedExportJobKind, input: ManagedExportControlInput): JobPlan {
  if (kind === 'png') {
    return { target: { kind: 'png', chartId: input.chartId ?? '' }, imageCount: () => 1, run: runPng }
  }
  return { target: { kind: 'pdf' }, imageCount: (snapshot) => drawablePositions(snapshot).length, run: runPdf }
}

/**
 * The typography a job's figures are COMPILED with.
 *
 * A PDF figure is printed into a page slot that may be shared with a sibling, so
 * it is compiled at the pair-safe size (task 164 repair); every other job keeps
 * its profile. The plan, the render request and the encoder all read this value,
 * so the compiled text, the placed text and the floor check agree.
 */
function compiledFigureType(kind: ManagedExportJobKind): ManagedFigureTypography {
  return figureTypeFor(kind)
}

/** A content plan plus the page/encoder projection it was admitted against. */
interface PlannedExport {
  plan: ManagedRenderPlan
  snapshot: ManagedExportSnapshotV1
}

/**
 * Resolve the job's geometry through the render plan (task 164, F-1/F-5).
 *
 * Derived once per command. A fixed (or omitted) policy returns no plan, so the
 * caller's single explicit viewport is used and behaviour is byte-identical to
 * the pre-task contract. A content policy recompiles every chart at each
 * candidate width through `recompute`, so the accepted plan carries each chart's
 * real content height and figure; that plan then feeds admission, every render
 * request and the PDF placement.
 */
function planForInput(
  input: ManagedExportControlInput,
  snapshot: ManagedExportSnapshotV1,
  kind: ManagedExportJobKind,
): PlannedExport | null | ManagedExportJobRefusal {
  if ((input.sizing ?? 'fixed') === 'fixed') return null
  const positions = drawablePositions(snapshot)
  const figureType = compiledFigureType(kind)
  // The bounded projection of each measured candidate width: the accepted width's
  // entry becomes the snapshot the renderer, admission and encoder all consume.
  const boundedByWidth = new Map<number, ManagedPopulationDocument>()
  const resolved = planManagedExportRender({
    charts: positions.map((position) => ({ chartId: position.chartId, height: input.viewport.height })),
    defaultWidth: input.viewport.width,
    policy: 'content',
    kind,
    pages: input.budget?.pageCount,
    // A PDF candidate bounds each over-ceiling figure to its largest readable
    // population BEFORE measuring it, so the height and label verdicts describe
    // the image that will actually be rendered (task 250). A PNG keeps the exact
    // pre-task compile: a screen raster has no page ceiling to clear.
    recompute: (width) => {
      if (kind !== 'pdf') {
        let labelsFit = true
        const charts = positions.map((position) => {
          const first = figureFor(
            input.capture.binding, snapshot, position, snapshot.metadata.palette_id,
            snapshot.metadata.dimension_mode, figureType, { width, sizing: 'content' }, input.captions,
          )
          const settled = Math.max(1, Math.round(first?.layout.height ?? input.viewport.height))
          const figure = figureFor(
            input.capture.binding, snapshot, position, snapshot.metadata.palette_id,
            snapshot.metadata.dimension_mode, figureType, { width, height: settled }, input.captions,
          ) ?? first
          if (first?.presentationLimit === 'label_layout_limit') labelsFit = false
          return {
            chartId: position.chartId,
            width,
            height: Math.max(1, Math.round(figure?.layout.height ?? settled)),
            figure,
          }
        })
        return { charts, labelsFit, pdfFloorOk: true }
      }
      const bounded = boundManagedPopulation({
        binding: input.capture.binding,
        snapshot,
        width,
        kind,
        captions: input.captions,
        fallbackHeight: input.viewport.height,
      })
      boundedByWidth.set(width, bounded)
      const charts = positions.map((position) => {
        const chart = bounded.charts[position.chartId]
        if (chart === undefined) {
          return { chartId: position.chartId, width, height: Math.max(1, input.viewport.height), figure: null }
        }
        return {
          chartId: position.chartId,
          width: chart.width,
          height: chart.height,
          figure: bounded.figures[position.chartId],
        }
      })
      return {
        charts,
        // A chart whose smallest population cannot clear the floor is a
        // readability refusal; every other bounded chart carries a placed figure.
        labelsFit: bounded.unreadable.length === 0,
        // The printable floor applies to PDF ONLY. The page planner is the one
        // authority on whether the bounded document clears it.
        pdfFloorOk: bounded.unreadable.length === 0
          && pdfPagePlanFits(bounded.snapshot, charts, figureType, width, input),
      }
    },
  })
  if (resolved.kind === 'refused') return jobRefusal(resolved.reason)
  const bounded = boundedByWidth.get(resolved.width)
  return { plan: resolved, snapshot: bounded?.snapshot ?? snapshot }
}

/**
 * Whether the REAL page planner can place every chart at the measured geometry
 * (task 164 repair).
 *
 * The pre-repair verdict approximated the print fit from width alone
 * (`pdfFloorHolds`), which disagreed with `planManagedPdfPages`: the plan claimed
 * a feasible document, eleven figures rendered, and the real planner then refused
 * `chart_label_floor` on G01. This runs the real planner — captions, pair and page
 * slots, per-figure typography — so feasibility is decided before any render.
 */
function pdfPagePlanFits(
  snapshot: ManagedExportSnapshotV1,
  charts: readonly { chartId: string; width?: number; height: number }[],
  figureType: ManagedFigureTypography,
  width: number,
  input: ManagedExportControlInput,
): boolean {
  const geometry: Record<string, ManagedPdfChartGeometry> = {}
  for (const chart of charts) {
    geometry[chart.chartId] = {
      // The exact source width this candidate compiled at: the planner measures
      // the placed ratio from it, not from a profile constant.
      width: chart.width ?? width,
      height: chart.height,
      // The natural printed size is the text the figure actually draws
      // (17 px = 12.75 pt), never the deleted pair-safe 22 pt constant, so this
      // preflight and the encoder's placement measure the same value.
      labelPt: printedLabelPt(figureType),
    }
  }
  const plan = planManagedPdfPages({
    snapshot,
    binding: input.capture.binding,
    charts: geometry,
    title: MANAGED_PDF_DOCUMENT_TITLE,
    context: managedPdfSnapshotContext(snapshot),
  })
  return plan.ok
}

/**
 * The per-chart logical geometry a plan carries, for the PDF placement.
 *
 * The chart geometry is the accepted plan's own per-chart width/height, and the
 * natural label size is the text the figure ACTUALLY draws (`printedLabelPt` of
 * the compiled profile) — the same value candidate fit and preflight used, so the
 * encoder executes the plan rather than re-deriving a substitute.
 */
function plannedChartGeometry(planned: ManagedRenderPlan) {
  return Object.fromEntries(planned.charts.map((chart) => [chart.chartId, {
    width: chart.width,
    height: chart.height,
    labelPt: printedLabelPt(chart.typography),
  }]))
}

/** The viewport a chart is rendered at: its planned size, or the caller's. */
function chartViewport(context: JobContext, chartId: string): ManagedExportViewport {
  const planned = context.planned?.charts.find((chart) => chart.chartId === chartId)
  return planned ? { width: planned.width, height: planned.height } : context.input.viewport
}
/**
 * Validate admission for one job before any allocation.
 *
 * In content mode the accepted plan's own per-chart widths and heights are what
 * is admitted: each chart's real decoded pixels are summed, and the working
 * buffer is priced by the shared per-image estimator (task 165's leaf) over those
 * exact sizes — never by a widest x tallest x count envelope, which charged every
 * chart the largest one's cost and disagreed with the plan every render and the
 * encoder consume.
 */
function admit(plan: JobPlan, input: ManagedExportControlInput, snapshot: ManagedExportSnapshotV1, planned?: ManagedRenderPlan): ManagedExportJobRefusal | null {
  const metadataBytes = new TextEncoder().encode(snapshot.serialized).byteLength
  const imageCount = plan.imageCount(snapshot)
  if (planned) {
    const images = planned.charts.map((chart) => ({ width: chart.width, height: chart.height }))
    const cumulativePixels = images.reduce((total, image) => total + image.width * image.height * MANAGED_EXPORT_LIMITS.imageScale ** 2, 0)
    // Per-image bounds use each chart's real size; the cumulative rows use the sum.
    for (const image of images) {
      if (!Number.isInteger(image.width) || !Number.isInteger(image.height) || image.width < 1 || image.height < 1) {
        return jobRefusal('pixel_limit')
      }
      if (image.width > MANAGED_EXPORT_LIMITS.maxLogicalWidthPx || image.height > MANAGED_EXPORT_LIMITS.maxLogicalHeightPx) {
        return jobRefusal('pixel_limit')
      }
      if (image.width * image.height * MANAGED_EXPORT_LIMITS.imageScale ** 2 > MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerImage) {
        return jobRefusal('pixel_limit')
      }
    }
    if (cumulativePixels > MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob) return jobRefusal('pixel_limit')
    const workingBytes = estimateManagedExportWorkingBytes({
      images,
      metadataBytes,
      pageCount: input.budget?.pageCount,
      encodedBytesRetained: input.budget?.encodedBytesRetained ?? 0,
    })
    return workingBytes > MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes ? jobRefusal('buffer_limit') : null
  }
  const budget: JobBudget = {
    imageCount,
    width: input.viewport.width,
    height: input.viewport.height,
    metadataBytes,
    pageCount: input.budget?.pageCount,
    encodedBytesRetained: input.budget?.encodedBytesRetained ?? 0,
  }
  const reason = preflightManagedExport(budget)
  return reason ? jobRefusal(reason) : null
}

async function execute(
  ports: ManagedExportPorts,
  kind: ManagedExportJobKind,
  input: ManagedExportControlInput,
  onJob: (job: { pending: Set<Promise<unknown>> }) => void,
): Promise<ManagedExportCommandResult> {
  if (input.signal.aborted) return jobRefusal('abort_requested')
  if (kind === 'png' && !input.chartId) return jobRefusal('unknown_target')

  const plan = planFor(kind, input)
  const captured = capture(ports, input, plan.target)
  if (!('snapshot' in captured)) return captured

  // One derivation: the plan's single viewport is what admission, every render
  // request and the PDF encoder all consume.
  const resolution = planForInput(input, captured.snapshot, kind)
  if (resolution !== null && 'reason' in resolution) return resolution
  const planned: ManagedRenderPlan | null = resolution?.plan ?? null
  // The bounded projection the plan was measured against: a reduced chart's
  // caption carries its population note and its result carries only the shown
  // entities, so the page and the encoded metadata state exactly what is drawn.
  const exportSnapshot = resolution?.snapshot ?? captured.snapshot
  // The admission envelope is the plan's widest chart; fixed callers keep theirs.
  const admitted = planned === null ? input : { ...input, viewport: managedExportViewportOf(planned) }

  const refusal = admit(plan, admitted, exportSnapshot, planned ?? undefined)
  if (refusal) return refusal

  const context: JobContext = {
    ports,
    input: admitted,
    planned: planned ?? undefined,
    kind,
    identity: identityOf(input),
    binding: input.capture.binding,
    snapshot: exportSnapshot,
    paletteId: captured.paletteId,
    dimensionMode: captured.snapshot.metadata.dimension_mode,
    start: ports.now(),
    encodedBytes: 0,
    pending: new Set(),
  }
  onJob(context)
  // The job has not rendered anything yet, so a stop here concerns its first
  // figure; only a caller abort or an authority loss can refuse without a stage.
  const started = boundary(context, { stage: 'render', figureIndex: 0 })
  if (started) return started
  return plan.run(context)
}

/**
 * Create the callable export commands over a set of injected ports.
 *
 * The returned object is the Agent-First parity anchor: a UI action and a
 * headless test call the same two commands. Admission is decided synchronously,
 * so at most one export holds the reservation at any time; a `deferred` request
 * waits for the active one and reports its own typed outcome. The reservation is
 * released only after the job's work and cleanup have settled, on every exit
 * path — success, refusal, throw, abort and authority loss.
 */
export function createManagedExportCommands(ports: ManagedExportPorts): ManagedExportCommands {
  const reservation = new ExportReservation()

  /**
   * Run one job, then release the reservation.
   *
   * The refusal reaches the caller as soon as the job stops, but the slot is
   * released only after every adapter promise the job started has settled — so
   * an interrupted render can never overlap the next export, even when the
   * adapter itself cannot be cancelled.
   */
  async function runWithCleanup(
    kind: ManagedExportJobKind,
    input: ManagedExportControlInput,
  ): Promise<ManagedExportCommandResult> {
    const job: { pending: Set<Promise<unknown>> } = { pending: new Set() }
    let result: ManagedExportCommandResult
    try {
      result = await execute(ports, kind, input, (started) => { job.pending = started.pending })
    } catch {
      result = jobRefusal('internal')
    }
    // The result returns now; the reservation is released asynchronously once
    // every adapter promise the job started has settled and been cleaned up, so
    // a caller is never blocked by an uncancellable render.
    void drain(job.pending).then(() => { reservation.release() })
    return result
  }

  function schedule(
    kind: ManagedExportJobKind,
    input: ManagedExportControlInput,
    options: ManagedExportCommandOptions,
  ): Promise<ManagedExportCommandResult> {
    const admission = reservation.acquire(options.deferred === true)
    if (admission === 'busy') return Promise.resolve(jobRefusal('busy'))
    if (admission === 'acquired') return runWithCleanup(kind, input)

    return new Promise<ManagedExportCommandResult>((resolve) => {
      const onAbort = (): void => {
        reservation.remove(entry)
        resolve(jobRefusal('abort_requested'))
      }
      const entry = (): void => {
        input.signal.removeEventListener('abort', onAbort)
        resolve(runWithCleanup(kind, input))
      }
      input.signal.addEventListener('abort', onAbort, { once: true })
      if (input.signal.aborted) onAbort()
      else reservation.enqueue(entry)
    })
  }

  const released = new Set<string>()

  return {
    exportManagedChartPng: (input, options = {}) => schedule('png', input, options),
    exportManagedDashboardPdf: (input, options = {}) => schedule('pdf', input, options),
    isBusy: () => reservation.isBusy(),
    releaseArtifactUrl: (url) => {
      if (released.has(url)) return
      released.add(url)
      ports.revokeArtifactUrl(url)
    },
    capture: (input, target) => ports.capture(input, target),
  }
}
