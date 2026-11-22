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
 *   - `content` searches a small, deterministic set of decreasing common widths
 *     for the widest one that fits every unchanged limit.
 *
 * The module is independent of React, Plotly and the ports, so the UI and any
 * programmatic caller plan the same geometry.
 */
import type { ManagedChartFigure } from '../ui/charts/managedChartConversion'
import type { ManagedFigureTypography } from '../ui/charts/managedChartFigureType'
import {
  MANAGED_EXPORT_LIMITS,
  estimateManagedExportWorkingBytes,
  figureTypeFor,
  type ManagedExportJobKind,
  type ManagedExportJobRefusalReason,
} from './managedDashboardExport'

/** How many decreasing common widths a content-mode search may try. */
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
   * The content-required height of one chart at a candidate width, when the
   * caller has already recompiled its geometry. Defaults to the input height,
   * which is the width-independent case.
   */
  readonly heightOf?: (chart: ManagedRenderPlanChartInput, width: number) => number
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
  | 'per_image_pixels'
  | 'job_pixels'
  | 'metadata'
  | 'pages'
  | 'buffer'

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
}

/** A refused plan: a typed reason plus the evidence that produced it. */
export interface ManagedRenderPlanRefusal {
  readonly kind: 'refused'
  readonly reason: ManagedExportJobRefusalReason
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

/** The deterministic decreasing candidate widths a content search tries. */
export function contentWidthCandidates(startingWidth: number, totalHeight: number): number[] {
  const first = firstContentWidth(totalHeight, startingWidth)
  const ceiling = Math.min(startingWidth, MANAGED_EXPORT_LIMITS.maxLogicalWidthPx)
  const candidates = [first]
  // Every later candidate is a strictly smaller integer width, still fitting the
  // job cap for this document: the search can only get cheaper.
  for (let step = 2; step <= CONTENT_HEIGHT_CANDIDATE_LIMIT && candidates.length < CONTENT_HEIGHT_CANDIDATE_LIMIT; step += 1) {
    const next = Math.min(first, Math.floor(ceiling / step))
    if (next >= 1 && !candidates.includes(next)) candidates.push(next)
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
 * The peak working buffer for a document of per-chart heights, in bytes.
 *
 * The shared estimator prices one decoded image at `width x height` and adds a
 * fixed document/metadata overhead plus one image being encoded. A document's
 * images have their own heights, so each is priced individually and the overhead
 * is added once — the same arithmetic as `estimateManagedExportWorkingBytes`,
 * without pretending the sum of heights is a single image.
 */
function estimateBuffer(width: number, heights: readonly number[], metadataBytes: number, pages: number): number {
  const overhead = estimateManagedExportWorkingBytes({
    width, height: 1, imageCount: 0, metadataBytes, pageCount: pages, encodedBytesRetained: 0,
  })
  const images = heights.reduce((total, height) => total + width * height * MANAGED_EXPORT_LIMITS.imageScale ** 2, 0)
  return overhead + images * 5
}

/** Whether the working-buffer estimate exceeds the unchanged 384 MiB ceiling. */
function exceedsBuffer(width: number, heights: readonly number[], metadataBytes: number, pages: number): boolean {
  return estimateBuffer(width, heights, metadataBytes, pages) > MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes
}

/** One measured attempt at a candidate width. */
interface Attempt {
  readonly width: number
  readonly heights: readonly number[]
  readonly totalLogicalHeight: number
  readonly cumulativeDecodedPixels: number
  readonly workingBytes: number
  readonly constraint: ManagedRenderPlanConstraint | null
}

function attemptAt(input: {
  charts: readonly ManagedRenderPlanChartInput[]
  width: number
  metadataBytes: number
  pages: number
  heightOf?: ManagedRenderPlanInput['heightOf']
}): Attempt {
  const heights = input.charts.map((chart) => Math.max(0, Math.round(
    input.heightOf ? input.heightOf(chart, input.width) : chart.height,
  )))
  const totalLogicalHeight = heights.reduce((total, height) => total + height, 0)
  const cumulativeDecodedPixels = input.width * totalLogicalHeight * MANAGED_EXPORT_LIMITS.imageScale ** 2
  const workingBytes = estimateBuffer(input.width, heights, input.metadataBytes, input.pages)
  const hard = constraintOf(input.width, heights, input.metadataBytes, input.pages)
  const constraint = hard ?? (exceedsBuffer(input.width, heights, input.metadataBytes, input.pages) ? 'buffer' : null)
  return { width: input.width, heights, totalLogicalHeight, cumulativeDecodedPixels, workingBytes, constraint }
}

/** The typed job refusal a plan constraint maps to; keeps one vocabulary. */
function refusalReason(constraint: ManagedRenderPlanConstraint): ManagedExportJobRefusalReason {
  switch (constraint) {
    case 'dimension':
    case 'per_image_pixels':
    case 'job_pixels':
      return 'pixel_limit'
    case 'metadata':
      return 'metadata_limit'
    case 'pages':
      return 'page_limit'
    case 'buffer':
      return 'buffer_limit'
  }
}

/** The immutable plan for an admitted attempt. */
function planned(
  attempt: Attempt,
  input: ManagedRenderPlanInput,
  policy: ManagedRenderSizingPolicy,
  typography: ManagedFigureTypography,
): ManagedRenderPlan {
  const charts = attempt.heights.map((height, index) => Object.freeze({
    chartId: input.charts[index].chartId,
    // A caller-supplied figure is used verbatim; recompilation is 164's job.
    figure: input.charts[index].figure ?? null,
    width: attempt.width,
    height,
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
function refused(attempt: Attempt, candidateCount: number, constraint: ManagedRenderPlanConstraint): ManagedRenderPlanRefusal {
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

  if (input.charts.length === 0) {
    // An empty document has no image to admit; it keeps the caller's width.
    return planned(attemptAt({ charts: [], width: defaultWidth, metadataBytes, pages, heightOf: input.heightOf }), input, policy, typography)
  }

  if (policy === 'fixed') {
    const attempt = attemptAt({ charts: input.charts, width: defaultWidth, metadataBytes, pages, heightOf: input.heightOf })
    return attempt.constraint === null
      ? planned(attempt, input, policy, typography)
      : refused(attempt, 1, attempt.constraint)
  }

  const starting = attemptAt({ charts: input.charts, width: defaultWidth, metadataBytes, pages, heightOf: input.heightOf })
  const candidates = [defaultWidth, ...contentWidthCandidates(defaultWidth, starting.totalLogicalHeight)
    .filter((width) => width !== defaultWidth)]
  let last = starting
  let tried = 0
  for (const width of candidates.slice(0, CONTENT_HEIGHT_CANDIDATE_LIMIT)) {
    const attempt = attemptAt({ charts: input.charts, width, metadataBytes, pages, heightOf: input.heightOf })
    tried += 1
    last = attempt
    if (attempt.constraint === null) return planned(attempt, input, policy, typography)
  }
  return refused(last, tried, last.constraint ?? 'job_pixels')
}
