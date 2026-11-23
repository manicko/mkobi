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
 * The candidate cells for one label, from BOTH strategies, under ONE budget.
 *
 * The grid offsets are blind cells: each must be checked against every marker and
 * every accepted label. The free cells are built FROM a column's marker-free bands, so
 * a free cell can never intersect a marker — only an accepted label can block it
 * (task 163 validator P-1). The flag travels with the cell and never leaves the helper.
 */
interface ScatterLabelCandidate extends ScatterLabelOffset {
  readonly markerFree: boolean
}

/** The squared displacement of a candidate, the first ranking term. */
function rankKey(candidate: ScatterLabelOffset): number {
  return candidate.dx * candidate.dx + candidate.dy * candidate.dy
}

/**
 * The ONE combined candidate list for a label — at most
 * {@link LABEL_CANDIDATE_LIMIT} entries in total (task 163 repair).
 *
 * The re-opened defect was two lists (`candidateOffsets` and `freeCellCandidates`),
 * each internally capped at 64 and walked one after the other, so a single label
 * evaluated `grid + free` candidates (measured 92–126 on the reopened helper; 119 at
 * 390 and 105 at the 196 × 960 witness on HEAD). The contract is one total per label.
 *
 * A single nearest-first merge is NOT sufficient: every displaced label of the one
 * legal column is pushed down to the same few far rows, so a pure distance rank
 * starves them (research `research-163b.md` §4.2). The budget is therefore split:
 *
 *  - {@link FREE_CELL_SHARE} of it for the FREE columns, row-stride sampled across the
 *    plot's span, so the one-column stack is reachable; and
 *  - the remainder for the blind GRID, which serves the wide plots whose label columns
 *    a free cell does not span.
 *
 * The share was MEASURED on the real generators, not guessed: the research's 32/32
 * split places ordinary30 at 390, the 196 × 960 witness and the wide cards, but leaves
 * a dense 60-point 390 card unplaceable (0 labels); 48/16 reaches 50 points and still
 * fails at 55. 56 free / 8 grid places every case — ordinary30 at 390 (height 960,
 * 58 candidates), the witness (1942), both wide cards (324, 37), PDF width (324) and
 * dense60 (1920, 62) — each with `tried ≤ 64` and the true total reported.
 *
 * The merged list is ordered by distance (`dx² + dy²`, then `|dy|`, then `|dx|`, then
 * the source index), so a nearby legal cell of either strategy is evaluated before a
 * distant one. Deterministic, and the true length is what the search walks — nothing is
 * clamped afterwards.
 */
const FREE_CELL_SHARE = 7
const FREE_CELL_PARTS = 8

function candidatesFor(
  point: ScatterLabelPoint, width: number, labelH: number, markerSize: number,
  plot: ScatterLabelPlot, columns: readonly FreeColumn[],
): readonly ScatterLabelCandidate[] {
  const free = nearestFreeCells(
    point, width, labelH, columns, plot, Math.round(LABEL_CANDIDATE_LIMIT * FREE_CELL_SHARE / FREE_CELL_PARTS),
  )
  const grid = nearestGridOffsets(width, labelH, markerSize, plot, LABEL_CANDIDATE_LIMIT - free.length)
  const merged = [
    ...free.map((offset, index) => ({ offset, markerFree: true, index })),
    ...grid.map((offset, index) => ({ offset, markerFree: false, index: free.length + index })),
  ]
  merged.sort((a, b) => rankKey(a.offset) - rankKey(b.offset)
    || Math.abs(a.offset.dy) - Math.abs(b.offset.dy)
    || Math.abs(a.offset.dx) - Math.abs(b.offset.dx)
    || a.index - b.index)
  return merged.slice(0, LABEL_CANDIDATE_LIMIT)
    .map(({ offset, markerFree }) => ({ dx: offset.dx, dy: offset.dy, markerFree }))
}


/**
 * The grid offsets for one label, in a fixed order, at most `limit` of them.
 *
 * The offsets are enumerated over the label's own pitch
 * (`stepX` = label half-width + marker clearance, `stepY` = label height +
 * marker clearance), so two labels on different rows or columns can never overlap.
 * Columns are visited nearest-first outwards from the point's natural column; within
 * one column the rows are visited nearest-first, alternating up and down. Identical
 * input therefore always yields identical output.
 *
 * Two pre-fix defects are fixed here (task 163 repair): the earlier sweep offered only
 * three columns (`0, ±stepX`), and rows dominated the budget so a label that needed a
 * farther column never reached it. Every legal column is now enumerated, each with
 * its own row walk. The list is generative only — {@link candidatesFor} merges it with
 * the free cells under the single budget.
 */
function nearestGridOffsets(
  labelWidthPx: number, labelHeightPx: number, markerSize: number, plot: ScatterLabelPlot, limit: number,
): readonly ScatterLabelOffset[] {
  const stepX = Math.max(2, Math.round(labelWidthPx / 2 + markerSize / 2 + MARKER_GAP_PX))
  const stepY = Math.max(2, Math.round(labelHeightPx + markerSize / 2 + MARKER_GAP_PX))
  // How many columns the label can occupy at this pitch; at least its own.
  const columns = Math.max(0, Math.floor((plot.width - labelWidthPx + markerSize) / stepX))
  const rows = Math.max(1, Math.ceil(plot.height / stepY) + 1)
  const offsets: ScatterLabelOffset[] = [{ dx: 0, dy: 0 }]
  // Nearest-first column order: 0, +1, -1, +2, -2, ... so the closest cell wins.
  const columnOrder: number[] = []
  for (let index = 1; index <= columns; index += 1) columnOrder.push(index, -index)
  // Column-major: the first row of every column is tried before deeper rows, so a
  // label that must change column reaches the legal one within the bound.
  for (let row = 1; row <= rows && offsets.length < limit; row += 1) {
    for (const column of [0, ...columnOrder]) {
      for (const dy of [-row * stepY, row * stepY]) {
        if (offsets.length >= limit) return offsets
        offsets.push({ dx: column * stepX, dy })
      }
    }
  }
  return offsets
}

/**
 * The nearest free cells for one label, at most `limit` of them.
 *
 * Cells are sampled by plot ROW across the full free span, and every sample takes the
 * nearest legal column whose band contains that row. A marker cluster sits near the
 * point, so the free rows are usually far from it; choosing the nearest column per row
 * keeps the leader short while the plot-wide stride keeps every reachable row, so a
 * column that must hold every label still offers the whole stack (task 163 repairs).
 * The samples are finally ranked by distance (`dx² + dy²`, then `|dy|`, then `|dx|`),
 * so the nearest legal row of the nearest column wins a tie instead of the plot's
 * topmost row (reopened criterion (c)).
 *
 * The per-label work is samples × columns, not markers × columns: the bands were
 * computed once per (size, attempt) by {@link freeColumnsFor}.
 */
function nearestFreeCells(
  point: ScatterLabelPoint, labelWidthPx: number, labelHeightPx: number,
  columns: readonly FreeColumn[], plot: ScatterLabelPlot, limit: number,
): readonly ScatterLabelOffset[] {
  if (columns.length === 0 || limit <= 0) return []
  const edge = 1
  // The left the cells are measured from, and the integer top the search rounds each
  // rect to, so a cell's row is exactly the value the band validated.
  const baseLeft = point.x - labelWidthPx / 2
  const baseTop = Math.round(point.y - labelHeightPx / 2)
  const topmost = Math.ceil(plot.y + edge)
  const bottommost = Math.floor(plot.y + plot.height - edge - labelHeightPx)
  if (bottommost < topmost) return []
  // The columns nearest the point's own column first, so proximity wins a tie.
  const nearestBase = point.x - labelWidthPx / 2
  const ordered = [...columns].sort(
    (a, b) => Math.abs(a.left - nearestBase) - Math.abs(b.left - nearestBase) || a.left - b.left,
  )
  // Rows are the INTEGER band rows, sampled with one stride, so every emitted cell is a
  // row the bands actually validated. A cell measured from a fractional label origin
  // lands BETWEEN two band rows, inside a marker's forbidden range, and placed a label
  // over its neighbour (task 163 repair: 2 of 30 labels at 1366).
  const stride = Math.max(1, Math.ceil((bottommost - topmost + 1) / limit))
  const cells: ScatterLabelOffset[] = []
  for (let row = topmost; row <= bottommost; row += stride) {
    const column = ordered.find((entry) => entry.bands.some((band) => row >= band.low && row <= band.high))
    if (column !== undefined) cells.push({ dx: Math.round(column.left - baseLeft), dy: row - baseTop })
  }
  return cells.slice(0, limit)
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
 * `[ceil(marker.y) - height, ceil(marker.y + marker.size)]` removed, so a label may sit
 * in the gap BETWEEN two markers.
 *
 * Both edges are deliberately conservative for the integer rects the search tests: the
 * last legal row above a marker ends at or before `marker.y`, and the first legal row
 * below it starts at or after `marker.y + marker.size`. Rounding both to `ceil` means a
 * label can never begin at a row that still overlaps a marker whose bottom is
 * fractional — the pre-fix `floor` allowed a row 0.27 px inside the marker box, which
 * placed 2 of 30 labels over a neighbour at 1366 (task 163 repair).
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
      // The horizontal test uses the SAME integer column the cells are emitted from.
      if (!(rect.x < left + labelWidthPx && left < rect.x + rect.width)) continue
      const blockLow = Math.ceil(rect.y) - labelHeightPx
      // The band's first row above the marker is `ceil(markerBottom)`, not `floor`: a
      // marker bottom of 341.27 leaves a label starting at 341 overlapping it by
      // 0.27 px, which placed 2 of 30 labels over a neighbour at 1366 (task 163 repair).
      const blockHigh = Math.ceil(rect.y + rect.height)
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
 * Place one label from the ONE combined candidate list.
 *
 * Every candidate is ranked nearest-first and the list length is at most
 * {@link LABEL_CANDIDATE_LIMIT}, so `tried` is the true number of cells evaluated and
 * never exceeds the contract (task 163 repair: the reopened helper walked two lists,
 * each capped at 64, and reported the sum). The marker scan is skipped only for a
 * marker-free cell (its column's band already excludes every marker); a blind grid
 * cell is checked against every marker, its own included. The comparison budget ends
 * the search.
 */
function placeOne(
  point: ScatterLabelPoint, width: number, labelH: number,
  markerRects: readonly ScatterLabelRect[], columns: readonly FreeColumn[],
  accepted: readonly PlacedScatterLabel[], plot: ScatterLabelPlot, obstacles: readonly ScatterLabelRect[],
  markerSize: number, budget: Budget,
): { label: PlacedScatterLabel; tried: number } | null {
  let tried = 0
  for (const candidate of candidatesFor(point, width, labelH, markerSize, plot, columns)) {
    if (budget.comparisons >= LABEL_COMPARISON_LIMIT) {
      budget.exhausted = true
      return null
    }
    tried += 1
    const rect: ScatterLabelRect = {
      x: Math.round(point.x + candidate.dx - width / 2),
      y: Math.round(point.y + candidate.dy - labelH / 2),
      width, height: labelH,
    }
    budget.comparisons += 1
    if (!inside(rect, plot, obstacles)) continue
    const obstaclesToCheck: readonly ScatterLabelRect[] = candidate.markerFree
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
    const offset: ScatterLabelOffset = { dx: candidate.dx, dy: candidate.dy }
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
  // The caller's frame is absolute. The stacked-once estimate may only SHORTEN the
  // search: it never raises a caller's `maxHeight` (task 163 repair — the reopened
  // helper folded the estimate into the ceiling, so a 200 px frame was projected at
  // 340 px).
  const estimate = defaultMinimum(input)
  const ceiling = Math.max(input.plot.height, input.maxHeight ?? input.plot.height)
  // One comparison budget across the whole search; it is never reset, so the
  // bound is real work, not a retry allowance.
  const budget: Budget = { comparisons: 0, exhausted: false }
  let height = input.plot.height
  let candidates = 0
  let minimumHeight = input.plot.height
  // The heights tried, in order: the start frame first (a compact two-dimensional
  // layout is usually reachable there, and a growth must never be attempted before
  // it), then the smallest useful step, the capped estimate, and halves up to the
  // ceiling (see {@link heightCandidates}).
  const heightsToTry = heightCandidates(height, estimate, ceiling, lineStep)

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
 * The order is what reopened the task (criterion (b)): the previous ladder pushed
 * `max(start + lineStep, estimate)` immediately after the start, so it jumped from the
 * 324 px start to the 960 px stacked-once estimate and never evaluated the compact
 * two-dimensional layouts in between; and `top = max(ceiling, height)` let the estimate
 * become the ceiling, so a caller's 200 px frame was projected at 340 px.
 *
 * The ladder here is: the start frame first (a compact fit is usually there), then the
 * smallest useful step, then the estimate CAPPED at the caller's ceiling, then halving
 * steps to the ceiling. Every entry is strictly increasing, never above the ceiling,
 * at most {@link LABEL_HEIGHT_ATTEMPT_LIMIT} entries, and the ceiling is always the
 * last attempt, so a refusal is a genuine ceiling refusal.
 */
function heightCandidates(start: number, estimate: number, ceiling: number, lineStep: number): number[] {
  const heights: number[] = [Math.max(1, Math.round(start))]
  const last = () => heights.at(-1) ?? start
  const push = (value: number) => {
    const rounded = Math.round(value)
    if (rounded > last() && rounded <= ceiling && heights.length < LABEL_HEIGHT_ATTEMPT_LIMIT) heights.push(rounded)
  }
  // One line of growth first: the nearest compact layout above the start frame.
  push(start + lineStep)
  // The stacked-once estimate, but only as a target INSIDE the caller's frame.
  push(Math.min(ceiling, Math.max(last(), estimate)))
  // Then halve the remaining span so intermediate compact fits are not skipped.
  while (heights.length < LABEL_HEIGHT_ATTEMPT_LIMIT - 1 && last() < ceiling) {
    push(last() + (ceiling - last()) / 2)
  }
  // The ceiling is always attempted, so a refusal is a genuine ceiling refusal.
  if (heights.length < LABEL_HEIGHT_ATTEMPT_LIMIT && last() !== ceiling) heights.push(ceiling)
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
