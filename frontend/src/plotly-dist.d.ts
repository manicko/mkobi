// Narrow local declaration for `plotly.js-dist-min` (research-007-010, install: none).
//
// The published package ships only `plotly.min.js` and declares no `types`. The
// tamper-evident export adapter lazily imports it for `toImage` on a figure
// object; no other member is used here, so this block types exactly that one
// call and re-uses the installed `@types/plotly.js` figure/option shapes rather
// than widening them. Precedent: `src/react-plotly.d.ts`.
declare module 'plotly.js-dist-min' {
  import type { PlotlyDataLayoutConfig, ToImgopts } from 'plotly.js'

  const Plotly: {
    toImage(root: PlotlyDataLayoutConfig, opts?: ToImgopts): Promise<string>
  }

  export default Plotly
}
