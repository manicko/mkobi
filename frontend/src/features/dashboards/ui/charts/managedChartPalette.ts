import type { PatternShape } from 'plotly.js'
import type { DashboardQueryDimensionMode } from '../../../../shared/types/enums'
import type { GroupIdentity } from '../../../../shared/types/managedDashboard.types'
import type { ManagedFigureViewport } from './managedChartFigureType'
import semanticSlots from './theissV2PaletteSlots.json'

export const CHART_PALETTE_IDS = ['A', 'B', 'C', 'D', 'E'] as const
export type ChartPaletteId = (typeof CHART_PALETTE_IDS)[number]
export const DEFAULT_CHART_PALETTE: ChartPaletteId = 'D'
export const CHART_PALETTE_STORAGE_KEY = 'mkobi.dashboard.chart_palette.v2'

export interface ManagedV2FigureInput {
  paletteId: ChartPaletteId
  dimensionMode: DashboardQueryDimensionMode
  /**
   * The selected measure's display label (e.g. `TRPs`), when the caller knows it.
   *
   * It names the measure the figure draws, so G11 can caption the plotted unit
   * truthfully. Optional: a legacy caller without it keeps a valid figure.
   */
  measureLabel?: string | null
  /**
   * The actual logical (CSS-pixel) viewport the host renders into, when known.
   *
   * Supplied by the screen's ResizeObserver adapter and by the export seam
   * before its scale factor, so the figure can reason about real label geometry.
   * It is a rendering input only: it is not part of the analytical scope, the
   * query key or any export snapshot, and omitting it keeps a legacy caller's
   * figure unchanged.
   */
  /**
   * The product caption copy for the figure (task 161 V2). The presentation
   * resource owns these strings; the figure falls back to its own constants when
   * a caller supplies none, so a legacy or headless caller stays valid.
   */
  captions?: {
    /** The bottom X caption, e.g. the count-of-weeks label. */
    readonly x: string
    /** The left Y caption's unit before the selected measure. */
    readonly unit: string
    /** The separator between the unit and the selected measure. */
    readonly separator: string
  }
  /**
   * The geometry shared by a paired horizontal chart frame (task 160 repair).
   *
   * Two charts rendered side by side in one section share these values so their
   * group rows align: one label gutter, one reserved top band and one row pitch.
   * Absent means the figure keeps its own intrinsic geometry.
   */
  pairFrame?: {
    /** The shared wrap length, in characters. */
    readonly wrapLength: number
    readonly labelGutter: number
    readonly topBand: number
    readonly rowPitch: number
    /**
     * The insets the figure's horizontal legend packs inside (task 160 4d8ce734).
     *
     * A paper-anchored legend above the plot occupies the PLOT width, not the card:
     * its entries cannot run under the shared group gutter on the left or under
     * the right/Av band. The frame fixes the gutter for the whole section and
     * carries its shared Av rail text, so every member packs its own legend in its
     * own real paper width and the pair's top band is the max of those packings.
     * Absent for a caller without a frame (the standalone/export path), which keeps
     * packing across the whole measured width.
     */
    readonly legendInset?: {
      readonly labelGutter: number
      readonly railText: string
    }
  }
  viewport?: ManagedFigureViewport
}

interface ChartPalette {
  name: string
  brand: readonly string[]
  others: string
  years: readonly string[]
  channels: readonly string[]
}

export const CHART_PALETTES: Readonly<Record<ChartPaletteId, ChartPalette>> = {
  A: {
    name: 'Calm Blue',
    brand: ['#4B89BF', '#8A6EBA', '#269B98', '#657E9E', '#C99E64', '#A56C91', '#B5796A', '#7D9EAE', '#AC8871', '#8C9C7D'],
    others: '#B5BDC6', years: ['#83B2D5', '#426C9A', '#D98B59'],
    channels: ['#4B89BF', '#8790BC', '#DA9369', '#7D6C98', '#74AD9E', '#BE9E64', '#B7819E', '#7D9EAE', '#AC8871', '#8C9C7D', '#B997BB', '#8D9AA6', '#B37B8A', '#6F9C8E', '#B59A55', '#9D84A0', '#7C9187'],
  },
  B: {
    name: 'Editorial',
    brand: ['#275B85', '#C47A4E', '#6B608B', '#2B8986', '#AD904C', '#8C6676', '#64859F', '#A68A76', '#8B9B81', '#B098A6'],
    others: '#B2B8BF', years: ['#91A8BA', '#537797', '#BF8056'],
    channels: ['#275B85', '#7690A1', '#C47A4E', '#6B608B', '#2B8986', '#AD904C', '#8C6676', '#64859F', '#A68A76', '#8B9B81', '#B098A6', '#B2B8BF', '#A98182', '#8E9A71', '#A78994', '#7C948A', '#BA9C71'],
  },
  C: {
    name: 'Soft Spectrum',
    brand: ['#387FC0', '#D27661', '#8D67B6', '#3C9C97', '#BAA044', '#A965A3', '#697DA7', '#86A387', '#C9907A', '#497B7A'],
    others: '#B8C0C9', years: ['#8BB8DF', '#536EAE', '#E49D5B'],
    channels: ['#387FC0', '#697DA7', '#D27661', '#8D67B6', '#3C9C97', '#BAA044', '#A965A3', '#8CA7B6', '#C9907A', '#86A387', '#AB8DB7', '#B8C0C9', '#A77C82', '#7E9B70', '#B8879C', '#789B9A', '#C39A56'],
  },
  D: {
    name: 'Spectrum Clear',
    brand: ['#236CB7', '#D66561', '#7059B7', '#14988D', '#C49A28', '#B34C96', '#6B864B', '#D17E39', '#4A7897', '#996D9F'],
    others: '#B4BFC9', years: ['#78AFD9', '#4A69AE', '#D98753'],
    channels: ['#236CB7', '#7059B7', '#D66561', '#14988D', '#C49A28', '#B34C96', '#6B864B', '#D17E39', '#4A7897', '#AD7968', '#8E80B6', '#B4BFC9', '#B26B69', '#709D77', '#B4924B', '#8C80B3', '#659AA8'],
  },
  E: {
    name: 'Spectrum Deep',
    brand: ['#1C5E9A', '#B65954', '#695397', '#137C78', '#AE892A', '#A34D83', '#778B49', '#B37445', '#477B96', '#8071A5'],
    others: '#B9C0C8', years: ['#89AECC', '#48658D', '#BD8665'],
    channels: ['#1C5E9A', '#695397', '#B65954', '#137C78', '#AE892A', '#A34D83', '#778B49', '#B37445', '#477B96', '#92746E', '#8C78AC', '#B9C0C8', '#AB6C70', '#739081', '#A8985B', '#8B7EA0', '#5796A0'],
  },
}

export function resolveManagedChartPalette(value: unknown): ChartPaletteId {
  return CHART_PALETTE_IDS.find((id) => id === value) ?? DEFAULT_CHART_PALETTE
}

export function readManagedChartPalette(storage?: Pick<Storage, 'getItem'>): ChartPaletteId {
  try {
    return resolveManagedChartPalette((storage ?? globalThis.localStorage)?.getItem(CHART_PALETTE_STORAGE_KEY))
  } catch {
    return DEFAULT_CHART_PALETTE
  }
}

export function saveManagedChartPalette(value: unknown, storage?: Pick<Storage, 'setItem'>): ChartPaletteId {
  const paletteId = resolveManagedChartPalette(value)
  try {
    (storage ?? globalThis.localStorage)?.setItem(CHART_PALETTE_STORAGE_KEY, paletteId)
  } catch {
    // The current view can still use the preference when storage is unavailable.
  }
  return paletteId
}

const patterns: readonly PatternShape[] = ['', '/', '.', '\\', 'x', '-']
const symbols = ['circle', 'diamond', 'square', 'triangle-up', 'triangle-down', 'hexagon'] as const

function stableHash(value: string): number {
  let hash = 2166136261
  for (let index = 0; index < value.length; index += 1) {
    hash = Math.imul(hash ^ value.charCodeAt(index), 16777619)
  }
  return hash >>> 0
}

export interface SeriesStyle {
  color: string
  pattern: PatternShape
  symbol: string
}

function seriesStyle(colors: readonly string[], slot: number, variant: number): SeriesStyle {
  return {
    color: colors[slot % colors.length],
    pattern: patterns[variant % patterns.length],
    symbol: symbols[variant % symbols.length],
  }
}

export function entitySeriesStyle(input: ManagedV2FigureInput, group: GroupIdentity): SeriesStyle {
  const palette = CHART_PALETTES[resolveManagedChartPalette(input.paletteId)]
  if (group.kind === 'others') return { color: palette.others, pattern: '', symbol: 'circle' }
  const hash = stableHash(`${input.dimensionMode}:${group.kind}:${group.id}`)
  return seriesStyle(palette.brand, hash, Math.floor(hash / palette.brand.length))
}

export function yearSeriesStyle(paletteId: ChartPaletteId, year: number): SeriesStyle {
  const palette = CHART_PALETTES[resolveManagedChartPalette(paletteId)]
  return seriesStyle(palette.years, year, Math.floor(year / palette.years.length))
}

const sourceSlots: Readonly<Partial<Record<string, readonly string[]>>> = semanticSlots

function segmentColors(palette: ChartPalette, field: string): readonly string[] {
  switch (field) {
    case 'channel': return palette.channels
    case 'duration_seconds': return [palette.years[1], palette.years[2], palette.brand[1], palette.brand[4], palette.brand[3], palette.brand[6]]
    case 'ad_type': return [palette.years[0], palette.years[2], palette.brand[1], palette.brand[5], palette.brand[2], palette.others]
    case 'distribution': return [palette.years[0], palette.years[1]]
    case 'prime_status': return [...palette.years, palette.others]
    case 'position': return [palette.brand[0], palette.years[1], palette.years[2], palette.brand[2], palette.brand[5], palette.others]
    default: return palette.brand
  }
}

export function segmentSeriesStyle(paletteId: ChartPaletteId, field: string, segment: string): SeriesStyle {
  const palette = CHART_PALETTES[resolveManagedChartPalette(paletteId)]
  const colors = segmentColors(palette, field)
  const key = field === 'duration_seconds' ? String(Number(segment)) : segment
  const known = Object.hasOwn(sourceSlots, field) ? sourceSlots[field]?.indexOf(key) ?? -1 : -1
  if (known >= 0) return seriesStyle(colors, known, 0)
  const hash = stableHash(`${field}:${segment}`)
  return seriesStyle(colors, hash, 1 + Math.floor(hash / colors.length))
}
