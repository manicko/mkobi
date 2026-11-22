/**
 * Place the full G11 point labels so no two labels, and no label and marker,
 * overlap — deterministically, within fixed bounds.
 *
 * The G11 chart is a scatter of real brands; a brand's identity is its name, so
 * the figure must draw **every** name in full. Word wrapping plus Plotly's eight
 * edge `textposition`s cannot separate two points at the same coordinates, so
 * the previous placement let those labels sit on top of each other. This helper
 * solves the placement as a bounded rectangle search and returns only display
 * offsets, which the figure renders as text annotations with a short neutral
 * leader line when a label had to move.
 *
 * It is a pure function: no React, no Plotly, no browser global. Real point
 * coordinates, order, identities, hover data and axes are never touched — the
 * caller keeps them and only draws these labels on top.
 */

/** One real point, in the display frame the caller already computed. */
export interface ScatterLabelPoint {
  /** The stable identity of the point (its group id); tie-breaks and ordering use it. */
  readonly key: string
  /** The full, already-wrapped label, with `<br>` line separators. */
  readonly label: string
  /** The point's displayed x, in logical plot pixels. */
  readonly x: number
  /** The point's displayed y, in logical plot pixels. */
  readonly y: number
  /** The analytical x, carried through untouched for the caller's assertions. */
  readonly observedWeeks: number
  /** The analytical y, carried through untouched for the caller's assertions. */
  readonly aww: number
}

/** An axis-aligned rectangle in logical plot pixels. */
export interface ScatterLabelRect {
  readonly x: number
  readonly y: number
  readonly width: number
  readonly height: number
}

/** The plot area the labels may be placed in, in logical pixels. */
export type ScatterLabelPlot = ScatterLabelRect

/** A display offset from the point centre; never an analytical coordinate. */
export interface ScatterLabelOffset {
  readonly dx: number
  readonly dy: number
}

/** A leader line from the marker to a displaced label, as a paper-independent segment. */
export interface ScatterLeader {
  readonly from: { readonly dx: number; readonly dy: number }
  readonly to: { readonly dx: number; readonly dy: number }
}

/** One placed label. */
export interface PlacedScatterLabel {
  readonly key: string
  /** The label rectangle in logical plot pixels (already offset). */
  readonly rect: ScatterLabelRect
  /** The display offset applied to the point centre. */
  readonly offset: ScatterLabelOffset
  /** Whether the label was moved off its natural position. */
  readonly displaced: boolean
  /** The leader to draw, or `null` when the label stayed in place. */
  readonly leader: ScatterLeader | null
}

/** The bounded work the helper performed, for evidence and tests. */
export interface ScatterLabelStats {
  /** The largest number of candidate offsets any single label tried. */
  readonly candidatesPerLabel: number
  /** The total rectangle comparisons across every height attempt. */
  readonly comparisons: number
  /** How many plot heights were attempted. */
  readonly heightAttempts: number
}

export interface ScatterLabelInput {
  readonly points: readonly ScatterLabelPoint[]
  readonly plot: ScatterLabelPlot
  /** The marker diameter, in logical pixels; a label may not cover its own or another marker. */
  readonly markerSize: number
  /** The selected typography; the label font is `labelPx`. */
  readonly typography: { readonly axisPx: number; readonly labelPx: number }
  /** No-go strips: caption bands and the tick rails. */
  readonly reserved: readonly ScatterLabelRect[]
  /** The tallest plot the helper may grow to; defaults to the current plot height. */
  readonly maxHeight?: number
  /** The height step used when growth is needed; defaults to one label line. */
  readonly stepPx?: number
}

/** At most this many candidate offsets are tried for one label. */
export const LABEL_CANDIDATE_LIMIT = 64
/** At most this many rectangle comparisons are made across the search. */
export const LABEL_COMPARISON_LIMIT = 100_000
/** At most this many plot heights are attempted. */
export const LABEL_HEIGHT_ATTEMPT_LIMIT = 8

/** A placed layout, or the explicit technical limit that refused it. */
export type ScatterLabelPlacement =
  | { readonly kind: 'placed'; readonly labels: readonly PlacedScatterLabel[]; readonly height: number; readonly minimumHeight: number; readonly stats: ScatterLabelStats }
  | { readonly kind: 'presentation_limit'; readonly reason: 'height_ceiling' | 'comparison_budget'; readonly minimumHeight: number; readonly stats: ScatterLabelStats }

/** The average character advance, as a fraction of the font size (shared with the tick estimate). */
const CHARACTER_EM = 0.7
/** The minimum gap kept between two label boxes and between a label and a marker. */
const GAP_PX = 2

/** The reserved gap between a marker's edge and its label. */
const MARKER_GAP_PX = 3

/**
 * The candidate offsets for one label, in a fixed order: a dense spiral of rings
 * scaled to the label's own extent, so a ring always clears the previous one.
 *
 * The order is the whole tie-break: a nearer ring wins, then the fixed compass
 * order inside the ring, then the earlier label wins. Nothing is random, so
 * identical input always yields identical output.
 */
function candidateOffsets(width: number, height: number, markerSize: number): readonly ScatterLabelOffset[] {
  const stepX = Math.max(1, Math.round(width / 2 + markerSize / 2 + MARKER_GAP_PX))
  const stepY = Math.max(1, Math.round(height / 2 + markerSize / 2 + MARKER_GAP_PX))
  const offsets: ScatterLabelOffset[] = [{ dx: 0, dy: 0 }]
  for (let ring = 1; ring <= 8 && offsets.length < LABEL_CANDIDATE_LIMIT; ring += 1) {
    offsets.push(
      { dx: 0, dy: -ring * stepY },
      { dx: 0, dy: ring * stepY },
      { dx: ring * stepX, dy: 0 },
      { dx: -ring * stepX, dy: 0 },
      { dx: ring * stepX, dy: -ring * stepY },
      { dx: -ring * stepX, dy: -ring * stepY },
      { dx: ring * stepX, dy: ring * stepY },
      { dx: -ring * stepX, dy: ring * stepY },
    )
  }
  return offsets.slice(0, LABEL_CANDIDATE_LIMIT)
}

/** The estimated width of the widest line of a wrapped label. */
function labelWidth(label: string, fontPx: number): number {
  const lines = label.split('<br>')
  const longest = lines.reduce((widest, line) => Math.max(widest, Array.from(line).length), 0)
  return Math.ceil(longest * CHARACTER_EM * fontPx)
}

/** The estimated height of a wrapped label at the given font size and line advance. */
function labelHeight(label: string, fontPx: number): number {
  const lines = label.split('<br>').length
  return Math.ceil(lines * fontPx * 1.35)
}

function intersects(a: ScatterLabelRect, b: ScatterLabelRect): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

function inside(rect: ScatterLabelRect, plot: ScatterLabelPlot): boolean {
  return rect.x >= plot.x && rect.y >= plot.y
    && rect.x + rect.width <= plot.x + plot.width
    && rect.y + rect.height <= plot.y + plot.height
}

function markerRect(point: ScatterLabelPoint, size: number): ScatterLabelRect {
  return { x: point.x - size / 2, y: point.y - size / 2, width: size, height: size }
}

/** The comparison counter for one attempt; the search stops when it is spent. */
interface Budget {
  comparisons: number
  exhausted: boolean
}

/** One attempt: place every label at the given height, or report that it could not. */
function attempt(
  input: ScatterLabelInput,
  height: number,
  budget: Budget,
): { labels: PlacedScatterLabel[]; candidates: number } | null {
  const plot: ScatterLabelPlot = { ...input.plot, height }
  const fontPx = input.typography.labelPx
  const obstacles = input.reserved.map((rect) => ({ ...rect }))
  const markers = input.points.map((point) => ({ point, rect: markerRect(point, input.markerSize) }))
  // Stable order: the input order is the tie-break, so it is never re-sorted.
  const labels: PlacedScatterLabel[] = []
  let candidatesUsed = 0

  for (const point of input.points) {
    const width = labelWidth(point.label, fontPx)
    const labelH = labelHeight(point.label, fontPx)
    let placed: PlacedScatterLabel | null = null
    let tried = 0
    for (const offset of candidateOffsets(width, labelH, input.markerSize)) {
      if (budget.comparisons >= LABEL_COMPARISON_LIMIT) {
        budget.exhausted = true
        return null
      }
      tried += 1
      const rect: ScatterLabelRect = {
        x: Math.round(point.x + offset.dx - width / 2),
        y: Math.round(point.y + offset.dy - labelH / 2),
        width, height: labelH,
      }
      budget.comparisons += 1
      if (!inside(rect, plot)) continue
      let blocked = false
      // A label may not cover any marker but its own: that one sits behind it.
      for (const obstacle of [...obstacles, ...markers.filter((marker) => marker.point !== point).map((marker) => marker.rect), ...labels.map((label) => label.rect)]) {
        if (budget.comparisons >= LABEL_COMPARISON_LIMIT) {
          budget.exhausted = true
          return null
        }
        budget.comparisons += 1
        if (intersects(rect, obstacle)) {
          blocked = true
          break
        }
      }
      if (blocked) continue
      const displaced = offset.dx !== 0 || offset.dy !== 0
      placed = {
        key: point.key,
        rect,
        offset,
        displaced,
        leader: displaced
          ? {
            from: { dx: 0, dy: 0 },
            to: {
              // Stop the leader at the label edge nearest the marker, with a gap.
              dx: offset.dx - Math.sign(offset.dx) * Math.max(0, width / 2 - GAP_PX),
              dy: offset.dy - Math.sign(offset.dy) * Math.max(0, labelH / 2 - GAP_PX),
            },
          }
          : null,
      }
      break
    }
    // The marker of every point is an obstacle for the next ones; the placed
    // label joins the accepted set so no two labels ever share pixels.
    if (placed === null) return null
    candidatesUsed = Math.max(candidatesUsed, tried)
    labels.push(placed)
  }
  return { labels, candidates: candidatesUsed }
}

/**
 * Place every label, or return the typed limit that stopped the search.
 *
 * The search grows the plot height in bounded steps (at most
 * {@link LABEL_HEIGHT_ATTEMPT_LIMIT}), stopping at the caller's ceiling. Nothing
 * is ever dropped: the failure is explicit and carries the attempted counts, so
 * the caller can present it instead of drawing overlapping labels.
 */
export function placeScatterLabels(input: ScatterLabelInput): ScatterLabelPlacement {
  const stats = { candidatesPerLabel: 0, comparisons: 0, heightAttempts: 0 }
  if (input.points.length === 0) {
    return { kind: 'placed', labels: [], height: input.plot.height, minimumHeight: input.plot.height, stats }
  }
  const step = input.stepPx ?? Math.ceil(input.typography.labelPx * 1.35)
  const ceiling = Math.max(input.plot.height, input.maxHeight ?? input.plot.height)
  const budget: Budget = { comparisons: 0, exhausted: false }
  let height = input.plot.height
  let candidates = 0
  let minimumHeight = input.plot.height

  for (let heights = 0; heights < LABEL_HEIGHT_ATTEMPT_LIMIT; heights += 1) {
    stats.heightAttempts = heights + 1
    const result = attempt(input, height, budget)
    candidates = Math.max(candidates, result?.candidates ?? candidates)
    if (result !== null) {
      const placed: ScatterLabelPlacement = {
        kind: 'placed',
        labels: result.labels,
        height,
        minimumHeight,
        stats: { ...stats, candidatesPerLabel: candidates },
      }
      return placed
    }
    if (budget.exhausted) {
      return {
        kind: 'presentation_limit',
        reason: 'comparison_budget',
        minimumHeight,
        stats: { ...stats, candidatesPerLabel: candidates, comparisons: budget.comparisons },
      }
    }
    if (height >= ceiling) break
    minimumHeight = Math.min(defaultMinimum(input), height + step)
    height = Math.min(ceiling, height + step)
  }
  return {
    kind: 'presentation_limit',
    reason: 'height_ceiling',
    minimumHeight: height,
    stats: { ...stats, candidatesPerLabel: candidates, comparisons: budget.comparisons },
  }
}

/** The smallest height that holds every label if they were all stacked once. */
function defaultMinimum(input: ScatterLabelInput): number {
  const fontPx = input.typography.labelPx
  const stacked = input.points.reduce((total, point) => total + labelHeight(point.label, fontPx) + GAP_PX, 0)
  return Math.max(input.plot.height, stacked)
}

/** The marker's radius, exported so the caller draws the same circle the helper reserved. */
export const SCATTER_LABEL_MARKER_GAP_PX = MARKER_GAP_PX
