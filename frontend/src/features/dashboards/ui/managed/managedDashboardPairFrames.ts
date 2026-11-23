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
import {
  resolvePairFrame,
  wrapPairLabel,
  type PairFrame,
  type PairFrameChart,
} from '../charts/managedChartPairFrame'
import { MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography } from '../charts/managedChartFigureType'
import { topLegendMargin } from '../charts/managedChartV2Figure'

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
  }
  /** The chart definition, when the caller has it (kind/orientation/segment field). */
  readonly definition?: {
    readonly id: string
    readonly kind?: string
    readonly orientation?: string
    readonly segment_field?: string | null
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

/**
 * The declared series-label wrap the figure's legend uses (task 038's approved 25).
 *
 * The figure wraps every legend entry at this width, so a band reserved from the
 * unwrapped names would be under-reserved. The frame reuses the same wrap through
 * {@link wrapPairLabel}, which is the same algorithm.
 */
const DEFAULT_LABEL_WIDTH = 25

/** The reserved top band a chart's own legend needs, from its real legend entries. */
function ownTopBand(source: PairFrameChartSource, type: ManagedFigureTypography): number {
  // A horizontal stack's legend has one entry per series, named from the segment,
  // so the band is reserved from those names — never the group count (which says
  // nothing about how many legend rows the chart draws). Each name wraps exactly
  // as the figure's legend wraps it, so the reserved band is the drawn one.
  const traces = (source.result.segment_order ?? []).map((segment) => {
    const label = source.definition?.segment_field === 'duration_seconds' ? `${segment} s` : segment
    return { name: wrapPairLabel(label, DEFAULT_LABEL_WIDTH).join('<br>') }
  })
  return topLegendMargin(traces, Math.max(76, 50 + traces.length * 6), type)
}

/**
 * The frame for every chart in every paired horizontal section, keyed by chart
 * id. A chart that is not in a paired horizontal section is absent.
 *
 * `slotWidth` is the REAL measured width of one card in the section, so a narrow
 * card wraps its labels more instead of paying a constant column. Omitted, the
 * frame keeps the declared paired slot default.
 */
export function pairFramesFor(
  layout: Pick<PackageLayoutDefinition, 'sections'>,
  results: ReadonlyMap<string, PairFrameChartSource>,
  type: ManagedFigureTypography = MANAGED_SCREEN_FIGURE_TYPE,
  slotWidth = DEFAULT_PAIR_SLOT_WIDTH_PX,
): ReadonlyMap<string, PairFrame> {
  const frames = new Map<string, PairFrame>()
  for (const section of layout.sections) {
    const horizontal = section.chart_ids
      .map((id) => results.get(id))
      .filter((source): source is PairFrameChartSource => source !== undefined)
      .filter((source) => source.definition?.orientation === 'h')
    if (horizontal.length < 2) continue
    const charts: PairFrameChart[] = horizontal.map((source) => ({
      chartId: source.result.chart_id,
      labels: source.result.groups.map((group) => group.label),
    }))
    const frame = resolvePairFrame({
      charts,
      axisPx: type.axisPx,
      topBands: Object.fromEntries(horizontal.map((source) => [
        source.result.chart_id, ownTopBand(source, type),
      ])),
      rowPitches: Object.fromEntries(horizontal.map((source) => [source.result.chart_id, 24])),
      slotWidth,
    })
    for (const source of horizontal) frames.set(source.result.chart_id, frame)
  }
  return frames
}
