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
  type PairFrame,
  type PairFrameChart,
} from '../charts/managedChartPairFrame'
import { MANAGED_SCREEN_FIGURE_TYPE, type ManagedFigureTypography } from '../charts/managedChartFigureType'
import { horizontalLegendBand, segmentLegendName } from '../charts/managedChartV2Figure'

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
 * The reserved top band a chart's own legend needs, from its real legend entries.
 *
 * A horizontal stack's legend has one entry per series, named from the segment,
 * so the band is reserved from those names — never the group count (which says
 * nothing about how many legend rows the chart draws). The names and the band are
 * both produced by the figure's own owners ({@link segmentLegendName},
 * {@link horizontalLegendBand}), so the pair reserves exactly what the figure
 * draws and no legend arithmetic is duplicated here (task 160 validator P-11).
 *
 * The band is packed at the REAL card slot width — the same width Plotly packs the
 * figure's own legend at — so a narrow card lets entries take their own row while a
 * wide one packs them (task 160 c7097885).
 */
function ownTopBand(source: PairFrameChartSource, type: ManagedFigureTypography, slotWidth: number): number {
  const field = source.definition?.segment_field ?? ''
  const names = (source.result.segment_order ?? []).map((segment) => segmentLegendName(field, segment))
  return horizontalLegendBand(names, type, slotWidth)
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
      typography: type,
      topBands: Object.fromEntries(horizontal.map((source) => [
        source.result.chart_id, ownTopBand(source, type, slotWidth),
      ])),
      slotWidth,
    })
    for (const source of horizontal) frames.set(source.result.chart_id, frame)
  }
  return frames
}
