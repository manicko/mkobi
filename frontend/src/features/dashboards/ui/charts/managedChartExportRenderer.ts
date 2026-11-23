/**
 * Offscreen Plotly image adapter for the managed V2 dashboard export (task 007).
 *
 * One callable adapter renders a captured {@link ManagedChartFigure} to a
 * bounded two-density PNG data URL, and the same `renderPng` is shared by the
 * PNG command and the dashboard PDF. The visible chart is never touched: no
 * graph div from the page is reused, no `newPlot` is issued and no
 * `plotly_afterplot` event is awaited. Plotly receives a *figure object*, owns
 * its own `-5000px` host div and awaits its internal render before drawing
 * (`toImage` → `newPlot` → `redrawFunc` → `convert`).
 *
 * Contract (research-007-010 Q1, plan 26 L642):
 *
 * - **Preflight before any allocation.** Finite positive integer dimensions,
 *   `≤ 1920 × 2400` logical pixels and `width·height·scale² ≤ 16 777 216`
 *   decoded pixels are refused as a typed error *before* `loadPlotly` runs.
 *   The per-job cumulative budget stays in 005.
 * - **Explicit logical size.** `layout.width/height` and `opts.width/height`
 *   are both set from the request, so the offscreen div never relies on
 *   `getBoundingClientRect` (which is 0 for an undisplayed host).
 * - **Fixed 2× output.** `scale: 2` only; `devicePixelRatio` is never folded
 *   in, because `toImage` never reads it and viewport-independent sizing is the
 *   requirement.
 * - **Static, opaque image.** `config.staticPlot: true` strips interactivity,
 *   `layout.paper_bgcolor` is forced to white, and `opts.setBackground: false`
 *   tells Plotly not to override that paper background with its own default.
 * - **Fonts first.** Text metrics are baked into the SVG, so the document's
 *   webfonts are awaited before the render.
 * - **Cheap output shape check.** The returned value must be a PNG base64 data
 *   URL. Decoding, the PNG signature and the iTXt chunk belong to 006, not here.
 * - **No PDF dependency.** This module neither imports nor names the PDF
 *   encoder, so a chart image export can never pull the browser PDF writer or
 *   its fonts (the dependency-direction guard asserts it).
 * - **No typography choice.** The caller compiles the figure (`renderPng` carries
 *   the profile as a declaration only), so the screen chart, the PNG and the PDF
 *   all share this one renderer without it learning which text size to draw.
 *
 * Test seam: `loadPlotly` is an injected port so the whole contract runs under
 * Vitest with a fake Plotly. The default loader is a `import('plotly.js-dist-min')`
 * for **test isolation only**: `vite.config.ts` maps plotly into a manual
 * `plotly` chunk and the shell already imports `react-plotly.js` eagerly, so a
 * lazy import cannot reduce the production initial chunk (research-007-010,
 * `OPEN:` 007).
 *
 * G-EXPORT evidence: Plotly purges its offscreen host only when the render
 * succeeds. A rejected `newPlot` leaves one un-purged `-5000px` div in
 * `document.body`. That leak is accepted as **bounded, not swept** — 005 admits
 * one in-flight export at a time, so the worst case is a single ghost host.
 * This module never sweeps `document.body` (a sibling export could be purged
 * mid-render) and never calls `Plots.purge` on a div Plotly owns.
 */

import type { Config, Data, Layout } from 'plotly.js'
import type { ManagedChartFigure } from './managedChartConversion'
import type { ManagedFigureTypography } from './managedChartFigureType'

export type { ManagedChartFigure }

/**
 * The fixed output density; never multiplied by `devicePixelRatio`.
 */
export const MANAGED_CHART_IMAGE_SCALE = 2 as const

/**
 * Per-image admission bounds (plan 26 L642; task 007 "refuse before render").
 *
 * The cumulative job budget is 005's; these are the single-image limits this
 * adapter enforces before `loadPlotly` is called.
 */
export const MANAGED_CHART_IMAGE_LIMITS = Object.freeze({
  maxWidthPx: 1920,
  maxHeightPx: 2400,
  maxDecodedPixels: 16_777_216,
})

/** The logical output size one render request carries. */
export interface ManagedChartImageRequest {
  width: number
  height: number
  scale: typeof MANAGED_CHART_IMAGE_SCALE
  /**
   * The typography profile the caller compiled the figure with.
   *
   * The adapter draws the figure exactly as handed, so this is a declaration the
   * adapter carries rather than a size it applies: the screen and PNG commands
   * hand the approved screen profile and the dashboard PDF hands its own profile
   * (task 038). Omitted means the screen profile.
   */
  figureType?: ManagedFigureTypography
}

/**
 * The surface of Plotly this adapter needs.
 *
 * This is the ONLY object a test replaces. The first parameter is the figure
 * object (`data`/`layout`/`config`), which is accepted structurally by the real
 * `Plotly.toImage(root, opts)`; the options are typed loosely because 006 owns
 * the exact output contract and only this module reads them.
 */
export interface ManagedPlotlyImageApi {
  toImage(figure: ManagedChartFigure, opts: Record<string, unknown>): Promise<string>
}

/** Why a render refused, in the calling code's vocabulary. */
export type ManagedChartImageRefusalReason =
  | 'pixel_limit'
  | 'malformed_output'
  | 'render_failed'
  | 'busy'

/**
 * The typed refusal every render failure surfaces.
 *
 * The reason is stable and actionable; the message is human-readable. Neither
 * an over-limit value nor the original exception is ever part of the payload.
 */
export class ManagedChartImageRefusal extends Error {
  readonly reason: ManagedChartImageRefusalReason

  /**
   * `cause` carries the underlying failure for diagnosis only; it is never part
   * of the reason or the message the caller reports.
   */
  constructor(reason: ManagedChartImageRefusalReason, message: string, options?: { cause?: unknown }) {
    super(message)
    this.name = 'ManagedChartImageRefusal'
    this.reason = reason
    if (options?.cause !== undefined) this.cause = options.cause
  }
}

/**
 * The production Plotly loader.
 *
 * `plotly.js-dist-min` is a UMD file; Vite dev interop wraps it as
 * `{ default: Plotly }` and the production chunk exports the function directly
 * (see `shared/components/PlotlyComponent.tsx`), so both shapes are unwrapped.
 * `plotly.min.js` resolves `toImage` from its unfiltered `index.js`, so the
 * image API is always present.
 */
async function loadPlotlyFromBundle(): Promise<ManagedPlotlyImageApi> {
  const module = await import('plotly.js-dist-min')
  const unwrapped: unknown = (module as { default?: unknown }).default ?? module
  return unwrapped as ManagedPlotlyImageApi
}

/** Await the document's webfonts so text metrics are measured on the real font. */
async function awaitFonts(): Promise<void> {
  await document.fonts?.ready
}

/**
 * Reject every size that would allocate an unbounded canvas.
 *
 * Checked before `loadPlotly` and before Plotly allocates its host, so an
 * oversize request never reaches the renderer at all.
 */
function refusalFor(request: ManagedChartImageRequest): ManagedChartImageRefusal | null {
  const { width, height, scale } = request
  if (scale !== MANAGED_CHART_IMAGE_SCALE) {
    return new ManagedChartImageRefusal('pixel_limit', 'The export supports only the fixed 2x image density.')
  }
  if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) {
    return new ManagedChartImageRefusal('pixel_limit', 'The requested chart size must be a positive whole number of pixels.')
  }
  if (width > MANAGED_CHART_IMAGE_LIMITS.maxWidthPx || height > MANAGED_CHART_IMAGE_LIMITS.maxHeightPx) {
    return new ManagedChartImageRefusal('pixel_limit', 'The requested chart size exceeds the export limit.')
  }
  if (width * height * scale ** 2 > MANAGED_CHART_IMAGE_LIMITS.maxDecodedPixels) {
    return new ManagedChartImageRefusal('pixel_limit', 'The requested chart image would contain more pixels than an export may hold.')
  }
  return null
}

/**
 * The figure Plotly draws: the captured data, with the export's own size, background and config.
 *
 * `data` and `layout` are **detached** with `structuredClone`: the dashboard PDF
 * hands a deeply frozen plan figure, and Plotly writes nested trace arrays,
 * marker colours, annotation fonts and axis objects while normalizing what it is
 * given. A shallow copy would leave every nested object frozen and fail inside
 * Plotly. `config` is built by spread instead of cloned because it may hold
 * supported callables (`DataCloneError` on a clone) and the `staticPlot: true`
 * merge is deliberate; it is a fresh literal per figure. The clone is made only
 * after the request was admitted.
 */
function imageFigure(figure: ManagedChartFigure, request: ManagedChartImageRequest): ManagedChartFigure {
  const data: Data[] = structuredClone(figure.data)
  const layout: Partial<Layout> = {
    ...structuredClone(figure.layout),
    width: request.width,
    height: request.height,
    paper_bgcolor: '#ffffff',
  }
  const config: Partial<Config> = { ...figure.config, staticPlot: true }
  return { data, layout, config }
}

/** The exact `toImage` options; the logical size is explicit, never the current graph size. */
function imageOptions(request: ManagedChartImageRequest): Record<string, unknown> {
  return { format: 'png', width: request.width, height: request.height, scale: MANAGED_CHART_IMAGE_SCALE, setBackground: false }
}

const PNG_DATA_URL_PREFIX = /^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/

/**
 * Cheap shape check only: a PNG base64 data URL with a non-empty payload.
 *
 * Chunk boundaries, CRCs and the embedded metadata are 006's concern; a full
 * decode here would duplicate it and allocate the whole image a second time.
 */
function isPngDataUrl(value: unknown): value is string {
  return typeof value === 'string' && PNG_DATA_URL_PREFIX.test(value)
}

/** The injected ports; `loadPlotly` is a test seam and production default. */
export interface ManagedChartExportRendererOptions {
  loadPlotly?: () => Promise<ManagedPlotlyImageApi>
}

/** The callable surface 005's `render` port and 010's PDF share. */
export interface ManagedChartExportRenderer {
  /**
   * Render one captured figure to a bounded PNG data URL at `scale: 2`.
   *
   * Rejects with {@link ManagedChartImageRefusal}: `pixel_limit` before Plotly is
   * loaded, `malformed_output` for a non-PNG result and `render_failed` when
   * Plotly rejects or throws. `busy` guards an accidental overlap; 005 already
   * admits one export at a time.
   */
  renderPng(figure: ManagedChartFigure, request: ManagedChartImageRequest): Promise<string>
  /** Whether a render currently holds this adapter. */
  isBusy(): boolean
}

/**
 * Create the offscreen image adapter over injected ports.
 *
 * The returned `renderPng` is exactly 005's `render` port shape:
 * `(request: ManagedExportPngRequest) => Promise<string>`.
 */
export function createManagedChartExportRenderer(
  options: ManagedChartExportRendererOptions = {},
): ManagedChartExportRenderer {
  const loadPlotly = options.loadPlotly ?? loadPlotlyFromBundle
  let inFlight = false

  return {
    isBusy: () => inFlight,

    async renderPng(figure, request) {
      const refusal = refusalFor(request)
      if (refusal) throw refusal
      if (inFlight) {
        throw new ManagedChartImageRefusal('busy', 'Another chart image is already being prepared.')
      }

      inFlight = true
      try {
        await awaitFonts()
        const plotly = await loadPlotly()
        let dataUrl: string
        try {
          // The clone runs here, inside this catch: a `DataCloneError` from
          // `imageFigure` is a clone refusal and must route to the same typed
          // `render_failed` as a Plotly normalization failure. The clone's own
          // error is kept as the cause for diagnosis and never reaches the payload.
          const rendered = imageFigure(figure, request)
          dataUrl = await plotly.toImage(rendered, imageOptions(request))
        } catch (error) {
          throw new ManagedChartImageRefusal('render_failed', 'The chart could not be rendered for export.', { cause: error })
        }
        if (!isPngDataUrl(dataUrl)) {
          throw new ManagedChartImageRefusal('malformed_output', 'The chart renderer did not produce a PNG image.')
        }
        return dataUrl
      } finally {
        inFlight = false
      }
    },
  }
}
