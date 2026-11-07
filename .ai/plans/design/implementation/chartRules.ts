/** MKOBI 2026-10-30 — pure reference logic, not a replacement for backend aggregation.
 * Entity ID and values arrive from the server; all money/rating data is treated as numeric.
 */
export type Entity = { id: string; label: string; total: number; isOthers?: boolean };

/** Bottom -> top for stacked vertical bars 1, 2, 4: highest first, Others top. */
export function stackBottomToTop(rows: readonly Entity[]): Entity[] {
  return [...rows].sort((a,b) => {
    if (a.isOthers !== b.isOthers) return a.isOthers ? 1 : -1;
    return b.total - a.total || a.id.localeCompare(b.id);
  });
}
/** Legend top -> bottom mirrors physically visible top -> bottom stack. */
export function stackLegendTopToBottom(rows: readonly Entity[]): Entity[] {
  return stackBottomToTop(rows).reverse();
}
/** Category order top -> bottom or left -> right, Others always final. */
export function entityOrderHighToLow(rows: readonly Entity[]): Entity[] {
  return [...rows].sort((a,b) => {
    if (a.isOthers !== b.isOthers) return a.isOthers ? 1 : -1;
    return b.total - a.total || a.id.localeCompare(b.id);
  });
}

export type YtdWindow = { year: number; start: string; end: string };
function utcDate(year: number, monthZeroBased: number, day: number) {
  return new Date(Date.UTC(year, monthZeroBased, day));
}
function isoDay(d: Date): string { return d.toISOString().slice(0, 10); }
/** Jan 1 through same month/day of last year's last available date (inclusive).
 * `selectedYears` MUST come from the global period; do NOT crop Jan1 using global date_from.
 * Leap day 29 Feb maps to 28 Feb when the compared year has no leap day.
 */
export function buildYtdWindows(selectedYears: readonly number[], lastYearCutoffIso: string): YtdWindow[] {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(lastYearCutoffIso);
  if (!match) throw new Error('Expected yyyy-mm-dd cutoff');
  const lastYear = Number(match[1]), month = Number(match[2])-1, day = Number(match[3]);
  if (isoDay(utcDate(lastYear, month, day)) !== lastYearCutoffIso) throw new Error('Invalid cutoff');
  return [...new Set(selectedYears)]
    .filter(y=>Number.isInteger(y) && y<=lastYear)
    .sort((a,b)=>a-b)
    .map(year=> {
      const lastDay = utcDate(year, month+1, 0).getUTCDate();
      return {year,start:`${year}-01-01`,end:isoDay(utcDate(year,month,Math.min(day,lastDay)))};
    });
}

export type EntityWeekWeights = {
  id: string;
  ratingSum: number;
  /** COUNT(DISTINCT ISO calendar week) per entity and selected year */
  weeksOnAir: number;
  isOthers?: boolean;
};
export type WeightedScatter = {
  id: string; x: number; y: number; total: number;
};
export type ScatterAxes = { points: WeightedScatter[]; xCenter: number; yCenter: number };
/** One dot per entity for one selected year, excluding synthetic Others.
 * Mean X = average own weeks; mean Y = sum ratings / sum own weeks.
 */
export function calculateScatterAxes(rows: readonly EntityWeekWeights[]): ScatterAxes | null {
  const valid = rows.filter(r=> !r.isOthers && Number.isFinite(r.ratingSum) && Number.isInteger(r.weeksOnAir) && r.weeksOnAir>0);
  if (valid.length===0) return null;
  const weeks = valid.reduce((sum,r)=>sum+r.weeksOnAir,0);
  const rating = valid.reduce((sum,r)=>sum+r.ratingSum,0);
  return {
    points:valid.map(r=>({id:r.id,x:r.weeksOnAir,y:r.ratingSum/r.weeksOnAir,total:r.ratingSum})),
    xCenter:weeks/valid.length,
    yCenter:rating/weeks,
  };
}
/** Axis position is a fractional PAPER coordinate in Plotly.js. */
export function axisPaperPosition(mean: number, min: number, max: number): number {
  if (![mean,min,max].every(Number.isFinite) || max<=min) throw new Error('Invalid axis bounds');
  const n=(mean-min)/(max-min);
  if (n<=0 || n>=1) throw new Error('Mean must be strictly within plot range');
  return n;
}
/** Keep real x/y axes, NO layout.shapes threshold lines. */
export function scatterCrossingAxes(
  a: ScatterAxes,
  xRange: readonly [number,number], yRange: readonly [number,number],
) {
  return {
    xaxis: { type:'linear' as const, range:[...xRange], anchor:'free' as const,
      position:axisPaperPosition(a.yCenter,yRange[0],yRange[1]),
      showline:true, linewidth:1.3, linecolor:'#556574', showgrid:false, zeroline:false },
    yaxis: { type:'linear' as const, range:[...yRange], anchor:'free' as const,
      position:axisPaperPosition(a.xCenter,xRange[0],xRange[1]),
      showline:true, linewidth:1.3, linecolor:'#556574', showgrid:false, zeroline:false },
    // deliberately no shapes / crosshair lines
  };
}

/** Chart 10 only: one record per channel/entity with absolute rating for the selected year.
 * Sort channel series bottom-to-top by summed rating descending. Never sort
 * by share on just one entity or by per-bar (100%-normalized) values.
 */
export type ChannelRating = { channelId: string; rating: number };
export function channelStackBottomToTop(rows: readonly ChannelRating[]): string[] {
  const totals = new Map<string,number>();
  for (const row of rows) {
    if (!Number.isFinite(row.rating)) throw new Error('Invalid channel rating');
    totals.set(row.channelId,(totals.get(row.channelId)??0)+row.rating);
  }
  return [...totals.entries()].sort((a,b)=>b[1]-a[1] || a[0].localeCompare(b[0])).map(([id])=>id);
}
/** Chart 10 right-side legend: same visual layers, read top to bottom. */
export function channelLegendTopToBottom(rows: readonly ChannelRating[]): string[] {
  return channelStackBottomToTop(rows).reverse();
}
