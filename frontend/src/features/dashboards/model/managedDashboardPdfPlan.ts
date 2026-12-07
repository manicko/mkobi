/**
 * Pure page planner for the full managed V2 dashboard PDF (task 009, plan 26 §DV2-4C).
 *
 * Input: 004's frozen {@link ManagedExportSnapshotV1} (``positions`` in declared
 * layout order and the accepted results) plus one measured logical image size per
 * drawable chart. Output: an ordered, immutable page plan that the lazy pdfmake
 * adapter (010) turns into a document definition.
 *
 * The planner is deliberately free of the DOM, of any PDF library, of I/O and of a
 * clock. Every browser-owned concern — measuring a figure, encoding an image,
 * handling authority — stays in the caller. That purity is what lets the layout
 * contract be proved headlessly (Agent-First parity, task 009).
 *
 * Contract (plan 26 §"Shared export contract" and §DV2-4C):
 *
 * - **Frozen page baseline.** A3 landscape with 24pt margins, 12pt gaps and 12pt
 *   body / chart-caption type. These are exported as {@link MANAGED_PDF_PAGE},
 *   {@link MANAGED_PDF_CHART_GAP_PT} and {@link MANAGED_PDF_TYPE}; the planner
 *   never inlines a magic number for them.
 * - **Declared order, eight rows, eleven positions.** Rows are the declared layout
 *   sections, kept in declared order ``[1,2] [3] [4] [5,6] [7,8] [9] [10] [11]``.
 *   Every snapshot position appears exactly once, whatever state it carries.
 * - **At most two charts per page.** A row is emitted as one page block.
 * - **Pair rule.** A two-chart row stays together when *both* figures plus their
 *   full captions fit the page at or above the readability floor. Otherwise it is
 *   split into a first page (chart one alone) and a continuation page (chart two)
 *   in declared order; each half must then fit on its own or the plan is refused.
 * - **Captions before images.** Caption space is reserved before the image is
 *   fitted; the full declared label is preserved and wrapped, and the caption is
 *   allowed to continue over its lines rather than being truncated.
 * - **Aspect preservation.** An image is scaled uniformly to the slot — width
 *   first, then height — so its width-to-height ratio is unchanged, never cropped.
 * - **Post-fit label floor.** A drawable figure carries its chart text at
 *   {@link MANAGED_PDF_TYPE.chartLabelPt} above the floor. After placement the
 *   scaled label must still be at least {@link MANAGED_PDF_TYPE.chartLabelFloorPt}
 *   (9pt), or the plan is refused — the floor is a refusal, never a clamp, and it
 *   is applied to the image the planner actually placed.
 * - **Page cap.** A plan longer than ``maxPages`` (default
 *   {@link MANAGED_PDF_LIMITS.maxPages}, 24) is refused, never truncated.
 * - **No invented content.** A status placeholder is emitted as a text card in its
 *   declared slot, never as an empty image.
 *
 * Advance widths used for caption wrapping are a conservative deterministic
 * estimate of the bundled Roboto face: the true glyph run is verified when the
 * encoder measures the same text, but the plan must be reproducible headlessly.
 */

import type { DashboardPackageBinding } from '../../../shared/types/api.types'
import type { ManagedFigureTypography } from '../ui/charts/managedChartFigureType'
import { stateMessage } from '../ui/charts/managedChartConversion'
import type {
  ManagedExportPosition,
  ManagedExportSnapshotV1,
} from './managedDashboardExportSnapshot'

/**
 * The A3 landscape page baseline (plan 26, frozen).
 *
 * A3 is 297 × 420 mm; landscape is 420 × 297 mm ≈ 1190.55 × 841.89 PostScript
 * points. The margin is applied on every side.
 */
export const MANAGED_PDF_PAGE = Object.freeze({
  widthPt: 1190.55,
  heightPt: 841.89,
  orientation: 'landscape' as const,
  marginPt: 24,
})

/** The vertical gap between two blocks on one page. */
export const MANAGED_PDF_CHART_GAP_PT = 12

/**
 * The frozen type scale in PostScript points.
 *
 * ``chartLabelFloorPt`` is the readability floor a figure's own text must keep
 * *after* the image is scaled into its page slot; ``bodyPt`` and
 * ``chartLabelPt`` are the heading/context and figure-label sizes before scaling.
 */
export const MANAGED_PDF_TYPE = Object.freeze({
  bodyPt: 12,
  titlePt: 20,
  contextPt: 10,
  chartLabelPt: 12,
  chartLabelFloorPt: 9,
  lineHeight: 1.3,
})

/** The admission bounds this planner enforces (plan 26 shared export contract). */
export const MANAGED_PDF_LIMITS = Object.freeze({
  maxPages: 24,
  maxChartsPerPage: 2,
})

/**
 * The conservative average glyph em-width used to wrap captions reproducibly.
 *
 * A uniform estimate is intentional: the planner must not depend on the text
 * shaper that only exists inside the lazy PDF chunk. 0.55 em is a safe upper
 * estimate for the bundled face's mixed-case Latin/Cyrillic run, so a line is
 * never planned wider than the documented slot when the encoder re-measures it.
 */
const CAPTION_AVERAGE_EM_PT = 0.55

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

/**
 * The logical CSS pixel width a figure is expected to be rendered at.
 *
 * 007 renders each managed figure at explicit logical dimensions up to
 * ``1920 × 2400`` px. 1600 px is the dashboard's reference chart width; the value
 * is exported so a caller can render every figure at this size and let the planner
 * scale it uniformly into the A3 landscape slot.
 */
export const MANAGED_PDF_PLAN_SOURCE_WIDTH_PX = 1600

/** Every contract breach the planner can report. */
export type ManagedPdfRefusalCode =
  | 'missing_geometry'
  | 'invalid_geometry'
  | 'chart_label_floor'
  | 'content_overflow'
  | 'page_limit'

/** An actionable refusal; there is no page plan and therefore no PDF bytes. */
export interface ManagedPdfPlanRefusal {
  ok: false
  reason: ManagedPdfRefusalCode
  message: string
  /** The chart codes the refusal concerns, when it concerns positions. */
  chartCodes: readonly string[]
}

/**
 * The smallest font size a figure rendered with ``type`` can visibly draw.
 *
 * Every text size in the figure derives from the profile: ``axisPx`` is the
 * axis/tick/legend/title font and ``labelPx`` the in-plot data label. Plotly's
 * ``uniformtext`` in ``hide`` mode never draws a bar label whose text would be
 * smaller than ``minsize``; the bar font is exactly one pixel above
 * ``minsize``, so the bar label is always drawn and the smallest visible size
 * is ``labelPx``. Taking ``min`` keeps that reasoning explicit and refuses to
 * claim a size the figure does not draw when the two ever diverge.
 */
export function managedFigureSmallestTextPx(type: ManagedFigureTypography): number {
  return Math.min(type.axisPx, type.labelPx)
}

/** The size in points a figure's smallest visible text keeps after a uniform ``ratio``. */
export function managedFigurePlacedLabelPt(type: ManagedFigureTypography, ratio: number): number {
  return managedFigureSmallestTextPx(type) * CAPTION_CSS_PX_TO_PT * ratio
}

/**
 * The logical CSS pixel to PostScript point factor (1 px = 1/96 in, 1 pt = 1/72
 * in). The PDF adapter renders in CSS pixels and the planner's floor is in
 * points, so the conversion happens once, in {@link managedFigurePlacedLabelPt}.
 */
const CAPTION_CSS_PX_TO_PT = 0.75

/**
 * One figure the caller has already rendered (task 007, at 2× on white).
 *
 * ``labelPt`` is the size of the chart's own text *inside the rendered image*, in
 * PostScript points at the image's natural size — 007 draws its axis, tick, legend
 * and mark labels at a known size, so the caller forwards that value. The planner
 * scales the whole image by ``ratio`` when it places it, and therefore verifies the
 * figure keeps at least {@link MANAGED_PDF_TYPE.chartLabelFloorPt} of
 * ``labelPt × ratio``.
 */
export interface ManagedPdfChartGeometry {
  /** Intended logical render width in pixels (007's explicit size, not the viewport). */
  width: number
  /** Intended logical render height in pixels. */
  height: number
  /** The figure's own text size in points at natural size; defaults to the chart label size. */
  labelPt?: number
  /**
   * The typography the figure was rendered with, when the caller knows it.
   *
   * The smallest visible size is derived from this profile (including Plotly's
   * uniform-text hiding) instead of trusted from ``labelPt``, so the floor is
   * checked against the text the image really draws.
   */
  typography?: ManagedFigureTypography
}

/** Everything the planner reads; all of it is already accepted or measured. */
export interface ManagedPdfPlanInput {
  /** 004's frozen projection: positions, results and section headings. */
  snapshot: ManagedExportSnapshotV1
  /** The trusted binding; only its declared layout and chart codes are read. */
  binding: DashboardPackageBinding
  /** One measured logical size per drawable chart, keyed by chart id. */
  charts: Readonly<Record<string, ManagedPdfChartGeometry>>
  /**
   * The document title, rendered once as the first page's first block.
   *
   * Building it from the frozen snapshot here — rather than letting the encoder
   * prepend it — is what keeps the page budget honest: whatever the title wraps
   * to on a narrow page width is reserved by the plan before any figure is fitted.
   */
  title?: string | null
  /**
   * The full active context of the export, rendered once below the title.
   *
   * The caller assembles it from the frozen snapshot (audience, palette, period,
   * categories, measure and the rest); the planner wraps and reserves it whole.
   */
  context?: string | null
  /** The page cap; defaults to {@link MANAGED_PDF_LIMITS.maxPages}. */
  maxPages?: number
}

/** One fitted image: its slot, its uniform scale and the resulting label size. */
export interface ManagedPdfFittedImage {
  sourceWidth: number
  sourceHeight: number
  availableWidthPt: number
  availableHeightPt: number
  /** The scaled width in points; ``widthPt / heightPt`` equals the source ratio. */
  widthPt: number
  heightPt: number
  /** The label size after the uniform scale; never below the floor. */
  scaledLabelPt: number
}

/** A section heading block. */
export interface ManagedPdfHeadingBlock {
  kind: 'heading'
  sectionId: string
  heading: string
}

/** The document title block; measured once, rendered once. */
export interface ManagedPdfTitleBlock {
  kind: 'title'
  text: string
  lines: readonly string[]
  heightPt: number
}

/** A page-level context block (headline, filters or selected metric). */
export interface ManagedPdfContextBlock {
  kind: 'context'
  sectionId: string | null
  lines: readonly string[]
  heightPt: number
}

/** One drawable chart: its caption, fitted image and reserved space. */
export interface ManagedPdfChartBlock {
  kind: 'chart'
  position: ManagedExportPosition
  caption: string
  captionLines: readonly string[]
  captionHeightPt: number
  image: ManagedPdfFittedImage
}

/** One non-drawable position: a labelled status card, never an empty image. */
export interface ManagedPdfStatusBlock {
  kind: 'status'
  position: ManagedExportPosition
  caption: string
  statusText: string
  captionLines: readonly string[]
  /** The state message wrapped to the content width, exactly as measured. */
  statusLines: readonly string[]
  heightPt: number
}

export type ManagedPdfBlock =
  | ManagedPdfTitleBlock
  | ManagedPdfHeadingBlock
  | ManagedPdfContextBlock
  | ManagedPdfChartBlock
  | ManagedPdfStatusBlock

/** One declared layout row as it was planned onto one page. */
export interface ManagedPdfPageRow {
  sectionId: string
  chartIds: readonly string[]
  chartCodes: readonly string[]
}

/** One planned page: its blocks in render order and the rows it covers. */
export interface ManagedPdfPage {
  /** 1-based page number in render order. */
  number: number
  rows: readonly ManagedPdfPageRow[]
  /** The section this page continues when it is the second page of a split pair. */
  continuedSectionId: string | null
  blocks: readonly ManagedPdfBlock[]
}

/** The immutable page plan 010 turns into a pdfmake document definition. */
export interface ManagedPdfPagePlan {
  ok: true
  pageCount: number
  pages: readonly ManagedPdfPage[]
  /** Every declared position, in declared order, exactly once. */
  positions: readonly ManagedExportPosition[]
}

/** A page plan, or the typed refusal that replaced it. */
export type ManagedPdfPlanResult = ManagedPdfPagePlan | ManagedPdfPlanRefusal

// ---------------------------------------------------------------------------
// Refusals
// ---------------------------------------------------------------------------

const REFUSAL_MESSAGES: Record<ManagedPdfRefusalCode, string> = {
  missing_geometry: 'A chart image is missing or has no measured size, so the dashboard PDF was cancelled.',
  invalid_geometry: 'A chart image has an unusable measured size, so the dashboard PDF was cancelled.',
  chart_label_floor:
    'A chart would be placed too small to keep its labels readable. Refine the selection before exporting.',
  content_overflow:
    'The title and context need more room than one page allows, so the dashboard PDF was cancelled.',
  page_limit: 'The dashboard needs more pages than the export limit allows, so the PDF was cancelled.',
}

function refuse(reason: ManagedPdfRefusalCode, chartCodes: readonly string[] = []): ManagedPdfPlanRefusal {
  return Object.freeze({
    ok: false as const,
    reason,
    message: REFUSAL_MESSAGES[reason],
    chartCodes: Object.freeze([...chartCodes]),
  })
}

// ---------------------------------------------------------------------------
// Measurement helpers (pure, deterministic)
// ---------------------------------------------------------------------------

function isUsableDimension(value: number): boolean {
  return Number.isFinite(value) && Number.isInteger(value) && value > 0
}

/** The rendered width of one line of text in points, using the estimate above. */
function textWidthPt(text: string, sizePt: number): number {
  return [...text].length * sizePt * CAPTION_AVERAGE_EM_PT
}

/**
 * The width one planned line occupies at its planned type size.
 *
 * The planner's own measurement, exported for a headless caller that must
 * verify a plan fits the page without a browser: asserting with a second
 * estimate would let a clipped line pass.
 */
export function managedPdfLineWidthPt(text: string, sizePt: number): number {
  return textWidthPt(text, sizePt)
}

/**
 * Break one word that is wider than the whole line into maximal runs that fit.
 *
 * A word wider than the slot is kept whole on its own line (nothing is dropped);
 * only whitespace is a break opportunity, so a caption stays exactly the
 * declared label. This helper is the one exception: an overlong token would
 * otherwise be planned as a line wider than the page and the rendered document
 * would clip it, so such a token is split at code-point boundaries, which never
 * splits a surrogate pair.
 */
function splitOverlongWord(word: string, widthPt: number, sizePt: number): string[] {
  const characters = Array.from(word)
  const runs: string[] = []
  let current = ''
  for (const character of characters) {
    if (current.length > 0 && textWidthPt(current + character, sizePt) > widthPt) {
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
 * Wrap text to ``widthPt`` at ``sizePt`` into complete words.
 *
 * No planned line is ever wider than ``widthPt``: a word that does not fit is
 * split by {@link splitOverlongWord}. Only whitespace is a break opportunity
 * between words, so a caption stays exactly the declared label.
 */
function wrapText(text: string, widthPt: number, sizePt: number): string[] {
  const words = text.split(/\s+/).filter((word) => word.length > 0)
  if (words.length === 0) return []
  const lines: string[] = []
  let current = ''
  for (const word of words) {
    const candidate = current.length === 0 ? word : `${current} ${word}`
    if (current.length > 0 && textWidthPt(candidate, sizePt) > widthPt) {
      lines.push(current)
      current = word
    } else {
      current = candidate
    }
  }
  if (current.length > 0) lines.push(current)
  // No planned line may ever be wider than the page: an overlong word is split.
  return lines.flatMap((line) =>
    textWidthPt(line, sizePt) > widthPt ? splitOverlongWord(line, widthPt, sizePt) : [line],
  )
}

/**
 * The number of lines the planner reserves for one caption or heading.
 *
 * This is the planner's own greedy wrap ({@link wrapText}) at the page's content
 * width, exported so a caller that derives a page metric — the export's 9 pt
 * image-height ceiling reserves the caption it will print — measures the exact
 * text block this planner places instead of keeping a second estimate that can
 * drift from it. It is a metric read, not a new rule: the planner's own height
 * arithmetic ({@link textHeightPt}) reads the same function.
 */
export function managedPdfTextLines(text: string, sizePt: number): number {
  return wrapText(text, contentWidthPt(), sizePt).length
}

function textHeightPt(text: string, sizePt: number): number {
  return wrapText(text, contentWidthPt(), sizePt).length * sizePt * MANAGED_PDF_TYPE.lineHeight
}

function contentWidthPt(): number {
  return MANAGED_PDF_PAGE.widthPt - 2 * MANAGED_PDF_PAGE.marginPt
}

function contentHeightPt(): number {
  return MANAGED_PDF_PAGE.heightPt - 2 * MANAGED_PDF_PAGE.marginPt
}

/** The height a caption reserves on the page, including its trailing gap. */
function captionHeightPt(caption: string): number {
  const height = textHeightPt(caption, MANAGED_PDF_TYPE.chartLabelPt)
  return height > 0 ? height + MANAGED_PDF_CHART_GAP_PT : 0
}

/** The height a section heading or context line reserves, including its trailing gap. */
function textBlockHeightPt(text: string, sizePt: number): number {
  return textHeightPt(text, sizePt) + MANAGED_PDF_CHART_GAP_PT
}

/**
 * Fit a figure uniformly into a slot: width first, then height.
 *
 * The slot width is the content width and the slot height is whatever the page
 * leaves once the caption is reserved. The ratio is the smaller of the two, so the
 * whole image fits without cropping or stretching and its aspect is unchanged.
 *
 * ``scaledLabelPt`` is the figure's own text after placement. 007 renders a
 * figure at `sourceWidth` logical pixels with its chart labels drawn at
 * `labelPt`; the image is then placed `ratio`-times that size. The label is
 * therefore `labelPt × ratio` — the exact number a reader sees, and the value the
 * 9pt floor is checked against.
 */
function fitImage(
  measured: ManagedPdfChartGeometry,
  availableWidthPt: number,
  availableHeightPt: number,
): ManagedPdfFittedImage {
  const ratio = Math.min(availableWidthPt / measured.width, availableHeightPt / measured.height)
  const labelPt = measured.typography
    ? managedFigureSmallestTextPx(measured.typography) * CAPTION_CSS_PX_TO_PT
    : measured.labelPt ?? MANAGED_PDF_TYPE.chartLabelPt
  return Object.freeze({
    sourceWidth: measured.width,
    sourceHeight: measured.height,
    availableWidthPt,
    availableHeightPt,
    widthPt: measured.width * ratio,
    heightPt: measured.height * ratio,
    scaledLabelPt: labelPt * ratio,
  })
}

// ---------------------------------------------------------------------------
// Row units and page packing
// ---------------------------------------------------------------------------

/** One declared layout row: its section, heading and order-preserving entries. */
interface PlannedRow {
  sectionId: string
  heading: string | null
  positions: readonly ManagedExportPosition[]
}

/** The declared rows in layout order, restricted to the positions the snapshot froze. */
function declaredRows(input: ManagedPdfPlanInput): PlannedRow[] {
  const byId = new Map(input.snapshot.positions.map((position) => [position.chartId, position] as const))
  const rows: PlannedRow[] = []
  for (const section of input.binding.snapshot.layout.sections) {
    const positions = section.chart_ids.flatMap((chartId) => {
      const position = byId.get(chartId)
      return position ? [position] : []
    })
    if (positions.length > 0) rows.push({ sectionId: section.id, heading: section.heading ?? null, positions })
  }
  return rows
}

/**
 * One row-sized unit of page space.
 *
 * A ``pair`` holds both positions of a two-chart row; it is split into two
 * ``single`` units in declared order when the pair cannot keep both figures at the
 * label floor on one page. ``continuation`` marks the second half of such a split.
 */
interface RowUnit {
  sectionId: string
  heading: string | null
  positions: readonly ManagedExportPosition[]
  continuation: boolean
}

/** The height a unit's heading reserves, gap included. */
function headingHeightPt(heading: string | null): number {
  return heading ? textBlockHeightPt(heading, MANAGED_PDF_TYPE.titlePt) : 0
}

/**
 * The height a unit's own page row reserves above its content: its section heading.
 *
 * A split pair repeats the heading on its continuation page, so both halves carry
 * the heading once each — never twice on one page.
 */
function rowOverheadPt(unit: RowUnit): number {
  return headingHeightPt(unit.heading)
}

/** The block height of a fitted unit's content (images, captions or status cards). */
function contentHeightOf(blocks: readonly ManagedPdfBlock[]): number {
  let total = 0
  for (const [index, block] of blocks.entries()) {
    if (index > 0) total += MANAGED_PDF_CHART_GAP_PT
    if (block.kind === 'chart') total += block.captionHeightPt + block.image.heightPt
    else if (block.kind === 'status') total += block.heightPt
  }
  return total
}

/** A page under construction, before numbering and freezing. */
interface DraftPage {
  rows: ManagedPdfPageRow[]
  blocks: ManagedPdfBlock[]
  continuedSectionId: string | null
  usedHeightPt: number
}

function emptyPage(): DraftPage {
  return { rows: [], blocks: [], continuedSectionId: null, usedHeightPt: 0 }
}

function pageRow(unit: RowUnit): ManagedPdfPageRow {
  return {
    sectionId: unit.sectionId,
    chartIds: Object.freeze(unit.positions.map((position) => position.chartId)),
    chartCodes: Object.freeze(unit.positions.map((position) => position.code)),
  }
}

/** The measured geometry of a drawable position, or the typed refusal that replaces it. */
function measuredGeometry(
  input: ManagedPdfPlanInput,
  position: ManagedExportPosition,
): ManagedPdfChartGeometry | ManagedPdfPlanRefusal {
  const measured = input.charts[position.chartId]
  if (!measured) return refuse('missing_geometry', [position.code])
  if (!isUsableDimension(measured.width) || !isUsableDimension(measured.height)) {
    return refuse('invalid_geometry', [position.code])
  }
  return measured
}

/** Whether a `T | refusal` union resolved to the refusal branch. */
function isRefusal<T>(value: T | ManagedPdfPlanRefusal): value is ManagedPdfPlanRefusal {
  return 'reason' in (value as Record<string, unknown>)
}

/**
 * Fit one unit's positions into ``heightPt`` of vertical chart space.
 *
 * Each drawable chart gets an equal share of the height left after the inter-chart
 * gaps; its caption is reserved first and the image fitted into the rest at the
 * full content width. A figure whose placed text falls below the 9pt floor refuses
 * `chart_label_floor`. A status placeholder is a text card, so it stands beside a
 * chart without claiming image height.
 *
 * Sharing one page's height is exactly what makes a pair split: two figures each
 * get half the row, so a figure that only keeps the floor at full row height is
 * detected here and handled by {@link rowUnits}' documented fallback.
 */
function fitUnitBlocks(
  input: ManagedPdfPlanInput,
  unit: RowUnit,
  heightPt: number,
): ManagedPdfBlock[] | ManagedPdfPlanRefusal {
  const charts = unit.positions.filter((position) => position.kind === 'chart')
  // Status cards carry their own text height, so only images share the image height.
  const statusHeight = unit.positions
    .filter((position) => position.kind !== 'chart')
    .reduce((total, position) => total + statusBlock(position).heightPt + MANAGED_PDF_CHART_GAP_PT, 0)
  const gaps = Math.max(0, charts.length - 1) * MANAGED_PDF_CHART_GAP_PT
  const imageBudget = heightPt - statusHeight
  const share = charts.length > 0 ? (imageBudget - gaps) / charts.length : imageBudget
  const blocks: ManagedPdfBlock[] = []
  for (const position of unit.positions) {
    if (position.kind !== 'chart') {
      blocks.push(statusBlock(position))
      continue
    }
    const measured = measuredGeometry(input, position)
    if (isRefusal(measured)) return measured
    const caption = captionHeightPt(position.label)
    const imageHeight = share - caption
    if (imageHeight <= 0) return refuse('chart_label_floor', [position.code])
    const image = fitImage(measured, contentWidthPt(), imageHeight)
    if (image.scaledLabelPt < MANAGED_PDF_TYPE.chartLabelFloorPt) {
      return refuse('chart_label_floor', [position.code])
    }
    blocks.push({
      kind: 'chart',
      position,
      caption: position.label,
      captionLines: Object.freeze(wrapText(position.label, contentWidthPt(), MANAGED_PDF_TYPE.chartLabelPt)),
      captionHeightPt: caption,
      image,
    })
  }
  return blocks
}

/**
 * Expand one row into the page units it needs.
 *
 * A two-chart row is first fitted as one ``pair``: both figures are measured at
 * the full content width, and the row keeps them together when each figure still
 * reaches the label floor while sharing the height left after the other. When a
 * figure cannot (the shared pair slot would shrink it below 9pt), the row is split
 * in declared order and each half is re-fitted alone at full height and width —
 * the documented pair fallback. A missing or invalid measurement, or a half that
 * still cannot fit alone, is a typed refusal.
 */
function rowUnits(input: ManagedPdfPlanInput, row: PlannedRow, heightPt: number): RowUnit[] | ManagedPdfPlanRefusal {
  const pair: RowUnit = { sectionId: row.sectionId, heading: row.heading, positions: row.positions, continuation: false }
  const pairBlocks = fitUnitBlocks(input, pair, heightPt - rowOverheadPt(pair))
  if (!isRefusal(pairBlocks)) return [pair]
  // A pair cannot keep the floor and the row is empty: nothing else to try.
  if (pairBlocks.reason !== 'chart_label_floor' || row.positions.length === 0) return pairBlocks

  const singles: RowUnit[] = row.positions.map((position, index) => ({
    ...pair,
    positions: [position],
    continuation: index > 0,
  }))
  if (row.positions.length === 1) return pairBlocks
  // The documented pair fallback: a two-chart row splits into its two halves in
  // declared order, each re-fitted alone at full height and width.
  if (row.positions.length === 2) {
    for (const unit of singles) {
      const fitted = fitUnitBlocks(input, unit, heightPt - rowOverheadPt(unit))
      if (isRefusal(fitted)) return fitted
    }
    return singles
  }
  // A declared row can hold more than two charts (task 164 repair). Fitting that
  // many figures into one page slot gave each a share below its caption, so the
  // row refused `chart_label_floor` with `imageHeight <= 0` even when every chart
  // fits alone. Split the row into page-sized units in declared order instead:
  // pairs while at least two remain, then the final chart alone. Each unit is
  // re-fitted at the full page height exactly as a declared pair would be, so
  // order is preserved and nothing is dropped or crop-fitted.
  const units: RowUnit[] = []
  for (let index = 0; index < row.positions.length; index += 2) {
    const positions = row.positions.slice(index, index + 2)
    const unit: RowUnit = { ...pair, positions, continuation: index > 0 }
    const fitted = fitUnitBlocks(input, unit, heightPt - rowOverheadPt(unit))
    if (isRefusal(fitted)) return fitted
    units.push(unit)
  }
  return units
}

/** What one planned unit costs on a page: its heading plus its fitted content. */
interface UnitCost {
  unit: RowUnit
  blocks: ManagedPdfBlock[]
  heightPt: number
}

/** Fit one unit at the height it is offered, or refuse. */
function costOf(input: ManagedPdfPlanInput, unit: RowUnit, offeredHeightPt: number): UnitCost | ManagedPdfPlanRefusal {
  const blocks = fitUnitBlocks(input, unit, offeredHeightPt)
  if (isRefusal(blocks)) return blocks
  return { unit, blocks, heightPt: rowOverheadPt(unit) + contentHeightOf(blocks) }
}

/**
 * A labelled status card for a non-drawable position.
 *
 * The card renders the exact caption and the state's own message as text (never an
 * empty image). Its height is the caption plus the status text so it shares a page
 * with a chart; the full text stays in the block and wraps in the encoder rather
 * than being dropped.
 */
function statusBlock(position: ManagedExportPosition): ManagedPdfStatusBlock {
  const statusText = stateMessage(position.state).split(/\s+/).filter((word) => word.length > 0).join(' ')
  const caption = captionHeightPt(position.label)
  const text = textHeightPt(statusText, MANAGED_PDF_TYPE.chartLabelPt)
  return {
    kind: 'status',
    position,
    caption: position.label,
    statusText,
    captionLines: Object.freeze(wrapText(position.label, contentWidthPt(), MANAGED_PDF_TYPE.chartLabelPt)),
    statusLines: Object.freeze(wrapText(statusText, contentWidthPt(), MANAGED_PDF_TYPE.chartLabelPt)),
    heightPt: caption + text,
  }
}

function contextBlock(headline: string | null | undefined): ManagedPdfContextBlock | null {
  if (!headline) return null
  return {
    kind: 'context',
    sectionId: null,
    lines: Object.freeze(wrapText(headline, contentWidthPt(), MANAGED_PDF_TYPE.contextPt)),
    heightPt: textHeightPt(headline, MANAGED_PDF_TYPE.contextPt),
  }
}

function titleBlock(title: string | null | undefined): ManagedPdfTitleBlock | null {
  if (!title) return null
  return {
    kind: 'title',
    text: title,
    lines: Object.freeze(wrapText(title, contentWidthPt(), MANAGED_PDF_TYPE.titlePt)),
    heightPt: textBlockHeightPt(title, MANAGED_PDF_TYPE.titlePt),
  }
}

/** Append one fitted unit to a page, consuming the inter-unit gap it needs. */
function placeUnit(page: DraftPage, cost: UnitCost): void {
  if (page.blocks.length > 0) page.usedHeightPt += MANAGED_PDF_CHART_GAP_PT
  if (cost.unit.heading) {
    page.blocks.push({ kind: 'heading', sectionId: cost.unit.sectionId, heading: cost.unit.heading })
  }
  page.blocks.push(...cost.blocks)
  page.rows.push(pageRow(cost.unit))
  if (cost.unit.continuation) page.continuedSectionId = cost.unit.sectionId
  page.usedHeightPt += cost.heightPt
}

// ---------------------------------------------------------------------------
// Public entry point
// ---------------------------------------------------------------------------

/**
 * The document title of a managed dashboard export.
 *
 * It is a constant of the product's layout, not of the planner: the planner
 * measures whatever title it is given, and this module names the one title the
 * dashboard ships so the corpus and the caller cannot drift apart.
 */
export const MANAGED_PDF_DOCUMENT_TITLE = 'Рынок и динамика — панель показателей'

/**
 * The full active context of an export, built from the frozen snapshot.
 *
 * One string, complete: audience, palette, structure year, period, categories,
 * measure, rating type, profile year and dimension mode. Every value comes from
 * the snapshot's frozen labels, so the context a reader sees is exactly the
 * projection embedded in `info`, never a re-derived selection.
 *
 * A chart whose projected metric coverage is not complete is named here as well,
 * so a reader of the printed page learns what the screen showed and is never
 * asked to read an unobserved or partially observed value as a whole one.
 */
export function managedPdfSnapshotContext(snapshot: ManagedExportSnapshotV1): string {
  const { labels, date_from, date_to, structure_year, dimension_mode } = snapshot.metadata
  const context = [
    `Аудитория: ${labels.audience}`,
    `Палитра: ${labels.palette}`,
    `Год структуры: ${structure_year ?? '—'}`,
    `Период: ${date_from ?? '—'} — ${date_to ?? '—'}`,
    `Категории: ${labels.categories}`,
    `Показатель: ${labels.measure}`,
    `Тип рейтинга: ${labels.rating_type}`,
    `Профильный год: ${labels.profile_year}`,
    `Режим измерений: ${dimension_mode}`,
    ...reducedCoverageLines(snapshot),
  ]
  return context.join(' · ')
}

/**
 * One line per chart whose projected coverage is not a full observation.
 *
 * Legacy v1 artifacts carry no coverage entries at all, so they add nothing and
 * print exactly as before. Entries are keyed by the frozen chart titles, never
 * by raw ids.
 */
function reducedCoverageLines(snapshot: ManagedExportSnapshotV1): string[] {
  const titles = new Map(snapshot.metadata.labels.charts.map((chart) => [chart.chart_id, chart.title]))
  return (snapshot.metadata.charts ?? []).flatMap((entry) => {
    if (entry.note === null || entry.state === 'complete') return []
    const title = titles.get(entry.chart_id) ?? entry.chart_id
    return [`Покрытие ${title}: ${entry.note}`]
  })
}

/**
 * Plan the declared rows onto an ordered A3 landscape page plan.
 *
 * The plan is a pure function of its input: it allocates no browser resource,
 * reads no clock and never mutates ``input``. Any breach — missing or invalid
 * measured geometry, a figure that cannot keep the 9pt label floor, more pages
 * than the cap — returns a typed {@link ManagedPdfPlanRefusal} instead of a
 * partial plan.
 *
 * Rows are packed in declared order, at most two charts per page. A two-chart row
 * is kept on one page while both figures fit at the label floor; otherwise it is
 * split in declared order across consecutive pages, and each half must fit alone.
 * The caller's headline context opens the first page's content.
 */
export function planManagedPdfPages(input: ManagedPdfPlanInput): ManagedPdfPlanResult {
  const maxPages = input.maxPages ?? MANAGED_PDF_LIMITS.maxPages
  const rows = declaredRows(input)
  if (rows.length === 0) {
    return { ok: true, pageCount: 0, pages: Object.freeze([]), positions: Object.freeze([]) }
  }

  const fullHeight = contentHeightPt()
  const pages: DraftPage[] = []
  let page = emptyPage()
  pages.push(page)

  // The title and the full context are planned content: they occupy the first
  // page's height budget before any row is fitted, so a long context shrinks the
  // figures (and can refuse) instead of growing an unplanned page.
  const opening = [titleBlock(input.title), contextBlock(input.context)].filter(
    (block): block is ManagedPdfTitleBlock | ManagedPdfContextBlock => block !== null,
  )
  for (const [index, block] of opening.entries()) {
    const gap = index > 0 ? MANAGED_PDF_CHART_GAP_PT : 0
    if (page.usedHeightPt + gap + block.heightPt > fullHeight) return refuse('content_overflow')
    page.usedHeightPt += gap + block.heightPt
    page.blocks.push(block)
  }

  for (const row of rows) {
    const units = rowUnits(input, row, fullHeight)
    if (isRefusal(units)) return units

    for (const unit of units) {
      // Fit the unit at the height it would keep on an empty page. When it no longer
      // fits what is left of the current page, start a new page and re-fit there.
      const natural = costOf(input, unit, fullHeight - rowOverheadPt(unit))
      if (isRefusal(natural)) return natural
      const gap = page.blocks.length > 0 ? MANAGED_PDF_CHART_GAP_PT : 0
      if (page.blocks.length > 0 && page.usedHeightPt + gap + natural.heightPt > fullHeight) {
        page = emptyPage()
        pages.push(page)
      }
      placeUnit(page, natural)
    }
  }

  if (pages.length > maxPages) return refuse('page_limit')

  const frozenPages: ManagedPdfPage[] = pages.map((draft, index) => Object.freeze({
    number: index + 1,
    rows: Object.freeze(draft.rows),
    continuedSectionId: draft.continuedSectionId,
    blocks: Object.freeze(draft.blocks),
  }))
  return {
    ok: true,
    pageCount: frozenPages.length,
    pages: Object.freeze(frozenPages),
    positions: input.snapshot.positions,
  }
}


