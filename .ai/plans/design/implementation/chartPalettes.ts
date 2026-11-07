/**
 * MKOBI chart color system, spec v2 (2026-10-30).
 * Scope: dashboard graphs ONLY. Does not mutate the global MUI theme.
 * A/B/C/D/E are visual concepts agreed in design review; D is default.
 * Chart values, chart types and source datasets MUST NOT change on palette change.
 */
export const PALETTE_IDS = ['A', 'B', 'C', 'D', 'E'] as const;
export type ChartPaletteId = (typeof PALETTE_IDS)[number];
export const DEFAULT_PALETTE: ChartPaletteId = 'D';

export interface ChartPalette {
  id: ChartPaletteId;
  name: string;
  brand: readonly string[]; // 10 positions; persistent slot -> brand_id mapping
  others: string;
  years: readonly string[]; // 3 ordered positions; use actual years in legend
  channels: readonly string[]; // 17 categories in source slide 8
}

// Each item at position i is the same stable brand slot across all five themes.
// Legacy A and B contained seven explicit brands; additional slots are supplied
// as consistent extensions so 10-brand view remains usable.
export const CHART_PALETTES: Record<ChartPaletteId, ChartPalette> = {
  A: { id: 'A', name: 'Calm Blue',
    brand: ['#4B89BF','#8A6EBA','#269B98','#657E9E','#C99E64','#A56C91','#B5796A','#7D9EAE','#AC8871','#8C9C7D'],
    others: '#B5BDC6', years: ['#83B2D5','#426C9A','#D98B59'],
    channels: ['#4B89BF','#8790BC','#DA9369','#7D6C98','#74AD9E','#BE9E64','#B7819E','#7D9EAE','#AC8871','#8C9C7D','#B997BB','#8D9AA6','#B37B8A','#6F9C8E','#B59A55','#9D84A0','#7C9187'] },
  B: { id: 'B', name: 'Editorial',
    brand: ['#275B85','#C47A4E','#6B608B','#2B8986','#AD904C','#8C6676','#64859F','#A68A76','#8B9B81','#B098A6'],
    others: '#B2B8BF', years: ['#91A8BA','#537797','#BF8056'],
    channels: ['#275B85','#7690A1','#C47A4E','#6B608B','#2B8986','#AD904C','#8C6676','#64859F','#A68A76','#8B9B81','#B098A6','#B2B8BF','#A98182','#8E9A71','#A78994','#7C948A','#BA9C71'] },
  C: { id: 'C', name: 'Soft Spectrum',
    brand: ['#387FC0','#D27661','#8D67B6','#3C9C97','#BAA044','#A965A3','#697DA7','#86A387','#C9907A','#497B7A'],
    others: '#B8C0C9', years: ['#8BB8DF','#536EAE','#E49D5B'],
    channels: ['#387FC0','#697DA7','#D27661','#8D67B6','#3C9C97','#BAA044','#A965A3','#8CA7B6','#C9907A','#86A387','#AB8DB7','#B8C0C9','#A77C82','#7E9B70','#B8879C','#789B9A','#C39A56'] },
  D: { id: 'D', name: 'Spectrum Clear',
    brand: ['#236CB7','#D66561','#7059B7','#14988D','#C49A28','#B34C96','#6B864B','#D17E39','#4A7897','#996D9F'],
    others: '#B4BFC9', years: ['#78AFD9','#4A69AE','#D98753'],
    channels: ['#236CB7','#7059B7','#D66561','#14988D','#C49A28','#B34C96','#6B864B','#D17E39','#4A7897','#AD7968','#8E80B6','#B4BFC9','#B26B69','#709D77','#B4924B','#8C80B3','#659AA8'] },
  E: { id: 'E', name: 'Spectrum Deep',
    brand: ['#1C5E9A','#B65954','#695397','#137C78','#AE892A','#A34D83','#778B49','#B37445','#477B96','#8071A5'],
    others: '#B9C0C8', years: ['#89AECC','#48658D','#BD8665'],
    channels: ['#1C5E9A','#695397','#B65954','#137C78','#AE892A','#A34D83','#778B49','#B37445','#477B96','#92746E','#8C78AC','#B9C0C8','#AB6C70','#739081','#A8985B','#8B7EA0','#5796A0'] },
};

export type ColorDimension =
  | 'brand' | 'year' | 'duration' | 'ad_type'
  | 'distribution' | 'prime' | 'position' | 'channel';

// Exact meaningful categories are independent of the color spectrum chosen.
// The retained chronology chart is page 4 (5–30 s); page 5 left duplicate has been removed.
export const DIMENSION_ORDER = {
  duration: ['5','10','15','20','25','30'],
  channel: ['ПЕРВЫЙ','РОССИЯ 1','РОССИЯ 24','НТВ','ТНТ','СТС','ПЯТЫЙ','РЕН ТВ','ТВ-3','ТВ ЦЕНТР','ДОМАШНИЙ','ЧЕ','ЗВЕЗДА','ТНТ 4','МАТЧ ТВ','2X2','ПЯТНИЦА'],
  distribution: ['Орбитальный','Сетевой'],
  prime: ['Вне блока','Вне прайм-тайма','Прайм-тайм'],
  position: ['Первый','Второй','Средний','Предпоследний','Последний','Вне блока'],
  // Full display labels for ad types must come from source data: PDF's
  // legend text is truncated. Never invent backend category identifiers here.
} as const;

// Semantic palettes are derived from fixed slots (not per-render data indexes).
// Distinct categories from different dimensions may share a hex color;
// they are never presented as the same legend on a single chart.
export function semanticColors(id: ChartPaletteId, dim: ColorDimension): readonly string[] {
  const p = CHART_PALETTES[id];
  switch (dim) {
    case 'brand': return p.brand;
    case 'year': return p.years;
    case 'channel': return p.channels;
    case 'duration': return [p.years[1], p.years[2], p.brand[1], p.brand[4], p.brand[3], p.brand[6]];
    case 'ad_type': return [p.years[0], p.years[2], p.brand[1], p.brand[5], p.brand[2], p.others];
    case 'distribution': return [p.years[0], p.years[1]];
    case 'prime': return [p.years[0], p.years[1], p.years[2]];
    case 'position': return [p.brand[0],p.years[1],p.years[2],p.brand[2],p.brand[5],p.others];
  }
}

/** Persist stable mapping in dashboard config or a versioned app-side registry.
 * Never reassign slot on filter/sort. Throws when more than 10 displayed
 * non-OTHERS brands require distinct slots. Up to 10 simultaneously is agreed.
 */
export type BrandSlotRegistry = Readonly<Record<string, number>>;
export function getBrandColor(brandId: string, paletteId: ChartPaletteId, slots: BrandSlotRegistry, isOthers = false): string {
  const p = CHART_PALETTES[paletteId];
  if (isOthers) return p.others;
  const slot = slots[brandId];
  if (!Number.isInteger(slot) || slot < 0 || slot >= 10) {
    throw new Error(`Unassigned MKOBI brand color slot: ${brandId}`);
  }
  return p.brand[slot];
}

export function categoryColor(
  paletteId: ChartPaletteId,
  dimension: Exclude<ColorDimension,'brand'>,
  categoryIndexInFixedOrder: number,
): string {
  const c = semanticColors(paletteId, dimension);
  if (!Number.isInteger(categoryIndexInFixedOrder) || categoryIndexInFixedOrder < 0 || categoryIndexInFixedOrder >= c.length) {
    throw new Error(`Unknown ${dimension} color category ${categoryIndexInFixedOrder}`);
  }
  return c[categoryIndexInFixedOrder];
}

/** A shared source-of-truth for the only retained duration chart (source page 4).
 * Converts duration values rather than chart-local index to color slot. */
export function durationColor(paletteId: ChartPaletteId, durationSeconds: string | number): string {
  const key = String(durationSeconds);
  const idx = DIMENSION_ORDER.duration.indexOf(key as typeof DIMENSION_ORDER.duration[number]);
  return categoryColor(paletteId, 'duration', idx);
}
