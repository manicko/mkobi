/**
 * The default Plotly config the shared `PlotlyChart` wrapper applies.
 *
 * Kept beside the wrapper but out of its module so the component file exports
 * only the component (the `react-refresh/only-export-components` invariant).
 * A caller may spread this into its own config to extend the defaults — for
 * example, to remove one built-in modebar button — while `autosize`, the
 * hover-only modebar and responsive sizing stay in exactly one place.
 */

import type { Config } from 'plotly.js'

export const PLOTLY_CHART_DEFAULT_CONFIG: Readonly<Partial<Config>> = Object.freeze({
  responsive: true,
  displayModeBar: 'hover',
})
