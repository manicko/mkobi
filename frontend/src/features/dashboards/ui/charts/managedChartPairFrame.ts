/**
 * The shared frame for a paired horizontal chart section (task 160 repair).
 *
 * Two horizontal charts rendered side by side (e.g. G05 duration mix and G06
 * segment share) each used to compute their own label gutter, reserved top band
 * and row pitch. A wider group name on one side produced a wider gutter there, so
 * the plots started at different x origins and their group rows drifted.
 *
 * The pair frame is derived once from the REAL tick labels, the selected
 * typography, the real legend content and the REAL measured slot width of the
 * section: the wrap length is chosen so the shared gutter leaves the plot its
 * share of that width, and the resulting gutter, top band and row pitch become the
 * shared values. The frame is pure (no React, Plotly or DOM).
 */

import { groupRowPitch, MAX_LABEL_SHARE_OF_SLOT } from './managedChartV2Figure'
import type { ManagedFigureTypography } from './managedChartFigureType'

/** The average advance of one wrapped character, as a fraction of the axis font size. */
const AVERAGE_CHARACTER_EM = 0.7

/** The breathing room a reserved gutter keeps beyond the widest wrapped line. */
const GUTTER_ROOM_PX = 16

/** The floor every horizontal label gutter keeps, in logical pixels. */
const MIN_GUTTER_PX = 20

/**
 * The share of one slot's real width the group labels may reserve
 * ({@link MAX_LABEL_SHARE_OF_SLOT}).
 *
 * A horizontal stack draws its bars to the right of the label gutter, so a gutter
 * wider than this share leaves only a sliver of bars at a narrow card width. The
 * wrap length therefore shortens until the widest member's gutter fits this share,
 * keeping a usable bar area beside the Av rail instead of spending a constant
 * column of the measured width. The budget has ONE owner (the figure module), so
 * a single exported chart and a pair choose the same wrap for the same width.
 */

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
  /**
   * The typography both figures are compiled with.
   *
   * The shared row pitch follows the real wrapped label heights at this profile
   * (the row-pitch owner is `managedChartV2Figure::groupRowPitch`); `axisPx` is
   * kept for the label-width estimate that shapes the wrap and the gutter.
   */
  readonly typography: ManagedFigureTypography
  /** The top band each chart's own legend needs, in logical pixels. */
  readonly topBands: Readonly<Record<string, number>>
  /** The REAL measured logical width of one paired card slot. */
  readonly slotWidth: number
  /** The Av rail text the section draws, shared with every member (task 160 4d8ce734). */
  readonly railText?: string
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
  /**
   * The Av rail text the section draws, shared with every member (task 160
   * 4d8ce734). The figure reserves its right band from it, so a member without a
   * rail still keeps clear of the one beside it; absent when the section draws none.
   */
  readonly railText?: string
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
 * The widest wrap length whose shared gutter still fits the slot's label share.
 *
 * Starting from the longest full label, the length shortens until the widest
 * member's gutter fits `slotWidth * MAX_LABEL_SHARE_OF_SLOT`, and never below one
 * character, so a narrow card wraps more instead of spending a constant column of
 * its real width. Every source character is kept; only its line breaks change.
 */
function sharedWrapLength(charts: readonly PairFrameChart[], axisPx: number, slotWidth: number): number {
  const widestLabel = Math.max(1, ...charts.flatMap((chart) => chart.labels.map((label) => Array.from(label).length)))
  const budget = Math.max(MIN_GUTTER_PX, Math.floor(slotWidth * MAX_LABEL_SHARE_OF_SLOT))
  const gutterAt = (wrapLength: number) => Math.max(...charts.map((chart) =>
    intrinsicGutter(chart.labels.flatMap((label) => wrapPairLabel(label, wrapLength)), axisPx)))
  let wrapLength = widestLabel
  while (wrapLength > 1 && gutterAt(wrapLength) > budget) wrapLength -= 1
  return wrapLength
}

/**
 * Derive the shared frame for a paired section.
 *
 * Frame math:
 *   1. `wrapLength` = the widest length whose shared gutter leaves the plot its
 *      share of the REAL `slotWidth` (see {@link sharedWrapLength}).
 *   2. `labelGutter` = the shared maximum gutter at that length.
 *   3. `topBand`    = the shared maximum reserved top band (no double counting:
 *      each figure reserves exactly this once). Each member's band was packed at
 *      its OWN paper width by the figure before it arrived here, so this maximum
 *      is over genuinely different numbers (task 160 4d8ce734).
 *   4. `rowPitch`   = the pitch the SHARED wrapped labels need at the selected
 *      typography, from the one row-pitch owner
 *      (`managedChartV2Figure::groupRowPitch`) — so a narrow card whose labels
 *      wrap to several lines deepens the band instead of overlapping rows, and
 *      both members place corresponding rows on the same baseline.
 */
export function resolvePairFrame(input: PairFrameInput): PairFrame {
  const ids = input.charts.map((chart) => chart.chartId)
  const topBand = Math.max(0, ...ids.map((id) => input.topBands[id] ?? 0))
  const rail = input.railText === undefined ? {} : { railText: input.railText }
  if (input.charts.length === 0) {
    return {
      wrapLength: 0, labelGutter: MIN_GUTTER_PX, topBand, rowPitch: groupRowPitch([], input.typography), ...rail,
    }
  }

  const wrapLength = sharedWrapLength(input.charts, input.axisPx, input.slotWidth)
  // One wrapped name per label, its lines joined by `<br>` exactly as the figure
  // renders them, so the shared pitch is the row-pitch owner's answer for the
  // labels both members actually draw.
  const sharedLabels = input.charts.flatMap((chart) =>
    chart.labels.flatMap((label) => wrapPairLabel(label, wrapLength).join('<br>')))
  const labelGutter = Math.max(MIN_GUTTER_PX, ...input.charts.map((chart) =>
    intrinsicGutter(chart.labels.flatMap((label) => wrapPairLabel(label, wrapLength)), input.axisPx)))
  return { wrapLength, labelGutter, topBand, rowPitch: groupRowPitch(sharedLabels, input.typography), ...rail }
}
