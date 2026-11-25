/**
 * Render one managed {@link ChartResult} through the shared Plotly wrapper.
 *
 * The component is deliberately thin: it converts the accepted typed result
 * with the capability-driven {@link convertManagedChart} module and hands the
 * resulting typed traces/layout to the existing ESM `PlotlyChart` wrapper. No
 * analytical value is recalculated here and nothing is dispatched on a chart
 * code or local id — the chart definition's declared capabilities drive the
 * conversion.
 */

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Box } from '@mui/material'
import type { Config, ModeBarDefaultButtons } from 'plotly.js'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import { PLOTLY_CHART_DEFAULT_CONFIG } from '../../../../shared/components/plotlyChartConfig'
import {
  MANAGED_CHART_HEIGHT,
  convertManagedChartPresentation,
  isManagedChartDrawable,
  stateMessage,
  type ManagedChartPresentationState,
} from './managedChartConversion'
import type { ManagedV2FigureInput } from './managedChartPalette'
import type { ManagedFigureViewport } from './managedChartFigureType'
import { PlotlyChart } from './PlotlyChart'

/**
 * Plotly's built-in "download plot as png" modebar button.
 *
 * A marked V2 chart exports through the shared, metadata-bearing callable
 * command instead, so the built-in button is removed **only** on a V2 plot the
 * card offered for export. V1 and unmanaged plots never receive this override,
 * so their modebar is exactly Plotly's default.
 */
const MANAGED_V2_PNG_MODE_BAR_BUTTON: ModeBarDefaultButtons = 'toImage'

const V2_EXPORT_CONFIG: Readonly<Partial<Config>> = Object.freeze({
  ...PLOTLY_CHART_DEFAULT_CONFIG,
  modeBarButtonsToRemove: [MANAGED_V2_PNG_MODE_BAR_BUTTON],
})

export interface ManagedChartRendererProps {
  /** The declared chart definition supplying the capability metadata. */
  chart: PackageChartDefinition
  /** The accepted result for this chart within the current generation. */
  result: ChartResult
  /** Cards own a wrapping heading; standalone renderers retain the plot title. */
  showTitle?: boolean
  v2?: ManagedV2FigureInput
  /**
   * Whether the host replaced Plotly's PNG button with its own export action.
   * Only a marked V2 plot can set it; a V1/unmanaged renderer ignores it.
   */
  replacePngModeBarButton?: boolean
  /** Optional observer receiving the explicit visible state of this chart. */
  onState?: (state: ManagedChartPresentationState) => void
  /**
   * Optional observer receiving the measured content-host width of a marked V2
   * plot, keyed by the DECLARED chart id (task 160g).
   *
   * This is the single width witness: it is the very `contentRect` width the
   * figure itself is compiled at, so a caller that derives width-dependent
   * geometry can derive it from the same number instead of measuring a card box of
   * its own. A V1/unmanaged plot never measures a host, so it never fires.
   */
  onContentWidth?: (chartId: string, width: number) => void
}

/**
 * The Plotly config this renderer hands the shared wrapper.
 *
 * The converted figure's own config is extended, never mutated: the wrapper's
 * defaults stay intact and only a marked, exportable V2 plot drops Plotly's
 * built-in PNG button.
 */
function plotlyConfig(
  figureConfig: Readonly<Partial<Config>>,
  replacePngModeBarButton: boolean,
): Partial<Config> {
  return replacePngModeBarButton ? { ...V2_EXPORT_CONFIG, ...figureConfig } : figureConfig
}

/**
 * The measured content width of a V2 plot host, or `null` until it is known.
 *
 * A rendering input only: it feeds nothing but the figure's geometry, so a
 * resize never touches analytical state, the query key or the palette. Zoom,
 * scroll and sub-pixel jitter of one logical pixel must not re-allocate a figure,
 * so a width is rounded and compared with the last accepted one.
 *
 * The measurement is an intrinsic sizing REQUEST for the measured width
 * (`sizing: 'content'`), never an exact frame and never capped by a height. A
 * host reports the height the previously drawn figure had, so echoing it back —
 * or adopting the figure compiled at the fallback width — would pin a geometry
 * that was computed for another width: a 390 px card capped at the fallback
 * width's height settled as a typed limit with no labels at all (task 162
 * repair). The builder therefore discovers the height the width needs, bounded
 * by its own whole-figure limit; only a frame a caller authored itself bounds it.
 */
function useLogicalViewport(
  host: HTMLDivElement | null, enabled: boolean, onWidth?: (width: number) => void,
): ManagedFigureViewport | null {
  const [measured, setMeasured] = useState<{ readonly width: number } | null>(null)
  const accepted = useRef<number | null>(null)
  // The observer effect must reach the latest observer without re-subscribing to
  // the host on every render, so the callback travels through a ref written in an
  // effect (never during render): a stable observer, a current report.
  const report = useRef(onWidth)
  useLayoutEffect(() => {
    report.current = onWidth
  }, [onWidth])
  useEffect(() => {
    // V1/unmanaged plots and hosts without an observer keep the pre-task figure.
    if (!enabled || !host || typeof ResizeObserver === 'undefined') return undefined
    const accept = (width: number) => {
      // Zero and non-finite observations (a hidden tab, a collapsing parent) are
      // never a real viewport: ignoring them leaves the figure untouched.
      if (!Number.isFinite(width) || width <= 0) return
      const next = Math.round(width)
      if (next === accepted.current) return
      accepted.current = next
      // One rounded width: the same number drives the figure and the observer, and
      // the accepted ref already deduplicates unchanged measurements.
      report.current?.(next)
      setMeasured({ width: next })
    }
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) accept(entry.contentRect.width)
    })
    observer.observe(host)
    return () => observer.disconnect()
  }, [host, enabled])
  return enabled && measured !== null ? { width: measured.width, sizing: 'content' } : null
}

/**
 * The viewport the screen figure is compiled with, for one measured width.
 *
 * The measured width is the authority, and the request is always a `content`
 * (intrinsic) discovery. The only height that survives is one the CALLER authored
 * on its own viewport: an explicit bound keeps its height as the ceiling the
 * discovery may not exceed. A caller that pinned an exact `fixed` frame keeps it
 * exactly, byte-for-byte as before the adapter existed. No height computed from
 * a previous or fallback-width rendering is ever promoted into a bound.
 */
function authoredViewport(
  measured: ManagedFigureViewport,
  authored: ManagedFigureViewport | undefined,
): ManagedFigureViewport {
  // A caller-authored exact frame is not re-sized by a host measurement.
  if (authored?.sizing !== 'content') return authored ?? measuredRequest(measured)
  const bound = authored.height
  return typeof bound === 'number' && Number.isFinite(bound) && bound > 0
    ? { width: measured.width, height: Math.round(bound), sizing: 'content' }
    : measuredRequest(measured)
}

/**
 * The sizing request a measured width becomes.
 *
 * The measurement is the whole request: `useLogicalViewport` already returns a
 * width-only `content` request, and the builder owns the intrinsic height
 * discovery and its whole-figure limit. No layout height is promoted into a
 * bound here — the declared frame of the current rendering is a computed
 * output, and a caller's own frame travels in `v2.viewport` and is honoured by
 * the builder as its ceiling.
 */
function measuredRequest(measured: ManagedFigureViewport): ManagedFigureViewport {
  return { width: measured.width, sizing: 'content' }
}

/**
 * Render one managed chart result through the shared Plotly wrapper.
 *
 * The figure is capability-driven; the explicit presentation state (ready,
 * empty, a reasoned gap, or an OUTPUT_LIMIT refusal) is derived by
 * {@link convertManagedChartPresentation} and surfaced through a text label as
 * well as handed to an optional {@link ManagedChartRendererProps.onState}
 * observer, so a caller can fold the state into the card's own chrome.
 *
 * The built-in PNG button is removed only when the host passes
 * {@link ManagedChartRendererProps.replacePngModeBarButton} — that is, for a
 * drawable marked V2 plot whose card owns the export action. V1 and unmanaged
 * plots keep Plotly's own modebar untouched.
 */
export function ManagedChartRenderer({
  chart, result, onState, showTitle = true, v2, replacePngModeBarButton = false, onContentWidth,
}: ManagedChartRendererProps) {
  // A V2 plot discovers its intrinsic geometry at the measured host width. Only
  // the width is taken from the measurement; a height is used solely when the
  // CALLER authored one on its own viewport (a fixed export frame or an explicit
  // bound), never the computed height of the current rendering (task 162 repair).
  const enabledViewport = v2 !== undefined
  const [host, setHost] = useState<HTMLDivElement | null>(null)
  // The host width is reported keyed by the DECLARED chart id, the identity the
  // layout and the pair frames use, never a local or DOM identity.
  const chartId = chart.id
  const measured = useLogicalViewport(host, enabledViewport,
    (width) => onContentWidth?.(chartId, width))
  const input = useMemo<ManagedV2FigureInput | undefined>(
    () => v2 === undefined || measured === null ? v2 : { ...v2, viewport: authoredViewport(measured, v2.viewport) },
    [v2, measured],
  )
  const presentation = useMemo(
    () => convertManagedChartPresentation(chart, result, input),
    [chart, result, input],
  )
  const message = stateMessage(presentation.state)
  const drawable = isManagedChartDrawable(presentation.state)
  const config = plotlyConfig(presentation.figure.config, v2 !== undefined && replacePngModeBarButton && drawable)

  // Report the state to the observer whenever it changes.
  useEffect(() => {
    onState?.(presentation.state)
  }, [onState, presentation.state])

  return (
    <Box
      data-testid={`managed-chart-${chart.id}`}
      data-chart-state={presentation.state.kind}
      sx={{ width: '100%', minWidth: 0 }}
    >
      {message.length > 0 && (
        <Box
          component="p"
          data-testid={`managed-chart-state-${chart.id}`}
          sx={{ m: 0, mb: 1, fontSize: 13, color: 'text.secondary' }}
        >
          {message}
        </Box>
      )}
      {(!v2 || drawable) && <Box
        ref={setHost}
        data-testid={`managed-chart-plot-${chart.id}`}
        sx={{ width: '100%', height: presentation.figure.layout.height ?? MANAGED_CHART_HEIGHT }}
      >
        <PlotlyChart
          data={presentation.figure.data}
          layout={showTitle ? presentation.figure.layout : { ...presentation.figure.layout, title: { text: '' } }}
          config={config}
        />
      </Box>}
      {presentation.notes.length > 0 && (
        <Box component="ul" aria-label={v2 ? 'Chart observation notes' : 'Unavailable chart points'} sx={{ mt: 1, mb: 0, pl: 2, fontSize: 13, color: 'text.secondary', overflowWrap: 'anywhere' }}>
          {presentation.notes.map((note, index) => <li key={index}>{note}</li>)}
        </Box>
      )}
    </Box>
  )
}
