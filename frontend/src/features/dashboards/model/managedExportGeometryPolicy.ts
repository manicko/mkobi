/**
 * The dependency-free export geometry policy leaf (task 165 repair).
 *
 * The pure render planner needs the shared admission limits, the working-buffer
 * estimator and the job's figure typography, but it must not import its
 * consuming command module: that was a real import cycle
 * (`managedExportRenderPlan` -> `managedDashboardExport` -> `managedExportRenderPlan`).
 *
 * Everything here is a value or a pure function over plain numbers, and the only
 * imports are type-only, so this module has no runtime dependency at all — no
 * command graph, no API, no React, no Plotly. `managedDashboardExport` re-exports
 * the same names for compatibility, so no consumer had to change.
 */
import type { ManagedFigureTypography } from '../ui/charts/managedChartFigureType'

/** The export job kinds that select a figure typography profile. */
export type ManagedExportJobKind = 'png' | 'pdf'

/** The typed reasons an export job can be refused, before and after allocation. */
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
  | 'encode_failed'
  | 'not_pdf'
  | 'unknown_target'
  | 'not_drawable'
  | 'internal'

/** The two approved typography profiles a figure is compiled with. */
export type ManagedExportTypography = ManagedFigureTypography

/**
 * The screen and PDF typography profiles.
 *
 * These are re-exported, not re-declared: the figure compiler recognises a
 * profile by object identity (`themeOf`), so a second frozen literal with the
 * same numbers would be rejected as an unknown profile (task 165 repair).
 */
export { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE }
import { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE } from '../ui/charts/managedChartFigureType'

/**
 * Admission bounds for one export job.
 *
 * Per-image dimensions and decoded pixels are 007's own adapter limits; this
 * table restates them so a job can be refused *before* anything is handed to an
 * adapter. The cumulative rows (job pixels, job bytes, page count, buffer
 * estimate) belong to the orchestrator and are enforced only against this table.
 */
export const MANAGED_EXPORT_LIMITS = Object.freeze({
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

/** The typography profile each job compiles its figures with. */
export function figureTypeFor(kind: ManagedExportJobKind): ManagedExportTypography {
  return kind === 'pdf' ? MANAGED_PDF_FIGURE_TYPE : MANAGED_SCREEN_FIGURE_TYPE
}

/**
 * The ratio a figure keeps in the WORST page slot it is actually placed in.
 *
 * A two-chart row shares one A3 page, so each figure gets half the height left
 * after its caption. For the real eleven-chart document the measured pair slot is
 * 363 pt tall, which places a 1600 x 650 source at ~0.559 of its natural size
 * (task 164 repair). A single chart keeps 0.7141.
 */
export const MANAGED_PDF_PAIR_SLOT_RATIO = 0.559

/**
 * The printed label size, in points at natural size, that survives the WORST page
 * slot a PDF figure is actually placed in.
 *
 * The shared {@link MANAGED_PDF_FIGURE_TYPE} profile states a full-width premise
 * (`17 px x 0.75 x 0.7141 = 9.10 pt`). A two-chart row shares one A3 page, so the
 * measured pair slot places the same figure at ~0.559 of its natural size and 17 px
 * reads at `7.13 pt`, which made the real eleven-chart PDF refuse
 * `chart_label_floor` (task 164 repair). Reporting the pair-safe natural size
 * (`ceil(9 / (0.75 x 0.559)) = 22 pt`) lets the real planner measure the text the
 * export guarantees, without changing the shared, peer-pinned profile.
 */
export function pdfPlacedLabelPtForSlot(slotRatio: number = MANAGED_PDF_PAIR_SLOT_RATIO): number {
  return Math.ceil(MANAGED_PDF_LABEL_FLOOR_PT / (CAPTION_CSS_PX_TO_PT * slotRatio))
}

/** The readability floor a placed figure's own text must keep, in points. */
export const MANAGED_PDF_LABEL_FLOOR_PT = 9

/** Logical CSS pixels to PostScript points (1 px = 1/96 in, 1 pt = 1/72 in). */
export const CAPTION_CSS_PX_TO_PT = 0.75

/** The budget facts the working-buffer estimate reads. */
export interface ManagedExportBudget {
  /** The logical width of one image. */
  width: number
  /** The logical height of one image. */
  height: number
  /** How many images the job holds decoded at once. */
  imageCount: number
  /** Captured metadata bytes. */
  metadataBytes: number
  /** The planned page count, when the caller knows it. */
  pageCount?: number
  /** Encoded bytes the caller keeps alive for the job's lifetime. */
  encodedBytesRetained: number
}

/** One image a document holds decoded, at its own logical size. */
export interface ManagedExportImageSize {
  readonly width: number
  readonly height: number
}

/**
 * The budget facts of a document whose images have their own sizes.
 *
 * This is the exact same arithmetic as {@link ManagedExportBudget}, with one
 * entry per decoded image instead of one `width x height x count` envelope: a
 * document's charts do not share a height, so each is priced individually.
 */
export interface ManagedExportImageBudget {
  /** One entry per decoded image, in the order they are held. */
  readonly images: readonly ManagedExportImageSize[]
  /** Captured metadata bytes. */
  readonly metadataBytes: number
  /** The planned page count, when the caller knows it. */
  pageCount?: number
  /** Encoded bytes the caller keeps alive for the job's lifetime. */
  readonly encodedBytesRetained: number
}

/**
 * Peak working buffer of one job, in bytes.
 *
 * Deliberately pessimistic: every decoded RGBA image is held at once, one
 * encoded data URL per image is retained, one image is being encoded, the
 * retained bytes and the final document plus metadata are buffered. Exceeding
 * {@link MANAGED_EXPORT_LIMITS.maxWorkingBufferBytes} refuses a job before it
 * allocates anything.
 *
 * A uniform envelope and a list of real per-image sizes are the same formula:
 * `4 * summedPixels` decoded RGBA, `summedPixels` retained data URLs, and
 * `largestPixels` for the one image being encoded. A uniform budget is simply
 * every image at the same size, so its legacy result is reproduced term for
 * term — admission (`preflightManagedExport`, `admit`) never moves by a byte.
 * Pricing the encoding workspace over the document instead of its largest image
 * (task 165's pre-repair planner formula) under-charges every real document.
 */
export function estimateManagedExportWorkingBytes(budget: ManagedExportBudget): number
export function estimateManagedExportWorkingBytes(budget: ManagedExportImageBudget): number
export function estimateManagedExportWorkingBytes(
  budget: ManagedExportBudget | ManagedExportImageBudget,
): number {
  const scale = MANAGED_EXPORT_LIMITS.imageScale ** 2
  if ('images' in budget) {
    let summed = 0
    let largest = 0
    for (const image of budget.images) {
      const pixels = image.width * image.height * scale
      summed += pixels
      if (pixels > largest) largest = pixels
    }
    return summed * 4 + summed + largest + budget.encodedBytesRetained
      + MANAGED_EXPORT_LIMITS.maxPdfBytes + budget.metadataBytes
  }
  const perImage = budget.width * budget.height * scale
  const rgbaBytes = perImage * budget.imageCount * 4
  const dataUrlBytes = perImage * budget.imageCount
  return rgbaBytes + dataUrlBytes + perImage + budget.encodedBytesRetained
    + MANAGED_EXPORT_LIMITS.maxPdfBytes + budget.metadataBytes
}
