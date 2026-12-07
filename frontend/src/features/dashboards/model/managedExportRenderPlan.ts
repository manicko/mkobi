/**
 * The pure, immutable render plan for a managed export job (task 165).
 *
 * One plan carries every compiled figure, each chart's logical width and height,
 * the typography and the scale, plus the cumulative resource estimates. Nothing
 * here renders, loads or allocates: planning, admission and the render requests
 * all consume this one object, so an export never discovers a budget breach
 * halfway through a job.
 *
 * Two sizing policies are supported, additively:
 *   - `fixed` (and an omitted policy) reproduces today's explicit-viewport
 *     contract exactly: the caller's width is used untouched and a budget breach
 *     is refused, never silently resized.
 *   - `content` runs a bounded, deterministic width search for the widest compiled
 *     plan that fits every unchanged limit: a measured descent, the refinement of an
 *     observed resource/readability transition, then upward backtracking inside the
 *     caller's starting width (see {@link contentSearch}).
 *
 * The module is independent of React, Plotly and the ports, so the UI and any
 * programmatic caller plan the same geometry.
 */
import type { ChartResult } from '../../../shared/types/managedDashboard.types'
import type { DashboardPackageBinding, PackageChartDefinition } from '../../../shared/types/api.types'
import {
  classifyManagedChart,
  convertManagedChartPresentation,
  isManagedChartDrawable,
  type ManagedChartFigure,
} from '../ui/charts/managedChartConversion'
import type { ManagedFigureTypography, ManagedFigureViewport } from '../ui/charts/managedChartFigureType'
import type { ManagedV2FigureInput } from '../ui/charts/managedChartPalette'
import type { ManagedExportSnapshotV1 } from './managedDashboardExportSnapshot'
import {
  MANAGED_PDF_CHART_GAP_PT,
  MANAGED_PDF_PAGE,
  MANAGED_PDF_TYPE,
  managedFigureSmallestTextPx,
  managedPdfLineWidthPt,
} from './managedDashboardPdfPlan'
import {
  CAPTION_CSS_PX_TO_PT,
  MANAGED_EXPORT_LIMITS,
  MANAGED_PDF_FIGURE_TYPE,
  estimateManagedExportWorkingBytes,
  figureTypeFor,
  type ManagedExportJobKind,
  type ManagedExportJobRefusalReason,
} from './managedExportGeometryPolicy'

/** How many unique content widths a content-mode search may compile. */
export const CONTENT_HEIGHT_CANDIDATE_LIMIT = 8

/** One declared chart the plan may render. */
export interface ManagedRenderPlanChartInput {
  /** The declared position's chart id, in declared order. */
  readonly chartId: string
  /** The chart's content-required logical height at the starting width. */
  readonly height: number
  /** A figure the caller already compiled, used verbatim in fixed mode. */
  readonly figure?: ManagedChartFigure | null
}

/** The policy the caller requests; an omitted policy means `fixed`. */
export type ManagedRenderSizingPolicy = 'fixed' | 'content'

export interface ManagedRenderPlanInput {
  /** The drawable charts, in declared order. Status positions are not charts. */
  readonly charts: readonly ManagedRenderPlanChartInput[]
  /** The caller's starting logical width (the existing explicit viewport). */
  readonly defaultWidth?: number
  /** `fixed` (default) keeps the width; `content` may narrow it to fit. */
  readonly policy?: ManagedRenderSizingPolicy
  /** The expected page count, so the page cap is admitted before any render. */
  readonly pages?: number
  /** The job kind; it selects the typography profile. */
  readonly kind?: ManagedExportJobKind
  /** Captured metadata bytes, part of the working-buffer estimate. */
  readonly metadataBytes?: number
  /**
   * Recompile one candidate's full geometry (F-1/F-2).
   *
   * The plan calls it at EVERY candidate width — including the caller's own —
   * and never caches a result between candidates. The caller compiles the real
   * figures, derives their content-required heights (legend wrap, label growth)
   * and reports the complete-label and 9 pt post-fit verdicts for that width.
   * A content-mode caller MUST supply this and both verdicts: a content plan
   * without a readability witness is refused (task 165 repair — a missing check
   * must never count as a passing one). A fixed or omitted caller may omit it
   * and keeps the pre-task explicit-viewport contract.
   */
  readonly recompute?: (width: number) => ManagedRenderPlanRecompute
}

/** One candidate's recompiled geometry and its readability verdicts. */
export interface ManagedRenderPlanRecompute {
  /** One entry per input chart, same order and ids. */
  readonly charts: readonly {
    readonly chartId: string
    readonly height: number
    /** The figure compiled at this width, when the caller compiled one. */
    readonly figure?: ManagedChartFigure | null
  }[]
  /**
   * Whether every point label fits without overlap at this width (the
   * bounded-label predicate). A content-mode caller must compute it; `undefined`
   * is treated as a missing witness and refuses the candidate.
   */
  readonly labelsFit: boolean
  /**
   * Whether the post-fit printed text keeps the approved 9 pt floor (the
   * existing PDF planner's verdict for this width). A content-mode caller must
   * compute it; `undefined` refuses the candidate.
   */
  readonly pdfFloorOk: boolean
}

/** One planned chart: its figure, its logical size and its typography. */
export interface ManagedRenderPlanChart {
  readonly chartId: string
  readonly figure: ManagedChartFigure | null
  readonly width: number
  readonly height: number
  readonly typography: ManagedFigureTypography
}

/** Which constraint refused a plan. */
export type ManagedRenderPlanConstraint =
  | 'dimension'
  | 'labels_incomplete'
  | 'pdf_floor'
  | 'per_image_pixels'
  | 'job_pixels'
  | 'metadata'
  | 'pages'
  | 'buffer'

/**
 * The typed reason a refused plan reports.
 *
 * A readability failure (`labels_incomplete` / `pdf_floor`) is its own reason,
 * never a render failure: nothing was rendered, and the repair is to narrow the
 * selection rather than retry the chart.
 */
export type ManagedRenderPlanRefusalReason = ManagedExportJobRefusalReason | 'readability_limit'

/** The measured evidence a refusal carries, so a caller never guesses. */
export interface ManagedRenderPlanEvidence {
  readonly failingConstraint: ManagedRenderPlanConstraint
  /** How many candidate widths were attempted (1 for a fixed plan). */
  readonly candidatesTried: number
  /** The last attempted logical width. */
  readonly width: number
  /** The summed logical heights of the last attempt. */
  readonly totalLogicalHeight: number
  /** The cumulative decoded pixels of the last attempt (scale squared applied). */
  readonly cumulativeDecodedPixels: number
  /** The working-buffer estimate of the last attempt, in bytes. */
  readonly workingBytes: number
  /**
   * Which readability predicates the caller supplied for this plan. An empty
   * list means the caller supplied no 
ecompute, so only the resource limits
   * were applied — the plan never claims an unperformed label/floor check.
   */
  readonly predicates: readonly ManagedRenderPlanConstraint[]
}

/** A refused plan: a typed reason plus the evidence that produced it. */
export interface ManagedRenderPlanRefusal {
  readonly kind: 'refused'
  readonly reason: ManagedRenderPlanRefusalReason
  readonly evidence: ManagedRenderPlanEvidence
}

/** An admitted plan: the immutable geometry every later stage consumes. */
export interface ManagedRenderPlan {
  readonly kind: 'planned'
  readonly policy: ManagedRenderSizingPolicy
  readonly width: number
  readonly totalLogicalHeight: number
  readonly scale: typeof MANAGED_EXPORT_LIMITS.imageScale
  readonly typography: ManagedFigureTypography
  readonly charts: readonly ManagedRenderPlanChart[]
  readonly pages: number
  readonly metadataBytes: number
  readonly plannedDecodedPixels: number
  readonly workingBytes: number
}

export type ManagedRenderPlanResult = ManagedRenderPlan | ManagedRenderPlanRefusal

/**
 * The first content-mode candidate width.
 *
 * Derived from the unchanged job cap rather than a tuned constant:
 * `floor(maxDecodedPixelsPerJob / (scale^2 * totalHeight))`. A degenerate
 * (zero-height) document keeps the caller's width.
 */
export function firstContentWidth(totalHeight: number, width: number = MANAGED_EXPORT_LIMITS.maxLogicalWidthPx): number {
  if (!Number.isFinite(totalHeight) || totalHeight <= 0) return width
  const fitted = Math.floor(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob
    / (MANAGED_EXPORT_LIMITS.imageScale ** 2 * totalHeight))
  return Math.max(1, Math.min(width, fitted))
}

/**
 * The resource-derived estimate of the next content width.
 *
 * `floor(maxDecodedPixelsPerJob / (scale^2 * totalLogicalHeight))`: the widest
 * width whose OWN compiled heights still fit the unchanged job cap, so every
 * later attempt is derived from the heights just measured instead of the first
 * attempt's frozen numbers. A degenerate (zero-height) document keeps the
 * ceiling.
 */
function resourceWidthEstimate(totalLogicalHeight: number, ceiling: number): number {
  if (!Number.isFinite(totalLogicalHeight) || totalLogicalHeight <= 0) return ceiling
  const fitted = Math.floor(MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob
    / (MANAGED_EXPORT_LIMITS.imageScale ** 2 * totalLogicalHeight))
  return Math.max(1, Math.min(ceiling, fitted))
}

/**
 * The exported decreasing fallback helper: the deterministic sequence of
 * strictly smaller widths a content search may try, derived from the first
 * width and then halving.
 *
 * It is kept for callers that want a simple ordered plan of widths. The planner
 * itself no longer follows it: a narrower plot can be TALLER (a legend or label
 * band that wraps at a smaller width costs more than the wider one), so the
 * content search derives each attempt from the geometry it just compiled and
 * refines the bracket a failure opens (task 165 `repair_4d8ce734`).
 */
export function contentWidthCandidates(startingWidth: number, totalHeight: number): number[] {
  const first = firstContentWidth(totalHeight, startingWidth)
  const candidates = [first]
  for (let step = 2; candidates.length < CONTENT_HEIGHT_CANDIDATE_LIMIT; step += 1) {
    const next = Math.floor(first / step)
    if (next < 1) break
    if (next < candidates[candidates.length - 1]) candidates.push(next)
  }
  return candidates
}
/** The constraint a preflight refusal names, in the plan's own vocabulary. */
function constraintOf(
  width: number, heights: readonly number[], metadataBytes: number, pages: number,
): ManagedRenderPlanConstraint | null {
  if (!Number.isInteger(width) || width <= 0) return 'dimension'
  if (width > MANAGED_EXPORT_LIMITS.maxLogicalWidthPx) return 'dimension'
  // The per-image limits apply to each chart; the job limits to their cumulative sum.
  let cumulative = 0
  for (const height of heights) {
    if (!Number.isInteger(height) || height <= 0) return 'dimension'
    if (height > MANAGED_EXPORT_LIMITS.maxLogicalHeightPx) return 'dimension'
    const perImage = width * height * MANAGED_EXPORT_LIMITS.imageScale ** 2
    if (perImage > MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerImage) return 'per_image_pixels'
    cumulative += perImage
  }
  if (cumulative > MANAGED_EXPORT_LIMITS.maxDecodedPixelsPerJob) return 'job_pixels'
  if (metadataBytes > MANAGED_EXPORT_LIMITS.maxMetadataBytes) return 'metadata'
  if (pages > MANAGED_EXPORT_LIMITS.maxPdfPages) return 'pages'
  return null
}

/**
 * The peak working buffer for a document of per-chart sizes, in bytes.
 *
 * One estimator prices the job: the shared {@link estimateManagedExportWorkingBytes}
 * over each chart's own `width`/`height` — decoded RGBA and retained data URLs
 * over the summed pixels, one encoding workspace for the LARGEST image, and the
 * document/retained-byte/metadata overhead once. The pre-repair private formula
 * (`overhead + images * 5`) charged that workspace over the whole document and
 * under-priced every real chart (task 165 repair).
 */
function estimateBuffer(
  images: readonly { readonly width: number; readonly height: number }[],
  metadataBytes: number,
): number {
  return estimateManagedExportWorkingBytes({ images, metadataBytes, encodedBytesRetained: 0 })
}

/** Whether the working-buffer estimate exceeds the unchanged 384 MiB ceiling. */
function exceedsBuffer(
  images: readonly { readonly width: number; readonly height: number }[],
  metadataBytes: number,
): boolean {
  return estimateBuffer(images, metadataBytes) > MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes
}

/** One measured attempt at a candidate width. */
interface Attempt {
  readonly width: number
  readonly charts: readonly { chartId: string; height: number; figure: ManagedChartFigure | null }[]
  readonly heights: readonly number[]
  readonly totalLogicalHeight: number
  readonly cumulativeDecodedPixels: number
  readonly workingBytes: number
  readonly constraint: ManagedRenderPlanConstraint | null
  /**
   * Whether the caller's readability verdict — the complete-label check and the 9 pt
   * print-floor check actually ran and PASSED — at this width. `null` when the caller
   * supplied no verdicts (fixed/omitted mode), so a resource-only attempt never claims
   * a readability outcome it did not measure.
   */
  readonly readable: boolean | null
}

/** Whether a constraint is a readability/height failure rather than a resource one. */
function isReadabilityConstraint(constraint: ManagedRenderPlanConstraint): boolean {
  return constraint === 'labels_incomplete' || constraint === 'pdf_floor'
}

function attemptAt(input: {
  charts: readonly ManagedRenderPlanChartInput[]
  width: number
  metadataBytes: number
  pages: number
  recompute?: ManagedRenderPlanInput['recompute']
  /** Which predicates the caller supplied, recorded in the evidence. */
  predicates: readonly ManagedRenderPlanConstraint[]
}): Attempt {
  // Recompile the whole candidate: every height and figure is derived at THIS
  // width, never carried over from another candidate (F-1).
  const recompiled = input.recompute ? input.recompute(input.width) : undefined
  const charts = input.charts.map((chart) => {
    const next = recompiled?.charts.find((candidate) => candidate.chartId === chart.chartId)
    return {
      chartId: chart.chartId,
      height: Math.max(0, Math.round(next ? next.height : chart.height)),
      figure: next ? next.figure ?? null : chart.figure ?? null,
    }
  })
  const heights = charts.map((chart) => chart.height)
  const totalLogicalHeight = heights.reduce((total, height) => total + height, 0)
  const cumulativeDecodedPixels = input.width * totalLogicalHeight * MANAGED_EXPORT_LIMITS.imageScale ** 2
  // Every chart in an attempt shares this candidate width, so the job is priced
  // from its real per-chart sizes rather than a uniform envelope.
  const images = charts.map((chart) => ({ width: input.width, height: chart.height }))
  const workingBytes = estimateBuffer(images, input.metadataBytes)
  // Readability first: a candidate whose labels do not fit or whose printed text
  // falls below the 9 pt floor is rejected whatever its resource headroom (F-2).
  const readability: ManagedRenderPlanConstraint | null = recompiled === undefined
    ? null
    : !recompiled.labelsFit ? 'labels_incomplete' : !recompiled.pdfFloorOk ? 'pdf_floor' : null
  const hard = readability ?? constraintOf(input.width, heights, input.metadataBytes, input.pages)
  const constraint = hard ?? (exceedsBuffer(images, input.metadataBytes) ? 'buffer' : null)
  const readable = recompiled === undefined ? null : readability === null
  return {
    width: input.width, charts, heights, totalLogicalHeight, cumulativeDecodedPixels, workingBytes,
    constraint, readable,
  }
}
/**
 * The content-mode width search (task 165 `repair_4d8ce734` / `validator_fixup_round6` /
 * `repair_68142d3b`).
 *
 * The pre-repair search froze eight widths from the FIRST attempt's height and halved
 * them: from 1600 it tried 1600, 1308, then 654/436/327/261/218/186 and refused with
 * zero renders, while the width beside the 1288 stroke fits at 47,989,656 decoded.
 * Narrowing does not monotonically reduce the cost — a legend or label band that wraps
 * at a smaller width makes the document TALLER — so a halving jump skips the feasible
 * neighbourhood entirely.
 *
 * The repaired policy runs in three deterministic steps, at most
 * {@link CONTENT_HEIGHT_CANDIDATE_LIMIT} unique compiles in total (the caller's width
 * compiled once, every width deduplicated, every attempt inside the caller's ceiling):
 *
 *   1. DESCENT. Until some width passes, a failing attempt steps to its OWN resource
 *      estimate (`resourceWidthEstimate` over the heights just compiled, never the
 *      first attempt's frozen numbers).
 *   2. TRANSITION REFINEMENT. The descent records both ends of an observed interval:
 *      the narrowest measured resource failure above and the readability failure it
 *      descended into — the narrower width is cheap enough, yet its complete labels or
 *      9 pt text do not fit. A readable width, if the descent is to find one without
 *      walking single pixels, lies in that observed interval, so its midpoint is
 *      compiled before descending further. `repair_68142d3b`: from 1600 the estimate
 *      steps land on 1200 (still over the job cap) and then 1090 (readable band
 *      missed); the observed midpoint of (1090, 1200) is 1145, which passes where the
 *      old descent walked 1000/999/998/997/996 to a refusal. The bracket is built from
 *      what was MEASURED, never from a constant, and only when it still holds an
 *      unmeasured integer.
 *   3. BACKTRACK. Once a width passes, that pass is a LOWER bound on the widest feasible
 *      width and the narrowest measured failure above it is the UPPER bound of its
 *      bracket. The search then probes the MIDPOINT of that bracket each time, which
 *      only ever RISES above the current pass — a real upward recompilation inside the
 *      caller's starting-width ceiling, not a formula.
 *
 * ACCEPTANCE RULE, stated plainly: the accepted plan is the widest width MEASURED as
 * passing. This is a BOUNDED SEARCH HEURISTIC, not a promise to discover every
 * disconnected feasible island or the global optimum: it resolves the transitions it
 * actually compiles and is bounded by the eight-attempt budget. When a feasible island
 * is wider than the remaining budget can bisect, the search stops on a measured pass
 * rather than claiming a width it never compiled (deterministic and bounded — see the
 * truncation case in the suite). With no measured pass at all the result is the typed
 * finite refusal of the narrowest attempt, and nothing is rendered before a complete
 * plan exists.
 */
function contentSearch(
  input: ManagedRenderPlanInput,
  starting: Attempt,
  predicates: readonly ManagedRenderPlanConstraint[],
  attemptArgs: Omit<Parameters<typeof attemptAt>[0], 'width'>,
  typography: ManagedFigureTypography,
): ManagedRenderPlanResult {
  const ceiling = starting.width
  const attempts = new Map<number, Attempt>([[starting.width, starting]])
  let pending: Attempt = starting

  while (attempts.size < CONTENT_HEIGHT_CANDIDATE_LIMIT) {
    const width = nextContentWidth(pending, attempts, ceiling)
    // A width is compiled once; an out-of-range, measured or out-of-ceiling proposal
    // ends the search instead of compiling geometry it already has.
    if (width === null) break
    if (width < 1 || width > ceiling || attempts.has(width)) break
    pending = attemptAt({ ...attemptArgs, width })
    attempts.set(width, pending)
  }

  const best = widestPass(attempts)
  if (best !== null) return planned(best, input, 'content', typography)
  const reported = narrowestAttempt(attempts, starting)
  return refused(reported, attempts.size, reported.constraint ?? 'job_pixels', predicates)
}

/**
 * The next width to compile after one measured attempt.
 *
 * Before any pass this is the descent, refined at an observed transition: a failure
 * steps to its own resource estimate, unless the descent has measured a readability
 * failure below an unreadable resource failure, in which case the midpoint of that
 * observed interval is probed before descending further. After a pass it is the
 * backtrack: the midpoint of the bracket bounded below by the widest measured pass and
 * above by the narrowest measured failure. That midpoint is always wider than the pass,
 * so the attempt really does rise.
 *
 * @param pending the attempt just measured
 * @param attempts every measured attempt so far
 * @param ceiling the caller's starting width
 * @returns the next width, or null when no further inside-ceiling width is proposed
 */
function nextContentWidth(
  pending: Attempt,
  attempts: ReadonlyMap<number, Attempt>,
  ceiling: number,
): number | null {
  const lower = widestPass(attempts)
  if (lower === null) {
    const estimate = resourceWidthEstimate(pending.totalLogicalHeight, ceiling)
    // With no pass, a readability failure is the only lower bound on a wider width that
    // could still read, so the interval it bounds is the one worth compiling next.
    if (pending.readable === false) {
      const bracket = transitionBracket(pending, attempts)
      if (bracket !== null) return bracket
    }
    return normalStep(pending, estimate)
  }
  // From the first pass on, every probe bisects the bracket the pass bounds from below,
  // whether or not the previous probe was the failing upper bound.
  let upper = ceiling + 1
  for (const attempt of attempts.values()) {
    if (attempt.constraint !== null && attempt.width > lower.width) {
      upper = Math.min(upper, attempt.width)
    }
  }
  if (upper - lower.width <= 1) return null
  return Math.floor((lower.width + upper) / 2)
}

/**
 * The midpoint of the interval an observed resource/readability transition bounded.
 *
 * The descent reached `failure` (a readability failure). Above it, the narrowest
 * measured resource failure is the upper end — the step that crossed out of the
 * resource band — so a readable width, if the descent is to find one at all without
 * walking single pixels, lies between the two. The bracket is built only from
 * measurements already taken, never from a constant, and only when it holds an
 * unmeasured integer narrower than the failure is it worth compiling.
 *
 * @returns the unmeasured midpoint width, or null when there is no such interval
 */
function transitionBracket(failure: Attempt, attempts: ReadonlyMap<number, Attempt>): number | null {
  let upper: Attempt | null = null
  for (const attempt of attempts.values()) {
    if (attempt.width <= failure.width || attempt.constraint === null) continue
    if (isReadabilityConstraint(attempt.constraint)) continue
    if (upper === null || attempt.width < upper.width) upper = attempt
  }
  if (upper === null) return null
  const midpoint = Math.floor((failure.width + upper.width) / 2)
  return midpoint > failure.width ? midpoint : null
}

/** A plain descent step: the narrower of one pixel down and the resource estimate. */
function normalStep(pending: Attempt, estimate: number): number {
  return Math.min(pending.width - 1, estimate)
}

/** The widest measured attempt that passed every unchanged bound, or null. */
function widestPass(attempts: ReadonlyMap<number, Attempt>): Attempt | null {
  let best: Attempt | null = null
  for (const attempt of attempts.values()) {
    if (attempt.constraint === null && (best === null || attempt.width > best.width)) best = attempt
  }
  return best
}

/** The narrowest measured attempt: the one closest to the feasible region. */
function narrowestAttempt(attempts: ReadonlyMap<number, Attempt>, starting: Attempt): Attempt {
  let narrowest = starting
  for (const attempt of attempts.values()) if (attempt.width < narrowest.width) narrowest = attempt
  return narrowest
}

function refusalReason(constraint: ManagedRenderPlanConstraint): ManagedRenderPlanRefusalReason {
  switch (constraint) {
    case 'dimension':
    case 'per_image_pixels':
    case 'job_pixels':
      return 'pixel_limit'
    case 'labels_incomplete':
    case 'pdf_floor':
      // A readability failure is a presentation limit, not a data limit and not a
      // render failure: no chart was rendered, so it gets its own actionable reason.
      return 'readability_limit'
    case 'metadata':
      return 'metadata_limit'
    case 'pages':
      return 'page_limit'
    case 'buffer':
      return 'buffer_limit'
  }
}

/**
 * Deep-detach and deep-freeze one planned figure (task 165 repair).
 *
 * The pre-repair `planned()` kept the caller's figure object by reference and
 * froze only the wrapper, so `plan.charts[i].figure.layout` stayed mutable and
 * aliased the caller's own object: mutating either side changed an admitted job.
 * This copies the figure (and its nested `data` traces, `layout` annotations,
 * shapes and config) into fresh arrays and objects, then freezes the copy. The
 * caller's input is never frozen — it only supplies the values.
 */
function detachFigure(figure: ManagedChartFigure | null): ManagedChartFigure | null {
  if (figure === null) return null
  const clone = cloneValue(figure)
  return deepFreeze(clone)
}

/** A JSON-shaped deep copy; figures are plain data plus arrays, never class instances. */
function cloneValue<T>(value: T): T {
  if (Array.isArray(value)) {
    return (value as unknown[]).map((entry: unknown) => cloneValue(entry)) as unknown as T
  }
  if (value !== null && typeof value === 'object') {
    const copy: Record<string, unknown> = {}
    for (const [key, entry] of Object.entries(value as Record<string, unknown>)) copy[key] = cloneValue(entry)
    return copy as T
  }
  return value
}

/** Freeze every object and array reachable from `value`; primitives pass through. */
function deepFreeze<T>(value: T): T {
  if (value !== null && typeof value === 'object' && !Object.isFrozen(value)) {
    if (Array.isArray(value)) for (const entry of value) deepFreeze(entry)
    else for (const entry of Object.values(value as Record<string, unknown>)) deepFreeze(entry)
    Object.freeze(value)
  }
  return value
}

/** The immutable plan for an admitted attempt. */
function planned(
  attempt: Attempt,
  input: ManagedRenderPlanInput,
  policy: ManagedRenderSizingPolicy,
  typography: ManagedFigureTypography,
): ManagedRenderPlan {
  const charts = attempt.charts.map((chart) => Object.freeze({
    chartId: chart.chartId,
    // The figure the caller compiled at this width, detached so neither side can
    // mutate the other's copy and then frozen so the plan is deeply immutable.
    figure: detachFigure(chart.figure),
    width: attempt.width,
    height: chart.height,
    typography,
  }))
  return Object.freeze({
    kind: 'planned' as const,
    policy,
    width: attempt.width,
    totalLogicalHeight: attempt.totalLogicalHeight,
    scale: MANAGED_EXPORT_LIMITS.imageScale,
    typography,
    charts: Object.freeze(charts),
    pages: input.pages ?? 1,
    metadataBytes: input.metadataBytes ?? 0,
    plannedDecodedPixels: attempt.cumulativeDecodedPixels,
    workingBytes: attempt.workingBytes,
  })
}

/** The immutable refusal for the last attempt. */
function refused(
  attempt: Attempt,
  candidateCount: number,
  constraint: ManagedRenderPlanConstraint,
  predicates: readonly ManagedRenderPlanConstraint[],
): ManagedRenderPlanRefusal {
  return Object.freeze({
    kind: 'refused' as const,
    reason: refusalReason(constraint),
    evidence: Object.freeze({
      failingConstraint: constraint,
      candidatesTried: candidateCount,
      width: attempt.width,
      totalLogicalHeight: attempt.totalLogicalHeight,
      cumulativeDecodedPixels: attempt.cumulativeDecodedPixels,
      workingBytes: attempt.workingBytes,
      predicates,
    }),
  })
}

/**
 * Plan one export job.
 *
 * A fixed plan is a single admission check at the caller's width — identical to
 * the pre-task contract, including its refusal. A content plan tries at most
 * {@link CONTENT_HEIGHT_CANDIDATE_LIMIT} strictly decreasing common widths and
 * accepts the first (widest) one that satisfies every unchanged limit.
 */
export function planManagedExportRender(input: ManagedRenderPlanInput): ManagedRenderPlanResult {
  const policy: ManagedRenderSizingPolicy = input.policy ?? 'fixed'
  const typography = figureTypeFor(input.kind ?? 'pdf')
  const metadataBytes = input.metadataBytes ?? 0
  const pages = input.pages ?? 1
  const defaultWidth = input.defaultWidth ?? MANAGED_EXPORT_LIMITS.maxLogicalWidthPx
  // Recorded in the evidence so a refusal never implies a check it did not run.
  const predicates: readonly ManagedRenderPlanConstraint[] = input.recompute
    ? ['labels_incomplete', 'pdf_floor']
    : []
  const attemptArgs = {
    charts: input.charts, metadataBytes, pages, predicates,
    // Fixed mode never calls the content callbacks: its geometry is the caller's.
    recompute: policy === 'content' ? input.recompute : undefined,
  }

  // The document-level gate runs on EVERY path, including an empty or all-status
  // document (task 165 repair: the pre-fix early return admitted width 0, 25
  // pages and oversized metadata as `planned`). A zero-height document still
  // needs a valid width and the metadata/page/buffer checks; its summed height is
  // legitimately 0 and never divides.
  const empty = constraintOf(defaultWidth, [], metadataBytes, pages)
    ?? (exceedsBuffer([], metadataBytes) ? 'buffer' : null)
  if (empty !== null) {
    return refused(attemptAt({ ...attemptArgs, charts: [], width: defaultWidth }), 1, empty, predicates)
  }

  if (input.charts.length === 0) {
    // Admitted: a legitimate empty document keeps the caller's width and has no
    // image to price, so its totals are honestly zero.
    return planned(attemptAt({ ...attemptArgs, charts: [], width: defaultWidth }), input, policy, typography)
  }

  if (policy === 'fixed') {
    const attempt = attemptAt({ ...attemptArgs, width: defaultWidth })
    return attempt.constraint === null
      ? planned(attempt, input, policy, typography)
      : refused(attempt, 1, attempt.constraint, predicates)
  }

  // A content plan must carry a genuine readability witness: without the caller's
  // compiled verdicts a resource-only pass would silently stand in for a
  // complete-label / print-fit check that never ran (task 165 repair).
  if (input.recompute === undefined) {
    return refused(attemptAt({ ...attemptArgs, width: defaultWidth }), 1, 'labels_incomplete', predicates)
  }

  // The content search compiles the caller's width exactly once as its starting
  // attempt (task 165 repair: the caller's width used to be compiled once as the
  // "starting" attempt and again as the first candidate, spending the eight-width
  // budget on nine compiles), then derives every later width from the geometry it
  // just measured.
  const starting = attemptAt({ ...attemptArgs, width: defaultWidth })
  return contentSearch(input, starting, predicates, attemptArgs, typography)
}

// ---------------------------------------------------------------------------
// Bounded population (task 250)
// ---------------------------------------------------------------------------

/** The logical line width the page planner wraps captions to, in points. */
function pdfContentWidthPt(): number {
  return MANAGED_PDF_PAGE.widthPt - 2 * MANAGED_PDF_PAGE.marginPt
}

/** Split one overlong word into maximal runs, exactly as the page planner does. */
function splitOverlongWord(word: string, sizePt: number): string[] {
  const runs: string[] = []
  let current = ''
  for (const character of Array.from(word)) {
    if (current.length > 0 && managedPdfLineWidthPt(current + character, sizePt) > pdfContentWidthPt()) {
      runs.push(current)
      current = character
    } else {
      current += character
    }
  }
  if (current.length > 0) runs.push(current)
  return runs
}

/**
 * Wrapped line count of one page-planner caption or heading at `sizePt`.
 *
 * The page planner reserves a caption/heading as `lines x size x lineHeight`
 * plus one inter-block gap, and wraps it greedily on whitespace (an overlong word
 * is split by code point). A plain `ceil(totalWidth / contentWidth)` is a lower
 * bound and would under-reserve a caption whose words break early, so this
 * reproduces the planner's wrap exactly using the planner's own width estimator.
 * The ceiling below is therefore the same height the planner will reserve.
 */
function pdfTextLines(text: string, sizePt: number): number {
  const words = text.split(/\s+/).filter((word) => word.length > 0)
  if (words.length === 0) return 0
  const widthPt = pdfContentWidthPt()
  const lines: string[] = []
  let current = ''
  for (const word of words) {
    const candidate = current.length === 0 ? word : `${current} ${word}`
    if (current.length > 0 && managedPdfLineWidthPt(candidate, sizePt) > widthPt) {
      lines.push(current)
      current = word
    } else {
      current = candidate
    }
  }
  if (current.length > 0) lines.push(current)
  return lines
    .reduce((count, line) => count + (managedPdfLineWidthPt(line, sizePt) > widthPt ? splitOverlongWord(line, sizePt).length : 1), 0)
}

/**
 * The tallest source image a single chart may be while keeping the 9 pt floor.
 *
 * Derived from the page planner's own geometry: one A3 landscape page, its
 * margins, the section heading and the chart caption it reserves, and the
 * uniform scale at which a figure's own text reaches `chartLabelFloorPt`. The
 * width term never binds at or below the export width (`1142.55 / 1600 = 0.714`
 * already exceeds the `9 / 12.75 = 0.706` floor ratio), so the ceiling is the
 * height only.
 */
export function managedPdfImageHeightCeilingPx(
  label: string,
  heading: string | null,
  typography: ManagedFigureTypography,
): number {
  const contentHeightPt = MANAGED_PDF_PAGE.heightPt - 2 * MANAGED_PDF_PAGE.marginPt
  const captionPt = pdfTextLines(label, MANAGED_PDF_TYPE.chartLabelPt)
    * MANAGED_PDF_TYPE.chartLabelPt * MANAGED_PDF_TYPE.lineHeight + MANAGED_PDF_CHART_GAP_PT
  const headingPt = heading === null ? 0
    : pdfTextLines(heading, MANAGED_PDF_TYPE.titlePt)
      * MANAGED_PDF_TYPE.titlePt * MANAGED_PDF_TYPE.lineHeight + MANAGED_PDF_CHART_GAP_PT
  const availablePt = contentHeightPt - headingPt - captionPt
  const floorRatio = MANAGED_PDF_TYPE.chartLabelFloorPt
    / (managedFigureSmallestTextPx(typography) * CAPTION_CSS_PX_TO_PT)
  return Math.max(0, Math.floor(availablePt / floorRatio))
}

/** The figure's smallest drawn text in points at its natural size. */
function naturalLabelPt(typography: ManagedFigureTypography): number {
  return managedFigureSmallestTextPx(typography) * CAPTION_CSS_PX_TO_PT
}

/** One chart's bounded population, when it had to be reduced to clear the floor. */
export interface ManagedPopulationChart {
  readonly chartId: string
  readonly width: number
  readonly height: number
  readonly labelPt: number
  readonly typography: ManagedFigureTypography
  /** How many of the chart's own ordered entities are shown/labelled. */
  readonly shown: number
  /** The full population the accepted result carries. */
  readonly total: number
  /** The caption the page states, with the population note when reduced. */
  readonly label: string
}

/**
 * One document after bounded-population reduction.
 *
 * `snapshot` is the page/encoder projection: over-ceiling charts have their
 * caption replaced with the population note, and a reduced family's result is
 * truncated to the shown entities. `figures` are the exact compiled figures the
 * renderer receives. `unreadable` names charts whose smallest population still
 * cannot clear the floor (the caller refuses those as a readability limit).
 */
export interface ManagedPopulationDocument {
  readonly snapshot: ManagedExportSnapshotV1
  readonly charts: Readonly<Record<string, ManagedPopulationChart>>
  readonly figures: Readonly<Record<string, ManagedChartFigure>>
  readonly unreadable: readonly string[]
}

export interface ManagedPopulationInput {
  readonly binding: DashboardPackageBinding
  readonly snapshot: ManagedExportSnapshotV1
  readonly width: number
  readonly kind?: ManagedExportJobKind
  readonly captions?: ManagedV2FigureInput['captions']
  /** The height a zero-height/degenerate compile falls back to. */
  readonly fallbackHeight?: number
}

interface CompiledPopulationChart {
  readonly figure: ManagedChartFigure
  readonly height: number
  readonly presentationLimit: ManagedChartFigure['presentationLimit']
}

/** The first `shown` groups of a result, in the chart's own canonical order. */
function truncatePopulation(result: ChartResult, shown: number): ChartResult {
  const groups = result.groups.slice(0, shown)
  const ids = new Set(groups.map((group) => group.id))
  const rows = result.rows.filter((row) => typeof row.key.group === 'string' && ids.has(row.key.group))
  // Group-keyed annotations stay (they speak for the shown entities); a group-less
  // total annotation describes the FULL population and would misstate a reduced
  // stack, so it is omitted rather than re-aggregated.
  const annotations = result.annotations.filter((annotation) =>
    typeof annotation.dimensions.group === 'string' && ids.has(annotation.dimensions.group))
  return { ...result, groups, rows, annotations }
}

function populationTotal(result: ChartResult): number {
  return result.profile_scatter !== undefined ? result.profile_scatter.points.length : result.groups.length
}

function populationNote(label: string, shown: number, total: number, labelledCloud: boolean): string {
  const hidden = total - shown
  return labelledCloud
    ? `${label} — Labels for top ${shown} of ${total} brands (${hidden} unlabelled)`
    : `${label} — Top ${shown} of ${total} brands (${hidden} not shown)`
}

function chartDefinitionOf(binding: DashboardPackageBinding, chartId: string): PackageChartDefinition | undefined {
  return binding.snapshot.charts.find((chart) => chart.id === chartId)
}

/**
 * Compile one chart at `width` for the export typography, with the same two-pass
 * settle `figureFor` uses. The `labelLimit` applies to the labelled cloud only.
 */
function compilePopulationChart(args: {
  definition: PackageChartDefinition
  result: ChartResult
  width: number
  typography: ManagedFigureTypography
  paletteId: ManagedSnapshotMetadata['palette_id']
  dimensionMode: ManagedSnapshotMetadata['dimension_mode']
  measureLabel: string | null
  captions: ManagedV2FigureInput['captions']
  fallbackHeight: number
  labelLimit?: number
}): CompiledPopulationChart {
  const frame = (viewport: ManagedFigureViewport) => convertManagedChartPresentation(
    args.definition, args.result,
    {
      paletteId: args.paletteId, dimensionMode: args.dimensionMode,
      measureLabel: args.measureLabel, captions: args.captions, viewport,
    },
    args.typography,
    {
      omitTitle: args.typography === MANAGED_PDF_FIGURE_TYPE,
      ...(args.labelLimit === undefined ? {} : { labelLimit: args.labelLimit }),
    },
  ).figure
  const discovery = frame({ width: args.width, sizing: 'content' })
  const settled = Math.max(1, Math.round(discovery.layout.height ?? args.fallbackHeight))
  const figure = frame({ width: args.width, height: settled })
  return {
    figure,
    height: Math.max(1, Math.round(figure.layout.height ?? settled)),
    presentationLimit: discovery.presentationLimit,
  }
}

type ManagedSnapshotMetadata = ManagedExportSnapshotV1['metadata']

/**
 * One chart's bounded population: the largest population that clears the
 * derived ceiling, or a mark that even one entity cannot.
 *
 * The search is a binary search over the chart's own population size (log2 N
 * compiles for 209 brands, versus up to N for a descending walk), then a
 * directional verification so a height that is not perfectly monotonic in N can
 * never claim a larger population than it measured. Every predicate uses the
 * real compiler and the real derived ceiling.
 *
 * The ceiling is evaluated against the caption that will ACTUALLY be printed
 * (task 250 correction): the original label while the whole population fits, the
 * population note for a reduced chart. A note long enough to wrap to a second
 * caption line therefore shrinks the available image height before N is chosen,
 * instead of admitting a note that the page planner would then refuse. This is
 * the iterative form — the candidate label is a pure function of N — and it
 * converges in the same bounded search.
 */
function boundOneChart(
  snapshot: ManagedExportSnapshotV1,
  chartId: string,
  definition: PackageChartDefinition,
  result: ChartResult,
  width: number,
  typography: ManagedFigureTypography,
  heading: string | null,
  captions: ManagedV2FigureInput['captions'],
  fallbackHeight: number,
): { chart: ManagedPopulationChart; figure: ManagedChartFigure; result: ChartResult } | 'unreadable' {
  const total = populationTotal(result)
  const labelledCloud = result.profile_scatter !== undefined
  const position = snapshot.positions.find((entry) => entry.chartId === chartId)
  const label = position?.label ?? definition.title
  /** The caption printed for `shown` entities: the note is part of the page budget. */
  const captionFor = (shown: number): string =>
    shown >= total ? label : populationNote(label, shown, total, labelledCloud)
  const ceilingFor = (shown: number): number =>
    managedPdfImageHeightCeilingPx(captionFor(shown), heading, typography)
  const compileArgs = {
    definition, width, typography,
    paletteId: snapshot.metadata.palette_id,
    dimensionMode: snapshot.metadata.dimension_mode,
    measureLabel: snapshot.metadata.labels?.measure ?? null,
    captions,
    fallbackHeight,
  }
  const cache = new Map<number, CompiledPopulationChart>()
  const compile = (shown: number): CompiledPopulationChart => {
    const cached = cache.get(shown)
    if (cached) return cached
    const compiled = labelledCloud
      ? compilePopulationChart({ ...compileArgs, result, labelLimit: shown })
      : compilePopulationChart({
        ...compileArgs,
        // The full population keeps the caller's result verbatim, so a document
        // below the ceiling is byte-identical to the pre-task export (including a
        // stack's group-less total annotations).
        result: shown >= total ? result : truncatePopulation(result, shown),
      })
    cache.set(shown, compiled)
    return compiled
  }
  const fits = (shown: number): boolean => {
    const compiled = compile(shown)
    return compiled.height <= ceilingFor(shown) && compiled.presentationLimit === undefined
  }

  const full = compile(total)
  if (fits(total)) {
    return {
      chart: {
        chartId, width, height: full.height,
        labelPt: naturalLabelPt(typography),
        typography, shown: total, total, label,
      },
      figure: full.figure,
      result,
    }
  }
  if (total <= 1) return 'unreadable'

  let low = 1
  let high = total - 1
  let best = 0
  while (low <= high) {
    const mid = Math.floor((low + high) / 2)
    if (fits(mid)) { best = mid; low = mid + 1 } else high = mid - 1
  }
  while (best > 1 && !fits(best)) best -= 1
  while (best < total - 1 && fits(best + 1)) best += 1
  if (best < 1 || !fits(best)) return 'unreadable'

  const compiled = compile(best)
  const boundedLabel = captionFor(best)
  return {
    chart: {
      chartId, width, height: compiled.height,
      labelPt: naturalLabelPt(typography),
      typography, shown: best, total, label: boundedLabel,
    },
    figure: compiled.figure,
    result: labelledCloud ? result : truncatePopulation(result, best),
  }
}

/**
 * Compile every drawable position at `width` and reduce any figure that cannot
 * clear the derived page ceiling to the largest population that can.
 *
 * A figure that already fits is compiled exactly once and returned verbatim, so
 * a document below the threshold produces the same geometry and figures as the
 * pre-task export. A reduced chart truncates in its own canonical group order
 * (the order the chart already presents) and states the retained population in
 * its caption; a labelled cloud keeps every point and limits its labels instead.
 */
export function boundManagedPopulation(input: ManagedPopulationInput): ManagedPopulationDocument {
  const typography = figureTypeFor(input.kind ?? 'pdf')
  const fallbackHeight = input.fallbackHeight ?? 650
  const headingBySection = new Map<string, string | null>(
    input.binding.snapshot.layout.sections.map((section) => [section.id, section.heading ?? null] as const),
  )
  const charts: Record<string, ManagedPopulationChart> = {}
  const figures: Record<string, ManagedChartFigure> = {}
  const truncated = new Map<string, ChartResult>()
  const labels = new Map<string, string>()
  const unreadable: string[] = []

  for (const position of input.snapshot.positions) {
    if (position.kind !== 'chart') continue
    const result = input.snapshot.results[position.chartId]
    const definition = chartDefinitionOf(input.binding, position.chartId)
    if (!result || !definition) continue
    if (!isManagedChartDrawable(classifyManagedChart(result, definition))) continue
    const bounded = boundOneChart(
      input.snapshot, position.chartId, definition, result, input.width, typography,
      headingBySection.get(position.sectionId) ?? null, input.captions, fallbackHeight,
    )
    if (bounded === 'unreadable') { unreadable.push(position.chartId); continue }
    charts[position.chartId] = bounded.chart
    figures[position.chartId] = bounded.figure
    if (bounded.chart.label !== position.label) labels.set(position.chartId, bounded.chart.label)
    if (bounded.result !== result) truncated.set(position.chartId, bounded.result)
  }

  const positions = input.snapshot.positions.map((position) => {
    const label = labels.get(position.chartId)
    return label === undefined ? position : { ...position, label }
  })
  const results = { ...input.snapshot.results }
  for (const [chartId, result] of truncated) results[chartId] = result

  return {
    snapshot: { ...input.snapshot, positions, results },
    charts, figures, unreadable,
  }
}

