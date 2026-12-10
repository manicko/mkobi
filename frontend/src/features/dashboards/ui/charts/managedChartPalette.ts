import type { PatternShape } from 'plotly.js'
import type { DashboardQueryDimensionMode } from '../../../../shared/types/enums'
import type { GroupIdentity } from '../../../../shared/types/managedDashboard.types'
import type { ManagedFigureViewport } from './managedChartFigureType'
import semanticSlots from './theissV2PaletteSlots.json'

export const CHART_PALETTE_IDS = ['A', 'B', 'C', 'D', 'E'] as const
export type ChartPaletteId = (typeof CHART_PALETTE_IDS)[number]
export const DEFAULT_CHART_PALETTE: ChartPaletteId = 'D'
export const CHART_PALETTE_STORAGE_KEY = 'mkobi.dashboard.chart_palette.v2'

/**
 * A visible window on a category axis, in fractional category ordinals.
 *
 * The coordinates are the pinned range's own (`-0.5 … N - 0.5`), which is what
 * Plotly reports for a category axis, so `from`/`to` are never category names and
 * never dates. A window may reach past the drawn data; the figure clamps it.
 */
export interface ManagedVisibleWindow {
  readonly from: number
  readonly to: number
}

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
  /**
   * The visible category window the host is drawing, when it has zoomed the axis.
   *
   * It is a rendering input only, exactly like `viewport`: not part of the
   * analytical scope, not a query key and not part of any export snapshot, and
   * omitting it keeps the full-range figure unchanged. The export seam builds its
   * own input without it, so a PNG/PDF keeps the full-range subset by construction.
   * Only the ISO-week category axis consumes it; the figure clamps it to its own
   * category count, so a caller never needs to know how many weeks are drawn.
   */
  visibleWindow?: ManagedVisibleWindow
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

/**
 * The categories each rendered entity is present in, keyed by group id.
 *
 * A caller derives it from the chart's own rows (never from the declared
 * category list, which may contain empty periods), so two entities are treated
 * as physically touching only where both actually draw a segment.
 */
export type EntityPresence = ReadonlyMap<string, ReadonlySet<string>>

/** The golden-angle hue step the overflow fallback walks to stay distinct. */
const OVERFLOW_HUE_STEP = 137.508

/**
 * A deterministic solid fill for an entity whose ten catalogue slots are all
 * held by earlier touching neighbours (register row `P14`).
 *
 * The hue starts from the identity's own stable hash and steps by the golden
 * angle until it clears every colour already drawn next to it, so it is a pure
 * function of the identity and that period's neighbours. It is a CSS `hsl(...)`
 * value, i.e. never one of the catalogue hexes or `palette.others`.
 */
function overflowSeriesStyle(key: string, blocked: ReadonlySet<string>): SeriesStyle {
  let hue = (stableHash(key) % 3600) / 10
  for (let attempt = 0; attempt < 360; attempt += 1) {
    const color = `hsl(${hue.toFixed(3)} 65% 50%)`
    if (!blocked.has(color)) return { color, pattern: '', symbol: 'circle' }
    hue = (hue + OVERFLOW_HUE_STEP) % 360
  }
  // A finite neighbour set cannot hold all 360 hues, so this is unreachable.
  return { color: `hsl(${hue.toFixed(3)} 65% 50%)`, pattern: '', symbol: 'circle' }
}

/**
 * The first unblocked catalogue colour walked from `preferredSlot`, or `null`.
 *
 * This is the shared core of both walks: an entity keeps its hash slot unless an
 * earlier touching neighbour holds it, and an unlisted segment takes the next
 * catalogue slot while one is free. The caller owns what happens on exhaustion.
 */
function resolveCatalogueStyle(
  colors: readonly string[],
  preferredSlot: number,
  variant: number,
  blocked: ReadonlySet<string>,
): SeriesStyle | null {
  for (let offset = 0; offset < colors.length; offset += 1) {
    const slot = (preferredSlot + offset) % colors.length
    if (!blocked.has(colors[slot])) return seriesStyle(colors, slot, variant)
  }
  return null
}

/** The colour an entity draws: its hash slot unless an earlier touching neighbour holds it. */
function resolvedEntitySeriesStyle(
  input: ManagedV2FigureInput,
  palette: ChartPalette,
  group: GroupIdentity,
  predecessors: ReadonlySet<string>,
  assigned: ReadonlyMap<string, SeriesStyle>,
): SeriesStyle {
  const key = `${input.dimensionMode}:${group.kind}:${group.id}`
  const hash = stableHash(key)
  const variant = Math.floor(hash / palette.brand.length)
  const blocked = new Set<string>()
  for (const id of predecessors) {
    const style = assigned.get(id)
    if (style) blocked.add(style.color)
  }
  const catalogue = resolveCatalogueStyle(palette.brand, hash % palette.brand.length, variant, blocked)
  return catalogue ?? overflowSeriesStyle(key, blocked)
}

/**
 * Assign every rendered entity a solid colour that differs from each entity it
 * physically touches, in server order (register row `P14`).
 *
 * Walking the list and letting an entity keep its hash slot unless an EARLIER
 * entity that touches it in some period already holds that colour is
 * prefix-stable: the same result truncated to its first N groups keeps the
 * screen's fills for those N, so the bounded PDF population matches the screen.
 * `palette.others` stays reserved for `kind: 'others'`; a literal brand named
 * `OTHERS` remains a normal brand and blocks/duplicates like any other. When all
 * ten catalogue slots are held by earlier touching neighbours the entity takes a
 * deterministic derived solid, never a pattern, opacity, reorder or new marker
 * key. The result is a pure function of the input palette, dimension mode, the
 * ordered groups and their presence; it reads no viewport, typography, clock,
 * storage or locale, and it neither reorders groups nor changes any value.
 *
 * Colours are stable WITHIN one result set, not across filter or rank changes:
 * removing an entity can free a slot for a later one, which is the trade-off
 * `P14` records against the old identity-only hash.
 */
export function assignEntitySeriesStyles(
  input: ManagedV2FigureInput,
  groups: readonly GroupIdentity[],
  presence: EntityPresence,
): Map<string, SeriesStyle> {
  const palette = CHART_PALETTES[resolveManagedChartPalette(input.paletteId)]
  const assigned = new Map<string, SeriesStyle>()
  // The most recent entity seen in each category is the predecessor of the next
  // one, so a stack is a path: an entity has at most one earlier neighbour per
  // period, and only those can block it.
  const lastPresentByCategory = new Map<string, string>()
  for (const group of groups) {
    const categories = presence.get(group.id)
    const predecessors = new Set<string>()
    if (categories) {
      for (const category of categories) {
        const previous = lastPresentByCategory.get(category)
        if (previous !== undefined) predecessors.add(previous)
      }
    }
    const style = group.kind === 'others'
      ? { color: palette.others, pattern: '' as PatternShape, symbol: 'circle' }
      : resolvedEntitySeriesStyle(input, palette, group, predecessors, assigned)
    assigned.set(group.id, style)
    if (categories) for (const category of categories) lastPresentByCategory.set(category, group.id)
  }
  return assigned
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

/**
 * Resolves ONE label's catalogue colour, without any chart-wide context.
 *
 * It cannot see the other rendered segments, so two labels that hash onto the
 * same catalogue slot still share a fill. Anything that shades a whole chart must
 * go through {@link assignSegmentSeriesStyles}, which owns the chart-wide
 * distinctness; this helper stays as the single-label oracle and the pin source.
 */
export function segmentSeriesStyle(paletteId: ChartPaletteId, field: string, segment: string): SeriesStyle {
  const palette = CHART_PALETTES[resolveManagedChartPalette(paletteId)]
  const colors = segmentColors(palette, field)
  const key = field === 'duration_seconds' ? String(Number(segment)) : segment
  const known = Object.hasOwn(sourceSlots, field) ? sourceSlots[field]?.indexOf(key) ?? -1 : -1
  if (known >= 0) return seriesStyle(colors, known, 0)
  const hash = stableHash(`${field}:${segment}`)
  return seriesStyle(colors, hash, 1 + Math.floor(hash / colors.length))
}

/** A CIE L*a*b* (D65) triple this module derives colours in. */
type LabColor = readonly [number, number, number]

/** An sRGB channel in the 0-255 range as a linear-light value. */
function linearChannel(channel: number): number {
  const value = channel / 255
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
}

/** An `hsl(H S% L%)` colour as sRGB channels in the 0-255 range. */
function hslToRgb(hue: number, saturation: number, lightness: number): readonly [number, number, number] {
  const chroma = (1 - Math.abs(2 * lightness - 1)) * saturation
  const sector = hue / 60
  const second = chroma * (1 - Math.abs((sector % 2) - 1))
  let rgb: [number, number, number]
  if (sector < 1) rgb = [chroma, second, 0]
  else if (sector < 2) rgb = [second, chroma, 0]
  else if (sector < 3) rgb = [0, chroma, second]
  else if (sector < 4) rgb = [0, second, chroma]
  else if (sector < 5) rgb = [second, 0, chroma]
  else rgb = [chroma, 0, second]
  const base = lightness - chroma / 2
  return [(rgb[0] + base) * 255, (rgb[1] + base) * 255, (rgb[2] + base) * 255]
}

/** The sRGB channels of the two CSS colours this module emits: hex and `hsl()`. */
function cssToRgb(color: string): readonly [number, number, number] {
  const trimmed = color.trim()
  const hex = /^#([0-9a-f]{6})$/i.exec(trimmed)
  if (hex) {
    const value = hex[1]
    return [0, 2, 4].map((offset) => Number.parseInt(value.slice(offset, offset + 2), 16)) as [number, number, number]
  }
  const hsl = /^hsl\(\s*([\d.]+)\s+([\d.]+)%\s+([\d.]+)%\s*\)$/i.exec(trimmed)
  if (hsl) return hslToRgb(Number(hsl[1]), Number(hsl[2]) / 100, Number(hsl[3]) / 100)
  throw new Error(`Unsupported colour: ${color}`)
}

/** CIE L*a*b* (D65) coordinates of a CSS hex or `hsl()` colour. */
function labCoordinates(color: string): LabColor {
  const [red, green, blue] = cssToRgb(color).map(linearChannel)
  const x = 0.4124564 * red + 0.3575761 * green + 0.1804375 * blue
  const y = 0.2126729 * red + 0.7151522 * green + 0.0721750 * blue
  const z = 0.0193339 * red + 0.1191920 * green + 0.9503041 * blue
  const pivot = (6 / 29) ** 3
  const f = (value: number): number => value > pivot ? Math.cbrt(value) : value / (3 * (6 / 29) ** 2) + 4 / 29
  const fx = f(x / 0.95047)
  const fy = f(y)
  const fz = f(z / 1.08883)
  return [116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)]
}

/** The CIE76 distance between two Lab colours. */
function perceptualDistance76(first: LabColor, second: LabColor): number {
  return Math.hypot(first[0] - second[0], first[1] - second[1], first[2] - second[2])
}

/** The squared CIE76 distance, so the search loop needs no `Math.sqrt`. */
function squaredDistance76(first: LabColor, second: LabColor): number {
  const lightness = first[0] - second[0]
  const greenRed = first[1] - second[1]
  const blueYellow = first[2] - second[2]
  return lightness * lightness + greenRed * greenRed + blueYellow * blueYellow
}

/** The lightness (%), saturation (%) pairs the segment overflow searches, in order. */
const SEGMENT_OVERFLOW_LEVELS: readonly (readonly [number, number])[] = [
  [50, 65], [38, 45], [62, 80], [28, 30], [72, 95], [20, 65],
  [80, 45], [44, 80], [56, 30], [34, 55], [68, 40], [24, 90],
  [76, 70], [42, 35], [58, 85], [30, 75], [70, 50], [48, 25],
]

/** Hue steps per level in the bounded search: 18 levels x 24 hues = 432 candidates. */
const SEGMENT_OVERFLOW_HUES_PER_LEVEL = 24

/** Hue steps per level in the widening walk used when every bounded candidate is used. */
const SEGMENT_OVERFLOW_WIDEN_HUE_STEPS = 3600

/**
 * The squared CIE76 distance a derived segment colour must clear.
 *
 * The product guarantee is ΔE76 >= 10; `10.5` is the rounding margin for the
 * three-decimal `hsl()` string the browser parses.
 */
const SEGMENT_OVERFLOW_MIN_SQUARED_DISTANCE = 10.5 * 10.5

/** A widened candidate is acceptable only when it is unused exactly and perceptually. */
function isUnusedCandidate(
  color: string,
  candidate: LabColor,
  used: ReadonlySet<string>,
  usedLabs: readonly LabColor[],
): boolean {
  if (used.has(color)) return false
  for (const other of usedLabs) if (perceptualDistance76(candidate, other) === 0) return false
  return true
}

/**
 * A derived solid for a segment once its catalogue colours are all held.
 *
 * The candidate space is deterministic and bounded over hue, lightness and
 * saturation: each of {@link SEGMENT_OVERFLOW_LEVELS}' lightness/saturation pairs
 * carries {@link SEGMENT_OVERFLOW_HUES_PER_LEVEL} golden-angle hue steps from the
 * segment's own stable hash, for 432 candidates. The walk returns the first
 * candidate whose CIE76 distance is >= 10 against every colour used in the chart
 * (pins, catalogue picks and earlier derived fills); the threshold is squared so
 * the inner loop needs no `Math.sqrt`. If none clears, it returns the candidate
 * with the largest minimum distance (maximum separation). If even that is
 * perceptually identical to a used colour, it widens deterministically over each
 * level's {@link SEGMENT_OVERFLOW_WIDEN_HUE_STEPS} golden-angle steps and returns
 * the first unused colour, so exact distinctness is unconditional at every
 * cardinality. Used and candidate Lab values are cached, so the bounded search
 * costs one parse per distinct colour, not one per comparison.
 */
function segmentOverflowSeriesStyle(
  key: string,
  used: ReadonlySet<string>,
  usedLabs: readonly LabColor[],
  labOf: (color: string) => LabColor,
): SeriesStyle {
  const startHue = (stableHash(key) % 3600) / 10
  const total = SEGMENT_OVERFLOW_LEVELS.length * SEGMENT_OVERFLOW_HUES_PER_LEVEL
  let bestColor = ''
  let bestMinSquared = -1
  for (let index = 0; index < total; index += 1) {
    const level = SEGMENT_OVERFLOW_LEVELS[Math.floor(index / SEGMENT_OVERFLOW_HUES_PER_LEVEL)]
    const hue = (startHue + (index % SEGMENT_OVERFLOW_HUES_PER_LEVEL) * OVERFLOW_HUE_STEP) % 360
    const color = `hsl(${hue.toFixed(3)} ${level[1]}% ${level[0]}%)`
    const candidate = labOf(color)
    let minSquared = Infinity
    for (const other of usedLabs) {
      const squared = squaredDistance76(candidate, other)
      if (squared < minSquared) minSquared = squared
      if (minSquared <= bestMinSquared) break
    }
    if (minSquared > bestMinSquared) {
      bestMinSquared = minSquared
      bestColor = color
    }
    if (bestMinSquared >= SEGMENT_OVERFLOW_MIN_SQUARED_DISTANCE) {
      return { color: bestColor, pattern: '', symbol: 'circle' }
    }
  }
  // No candidate clears the guard: keep the deterministic maximum-separation colour.
  if (bestMinSquared > 0) return { color: bestColor, pattern: '', symbol: 'circle' }
  // Every bounded candidate is perceptually identical to a used colour: widen to
  // the first exactly-unused colour so distinctness never depends on the guard.
  for (const level of SEGMENT_OVERFLOW_LEVELS) {
    let hue = startHue
    for (let step = 0; step < SEGMENT_OVERFLOW_WIDEN_HUE_STEPS; step += 1) {
      const color = `hsl(${hue.toFixed(3)} ${level[1]}% ${level[0]}%)`
      if (isUnusedCandidate(color, labOf(color), used, usedLabs)) {
        return { color, pattern: '', symbol: 'circle' }
      }
      hue = (hue + OVERFLOW_HUE_STEP) % 360
    }
  }
  // Defensive: reachable only if one chart holds more than 64 800 distinct fills
  // (18 levels x 3 600 widening hue steps).
  return { color: bestColor, pattern: '', symbol: 'circle' }
}

/**
 * Assign every rendered segment of one chart a distinct fill (register row `P15`).
 *
 * Catalogue and slot-map labels are reserved FIRST and are absolute: each keeps
 * the colour `segmentSeriesStyle` returns for a known label (`colors[slotIndex]`),
 * so a canonical label never moves and no unlisted label can take a pinned
 * colour. The unlisted labels are then walked once in the rendered order, taking
 * the first free catalogue slot from the slot their own hash prefers. Only when
 * every catalogue colour is held does the caller fall through to the bounded
 * perceptual overflow, which searches a deterministic hue/lightness/saturation
 * candidate space until a candidate clears CIE76 >= 10 against every colour
 * already used in the chart (pins, catalogue slots and any earlier derived
 * colour); exact distinctness is unconditional, while ΔE76 >= 10 holds whenever a
 * clear candidate exists and a population that cannot be perceptually separated
 * takes the maximum-separation exactly-distinct colour. Used and candidate Lab
 * values are cached, so a dense chart stays cheap. The result is a pure function
 * of the palette, the field and the ordered rendered segments; it reads no
 * viewport, typography, clock, locale or storage, and it changes no value or
 * trace identity.
 */
export function assignSegmentSeriesStyles(
  input: ManagedV2FigureInput,
  field: string,
  segments: readonly string[],
): Map<string, SeriesStyle> {
  const palette = CHART_PALETTES[resolveManagedChartPalette(input.paletteId)]
  const colors = segmentColors(palette, field)
  const slotList = Object.hasOwn(sourceSlots, field) ? sourceSlots[field] : undefined
  const duration = field === 'duration_seconds'
  const knownSlot = (segment: string): number => slotList?.indexOf(duration ? String(Number(segment)) : segment) ?? -1
  const labCache = new Map<string, LabColor>()
  const labOf = (color: string): LabColor => {
    const cached = labCache.get(color)
    if (cached) return cached
    const coordinates = labCoordinates(color)
    labCache.set(color, coordinates)
    return coordinates
  }
  const styles = new Map<string, SeriesStyle>()
  const used = new Set<string>()
  // One Lab value per used colour, parallel to `used`, so the guarded walk never
  // re-parses or re-converts a colour it has already seen.
  const usedLabs: LabColor[] = []
  const reserve = (segment: string, style: SeriesStyle): void => {
    styles.set(segment, style)
    used.add(style.color)
    usedLabs.push(labOf(style.color))
  }
  for (const segment of segments) {
    const slot = knownSlot(segment)
    if (slot < 0) continue
    reserve(segment, seriesStyle(colors, slot, 0))
  }
  for (const segment of segments) {
    if (knownSlot(segment) >= 0) continue
    const hash = stableHash(`${field}:${segment}`)
    const catalogue = resolveCatalogueStyle(colors, hash % colors.length, 1 + Math.floor(hash / colors.length), used)
    const style = catalogue ?? segmentOverflowSeriesStyle(`${field}:${segment}`, used, usedLabs, labOf)
    reserve(segment, style)
  }
  return styles
}
