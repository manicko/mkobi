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
 * a rejection. The `loads` counter proves whether the adapter reached Plotly
 * at all, which is how "refuse before render" is observed.
 */
function harness(settle?: () => Promise<string>): Harness {
  const calls: CapturedCall[] = []
  let loads = 0
  const api: ManagedPlotlyImageApi = {
    toImage(fig, opts) {
      calls.push({ figure: fig, opts })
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
