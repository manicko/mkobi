/**
 * The V2 figure's two typography profiles, in logical CSS pixels.
 *
 * The approved dashboard design draws its charts on screen — and therefore in a
 * per-chart PNG — at 11–12 px: the axis, tick and legend font is 12 px and the
 * in-plot data label 11 px. The dashboard PDF cannot use those sizes: it places
 * the same figure into an A3 slot at ×0.714, where 11 px would read at 5.89 pt
 * and 12 px at 6.43 pt, both under 009's 9 pt readability floor. The PDF
 * therefore renders the figure through this same builder with its own profile,
 * and the placement is measured against that profile (task 038).
 *
 * Both profiles derive every text size the figure draws, so a caller can measure
 * the smallest visible font from one source instead of copying a number:
 * `axisPx` is the axis/tick/legend and title font, `labelPx` the in-plot data
 * label, bar annotation and scatter label font, and the bar-label hiding floor
 * is `labelPx - 1` (Plotly's `uniformtext` hides a bar label below it).
 *
 * A value type rather than a constant lives here so the figure module (which
 * builds the figure) and the PDF plan adapter (which measures its placement) can
 * share the contract without importing each other.
 */
export interface ManagedFigureTypography {
  /** The axis/tick/legend and title font, in logical CSS pixels. */
  readonly axisPx: number
  /** The in-plot data-label and bar-annotation font, in logical CSS pixels. */
  readonly labelPx: number
}

/**
 * The approved screen typography: 12 px axis/tick/legend, 11 px bar labels.
 *
 * Used by the live chart and by the per-chart PNG (task 038).
 */
export const MANAGED_SCREEN_FIGURE_TYPE: ManagedFigureTypography = Object.freeze({ axisPx: 12, labelPx: 11 })

/**
 * The PDF typography: the smallest integer size that clears the 9 pt floor.
 *
 * The dashboard PDF places a 1600 × 650 figure into an A3 slot at ×0.7141, so
 * `17 × 0.75 × 0.7141 = 9.10 pt` — above the floor — while 16 px would read at
 * 8.57 pt. Both axis/legend text and in-plot labels are real page text, so both
 * are raised to the same size.
 *
 * A two-chart row shares the page height, so a placed pair keeps only ~0.559 of
 * its natural size and this profile's own 17 px reads at ~7.1 pt there. The
 * profile stays exactly as drawn: the export reports this real printed size to
 * the page planner, which splits a pair that cannot keep the 9 pt floor rather
 * than substituting a larger, never-drawn size (task 164 repair).
 */
export const MANAGED_PDF_FIGURE_TYPE: ManagedFigureTypography = Object.freeze({ axisPx: 17, labelPx: 17 })

/**
 * How a caller's viewport is to be read (task 162 repair).
 *
 * - `fixed` (the default, and the meaning of a bare `{ width, height }`): the
 *   caller authors an exact final frame. Both dimensions are pinned
 *   byte-identically, which is what a settled export frame and a measured host
 *   need.
 * - `content`: intrinsic content-size discovery. The caller supplies the
 *   candidate WIDTH only; the builder computes the height the content actually
 *   needs — legend reservation, top bands, displaced G11 labels — so a later
 *   frame can be settled from a real measurement instead of a guess. A `content`
 *   viewport MAY also carry a height: it is then the CEILING the discovery must
 *   not exceed (a measured host frame), never a pinned frame. A wide card can
 *   therefore settle far below an earlier enlarged height instead of keeping it
 *   (task 162 recheck), while real content growth still reaches the frame.
 *
 * The two meanings are never inferred from a missing height alone: an explicit
 * discriminator keeps a legacy `{ width, height }` a fixed frame.
 */
export type ManagedFigureSizing = 'fixed' | 'content'

/**
 * A logical (CSS-pixel) render viewport: the actual content width a host gives
 * the plot and the logical figure height it draws into.
 *
 * This is a *rendering* input only. It is deliberately separate from the
 * analytical scope, filter selections, the persisted palette, the query key and
 * any serialized export snapshot: geometry must never change what is queried or
 * what a frozen artifact records. It is never a device pixel ratio either — the
 * scale an exporter applies is applied on top of these logical pixels.
 */
export interface ManagedFigureViewport {
  /** The measured content width, in logical CSS pixels. Always authoritative. */
  readonly width: number
  /**
   * The exact logical figure height, in logical CSS pixels.
   *
   * Required for a `fixed` viewport; for a `content` viewport it is the optional
   * ceiling the discovered height must not exceed (see {@link ManagedFigureSizing}).
   */
  readonly height?: number
  /**
   * Whether the viewport is an exact frame (`fixed`, default) or a content-size
   * request (`content`). See {@link ManagedFigureSizing}.
   */
  readonly sizing?: ManagedFigureSizing
}