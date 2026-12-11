/**
 * Derive the shared frame for every paired horizontal section of a V2 layout
 * (task 160 repair).
 *
 * A section that holds two or more horizontal charts gets one frame: a shared
 * wrap length chosen from the real labels inside the REAL measured slot width,
 * the widest label gutter, the tallest reserved top band and the largest row
 * pitch. The top band comes from the legend entries each chart actually draws
 * (its wrapped segment names), never from its group count. Charts rendered
 * without a pair (a wide single, vertical, scatter) receive no frame and keep
 * their intrinsic geometry.
 */
import type { PackageLayoutDefinition } from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import {
  resolvePairFrame,
  type PairFrame,
  type PairFrameChart,
} from '../charts/managedChartPairFrame'
import { MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography } from '../charts/managedChartFigureType'
import {
  averageRailBandPx, drawsDurationRail, horizontalLegendBand, sectionRailText, segmentLegendName,
} from '../charts/managedChartV2Figure'

/** One resolved row the view holds: the chart result plus the response it came from. */
export interface PairFrameChartSource {
  /** The chart result (kind/orientation live on its definition, so they are read from the layout). */
  readonly result: {
    readonly chart_id: string
    readonly groups: readonly { readonly label: string; readonly id: string }[]
    /**
     * The legend entries the chart draws, keyed by series (a profile stack draws
     * one entry per segment). Omitted by a caller that has no series yet: the
     * band then falls back to the chart's own minimum.
     */
    readonly segment_order?: readonly string[]
    /**
     * The result's annotations. The section's Av rail text is read from them (the
     * same `duration_average` entries the figures draw), so a member that draws no
     * rail still reserves the one beside it (task 160 4d8ce734).
     */
    readonly annotations?: ChartResult['annotations']
  }
  /** The chart definition, when the caller has it (kind/orientation/segment field). */
  readonly definition?: {
    readonly id: string
    readonly kind?: string
    readonly orientation?: string
    readonly segment_field?: string | null
    /** Whether the member draws the Av rail, which reserves its right band. */
    readonly show_duration_average?: boolean
  }
}

/**
 * The declared width of one paired card slot before a host measurement arrives.
 *
 * A caller that has not measured the card yet (a headless or export consumer)
 * gets the historical two-column card width; a screen forwards its REAL measured
 * slot instead (task 160 recheck).
 */
export const DEFAULT_PAIR_SLOT_WIDTH_PX = 620

/** The figure's own narrow right band for a member that draws no Av rail, in logical pixels. */
const PAIR_NARROW_RIGHT_BAND_PX = 20

/**
 * The reserved top band a chart's own legend needs, from its real legend entries.
 *
 * A horizontal stack's legend has one entry per series, named from the segment,
 * so the band is reserved from those names — never the group count (which says
 * nothing about how many legend rows the chart draws). The names and the band are
 * both produced by the figure's own owners ({@link segmentLegendName},
 * {@link horizontalLegendBand}), so the pair reserves exactly what the figure
 * draws and no legend arithmetic is duplicated here (task 160 validator P-11).
 *
 * The band is packed at the member's OWN paper width — the plot width Plotly
 * actually packs that member's legend across, after the group gutter and the right
 * band — so a narrow plot lets entries take their own row while a wide one packs
 * them (task 160 c7097885, 4d8ce734).
 */
function ownTopBand(source: PairFrameChartSource, type: ManagedFigureTypography, paperWidth: number): number {
  const field = source.definition?.segment_field ?? ''
  const names = (source.result.segment_order ?? []).map((segment) => segmentLegendName(field, segment))
  return horizontalLegendBand(names, type, paperWidth)
}

/**
 * The paper width one member's horizontal legend really occupies (task 160
 * 4d8ce734).
 *
 * The card slot minus the section's shared group gutter and the member's own
 * right band. The right band is the figure's own inset owner
 * ({@link averageRailBandPx}) at the member's rail text — the section's shared
 * text, because the figure reserves its band from the same text — and
 * {@link PAIR_NARROW_RIGHT_BAND_PX} is the figure's own band for a member without
 * a rail. An unmeasured, non-positive slot keeps the whole width, which is the
 * figure's own unknown-width behaviour.
 */
function ownPaperWidth(
  source: PairFrameChartSource, type: ManagedFigureTypography, slotWidth: number, labelGutter: number, railText: string,
): number {
  if (!Number.isFinite(slotWidth) || slotWidth <= 0) return slotWidth
  // The rail band is charged only to a member that really DRAWS the rail - the
  // same predicate the figure and the text handoff use (task 160g). Charging it
  // from the declared flag alone shrank a declared-but-rail-less member to the
  // rail paper and gave its legend 132 px instead of the 86 its unflagged twin
  // packs at.
  const rightBand = drawsDurationRail(source.definition ?? {}, source.result)
    ? averageRailBandPx(slotWidth, labelGutter, railText, type)
    : PAIR_NARROW_RIGHT_BAND_PX
  return Math.max(0, slotWidth - labelGutter - rightBand)
}

/**
 * The rail text a paired member's figure receives (task 160 R4).
 *
 * One condition decides both the reserved paper and the text: does the member
 * DRAW the rail?
 *
 * - the pair reserves `averageRailBandPx(text)` only for a member that draws the
 *   rail and the narrow `20` for every other member (`ownPaperWidth`), using the
 *   figure's own `drawsDurationRail` predicate - the flag PLUS the duration
 *   annotations that make a rail drawable (task 160g);
 * - the figure takes its band from the same predicate on the pair path, so the
 *   reserved and packed papers are the same number;
 * - the text is what sizes that band, so it is handed to a rail-drawing member
 *   only.
 *
 * Handing the text to a declared-but-rail-less member used to make the figure
 * reserve `averageRailBandPx(text)` where the pair resolved `20`; returning
 * nothing to a member that draws the rail would instead size its band from an
 * empty string and clip the text.
 */
export function pairMemberRailText(frame: PairFrame, drawsRail: boolean): string {
  return drawsRail ? frame.railText ?? '' : ''
}

/**
 * The frame for every chart in every paired horizontal section, keyed by chart
 * id. A chart that is not in a paired horizontal section is absent.
 *
 * `slotWidth` is the REAL measured width of one card in the section, so a narrow
 * card wraps its labels more instead of paying a constant column. Omitted, the
 * frame keeps the declared paired slot default.
 *
 * The frame is resolved in three steps, each from one owner: the shared wrap and
 * gutter first (`resolvePairFrame`), then each member's band at ITS OWN paper
 * width from that gutter and the section's shared rail text, and finally the frame
 * again with those member bands — so its unchanged `Math.max` is a maximum over
 * truly different packings (task 160 4d8ce734).
 *
 * The answer is memoised on the layout, the result sources and the measured
 * widths themselves (task 369): geometry is expensive and the returned
 * `PairFrame` objects feed a chart's figure input, so re-deriving them on an
 * unrelated parent render would re-plot every paired chart. The widths are
 * compared as values, because a caller reads them through a closure whose own
 * identity says nothing about the measurements.
 */
export function pairFramesFor(
  layout: Pick<PackageLayoutDefinition, 'sections'>,
  results: ReadonlyMap<string, PairFrameChartSource>,
  type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE,
  widthOf: number | ((chartId: string) => number | undefined) = DEFAULT_PAIR_SLOT_WIDTH_PX,
): ReadonlyMap<string, PairFrame> {
  // One width reader for every section: a caller passes its per-chart measured
  // widths, and a section is then derived from ITS OWN members (task 160g). A bare
  // number keeps the historical fixed-slot callers byte-for-byte.
  const widthFor = typeof widthOf === 'number' ? () => widthOf : widthOf
  const signature = pairWidthSignature(results, widthFor)
  if (cachedPairFrames !== null && cachedPairFrames.layout === layout && cachedPairFrames.results === results &&
      cachedPairFrames.type === type && cachedPairFrames.signature === signature) {
    return cachedPairFrames.frames
  }
  const frames = computePairFrames(layout, results, type, widthFor)
  cachedPairFrames = { layout, results, type, signature, frames }
  return frames
}

/** The last derived frame set, with the exact inputs it was derived from. */
let cachedPairFrames: {
  readonly layout: Pick<PackageLayoutDefinition, 'sections'>
  readonly results: ReadonlyMap<string, PairFrameChartSource>
  readonly type: ManagedFigureTypography
  readonly signature: string
  readonly frames: ReadonlyMap<string, PairFrame>
} | null = null

/** The measured width of every chart a frame set would be derived from. */
function pairWidthSignature(
  results: ReadonlyMap<string, PairFrameChartSource>,
  widthFor: (chartId: string) => number | undefined,
): string {
  const parts: string[] = []
  for (const chartId of results.keys()) {
    const width = widthFor(chartId)
    parts.push(`${chartId}=${typeof width === 'number' && Number.isFinite(width) ? width : ''}`)
  }
  return parts.join('\u0000')
}

/** The last frame each section object resolved to, so an unchanged section keeps its identity. */
const sectionFrames = new WeakMap<object, PairFrame>()

/** Whether two frames describe the same geometry. */
function sameFrameGeometry(left: PairFrame, right: PairFrame): boolean {
  return left.wrapLength === right.wrapLength && left.labelGutter === right.labelGutter &&
    left.topBand === right.topBand && left.rowPitch === right.rowPitch && left.railText === right.railText
}

/**
 * The frame object one section keeps while its geometry is unchanged.
 *
 * A frame feeds each member's figure input, so a fresh object for an unchanged
 * section would re-plot that section's charts whenever a SIBLING section's result
 * changed (task 369). Five number comparisons are cheaper than two plot renders.
 */
function reusedFrame(section: object, frame: PairFrame): PairFrame {
  const previous = sectionFrames.get(section)
  if (previous !== undefined && sameFrameGeometry(previous, frame)) return previous
  sectionFrames.set(section, frame)
  return frame
}

/** Derive the frame set for one layout, one result set and one set of widths. */
function computePairFrames(
  layout: Pick<PackageLayoutDefinition, 'sections'>,
  results: ReadonlyMap<string, PairFrameChartSource>,
  type: ManagedFigureTypography,
  widthFor: (chartId: string) => number | undefined,
): ReadonlyMap<string, PairFrame> {
  const frames = new Map<string, PairFrame>()
  for (const section of layout.sections) {
    const horizontal = section.chart_ids
      .map((id) => results.get(id))
      .filter((source): source is PairFrameChartSource => source !== undefined)
      .filter((source) => source.definition?.orientation === 'h')
    if (horizontal.length < 2) continue
    // The narrowest measured member is the width the shared wrap and gutter must
    // fit; unmeasured members contribute nothing, and a section with no
    // measurement at all keeps the declared default.
    const measured = horizontal
      .map((source) => widthFor(source.result.chart_id))
      .filter((width): width is number => typeof width === 'number' && Number.isFinite(width) && width > 0)
    const slotWidth = measured.length > 0 ? Math.min(...measured) : DEFAULT_PAIR_SLOT_WIDTH_PX
    const charts: PairFrameChart[] = horizontal.map((source) => ({
      chartId: source.result.chart_id,
      labels: source.result.groups.map((group) => group.label),
    }))
    const railText = sectionRailText(horizontal.map((source) => ({ annotations: source.result.annotations ?? [] })), type)
    const rail = railText === '' ? {} : { railText }
    // Step 1: the shared wrap and gutter (the legend bands do not shape them).
    const geometry = resolvePairFrame({
      charts, axisPx: type.axisPx, typography: type, topBands: {}, slotWidth, ...rail,
    })
    // Step 2: each member packs its own legend at its own paper width.
    const topBands = Object.fromEntries(horizontal.map((source) => [
      source.result.chart_id,
      ownTopBand(source, type, ownPaperWidth(source, type, slotWidth, geometry.labelGutter, railText)),
    ]))
    const frame = reusedFrame(section, resolvePairFrame({
      charts, axisPx: type.axisPx, typography: type, topBands, slotWidth, ...rail,
    }))
    for (const source of horizontal) frames.set(source.result.chart_id, frame)
  }
  return frames
}
