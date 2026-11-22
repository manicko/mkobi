/**
 * The shared frame for a paired horizontal chart section (task 160 repair).
 *
 * Two horizontal charts rendered side by side (e.g. G05 duration mix and G06
 * segment share) each used to compute their own label gutter, reserved top band
 * and row pitch. A wider group name on one side produced a wider gutter there, so
 * the plots started at different x origins and their group rows drifted.
 *
 * The pair frame is derived once from the REAL tick labels and typography of both
 * charts: the widest wrap becomes the shared wrap length, and the widest resulting
 * gutter, the tallest top band and the largest row pitch become the shared values.
 * The frame is pure (no React, Plotly or DOM).
 */

/** The average advance of one wrapped character, as a fraction of the axis font size. */
const AVERAGE_CHARACTER_EM = 0.7

/** The breathing room a reserved gutter keeps beyond the widest wrapped line. */
const GUTTER_ROOM_PX = 16

/** The floor every horizontal label gutter keeps, in logical pixels. */
const MIN_GUTTER_PX = 20

/** One chart's declared labels and shared typography at a candidate frame. */
export interface PairFrameChart {
  readonly chartId: string
  /** The full, unwrapped group labels this chart plots, in row order. */
  readonly labels: readonly string[]
}

export interface PairFrameInput {
  /** The charts to align; one chart is a legal (degenerate) pair. */
  readonly charts: readonly PairFrameChart[]
  /** The axis font size both figures are compiled with, in logical pixels. */
  readonly axisPx: number
  /** The top band each chart's own legend needs, in logical pixels. */
  readonly topBands: Readonly<Record<string, number>>
  /** The row pitch each chart would otherwise use, in logical pixels. */
  readonly rowPitches: Readonly<Record<string, number>>
  /** The logical width of one paired slot, before redistribution. */
  readonly slotWidth: number
}

/** The shared frame every figure of the pair receives. */
export interface PairFrame {
  /** The shared wrap length, in characters. */
  readonly wrapLength: number
  /** The shared reserved left gutter, in logical pixels. */
  readonly labelGutter: number
  /** The shared reserved top band, in logical pixels. */
  readonly topBand: number
  /** The shared row pitch, in logical pixels. */
  readonly rowPitch: number
  /** Per-chart plot width, so no plot is shrunk by the shared gutter. */
  readonly plotWidths: Readonly<Record<string, number>>
}

/** The estimated logical width of one tick line at the given axis font size. */
export function estimatedTickWidth(line: string, axisPx: number): number {
  const longest = line.split('<br>')
    .reduce((widest, part) => (Array.from(part).length > Array.from(widest).length ? part : widest), '')
  return Math.ceil(Array.from(longest).length * AVERAGE_CHARACTER_EM * axisPx)
}

/**
 * Wrap a label into lines of at most `width` characters without dropping any
 * source character (the same contract the figure uses for its ticks).
 */
export function wrapPairLabel(label: string, width: number): string[] {
  const characters = Array.from(label)
  const lines: string[] = []
  for (let start = 0; start < characters.length;) {
    let end = Math.min(start + width, characters.length)
    if (end < characters.length) {
      // Prefer a space near the end of the line so words are not split mid-way.
      const slice = characters.slice(start, end)
      const lastSpace = slice.lastIndexOf(' ')
      if (lastSpace > 0) end = start + lastSpace
    }
    lines.push(characters.slice(start, end).join('').trim())
    start = end
    while (characters[start] === ' ') start += 1
  }
  return lines.length > 0 ? lines : ['']
}

/** The gutter one chart needs for its own labels at a given wrap length. */
function intrinsicGutter(lines: readonly string[], axisPx: number): number {
  return lines.reduce((widest, line) => Math.max(widest, estimatedTickWidth(line, axisPx) + GUTTER_ROOM_PX), MIN_GUTTER_PX)
}

/**
 * Derive the shared frame for a paired section.
 *
 * Frame math:
 *   1. `wrapLength` = the shortest length that keeps every chart's gutter under
 *      the same target: the charts are wrapped at ONE shared length, chosen so the
 *      widest pair member's gutter is no larger than the narrow member's intrinsic
 *      gutter plus the pair's redistributable width. That keeps both labels legible
 *      and prevents one chart from paying for the other's long names.
 *   2. `labelGutter` = the shared maximum gutter at that length.
 *   3. `topBand`    = the shared maximum top band (no double counting: each figure
 *      reserves exactly this once).
 *   4. `rowPitch`   = the shared maximum row pitch.
 *   5. `plotWidths` = each chart keeps its intrinsic plot width: the chart whose
 *      gutter is narrower receives the gutter difference as extra slot width, so
 *      a wider gutter never shrinks the other plot.
 */
export function resolvePairFrame(input: PairFrameInput): PairFrame {
  const ids = input.charts.map((chart) => chart.chartId)
  const topBand = Math.max(0, ...ids.map((id) => input.topBands[id] ?? 0))
  const rowPitch = Math.max(1, ...ids.map((id) => input.rowPitches[id] ?? 1))
  if (input.charts.length === 0) {
    return { wrapLength: 0, labelGutter: MIN_GUTTER_PX, topBand, rowPitch, plotWidths: {} }
  }

  // The shared wrap length is the one that gives the widest member the same gutter
  // the narrowest member would have had intrinsically, so neither chart dictates
  // the other's plot width.
  const widestLabel = Math.max(1, ...input.charts.flatMap((chart) => chart.labels.map((label) => Array.from(label).length)))
  const narrowestIntrinsic = Math.max(MIN_GUTTER_PX, ...input.charts.map((chart) => {
    const lengths = chart.labels.map((label) => Array.from(label).length)
    const ownWrap = Math.max(1, Math.min(...lengths))
    return intrinsicGutter(chart.labels.flatMap((label) => wrapPairLabel(label, ownWrap)), input.axisPx)
  }))
  // Start from the widest member's longest label, then shorten until its gutter
  // fits the pair's shared target; never below one character.
  let wrapLength = widestLabel
  while (wrapLength > 1) {
    const gutters = input.charts.map((chart) => intrinsicGutter(
      chart.labels.flatMap((label) => wrapPairLabel(label, wrapLength)), input.axisPx,
    ))
    if (Math.max(...gutters) <= narrowestIntrinsic) break
    wrapLength -= 1
  }

  const gutters = new Map(input.charts.map((chart) => [
    chart.chartId,
    intrinsicGutter(chart.labels.flatMap((label) => wrapPairLabel(label, wrapLength)), input.axisPx),
  ] as const))
  const labelGutter = Math.max(MIN_GUTTER_PX, ...gutters.values())
  // Each plot keeps its intrinsic width; the chart with the wider gutter gives the
  // narrower one the difference, so both plot areas stay whole.
  const plotWidths = Object.fromEntries(input.charts.map((chart) => {
    const own = gutters.get(chart.chartId) ?? MIN_GUTTER_PX
    return [chart.chartId, Math.max(1, Math.floor(input.slotWidth + (labelGutter - own)))]
  }))
  return { wrapLength, labelGutter, topBand, rowPitch, plotWidths }
}
