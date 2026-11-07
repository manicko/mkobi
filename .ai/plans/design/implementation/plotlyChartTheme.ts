/** Presentation overrides for 11 retained MKOBI charts; no calculations here. */
import type { Layout } from 'plotly.js';
import {CHART_PALETTES, type ChartPaletteId} from './chartPalettes';
import {scatterCrossingAxes, type ScatterAxes} from './chartRules';

export type MkobiChartKey =
  | 'volume' | 'share' | 'ytd' | 'weekly'
  | 'duration' | 'adType' | 'distribution' | 'prime'
  | 'position' | 'channels' | 'scatter';

const noGrid = { showgrid:false, zeroline:false, showline:false };
const rightLegend = {orientation:'v' as const, x:1.01, y:1, xanchor:'left' as const, yanchor:'top' as const, traceorder:'normal' as const};
const topLegend = {orientation:'h' as const, x:0, y:1.15, xanchor:'left' as const, yanchor:'bottom' as const};

export function mkobiChartLayout(chart: MkobiChartKey, paletteId: ChartPaletteId): Partial<Layout> {
  const verticalBrandStack = chart==='volume'||chart==='share'||chart==='weekly';
  const vertical = chart==='ytd'||chart==='channels';
  const isScatter = chart==='scatter';
  const legend=chart==='channels' ? {...rightLegend, traceorder:'reversed' as const} : verticalBrandStack ? rightLegend : topLegend; // Channel stack sorted largest bottom; legend smallest top.
  return {
    template:'plotly_white',
    paper_bgcolor:'#FFFFFF', plot_bgcolor:'#FFFFFF',
    font:{family:'Roboto, Arial, sans-serif',color:'#253444',size:11},
    margin:{l:isScatter?55:verticalBrandStack?32:100,r:verticalBrandStack||chart==='channels'?166:26,t:chart==='ytd'?64:54,b:52},
    showlegend:!isScatter,
    legend:{...legend,font:{size:11,color:'#536273'}},
    xaxis:{...noGrid,automargin:true},
    yaxis:{...noGrid,visible: !(chart==='volume'||chart==='share'||chart==='ytd'||chart==='weekly'), automargin:true},
    ...(chart==='share'||chart==='channels'||['adType','distribution','prime','position'].includes(chart) ? {barmode:'stack'} : {}),
    ...(chart==='volume'||chart==='weekly'||chart==='duration' ? {barmode:'stack'} : {}),
    ...(chart==='ytd' ? {barmode:'group'} : {}),
    ...(chart==='weekly' ? {bargap:0.045} : {}),
    colorway:[...CHART_PALETTES[paletteId].brand],
  };
}
/** Scatter requires an additional data-dependent axis override.
 * Do NOT use Plotly shape objects for average lines.
 */
export function mkobiScatterLayout(
  paletteId: ChartPaletteId,a:ScatterAxes,
  xRange:readonly [number,number],yRange:readonly [number,number],
): Partial<Layout> {
  const base=mkobiChartLayout('scatter',paletteId);
  const crossing=scatterCrossingAxes(a,xRange,yRange);
  return {...base,...crossing,showlegend:false};
}
