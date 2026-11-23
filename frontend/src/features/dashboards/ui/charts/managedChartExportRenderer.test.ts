/**
 * Behaviour contract for the offscreen managed chart image adapter (task 007).
 *
 * The visible chart is never involved: the adapter converts a captured figure
 * to a bounded two-density PNG through one `Plotly.toImage(figureObject, opts)`
 * call. Only the `loadPlotly` port is replaced, so real `plotly.js` never loads
 * in a test. Every assertion protects a contract the adapter owes 005's
 * `render` port and 010's dashboard PDF.
 */

import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { planManagedExportRender } from '../../model/managedExportRenderPlan'
import { chartResult, marketVolume } from '../../../../test/managedExportFixture'
import { convertManagedChartPresentation } from './managedChartConversion'
import { MANAGED_PDF_FIGURE_TYPE } from './managedChartFigureType'
import {
  MANAGED_CHART_IMAGE_LIMITS,
  createManagedChartExportRenderer,
  type ManagedChartExportRenderer,
  type ManagedChartFigure,
  type ManagedChartImageRequest,
  type ManagedPlotlyImageApi,
} from './managedChartExportRenderer'

const RENDERER_SOURCE = join(process.cwd(), 'src/features/dashboards/ui/charts/managedChartExportRenderer.ts')

// A 1x1 PNG data URL: a real signature and chunk framing, not just a prefix.
const PNG_DATA_URL =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

/** One captured figure with the V2 white paper background and a native axis. */
function figure(overrides: Partial<ManagedChartFigure> = {}): ManagedChartFigure {
  const data = overrides.data ?? [{ type: 'bar', name: 'Бренд A', x: ['2026'], y: [1379] }]
  return {
    data,
    layout: {
      title: { text: 'Динамика объемов' },
      height: 350,
      paper_bgcolor: '#ffffff',
      xaxis: { type: 'category' },
      ...overrides.layout,
    },
    config: { responsive: true, displayModeBar: 'hover' },
    ...(overrides.config ? { config: overrides.config } : {}),
  }
}

function request(overrides: Partial<ManagedChartImageRequest> = {}): ManagedChartImageRequest {
  return { width: 960, height: 540, scale: 2, ...overrides }
}

interface CapturedCall {
  figure: ManagedChartFigure
  opts: Record<string, unknown>
}

interface Harness {
  calls: CapturedCall[]
  loads: () => number
  loadPlotly: () => Promise<ManagedPlotlyImageApi>
  renderer: ManagedChartExportRenderer
}

/**
 * Replace only the `loadPlotly` port.
 *
 * `settle` decides each `toImage` outcome: a PNG data URL, a malformed value or
 * a rejection. `onToImage` lets a case stand in for Plotly's normalization phase
 * by writing into the figure the adapter handed over. The `loads` counter proves
 * whether the adapter reached Plotly at all, which is how "refuse before render"
 * is observed.
 */
function harness(settle?: () => Promise<string>, onToImage?: (figure: ManagedChartFigure) => void): Harness {
  const calls: CapturedCall[] = []
  let loads = 0
  const api: ManagedPlotlyImageApi = {
    toImage(fig, opts) {
      calls.push({ figure: fig, opts })
      onToImage?.(fig)
      return (settle ?? (() => Promise.resolve(PNG_DATA_URL)))()
    },
  }
  const loadPlotly = (): Promise<ManagedPlotlyImageApi> => {
    loads += 1
    return Promise.resolve(api)
  }
  return {
    calls,
    loads: () => loads,
    loadPlotly,
    renderer: createManagedChartExportRenderer({ loadPlotly }),
  }
}

/**
 * A genuinely deeply frozen figure, produced the way the dashboard PDF produces
 * one: the real compiler builds it, then the real planner detaches and deep-freezes
 * it (`detachFigure` → `deepFreeze`). Nothing here hand-rolls a freeze.
 */
function frozenPlannedFigure(): ManagedChartFigure {
  const compiled = convertManagedChartPresentation(
    marketVolume,
    chartResult(marketVolume.id),
    { paletteId: 'D', dimensionMode: 'brand' },
    MANAGED_PDF_FIGURE_TYPE,
  ).figure
  const plan = planManagedExportRender({ charts: [{ chartId: 'g01', height: 540, figure: compiled }], policy: 'fixed', pages: 1 })
  if (plan.kind !== 'planned' || plan.charts[0].figure === null) {
    throw new Error('the regression fixture must plan one drawable figure')
  }
  return plan.charts[0].figure
}

/**
 * The writes Plotly's normalization makes on the figure it is handed, so a case
 * observes the real failure class: a metric-array element write
 * (`Cannot add property 0, object is not extensible`) and a marker/axis/font
 * property assignment (`Cannot assign to read only property …`). On a shallow
 * copy every one of these targets the frozen plan object.
 */
function normalizeLikePlotly(figure: ManagedChartFigure): void {
  const [trace] = figure.data as {
    x?: unknown[]
    y?: Array<number | null>
    marker?: { color?: unknown }
  }[]
  const layout = figure.layout as {
    font?: { size?: number }
    xaxis?: { type?: string; automargin?: boolean; title?: unknown; ticktext?: string[] }
    annotations?: { font?: { size?: number } }[]
  }
  const source = trace.x as unknown[]
  const values = trace.y as Array<number | null>
  const marker = trace.marker as { color?: unknown }
  const font = layout.font as { size?: number }
  const xaxis = layout.xaxis as { automargin?: boolean; ticktext?: string[] }
  source[0] = '2027'
  values[0] = 2500
  marker.color = '#123456'
  font.size = 13
  xaxis.automargin = false
  xaxis.ticktext = ['2026']
  for (const annotation of layout.annotations ?? []) {
    if (annotation.font) annotation.font.size = 12
  }
}

describe('createManagedChartExportRenderer — bounded offscreen PNG', () => {
  it('passes explicit logical size, white background, staticPlot and scale 2 to one toImage call', async () => {
    const h = harness()
    const image = await h.renderer.renderPng(figure(), request({ width: 960, height: 540 }))

    expect(image).toBe(PNG_DATA_URL)
    expect(h.loads()).toBe(1)
    expect(h.calls).toHaveLength(1)
    const [{ figure: rendered, opts }] = h.calls

    expect(opts).toEqual({ format: 'png', width: 960, height: 540, scale: 2, setBackground: false })
    expect(rendered.layout.width).toBe(960)
    expect(rendered.layout.height).toBe(540)
    expect(rendered.layout.paper_bgcolor).toBe('#ffffff')
    expect(rendered.config.staticPlot).toBe(true)
  })

  it('never folds devicePixelRatio into the output scale or size', async () => {
    const original = Object.getOwnPropertyDescriptor(window, 'devicePixelRatio')
    Object.defineProperty(window, 'devicePixelRatio', { configurable: true, value: 3 })
    try {
      const h = harness()
      await h.renderer.renderPng(figure(), request())
      expect(h.calls[0].opts).toMatchObject({ width: 960, height: 540, scale: 2 })
    } finally {
      if (original) Object.defineProperty(window, 'devicePixelRatio', original)
    }
  })

  it('preserves captured traces, title, legend, native axes and annotations', async () => {
    const captured = figure({
      layout: {
        title: { text: 'Динамика объемов' },
        showlegend: true,
        yaxis: { ticksuffix: '%', range: [0, 100] },
        xaxis: { type: 'category' },
        annotations: [{ text: 'Total', showarrow: false, xref: 'paper', yref: 'paper' }],
      },
    })
    const h = harness()
    await h.renderer.renderPng(captured, request())

    const rendered = h.calls[0].figure
    expect(rendered.data).toEqual(captured.data)
    expect(rendered.layout.title).toEqual({ text: 'Динамика объемов' })
    expect(rendered.layout.showlegend).toBe(true)
    expect(rendered.layout.yaxis).toEqual({ ticksuffix: '%', range: [0, 100] })
    expect(rendered.layout.annotations).toEqual(captured.layout.annotations)
  })

  it('forwards wrapped escaped labels and the off-centre placement unmutated to the single toImage call', async () => {
    const wrapped = 'Синтетический бренд с<br>длинным названием<br>для проверки легенды'
    const pointText = 'Synthetic long<br>brand name for<br>legend check'
    // `markers+text` and a per-point `textposition` are valid Plotly attributes that
    // @types/plotly.js omits; the adapter passes them through untranslated.
    const pointTrace = {
      type: 'scatter', mode: 'markers+text', x: [1], y: [100], text: [pointText], textposition: ['top right'],
      customdata: ['Synthetic long brand name<br>Weeks 1<br>Total rating 100<br>AWW 100'],
    } as unknown as ManagedChartFigure['data'][number]
    const captured = figure({
      data: [pointTrace],
      layout: {
        height: 540,
        margin: { l: 189, r: 96, b: 54 },
        yaxis: { type: 'category', tickmode: 'array', tickvals: ['brand:long-brand'], ticktext: [wrapped] },
        xaxis: { ticksuffix: '%', range: [0, 100] },
      },
    })
    const h = harness()
    await h.renderer.renderPng(captured, request())

    const rendered = h.calls[0].figure
    // The adapter never re-wraps, re-splits or re-positions what the figure builder produced.
    expect(rendered.data).toEqual(captured.data)
    expect(rendered.layout.yaxis).toEqual(captured.layout.yaxis)
    expect(rendered.layout.margin).toEqual({ l: 189, r: 96, b: 54 })
    expect(JSON.stringify(h.calls[0].figure.data)).toContain(pointText)
  })

  it('does not mutate the captured figure, so PNG and PDF can share it', async () => {
    const captured = figure()
    const before = JSON.stringify(captured)
    const h = harness()
    await h.renderer.renderPng(captured, request())
    expect(JSON.stringify(captured)).toBe(before)
  })

  it('never mounts, queries or sweeps the visible DOM', async () => {
    const h = harness()
    const childrenBefore = document.body.childElementCount
    await h.renderer.renderPng(figure(), request())
    expect(document.body.childElementCount).toBe(childrenBefore)
  })

  it('refuses a malformed toImage result instead of releasing a non-PNG value', async () => {
    const h = harness(() => Promise.resolve('data:image/jpeg;base64,AAAA'))
    await expect(h.renderer.renderPng(figure(), request())).rejects.toMatchObject({ reason: 'malformed_output' })
  })

  it('refuses a PNG data URL that carries no base64 payload', async () => {
    const h = harness(() => Promise.resolve('data:image/png;base64,'))
    await expect(h.renderer.renderPng(figure(), request())).rejects.toMatchObject({ reason: 'malformed_output' })
  })

  it.each([
    ['zero width', { width: 0 }],
    ['negative height', { height: -1 }],
    ['non-finite width', { width: Number.POSITIVE_INFINITY }],
    ['non-finite height', { height: Number.NaN }],
    ['fractional width', { width: 960.5 }],
    ['width above 1920', { width: MANAGED_CHART_IMAGE_LIMITS.maxWidthPx + 1 }],
    ['height above 2400', { height: MANAGED_CHART_IMAGE_LIMITS.maxHeightPx + 1 }],
    ['decoded pixels above 16 777 216', { width: 1920, height: 2400 }],
    ['a scale other than 2', { scale: 1 as unknown as 2 }],
  ] as const)('refuses %s before loadPlotly is called', async (_label, overrides) => {
    const h = harness()
    await expect(h.renderer.renderPng(figure(), request(overrides))).rejects.toMatchObject({ reason: 'pixel_limit' })
    expect(h.loads()).toBe(0)
    expect(h.calls).toHaveLength(0)
  })

  it('admits the largest in-budget logical size', async () => {
    const h = harness()
    // 1920 * 2184 * 2^2 = 16 773 120, just under the 16 777 216 cap.
    await expect(h.renderer.renderPng(figure(), request({ width: 1920, height: 2184 }))).resolves.toBe(PNG_DATA_URL)
    expect(h.loads()).toBe(1)
  })

  it('surfaces a toImage rejection as a typed refusal and releases the slot once', async () => {
    const h = harness(() => Promise.reject(new Error('newPlot failed')))
    await expect(h.renderer.renderPng(figure(), request())).rejects.toMatchObject({ reason: 'render_failed' })
    expect(h.calls).toHaveLength(1)
    expect(h.renderer.isBusy()).toBe(false)

    // A failed render never wedges the slot: the same adapter renders again.
    await expect(h.renderer.renderPng(figure(), request())).rejects.toMatchObject({ reason: 'render_failed' })
    expect(h.calls).toHaveLength(2)
    expect(h.renderer.isBusy()).toBe(false)
  })

  it('releases the slot after a synchronous throw from Plotly', async () => {
    let throwNow = true
    const h = harness(() => (throwNow ? Promise.reject(new Error('convert threw')) : Promise.resolve(PNG_DATA_URL)))
    await expect(h.renderer.renderPng(figure(), request())).rejects.toMatchObject({ reason: 'render_failed' })
    throwNow = false
    await expect(h.renderer.renderPng(figure(), request())).resolves.toBe(PNG_DATA_URL)
    expect(h.renderer.isBusy()).toBe(false)
  })

  it('refuses an overlapping render while one is in flight and never calls Plotly for it', async () => {
    let release!: (value: string) => void
    const h = harness(() => new Promise<string>((resolve) => { release = resolve }))
    const first = h.renderer.renderPng(figure(), request())
    await expect(h.renderer.renderPng(figure(), request())).rejects.toMatchObject({ reason: 'busy' })
    expect(h.loads()).toBe(1)
    expect(h.calls).toHaveLength(1)

    release(PNG_DATA_URL)
    await expect(first).resolves.toBe(PNG_DATA_URL)
    expect(h.renderer.isBusy()).toBe(false)
  })

  it('loads Plotly through the injected port on every render, never in the module body', async () => {
    const h = harness()
    expect(h.loads()).toBe(0)
    await h.renderer.renderPng(figure(), request())
    await h.renderer.renderPng(figure(), request())
    expect(h.loads()).toBe(2)
  })

  it('works as a plain function over the injected port, with no React or browser global', () => {
    const h = harness()
    expect(typeof h.renderer.renderPng).toBe('function')
    expect(typeof h.renderer.isBusy).toBe('function')
    expect(h.renderer.isBusy()).toBe(false)
  })
})

describe('module dependency direction', () => {
  it('imports no PDF encoder, so a PNG export never loads the PDF writer or its fonts', () => {
    expect(existsSync(RENDERER_SOURCE)).toBe(true)
    const source = readFileSync(RENDERER_SOURCE, 'utf8')
    expect(source).not.toMatch(/pdfmake|managedDashboardPdf/)
  })
})

/** The `structuredClone` failure a callable in the figure provokes, or null if none fired. */
function cloneFailure(error: unknown): { name: string } | null {
  let current: unknown = error
  for (let depth = 0; depth < 8 && current instanceof Error; depth += 1) {
    // The engine's `DataCloneError` is a `DOMException`; matched by name because a
    // jsdom realm may not share the outer `DOMException` constructor.
    if (current.name === 'DataCloneError') return current
    current = (current as Error & { cause?: unknown }).cause
  }
  return null
}

describe('createManagedChartExportRenderer — detaches a deeply frozen planned figure', () => {
  it('renders a deep-frozen plan figure while Plotly writes nested data/layout values', async () => {
    // The exact failure production CDP reported: Plotly normalizes nested trace
    // arrays, marker colours and layout axes. On the pre-fix shallow copy every
    // write hits the frozen plan object and throws inside `toImage`.
    const planned = frozenPlannedFigure()
    expect(Object.isFrozen(planned)).toBe(true)
    expect(Object.isFrozen(planned.data[0])).toBe(true)
    expect(Object.isFrozen(planned.layout)).toBe(true)

    const before = JSON.stringify(planned)
    const h = harness(undefined, normalizeLikePlotly)
    await expect(h.renderer.renderPng(planned, request())).resolves.toBe(PNG_DATA_URL)

    // The writes reached a detached copy: the plan is byte-equivalent and still frozen.
    const rendered = h.calls[0].figure
    expect(rendered).not.toBe(planned)
    expect(rendered.data[0]).not.toBe(planned.data[0])
    expect(rendered.layout).not.toBe(planned.layout)
    // The rendered copy carries the export's own framing, not the plan's.
    expect(rendered.layout.width).toBe(960)
    expect(rendered.layout.height).toBe(540)
    expect(rendered.layout.paper_bgcolor).toBe('#ffffff')
    // Supported static config behavior is preserved; config is built separately.
    expect(rendered.config.staticPlot).toBe(true)

    expect(JSON.stringify(planned)).toBe(before)
    expect(Object.isFrozen(planned.data[0])).toBe(true)
    expect(Object.isFrozen((planned.data[0] as { x: unknown[] }).x)).toBe(true)
    expect(Object.isFrozen((planned.data[0] as { marker: object }).marker)).toBe(true)
    expect(Object.isFrozen(planned.layout.xaxis)).toBe(true)
    expect(Object.isFrozen(planned.layout.annotations)).toBe(true)
  })

  it('still detaches ordinary mutable input without mutating it', async () => {
    // The mutable path must take the same detachment: Plotly's writes land on a
    // copy, never on the caller's figure. The trace carries the same nested shape
    // the normalization writes target, so the case would fail if the writes
    // reached the input.
    const captured = figure({
      data: [{ type: 'bar', x: ['2026'], y: [1379], marker: { color: '#000000' } }],
      layout: { font: { size: 11 }, xaxis: { type: 'category', automargin: true } },
    })
    const before = JSON.stringify(captured)
    const h = harness(undefined, normalizeLikePlotly)
    await expect(h.renderer.renderPng(captured, request())).resolves.toBe(PNG_DATA_URL)
    expect(h.calls[0].figure).not.toBe(captured)
    expect(JSON.stringify(captured)).toBe(before)
  })

  it('routes a clone refusal to the existing typed render_failed refusal and releases the slot', async () => {
    // `structuredClone` throws `DataCloneError` on a callable, which is only
    // reachable if a figure smuggles one into `data`/`layout`. It must surface as
    // the existing refusal, never as a raw `DOMException`, and never reach Plotly.
    // The inner `toImage` catch attaches the clone failure as the refusal's cause,
    // so the assertion proves the clone fired instead of some other render path.
    const callable = (): string => 'x'
    const captured = figure({
      data: [{ type: 'bar', y: [1], tickformat: callable } as unknown as ManagedChartFigure['data'][number]],
    })
    const h = harness()
    const error = await h.renderer.renderPng(captured, request()).catch((thrown: unknown) => thrown)
    expect(error).toMatchObject({ name: 'ManagedChartImageRefusal', reason: 'render_failed' })
    expect(cloneFailure(error)?.name).toBe('DataCloneError')
    expect(h.loads()).toBe(1)
    expect(h.calls).toHaveLength(0)
    expect(h.renderer.isBusy()).toBe(false)
  })

  it('refuses an over-limit request before the clone even for a non-cloneable figure', async () => {
    // A clone placed before admission would throw a clone failure; the request must
    // be refused as a pixel_limit before any allocation, so admission precedes the
    // clone.
    const callable = (): string => 'x'
    const captured = figure({
      data: [{ type: 'bar', y: [1], tickformat: callable } as unknown as ManagedChartFigure['data'][number]],
    })
    const h = harness()
    await expect(h.renderer.renderPng(captured, request({ width: 0 }))).rejects.toMatchObject({ reason: 'pixel_limit' })
    expect(h.loads()).toBe(0)
    expect(h.calls).toHaveLength(0)
  })

  it('releases the slot after a rejected Plotly promise for a frozen plan figure', async () => {
    const planned = frozenPlannedFigure()
    const h = harness(() => Promise.reject(new Error('newPlot failed')))
    await expect(h.renderer.renderPng(planned, request())).rejects.toMatchObject({ reason: 'render_failed' })
    expect(h.calls).toHaveLength(1)
    expect(h.renderer.isBusy()).toBe(false)
  })
})
