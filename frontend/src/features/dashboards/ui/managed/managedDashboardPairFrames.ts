/**
 * Derive the shared frame for every paired horizontal section of a V2 layout
 * (task 160 repair).
 *
 * A section that holds two or more horizontal charts gets one frame: a shared
 * wrap length chosen from the real labels, the widest label gutter, the tallest
 * reserved top band and the largest row pitch. Charts rendered without a pair
 * (a wide single, vertical, scatter) receive no frame and keep their intrinsic
 * geometry.
 */
import type { PackageLayoutDefinition } from '../../../../shared/types/api.types'
import {
  resolvePairFrame,
  type PairFrame,
  type PairFrameChart,
} from '../charts/managedChartPairFrame'
import type { ManagedFigureTypography } from '../charts/managedChartFigureType'

/** One resolved row the view holds: the chart result plus the response it came from. */
export interface PairFrameChartSource {
  /** The chart result (kind/orientation live on its definition, so they are read from the layout). */
  readonly result: {
    readonly chart_id: string
    readonly groups: readonly { readonly label: string; readonly id: string }[]
  }
  /** The chart definition, when the caller has it (kind/orientation/segment field). */
  readonly definition?: {
    readonly id: string
    readonly kind?: string
    readonly orientation?: string
    readonly segment_field?: string | null
  }
}

/** The reserved top band a chart's own legend needs, at the given typography. */
function ownTopBand(groups: number, type: ManagedFigureTypography): number {
  return Math.max(76, 50 + groups * 6) + Math.round(type.axisPx * 1.9)
}

/**
 * The frame for every chart in every paired horizontal section, keyed by chart
 * id. A chart that is not in a paired horizontal section is absent.
 */
export function pairFramesFor(
  layout: Pick<PackageLayoutDefinition, 'sections'>,
  results: ReadonlyMap<string, PairFrameChartSource>,
  type: ManagedFigureTypography,
  slotWidth = 620,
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
        source.result.chart_id, ownTopBand(source.result.groups.length, type),
      ])),
      rowPitches: Object.fromEntries(horizontal.map((source) => [source.result.chart_id, 24])),
      slotWidth,
    })
    for (const source of horizontal) frames.set(source.result.chart_id, frame)
  }
  return frames
}
