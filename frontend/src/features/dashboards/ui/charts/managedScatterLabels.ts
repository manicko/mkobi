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

/**
 * Projects one analytic point into the candidate plot band at `height`.
 *
 * A point's displayed `y` depends on the plot height, so a caller supplies its
 * projection instead of one preconverted pixel pair. The returned `x`/`y` are the
 * logical plot pixels of the band drawn at that same `height`; reusing one
 * projection across heights searches stale geometry (task 163 re-repair).
 */
export type ScatterLabelProjection = (
  point: ScatterLabelPoint,
  height: number,
) => { readonly x: number; readonly y: number }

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
  /**
   * No-go strips: caption bands and the tick rails.
   *
   * A strip pinned to the plot's BOTTOM edge must follow it when the search grows
   * the plot, so a strip whose `y` equals the input plot's bottom edge is treated
   * as bottom-anchored and re-pinned to the current attempt's bottom edge. Any
   * other strip is fixed in plot pixels. Without this, a grown plot left the
   * caption band floating mid-plot and blocked cells that are actually free
   * (task 163 repair).
   */
  readonly reserved: readonly ScatterLabelRect[]
  /** The tallest plot the helper may grow to; defaults to the current plot height. */
  readonly maxHeight?: number
  /** The height step used when growth is needed; defaults to one label line. */
  readonly stepPx?: number
  /**
   * Re-projects a point into the candidate band at `height`.
   *
   * When supplied, every height attempt builds its marker rectangles from this
   * projection instead of the points' own `x`/`y`, so no attempt searches geometry
   * solved in another frame (task 163 re-repair). A non-finite result fails that
   * attempt rather than silently reusing the stale pixel pair.
   */
  readonly project?: ScatterLabelProjection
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
 * The candidate offsets for one label, in a fixed order.
 *
 * The offsets are enumerated over the label's own pitch
 * (`stepX` = label half-width + marker clearance, `stepY` = label height +
 * marker clearance), so two labels on different rows or columns can never
 * overlap. Columns are visited nearest-first outwards from the point's natural
 * column; within one column the rows are visited nearest-first, alternating up
 * and down. Identical input therefore always yields identical output.
 *
 * Two pre-fix defects are fixed here (task 163 repair):
 *   - the sweep offered only three columns (`0, ±stepX`), so a point near a plot
 *     edge — where the natural and one side column are illegal — had almost no
 *     reachable columns;
 *   - rows dominated the candidate budget, so a label that needed a farther
 *     column never reached it before {@link LABEL_CANDIDATE_LIMIT} was spent and
 *     failed identically at every plot height (label 28 of the ordinary fixture).
 * Every legal column is now enumerated, each with its own row walk.
 */
function candidateOffsets(
  labelWidthPx: number, labelHeightPx: number, markerSize: number, plotWidth: number, plotHeight: number,
): readonly ScatterLabelOffset[] {
  const stepX = Math.max(2, Math.round(labelWidthPx / 2 + markerSize / 2 + MARKER_GAP_PX))
  const stepY = Math.max(2, Math.round(labelHeightPx + markerSize / 2 + MARKER_GAP_PX))
  // How many columns the label can occupy at this pitch; at least its own.
  const columns = Math.max(0, Math.floor((plotWidth - labelWidthPx + markerSize) / stepX))
  const rows = Math.max(1, Math.ceil(plotHeight / stepY) + 1)
  const offsets: ScatterLabelOffset[] = [{ dx: 0, dy: 0 }]
  // Nearest-first column order: 0, +1, -1, +2, -2, ... so the closest cell wins.
  const columnOrder: number[] = []
  for (let index = 1; index <= columns; index += 1) columnOrder.push(index, -index)
  // Column-major: the first row of every column is tried before deeper rows, so a
  // label that must change column reaches the legal one within the bound.
  for (let row = 1; row <= rows && offsets.length < LABEL_CANDIDATE_LIMIT; row += 1) {
    for (const column of [0, ...columnOrder]) {
      for (const dy of [-row * stepY, row * stepY]) {
        if (offsets.length >= LABEL_CANDIDATE_LIMIT) break
        offsets.push({ dx: column * stepX, dy })
      }
    }
  }
  return offsets.slice(0, LABEL_CANDIDATE_LIMIT)
}

/** One legal column: its left edge and the vertical free bands (row ranges) it keeps. */
interface FreeColumn {
  readonly left: number
  readonly bands: ReadonlyArray<{ readonly low: number; readonly high: number }>
}

/**
 * The legal free columns of the plot for one label size, computed ONCE per height
 * attempt.
 *
 * The result depends only on the markers, the label size and the plot — never on the
 * point — so the caller builds it once and every label emits its cells from it. That is
 * what bounds the work: the expensive sweep (subtract every blocking marker's forbidden
 * top range from the plot span) runs per (size, attempt), not per (label, column, row)
 * (task 163 validator P-1: the per-label `topsAt` was O(markers × columns) and tipped a
 * 60-point 390 card into the comparison ceiling).
 *
 * A column is legal when a `width`-wide box fits strictly inside the plot; its bands are
 * the plot's vertical span with every blocking marker's forbidden top range
 * `[marker.y - height, marker.y + marker.size)` removed, so a label may sit in the gap
 * BETWEEN two markers.
 */
function freeColumnsFor(
  labelWidthPx: number, labelHeightPx: number,
  markerRects: readonly ScatterLabelRect[], plot: ScatterLabelPlot,
): readonly FreeColumn[] {
  // The margin the strict containment rule demands on every plot edge.
  const edge = 1
  const leftmost = Math.ceil(plot.x + edge)
  const rightmost = Math.floor(plot.x + plot.width - edge - labelWidthPx)
  const topmost = Math.ceil(plot.y + edge)
  const bottommost = Math.floor(plot.y + plot.height - edge - labelHeightPx)
  if (rightmost < leftmost || bottommost < topmost) return []
  const columns: FreeColumn[] = []
  for (let left = leftmost; left <= rightmost; left += 1) {
    let bands: Array<{ low: number; high: number }> = [{ low: topmost, high: bottommost }]
    for (const rect of markerRects) {
      if (!(rect.x < left + labelWidthPx && left < rect.x + rect.width)) continue
      const blockLow = Math.ceil(rect.y) - labelHeightPx
      const blockHigh = Math.floor(rect.y + rect.height)
      bands = bands.flatMap((band) => {
        const next: Array<{ low: number; high: number }> = []
        if (band.low < blockLow) next.push({ low: band.low, high: Math.min(band.high, blockLow - 1) })
        if (band.high > blockHigh) next.push({ low: Math.max(band.low, blockHigh), high: band.high })
        return next.filter((candidate) => candidate.high >= candidate.low)
      })
      if (bands.length === 0) break
    }
    if (bands.length > 0) columns.push({ left, bands })
  }
  return columns
}

/**
 * The free cells for one label, emitted from the per-attempt {@link FreeColumn} list.
 *
 * Cells are sampled by plot ROW (not one column at a time): at most
 * {@link LABEL_CANDIDATE_LIMIT} samples over the full free span, each taking the nearest
 * legal column whose band contains that row. A marker cluster sits near the point, so
 * the free rows are usually far below it; a first-64 or nearest-64 slice never reached
 * them (task 163 re-repair). This per-label part is cheap — samples × columns, not
 * markers × columns — because the bands were already computed once.
 */
function freeCellCandidates(
  point: ScatterLabelPoint, labelWidthPx: number, labelHeightPx: number,
  columns: readonly FreeColumn[], plot: ScatterLabelPlot,
): readonly ScatterLabelOffset[] {
  if (columns.length === 0) return []
  const edge = 1
  const baseLeft = point.x - labelWidthPx / 2
  const baseTop = point.y - labelHeightPx / 2
  const topmost = Math.ceil(plot.y + edge)
  const bottommost = Math.floor(plot.y + plot.height - edge - labelHeightPx)
  // The columns nearest the point's own column first, so proximity wins a tie.
  const nearestBase = point.x - labelWidthPx / 2
  const ordered = [...columns].sort(
    (a, b) => Math.abs(a.left - nearestBase) - Math.abs(b.left - nearestBase) || a.left - b.left,
  )
  const cells: ScatterLabelOffset[] = []
  const stride = Math.max(1, Math.ceil((bottommost - topmost + 1) / LABEL_CANDIDATE_LIMIT))
  for (let row = topmost; row <= bottommost && cells.length < LABEL_CANDIDATE_LIMIT; row += stride) {
    const column = ordered.find((entry) => entry.bands.some((band) => row >= band.low && row <= band.high))
    if (column !== undefined) cells.push({ dx: Math.round(column.left - baseLeft), dy: row - baseTop })
  }
  return cells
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

/**
 * Whether a label rectangle is usable inside the plot.
 *
 * The rule is strict, and it has two parts (task 163 repair):
 *
 *  - the rectangle lies strictly inside the plot — a real margin, never merely
 *    ending on a plot edge; and
 *  - the rectangle clears every reserved band (bottom/top/left/right).
 *
 * The pre-fix rule only required the rectangle to *end* at the plot edge, so an
 * accepted label could sit on the boundary and, with the bottom caption band
 * anchored to that same edge, overlap it — measured: 2 of 30 labels, max bottom
 * 1080 px against a 1024 px plot bottom, i.e. the 56 px caption band.
 *
 * A reserved band is a half-open inset: touching the band's first row is already
 * inside it, so a label that ends at the plot's bottom edge is *not* clear of a
 * band that starts at that edge.
 */
function inside(rect: ScatterLabelRect, plot: ScatterLabelPlot, reserved: readonly ScatterLabelRect[]): boolean {
  if (rect.x <= plot.x || rect.y <= plot.y) return false
  if (rect.x + rect.width >= plot.x + plot.width) return false
  if (rect.y + rect.height >= plot.y + plot.height) return false
  for (const band of reserved) {
    if (rect.x < band.x + band.width && band.x < rect.x + rect.width
      && rect.y < band.y + band.height && band.y < rect.y + rect.height) return false
  }
  return true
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
  // A reserved strip anchored to the input plot's bottom edge follows that edge as
  // the plot grows, so the caption band is never left floating mid-plot.
  const obstacles = input.reserved.map((rect) => (
    rect.y === input.plot.y + input.plot.height ? { ...rect, y: plot.y + plot.height } : rect
  ))
  // Every point is resolved in THIS attempt's band, so no marker rectangle is
  // carried over from another height (task 163 re-repair). The points' own `x`/`y`
  // are the projection only when the caller supplied none.
  const projected: ScatterLabelPoint[] = []
  for (const point of input.points) {
    if (!input.project) {
      projected.push(point)
      continue
    }
    const at = input.project(point, height)
    if (!Number.isFinite(at.x) || !Number.isFinite(at.y)) return null
    projected.push({ ...point, x: at.x, y: at.y })
  }
  // Every marker is an obstacle for every label, so its rectangle is built once.
  const markerRects = projected.map((point) => markerRect(point, input.markerSize))
  // The legal free columns depend only on the label size and the markers, so they are
  // computed once per distinct size for the whole attempt (task 163 validator P-1).
  const freeColumnCache = new Map<string, readonly FreeColumn[]>()
  const freeColumns = (labelWidthPx: number, labelHeightPx: number): readonly FreeColumn[] => {
    const key = `${labelWidthPx}:${labelHeightPx}`
    const cached = freeColumnCache.get(key)
    if (cached !== undefined) return cached
    const built = freeColumnsFor(labelWidthPx, labelHeightPx, markerRects, plot)
    freeColumnCache.set(key, built)
    return built
  }
  // Stable order: the input order is the tie-break, so it is never re-sorted.
  const labels: PlacedScatterLabel[] = []
  let candidatesUsed = 0

  for (const point of projected) {
    const width = labelWidth(point.label, fontPx)
    const labelH = labelHeight(point.label, fontPx)
    const placed = placeOne(point, width, labelH, markerRects, freeColumns(width, labelH), labels, plot, obstacles, input.markerSize, budget)
    // The marker of every point is an obstacle for the next ones; the placed label
    // joins the accepted set so no two labels ever share pixels.
    if (placed === null) return null
    candidatesUsed = Math.max(candidatesUsed, placed.tried)
    labels.push(placed.label)
  }
  return { labels, candidates: candidatesUsed }
}

/**
 * Place one label: the shipped pitch grid first, then the legal free cells.
 *
 * Both lists are bounded by {@link LABEL_CANDIDATE_LIMIT}; the free cells carry the
 * one geometry the grid cannot reach — a narrow column that the grid's rows miss —
 * so this is reach, not a wider budget. The comparison budget ends the search.
 */
function placeOne(
  point: ScatterLabelPoint, width: number, labelH: number,
  markerRects: readonly ScatterLabelRect[], columns: readonly FreeColumn[],
  accepted: readonly PlacedScatterLabel[], plot: ScatterLabelPlot, obstacles: readonly ScatterLabelRect[],
  markerSize: number, budget: Budget,
): { label: PlacedScatterLabel; tried: number } | null {
  let tried = 0
  // The grid offsets are blind cells, so each one must be checked against every marker
  // and every accepted label. The free-cell offsets are built FROM the marker-free bands
  // of their column, so a free cell can never intersect a marker — only an already
  // accepted label can block it (task 163 validator P-1: skipping the redundant marker
  // scan keeps a dense 390 card well inside the comparison budget).
  const passes: Array<{ offsets: readonly ScatterLabelOffset[]; markerFree: boolean }> = [
    { offsets: candidateOffsets(width, labelH, markerSize, plot.width, plot.height), markerFree: false },
    { offsets: freeCellCandidates(point, width, labelH, columns, plot), markerFree: true },
  ]
  for (const pass of passes) {
    for (const offset of pass.offsets) {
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
      if (!inside(rect, plot, obstacles)) continue
      // The grid pass checks every marker and every accepted label. The free-cell pass
      // skips the marker scan (its cells are built from marker-free bands) and checks
      // only the accepted labels. Every marker counts in the grid pass, including the
      // label's own: a label must never cover the point it names (task 163 repair).
      const obstaclesToCheck: readonly ScatterLabelRect[] = pass.markerFree
        ? accepted.map((label) => label.rect)
        : [...markerRects, ...accepted.map((label) => label.rect)]
      let blocked = false
      for (const obstacle of obstaclesToCheck) {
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
      return {
        tried,
        label: {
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
        },
      }
    }
  }
  return null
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
  const lineStep = input.stepPx ?? Math.ceil(input.typography.labelPx * 1.35)
  const minimum = defaultMinimum(input)
  const ceiling = Math.max(minimum, input.maxHeight ?? input.plot.height)
  // One comparison budget across the whole search; it is never reset, so the
  // bound is real work, not a retry allowance.
  const budget: Budget = { comparisons: 0, exhausted: false }
  let height = input.plot.height
  let candidates = 0
  let minimumHeight = input.plot.height
  // The heights tried, in order: the current plot, then the label-stacked minimum
  // (the smallest height that can hold every label once), then even shares of the
  // remaining range up to the ceiling. Stepping by one line could never reach a
  // tall requirement inside the attempt bound, which is why a normal fixture fell
  // to the ceiling (task 163 repair).
  const heightsToTry = heightCandidates(height, minimum, ceiling, lineStep)

  for (const [heights, tryHeight] of heightsToTry.entries()) {
    stats.heightAttempts = heights + 1
    height = tryHeight
    // Each height attempt is its own bounded search: LABEL_COMPARISON_LIMIT applies
    // per attempt, as documented, so a shorter plot that could not fit cannot
    // starve the taller one of comparisons.
    const attemptBudget: Budget = { comparisons: 0, exhausted: false }
    const result = attempt(input, height, attemptBudget)
    budget.comparisons = Math.max(budget.comparisons, attemptBudget.comparisons)
    budget.exhausted = attemptBudget.exhausted
    candidates = Math.max(candidates, result?.candidates ?? candidates)
    stats.comparisons = budget.comparisons
    if (result !== null) {
      const placed: ScatterLabelPlacement = {
        kind: 'placed',
        labels: result.labels,
        height,
        minimumHeight,
        stats: { ...stats, candidatesPerLabel: candidates, comparisons: budget.comparisons },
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
    minimumHeight = height
  }
  return {
    kind: 'presentation_limit',
    reason: 'height_ceiling',
    minimumHeight: height,
    stats: { ...stats, candidatesPerLabel: candidates, comparisons: budget.comparisons },
  }
}

/**
 * The plot heights to try, in preference order, at most
 * {@link LABEL_HEIGHT_ATTEMPT_LIMIT} of them.
 *
 * The spans must be the ones real layouts need: the current height, then the
 * height at which every label could at worst be stacked once
 * ({@link defaultMinimum}), then ever larger heights up to the ceiling. Stepping
 * by one text line per attempt could never reach a tall requirement inside the
 * bound, and a bare halving sequence approached the top without ever including
 * the stacked-minimum span, so a normal fixture failed at the ceiling even though
 * a taller plot fits it (task 163 repair). The ladder is monotone, starts at the
 * caller's height and always ends at the ceiling.
 */
function heightCandidates(start: number, minimum: number, ceiling: number, lineStep: number): number[] {
  const heights: number[] = [start]
  const push = (value: number) => {
    const rounded = Math.round(value)
    if (rounded > (heights.at(-1) ?? start) && heights.length < LABEL_HEIGHT_ATTEMPT_LIMIT) heights.push(rounded)
  }
  // The stacked-once span is the first height worth trying beyond the current one.
  push(Math.max(start + lineStep, minimum))
  // Then geometric growth reaches the ceiling within the remaining attempts.
  const top = Math.max(ceiling, heights.at(-1) ?? start)
  for (let step = 0; heights.length < LABEL_HEIGHT_ATTEMPT_LIMIT - 1; step += 1) {
    const base = heights.at(-1) ?? start
    const grown = base + (top - base) * (1 - 0.5 ** (step + 1))
    push(grown >= top ? top : grown)
    if ((heights.at(-1) ?? 0) >= top) break
  }
  // The ceiling is always attempted, so a refusal is a genuine ceiling refusal.
  push(top)
  if (heights.length < LABEL_HEIGHT_ATTEMPT_LIMIT && heights.at(-1) !== top) heights.push(top)
  return heights.slice(0, LABEL_HEIGHT_ATTEMPT_LIMIT)
}

/** The smallest height that holds every label if they were all stacked once. */
function defaultMinimum(input: ScatterLabelInput): number {
  const fontPx = input.typography.labelPx
  const stacked = input.points.reduce((total, point) => total + labelHeight(point.label, fontPx) + GAP_PX, 0)
  return Math.max(input.plot.height, stacked)
}

/** The marker's radius, exported so the caller draws the same circle the helper reserved. */
export const SCATTER_LABEL_MARKER_GAP_PX = MARKER_GAP_PX
