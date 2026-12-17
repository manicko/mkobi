import { afterEach, describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import type { Data, Layout } from 'plotly.js'
import type { Config } from 'plotly.js'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import type {
  ChartResult,
  GroupIdentity,
  ProfileScatter,
  QueryWeekScope,
  ScatterPoint,
  TypedRow,
} from '../../../../shared/types/managedDashboard.types'
import {
  brandGroupId,
  POOLED_OTHERS_GROUP_ID,
} from '../../../../shared/types/managedDashboard.types'
import { COMPARISON_LINE_COLOR, convertManagedChartPresentation } from './managedChartConversion'
import { MANAGED_SCREEN_FIGURE_TYPE } from './managedChartFigureType'
import { groupRowPitch } from './managedChartV2Figure'
import { pairFramesFor } from '../managed/managedDashboardPairFrames'
import axiosInstance from '../../../../shared/api/axiosInstance'

// The renderer's only boundary is the Plotly wrapper; capture exactly what it
// receives so the conversion (typed traces/layout) stays under test.
const plotProps = vi.hoisted(() => ({
  last: null as {
    data: Data[]
    layout: Partial<Layout>
    config?: Partial<Config>
    onRelayout?: (event: Record<string, unknown>) => void
  } | null,
  /** How many times the wrapper rendered: the loop guard is a "no re-render" fact. */
  renders: 0,
}))

vi.mock('./PlotlyChart', () => ({
  PlotlyChart: ({ data, layout, config, onRelayout }: {
    data: Data[]
    layout: Partial<Layout>
    config?: Partial<Config>
    onRelayout?: (event: Record<string, unknown>) => void
  }) => {
    plotProps.last = { data, layout, config, onRelayout }
    plotProps.renders += 1
    return <div data-testid="plotly-stub" />
  },
}))

import { ManagedChartRenderer } from './ManagedChartRenderer'

const v2 = { paletteId: 'D', dimensionMode: 'brand' } as const

// ---------------------------------------------------------------------------
// Independent literal presentation fixtures.
//
// These are LITERAL accepted-B04 result objects, authored by hand to the exact
// values in the task contract. They are deliberately NOT produced by the
// production converters, so a converter change can never silently agree with
// its own expectation. Each fixture is a plain object literal: the expected
// trace values are written next to it, never derived from a converter call.
// ---------------------------------------------------------------------------

const BRAND_A: GroupIdentity = { kind: 'brand', value: 'A', id: brandGroupId('A'), label: 'A' }
const BRAND_B: GroupIdentity = { kind: 'brand', value: 'B', id: brandGroupId('B'), label: 'B' }
const BRAND_OTHERS: GroupIdentity = {
  kind: 'brand',
  value: 'OTHERS',
  id: brandGroupId('OTHERS'),
  label: 'OTHERS',
}
const POOLED: GroupIdentity = { kind: 'others', value: null, id: POOLED_OTHERS_GROUP_ID, label: 'OTHERS' }

function chart(overrides: Partial<PackageChartDefinition> = {}): PackageChartDefinition {
  return {
    id: 'c',
    code: 'X',
    title: 'Chart',
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
    ...overrides,
  }
}

function scope(overrides: Partial<ChartResult['scope']> = {}): ChartResult['scope'] {
  return {
    audience: null,
    category: null,
    advertisers: [],
    date_start: null,
    date_end: null,
    profile_year: null,
    iso_year: null,
    iso_week_start: null,
    iso_week_end: null,
    current_partial_week: false,
    active_week_threshold: null,
    weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    ...overrides,
  }
}

function result(overrides: Partial<ChartResult> = {}): ChartResult {
  return {
    chart_id: 'c',
    status: 'complete',
    scope: scope(),
    groups: [],
    rows: [],
    comparisons: [],
    annotations: [],
    scatter_points: [],
    scatter_summaries: [],
    true_row_count: 0,
    returned_row_count: 0,
    unavailable_reason: null,
    ...overrides,
  }
}

function row(
  key: Record<string, string | number | null>,
  values: TypedRow['values'],
): TypedRow {
  return { key, values }
}

function renderFigure(chartDef: PackageChartDefinition, chartResult: ChartResult) {
  const view = render(<ManagedChartRenderer chart={chartDef} result={chartResult} />)
  const figure = plotProps.last
  if (!figure) throw new Error('the Plotly stub was not rendered')
  return { figure, view }
}

/** Render the marked V2 path and capture exactly what reaches the Plotly boundary. */
function renderFigureV2(
  chartDef: PackageChartDefinition,
  chartResult: ChartResult,
  replacePngModeBarButton = false,
) {
  const view = render(
    <ManagedChartRenderer
      chart={chartDef}
      result={chartResult}
      v2={v2}
      replacePngModeBarButton={replacePngModeBarButton}
    />,
  )
  const figure = plotProps.last
  if (!figure) throw new Error('the Plotly stub was not rendered')
  return { figure, view }
}

/**
 * A controllable ResizeObserver: the tests drive the entries a real host would emit.
 *
 * Each instance records the target it observes; the newest instance is the one
 * the renderer's current effect owns, so `emit` behaves like a real observer
 * callback for whichever observer is alive.
 */
const observer = vi.hoisted(() => {
  const instances: Array<{
    callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void
    observer: ResizeObserver
    targets: Element[]
  }> = []
  return {
    instances,
    reset() { instances.length = 0 },
    emit(width: number, height: number) {
      const current = instances.at(-1)
      current?.callback([{ contentRect: { width, height } }])
    },
  }
})

describe('the renderer reports its measured content host width (task 160g)', () => {
  beforeEach(() => {
    observer.reset()
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: (typeof observer.instances)[number]
      constructor(callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void) {
        this.entry = { callback, observer: this, targets: [] }
        observer.instances.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets = this.entry.targets.filter((item) => item !== target) }
      disconnect() { this.entry.targets = [] }
    })
  })
  afterEach(() => { vi.unstubAllGlobals() })

  const definition = () => chart({
    id: 'duration-mix', code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
    segment_field: 'duration_seconds', denominator: 'display_group', segment_labels: 'percent',
  })
  const chartResult = () => result({
    groups: [BRAND_A],
    rows: [row({ group: BRAND_A.id, segment: '10' }, { value: { value: 100, reason: null }, share: { value: 1, reason: null } })],
  })

  it('emits the rounded host width once per change, keyed by the declared chart id', () => {
    const onContentWidth = vi.fn()
    render(<ManagedChartRenderer chart={definition()} result={chartResult()} v2={v2} onContentWidth={onContentWidth} />)
    act(() => observer.emit(627.4, 460))
    expect(onContentWidth).toHaveBeenLastCalledWith('duration-mix', 627)
    // The same rounded width is a no-op: the accepted measurement is deduplicated.
    act(() => observer.emit(627.2, 460))
    expect(onContentWidth).toHaveBeenCalledTimes(1)
    act(() => observer.emit(894, 460))
    expect(onContentWidth).toHaveBeenLastCalledWith('duration-mix', 894)
    expect(onContentWidth).toHaveBeenCalledTimes(2)
    // A collapsing host reports zero: never a real width, so it is ignored.
    act(() => observer.emit(0, 460))
    act(() => observer.emit(Number.NaN, 460))
    expect(onContentWidth).toHaveBeenCalledTimes(2)
  }, 30_000)

  it('never fires for a V1/unmanaged plot', () => {
    const onContentWidth = vi.fn()
    render(<ManagedChartRenderer chart={definition()} result={chartResult()} onContentWidth={onContentWidth} />)
    expect(observer.instances).toHaveLength(0)
    expect(onContentWidth).not.toHaveBeenCalled()
  })
})

describe('screen geometry follows the measured width (task 162 recheck)', () => {
  /** The ordinary shape the recheck measured: thirty brands with a two-line name. */
  function ordinary30(): ProfileScatter {
    const groups = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand',
      id: brandGroupId(`ordinary-${index}`),
      value: String(index),
      label: `Обычный бренд ${index + 1} компании`,
    }))
    return {
      year: 2026, x_center: { value: 7.5, reason: null }, y_center: { value: 100, reason: null },
      points: groups.map((group, index) => ({
        group,
        observed_weeks: 1 + (index % 14),
        total_rating: 100 + index * 30,
        aww: 10 + ((index * 7) % 90),
      })),
    }
  }

  const scatterDefinition = () => chart({
    id: 'weekly-weight-scatter', code: 'G11', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks',
  })

  /**
   * The figure the real builder produces at a measured width, independent of the
   * adapter: a content request, as the screen sends, bounded by the declared frame
   * of the current rendering.
   */
  function builtAt(width: number) {
    return convertManagedChartPresentation(
      scatterDefinition(), result({ profile_scatter: ordinary30() }), { ...v2, viewport: { width, sizing: 'content' } },
    ).figure
  }

  /** Every label of the ordinary fixture actually drawn by a figure. */
  function drawnLabels(figure: { layout: unknown }): number {
    const annotations = (figure.layout as {
      annotations?: Array<{ showarrow?: boolean; text?: string | number }>
    }).annotations ?? []
    return annotations.filter((annotation) => annotation.showarrow === false
      && typeof annotation.text === 'string' && annotation.text.includes('Обычный')).length
  }


  beforeEach(() => {
    observer.reset()
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: (typeof observer.instances)[number]
      constructor(callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void) {
        this.entry = { callback, observer: this, targets: [] }
        observer.instances.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets = this.entry.targets.filter((item) => item !== target) }
      disconnect() { this.entry.targets = [] }
    })
  })

  afterEach(() => { vi.unstubAllGlobals() })

  it('shrinks a previously grown figure back to compact geometry when the card widens again', () => {
    render(<ManagedChartRenderer chart={scatterDefinition()} result={result({ profile_scatter: ordinary30() })} v2={v2} />)

    // At 1366 the re-repair placement fits all thirty names in the compact 460 px
    // default, so this width needs no growth; every label is still drawn.
    act(() => observer.emit(1366, 1096))
    expect(plotProps.last?.layout.width).toBe(1366)
    expect(plotProps.last?.layout.height).toBe(460)
    expect(drawnLabels(plotProps.last!)).toBe(30)

    // The very same card is widened. The enlarged height is NOT fed back as a new
    // sizing request, so the builder rediscovers the compact frame at 1920 — the
    // figure shrinks to exactly the independent builder's geometry for that width.
    act(() => observer.emit(1920, 1096))
    expect(plotProps.last?.layout.width).toBe(1920)
    expect(plotProps.last?.layout.height).toBe(460)
    const wide = builtAt(1920)
    expect(drawnLabels(wide)).toBe(30)
    expect(plotProps.last?.layout.annotations).toEqual(wide.layout.annotations)

    // Narrowing again must not accumulate height either: it settles at that
    // width's own honest geometry — every label placed, inside the 2400 px bound —
    // never at a height carried over from the previous enlarged frame.
    act(() => observer.emit(742, 1096))
    expect(plotProps.last?.layout.width).toBe(742)
    expect(plotProps.last?.layout.height ?? Number.POSITIVE_INFINITY).toBeLessThanOrEqual(2400)
    expect(drawnLabels(plotProps.last!)).toBe(30)
    expect(drawnLabels(builtAt(742))).toBe(30)
  }, 30_000)

  it('never pins the old enlarged height while keeping every label of a previously limited card', () => {
    // The host still reports the old 1920 x 2536 enlarged frame. The old height is
    // never fed back as a new sizing request: at this width the thirty two-line
    // labels are placed in the compact 460 px default, so the card both shrinks and
    // loses no label.
    render(<ManagedChartRenderer chart={scatterDefinition()} result={result({ profile_scatter: ordinary30() })} v2={v2} />)
    act(() => observer.emit(1920, 2536))
    expect(plotProps.last?.layout.width).toBe(1920)
    expect(plotProps.last?.layout.height).toBe(460)
    expect(drawnLabels(plotProps.last!)).toBe(30)

    // A still-wider card keeps discovering at the measured width instead of
    // carrying the reported 2536 px into the builder.
    act(() => observer.emit(2560, 2536))
    expect(plotProps.last?.layout.width).toBe(2560)
    expect(plotProps.last?.layout.height).toBe(460)
    expect(drawnLabels(plotProps.last!)).toBe(30)
  }, 30_000)

  it('settles a caller-supplied figure frame as the ceiling, not as a pinned height', () => {
    // An EXACT frame is a caller's own authoring (a fixed export frame), so it is
    // never re-sized by a host measurement: 960 x 1200 stays the frame, and every
    // one of the thirty names is placed inside it.
    const definition = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const chartResult = result({ profile_scatter: ordinary30() })
    render(<ManagedChartRenderer chart={definition} result={chartResult} v2={{ ...v2, viewport: { width: 960, height: 1200 } }} />)
    act(() => observer.emit(960, 1200))
    expect(plotProps.last?.layout.width).toBe(960)
    expect(plotProps.last?.layout.height).toBe(1200)
    expect(drawnLabels(plotProps.last!)).toBe(30)

    // Same width, fewer names: the frame settles strictly inside the caller's own
    // bound (the compact 460 px default), never at the pinned 1200 px.
    const fewNames: ProfileScatter = {
      ...ordinary30(),
      points: ordinary30().points.slice(0, 8),
    }
    const settle = (width: number) => convertManagedChartPresentation(
      definition, result({ profile_scatter: fewNames }), { ...v2, viewport: { width, height: 1200, sizing: 'content' } },
    ).figure
    const rendered = settle(960)
    expect(rendered.layout.width).toBe(960)
    expect(rendered.layout.height).toBe(460)
    expect(drawnLabels(rendered)).toBe(8)
  })

  it('settles a returning width at its own honest label geometry', () => {
    render(<ManagedChartRenderer chart={scatterDefinition()} result={result({ profile_scatter: ordinary30() })} v2={v2} />)
    // Wide: every label is placed in the compact 460 px default.
    act(() => observer.emit(1920, 460))
    expect(plotProps.last?.layout.width).toBe(1920)
    expect(plotProps.last?.layout.height).toBe(460)
    expect(drawnLabels(plotProps.last!)).toBe(30)

    // Narrow again: at this width the labels still all fit, inside the 2400 px
    // bound, never at the wide geometry it came from or a carried-over height.
    act(() => observer.emit(960, 460))
    expect(plotProps.last?.layout.width).toBe(960)
    expect(plotProps.last?.layout.height ?? Number.POSITIVE_INFINITY).toBeLessThanOrEqual(2400)
    expect(drawnLabels(plotProps.last!)).toBe(30)
    expect(drawnLabels(builtAt(960))).toBe(30)
    expect(drawnLabels(convertManagedChartPresentation(
      scatterDefinition(), result({ profile_scatter: ordinary30() }), { ...v2, viewport: { width: 960, height: 2536, sizing: 'content' } },
    ).figure)).toBe(30)
  }, 30_000)

  it('makes no analytical request while the card resizes', () => {
    // A negative control: the transport the dashboard data hooks would use is
    // spied, so an accidental analytical fetch from a resize cannot pass silently.
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const readSpy = vi.spyOn(axiosInstance, 'get')
    const xhrOpen = vi.spyOn(XMLHttpRequest.prototype, 'open')
    render(<ManagedChartRenderer chart={scatterDefinition()} result={result({ profile_scatter: ordinary30() })} v2={v2} />)
    act(() => observer.emit(1366, 1096))
    act(() => observer.emit(1920, 1096))
    act(() => observer.emit(742, 1096))
    // Geometry is presentation only: the resize reaches the figure and nothing else.
    expect(plotProps.last?.layout.width).toBe(742)
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(readSpy).not.toHaveBeenCalled()
    expect(xhrOpen).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
    readSpy.mockRestore()
    xhrOpen.mockRestore()
  }, 30_000)
})

/**
 * Task 162 round-3 repair: the screen requests an intrinsic size for the
 * MEASURED width and never promotes a computed height into a ceiling.
 *
 * `settledFrame` used to hand the builder the declared frame of the current
 * rendering (the default-width compiler output) as a `content` ceiling, so a
 * real 390 px screen — a 332 px content width — was capped at the 1096 px that
 * the fallback width happened to need and settled as a typed `label_layout_limit`
 * with zero labels, although the same width fits all thirty at 1748 px.
 */
describe('screen geometry requests the measured width only (task 162 repair)', () => {
  /** The ordinary shape the review measured: thirty brands with a two-line name. */
  function ordinary30(): ProfileScatter {
    const groups = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand',
      id: brandGroupId(`ordinary-${index}`),
      value: String(index),
      label: `Обычный бренд ${index + 1} компании`,
    }))
    return {
      year: 2026, x_center: { value: 7.5, reason: null }, y_center: { value: 100, reason: null },
      points: groups.map((group, index) => ({
        group,
        observed_weeks: 1 + (index % 14),
        total_rating: 100 + index * 30,
        aww: 10 + ((index * 7) % 90),
      })),
    }
  }

  const scatterDefinition = () => chart({
    id: 'weekly-weight-scatter', code: 'G11', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks',
  })
  const scatterResult = () => result({ profile_scatter: ordinary30() })

  /** Every label of the ordinary fixture actually drawn by a figure. */
  function drawnLabels(figure: { layout: unknown } | null): number {
    const annotations = (figure?.layout as {
      annotations?: Array<{ showarrow?: boolean; text?: string | number }>
    } | undefined)?.annotations ?? []
    return annotations.filter((annotation) => annotation.showarrow === false
      && typeof annotation.text === 'string' && annotation.text.includes('Обычный')).length
  }

  /** The independent builder's figure for one explicit request, without the adapter. */
  function builtWith(width: number, height?: number) {
    return convertManagedChartPresentation(
      scatterDefinition(), scatterResult(),
      { ...v2, viewport: height === undefined
        ? { width, sizing: 'content' }
        : { width, height, sizing: 'content' } },
    ).figure
  }

  /** The independent builder's figure for any chart/result at an explicit request. */
  function builtWithFor(
    definition: PackageChartDefinition, chartResult: ChartResult, width: number, height: number,
    sizing: 'fixed' | 'content' = 'content',
  ) {
    return convertManagedChartPresentation(
      definition, chartResult, { ...v2, viewport: { width, height, sizing } },
    ).figure
  }

  beforeEach(() => {
    observer.reset()
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: (typeof observer.instances)[number]
      constructor(callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void) {
        this.entry = { callback, observer: this, targets: [] }
        observer.instances.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets = this.entry.targets.filter((item) => item !== target) }
      disconnect() { this.entry.targets = [] }
    })
  })

  afterEach(() => { vi.unstubAllGlobals() })

  it('places all thirty labels at a 332 px content width on a 390 px screen, with no false 1096 cap', () => {
    // Pre-fix witness (measured on the unchanged code with the same fixture):
    //   { width: 332, height: 1096, sizing: 'content' }    -> height 1096,  0 labels
    // The screen path produced exactly that: the 1096 px the fallback width needed
    // came back as a ceiling, so the card reported a typed limit with no labels.
    render(<ManagedChartRenderer chart={scatterDefinition()} result={scatterResult()} v2={v2} />)
    const before = plotProps.last?.layout.height
    act(() => observer.emit(332, 460))

    // The measured width is the whole request: no promoted 1096 / stale 460 cap. The
    // accepted height is the tallest label row's own geometry (2074 px: the first ladder
    // entry that holds all thirty two-line labels in the single legal column).
    expect(plotProps.last?.layout.width).toBe(332)
    expect(plotProps.last?.layout.height).toBeLessThanOrEqual(2400)
    expect(plotProps.last?.layout.height).toBeGreaterThan(1096)
    expect(plotProps.last?.layout.height).not.toBe(before)
    // Every ordinary label is placed: no typed limit and nothing is hidden.
    expect(drawnLabels(plotProps.last)).toBe(30)
    expect(screen.getByTestId('managed-chart-weekly-weight-scatter')).toHaveAttribute('data-chart-state', 'ready')
    expect(screen.queryByTestId('managed-chart-state-weekly-weight-scatter')).not.toBeInTheDocument()
    // The drawn geometry is exactly the independent builder's for that width.
    expect(plotProps.last?.layout).toEqual(builtWith(332).layout)
  }, 30_000)


  it('widens then narrows again: the compact wide result returns and no height accumulates', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const readSpy = vi.spyOn(axiosInstance, 'get')
    const xhrOpen = vi.spyOn(XMLHttpRequest.prototype, 'open')
    render(<ManagedChartRenderer chart={scatterDefinition()} result={scatterResult()} v2={v2} />)

    // Narrow phone card first: the content needs its own tall geometry.
    act(() => observer.emit(332, 460))
    expect(plotProps.last?.layout.width).toBe(332)
    const narrowHeight = plotProps.last?.layout.height
    expect(narrowHeight).toBeGreaterThan(1096)
    expect(drawnLabels(plotProps.last)).toBe(30)

    // Widen: the enlarged narrow geometry is NOT fed back, so the card returns to
    // the compact wide result (all thirty labels in the default 460 px figure).
    act(() => observer.emit(1366, narrowHeight ?? 460))
    expect(plotProps.last?.layout.width).toBe(1366)
    expect(plotProps.last?.layout.height).toBe(460)
    expect(drawnLabels(plotProps.last)).toBe(30)

    // Narrow again: that width's own honest geometry, never the wide compact frame
    // and never an accumulated height.
    act(() => observer.emit(332, 460))
    expect(plotProps.last?.layout.width).toBe(332)
    expect(plotProps.last?.layout.height).toBe(narrowHeight)
    expect(plotProps.last?.layout.height).toBeLessThanOrEqual(2400)
    expect(drawnLabels(plotProps.last)).toBe(30)


    // Geometry is presentation only: the resize reaches the figure and nothing else.
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(readSpy).not.toHaveBeenCalled()
    expect(xhrOpen).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
    readSpy.mockRestore()
    xhrOpen.mockRestore()
  }, 30_000)

  it('keeps an explicitly caller-authored frame as the effective ceiling', () => {
    // A caller's own frame is authored, not computed: it stays the bound the
    // discovery may not exceed, and its width stays authoritative. At 210 px no
    // thirty-label layout fits even the whole-figure limit (measured: 2400 px,
    // typed limit, zero labels), so a 600 px authored ceiling is a real bound.
    const authored = chart({ id: 'authored-frame', code: 'G11', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const ceilingResult = result({ profile_scatter: ordinary30() })
    render(<ManagedChartRenderer chart={authored} result={ceilingResult} v2={{ ...v2, viewport: { width: 600, height: 600, sizing: 'content' } }} />)
    act(() => observer.emit(210, 600))
    expect(plotProps.last?.layout.width).toBe(210)
    expect(plotProps.last?.layout.height).toBe(600)
    expect(drawnLabels(plotProps.last)).toBe(0)
    expect(drawnLabels(plotProps.last)).toBe(drawnLabels(builtWithFor(authored, ceilingResult, 210, 600)))
  }, 30_000)
})

describe('logical viewport adapter (task 162)', () => {
  beforeEach(() => {
    observer.reset()
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: (typeof observer.instances)[number]
      constructor(callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void) {
        this.entry = { callback, observer: this, targets: [] }
        observer.instances.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets = this.entry.targets.filter((item) => item !== target) }
      disconnect() { this.entry.targets = [] }
    })
  })

  afterEach(() => { vi.unstubAllGlobals() })

  it('observes the plot host once and feeds the measured content size into the figure input', () => {
    const chartDef = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const chartResult = result({ profile_scatter: { year: 2024, points: [], x_center: { value: 7.5, reason: null }, y_center: { value: 0, reason: null } } })
    render(<ManagedChartRenderer chart={chartDef} result={chartResult} v2={v2} />)
    expect(observer.instances).toHaveLength(1)
    expect(observer.instances[0].targets).toHaveLength(1)
    const host = screen.getByTestId('managed-chart-plot-c')
    expect(observer.instances[0].targets[0]).toBe(host)

    act(() => observer.emit(742, 300))
    // The measured viewport reaches the figure input: the host's content width
    // is the authority and the figure settles inside the declared frame. The
    // reported 300 px is the previous figure's height, so it never becomes the
    // new geometry: an empty scatter discovers the compact default at 742 instead
    // of pinning the stale 300 px (task 162 recheck).
    expect(plotProps.last?.layout.width).toBe(742)
    expect(plotProps.last?.layout.height).toBe(460)
  })

  it('ignores zero and non-finite measurements and dedupes an unchanged size', () => {
    const chartDef = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const chartResult = result({ profile_scatter: { year: 2024, points: [], x_center: { value: 7.5, reason: null }, y_center: { value: 0, reason: null } } })
    render(<ManagedChartRenderer chart={chartDef} result={chartResult} v2={v2} />)
    const declared = screen.getByTestId('managed-chart-plot-c').style.height
    const emit = observer.instances[0].callback

    // Zero and non-finite observations are never a viewport: the host keeps its
    // declared height and the adapter commits nothing.
    act(() => emit([{ contentRect: { width: 0, height: 320 } }]))
    act(() => emit([{ contentRect: { width: 742, height: 0 } }]))
    act(() => emit([{ contentRect: { width: Number.NaN, height: 320 } }]))
    act(() => emit([{ contentRect: { width: 742, height: Number.POSITIVE_INFINITY } }]))
    act(() => emit([{ contentRect: { width: -1, height: -1 } }]))
    expect(screen.getByTestId('managed-chart-plot-c').style.height).toBe(declared)

    // The first real measurement is accepted and re-derives the figure with that
    // width; repeating the same logical size is deduped.
    act(() => emit([{ contentRect: { width: 742, height: 460 } }]))
    const settled = plotProps.last
    act(() => emit([{ contentRect: { width: 742, height: 460 } }, { contentRect: { width: 742, height: 460 } }]))
    expect(plotProps.last).toBe(settled)
  })

  it('disconnects the observer on unmount', () => {
    const chartDef = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const chartResult = result({ profile_scatter: { year: 2024, points: [], x_center: { value: 7.5, reason: null }, y_center: { value: 0, reason: null } } })
    const { unmount } = render(<ManagedChartRenderer chart={chartDef} result={chartResult} v2={v2} />)
    const observed = observer.instances[0]
    expect(observed.targets).toHaveLength(1)
    unmount()
    expect(observed.targets).toHaveLength(0)
  })

  it('never observes or measures for a V1/unmanaged caller', () => {
    render(<ManagedChartRenderer chart={chart()} result={result()} />)
    expect(observer.instances).toHaveLength(0)
  })
})

describe('marked renderer admission', () => {
  it('renders a centres-only native plot without inventing a scatter point', () => {
    const chartDef = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const chartResult = result({
      status: 'empty', scope: scope({ profile_year: 2024 }),
      profile_scatter: { year: 2024, points: [], x_center: { value: 7.5, reason: null }, y_center: { value: 0, reason: null } },
    })
    const onState = vi.fn()
    render(<ManagedChartRenderer chart={chartDef} result={chartResult} v2={v2} onState={onState} />)
    expect(screen.getByTestId('plotly-stub')).toBeInTheDocument()
    expect(screen.getByText(/No visible points for this selection/)).toBeVisible()
    expect(plotProps.last).toMatchObject({ data: [], layout: { xaxis: { anchor: 'free', position: 0.5 }, yaxis: { anchor: 'free' } } })
    expect(onState).toHaveBeenCalledWith({ kind: 'profile_centres_only' })
  })

  it('keeps a nondrawable share out of Plotly when only its absolute value exists', () => {
    const chartDef = chart({ kind: 'share_bar', denominator: 'eligible_year' })
    const chartResult = result({ groups: [BRAND_A], rows: [
      row({ year: 2024, group: BRAND_A.id }, { value: { value: 7, reason: null }, share: { value: null, reason: 'zero_denominator' } }),
    ] })
    render(<ManagedChartRenderer chart={chartDef} result={chartResult} v2={v2} />)
    expect(screen.getByTestId('managed-chart-c')).toHaveAttribute('data-chart-state', 'zero_denominator')
    expect(screen.getByText('Unavailable: the denominator is zero')).toBeVisible()
    expect(screen.queryByTestId('plotly-stub')).not.toBeInTheDocument()
  })

  it('still draws a scatter whose label layout hit its limit, alongside the visible notice', () => {
    // Two coincident points and a tiny frame: the placer cannot fit every name,
    // so the state is a limitation — but the markers and hover must still draw.
    const chartDef = chart({ kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const groups = ['one', 'two', 'three'].map((id, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(id), value: id, label: `Синтетический бренд с очень длинным названием ${index}`,
    }))
    const chartResult = result({
      groups,
      profile_scatter: {
        year: 2025, x_center: { value: 4, reason: null }, y_center: { value: 75, reason: null },
        points: [
          { group: groups[0], observed_weeks: 4, total_rating: 300, aww: 75 },
          { group: groups[1], observed_weeks: 4, total_rating: 300, aww: 75 },
          { group: groups[2], observed_weeks: 8, total_rating: 800, aww: 100 },
        ],
      },
    })
    render(<ManagedChartRenderer chart={chartDef} result={chartResult} v2={{ ...v2, viewport: { width: 160, height: 120 } }} />)

    // The chart is drawable: the state attribute names the limitation, the plot
    // exists and Plotly receives the markers.
    const card = screen.getByTestId('managed-chart-c')
    expect(card).toHaveAttribute('data-chart-state', 'label_layout_limit')
    expect(screen.getByTestId('managed-chart-plot-c')).toBeInTheDocument()
    expect(screen.getByTestId('plotly-stub')).toBeInTheDocument()
    // Plotly receives the marker trace itself: no entity was hidden.
    expect(plotProps.last?.data[0]).toMatchObject({ mode: 'markers', x: [4, 4, 8] })
    expect((plotProps.last?.data[0] as { customdata?: unknown[] } | undefined)?.customdata).toHaveLength(3)
  })
})

describe('ManagedChartRenderer — G01 supplied segment and total labels', () => {
  it('retains the standalone title when card mode is toggled without mutating the converted layout', () => {
    const definition = chart({ title: 'A long chart title owned by its caller' })
    const fixture = result({ groups: [BRAND_A], rows: [row({ year: 2025, group: BRAND_A.id }, { value: { value: 10, reason: null } })] })
    const view = render(<ManagedChartRenderer chart={definition} result={fixture} />)
    expect(plotProps.last?.layout.title).toEqual({ text: definition.title })

    view.rerender(<ManagedChartRenderer chart={definition} result={fixture} showTitle={false} />)
    expect(plotProps.last?.layout.title).toEqual({ text: '' })
    view.rerender(<ManagedChartRenderer chart={definition} result={fixture} />)
    expect(plotProps.last?.layout.title).toEqual({ text: definition.title })
  })

  it('passes category-position totals and readable labels to Plotly without rounding plotted values', () => {
    const { figure } = renderFigure(chart({ show_totals: true }), result({
      groups: [BRAND_A],
      rows: [
        row({ year: 2025, group: BRAND_A.id }, { value: { value: 560.7500000000025, reason: null } }),
        row({ year: 2026, group: BRAND_A.id }, { value: { value: 0, reason: null } }),
      ],
      annotations: [
        { key: 'stack:year:2026', kind: 'stack_total', dimensions: { year: 2026 }, value: { value: null, reason: 'no_data' } },
        { key: 'stack:year:2025', kind: 'stack_total', dimensions: { year: 2025 }, value: { value: 999.5000000000025, reason: null } },
      ],
    }))

    expect(figure.layout.xaxis).toMatchObject({ categoryorder: 'array', categoryarray: ['2025', '2026'] })
    expect(figure.data[0]).toMatchObject({
      // The plotted marks keep full precision: only the drawn label and hover text are whole numbers.
      x: ['2025', '2026'], y: [560.7500000000025, 0],
      text: ['561', '0'], customdata: ['561', '0'],
    })
    expect(figure.layout.annotations).toMatchObject([
      { x: 1, yref: 'paper', text: 'Total unavailable: no data observed' },
      { x: 0, y: 999.5000000000025, text: '1\u202F000', hovertext: '1\u202F000' },
    ])
  })

  it('passes grouped whole labels, hover and axis ticks to Plotly while preserving raw marks', () => {
    const { figure } = renderFigure(
      chart({ id: 'fmt', code: 'G01', kind: 'grouped_bar' }),
      result({
        chart_id: 'fmt',
        groups: [BRAND_A],
        rows: [
          row({ year: 2025, group: BRAND_A.id }, { value: { value: 12345.6, reason: null } }),
        ],
      }),
    )
    expect(figure.data[0]).toMatchObject({
      x: ['brand:A'], y: [12345.6], text: ['12\u202F346'], customdata: ['12\u202F346'],
    })
    const axis = figure.layout.yaxis as { tickmode?: string; tickformat?: string; tickvals?: number[]; ticktext?: string[] }
    expect(axis.tickformat).toBeUndefined()
    expect(axis.tickmode).toBe('array')
    expect(axis.ticktext).toEqual(axis.tickvals?.map((value) => {
      const rounded = Math.sign(value) * Math.round(Math.abs(value)) + 0
      return rounded === 0 ? '0' : String(rounded).replace(/\B(?=(\d{3})+(?!\d))/g, '\u202F')
    }))
    expect(axis.ticktext?.some((text) => text.includes('\u202F'))).toBe(true)
  })

  it('passes V2 percentage labels and hover to Plotly with explicit percent ticks', () => {
    const { figure } = renderFigureV2(
      chart({ id: 'fmt-v2', code: 'G02', kind: 'share_bar', orientation: 'h', period: 'profile_year', segment_field: 'channel' }),
      result({
        chart_id: 'fmt-v2',
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: 'TV' }, { value: { value: 12345.6, reason: null }, share: { value: 0.34231, reason: null } }),
        ],
      }),
    )
    expect(figure.data[0]).toMatchObject({
      name: 'TV', y: [BRAND_A.id], text: ['34%'],
      customdata: ['A · TV<br>Value 12\u202F346<br>Share 34%'],
    })
    const x = (figure.data[0] as { x?: number[] }).x ?? []
    expect(x[0]).toBeCloseTo(34.231, 6)
    expect(figure.layout.yaxis).toMatchObject({ autorange: 'reversed', categoryarray: [BRAND_A.id] })
    expect(figure.layout.xaxis).toMatchObject({
      tickmode: 'array',
      tickvals: [0, 20, 40, 60, 80, 100],
      ticktext: ['0%', '20%', '40%', '60%', '80%', '100%'],
      range: [0, 100],
    })
    expect((figure.layout.xaxis as { ticksuffix?: string }).ticksuffix).toBeUndefined()
  })

  it('renders one stacked bar per group with the exact literal values', () => {
    const { figure } = renderFigure(
      chart({ id: 'annual-brand-volume', code: 'G01', kind: 'stacked_bar', show_totals: true }),
      result({
        chart_id: 'annual-brand-volume',
        groups: [BRAND_A, BRAND_B, POOLED],
        rows: [
          row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } }),
          row({ year: 2024, group: BRAND_B.id }, { value: { value: 200, reason: null } }),
          row({ year: 2024, group: POOLED.id }, { value: { value: 50, reason: null } }),
        ],
        true_row_count: 3,
        returned_row_count: 3,
        annotations: [{ key: 'stack:year:2024', kind: 'stack_total', dimensions: { year: 2024 }, value: { value: 777, reason: null } }],
      }),
    )
    expect(figure.data).toHaveLength(3)
    const [a, b, others] = figure.data as { name: string; y: number[] }[]
    expect(a.y).toEqual([100])
    expect(b.y).toEqual([200])
    expect(others.y).toEqual([50])
    expect(figure.layout.barmode).toBe('stack')
    expect(figure.data).toMatchObject([{ text: ['100'] }, { text: ['200'] }, { text: ['50'] }])
    expect(figure.layout.annotations).toMatchObject([{ x: 0, y: 777, text: '777' }])
  })
})

describe('ManagedChartRenderer — G11 scatter literal fixture', () => {
  const scatterPoints: ScatterPoint[] = [
    { group: BRAND_A, iso_year: 2025, x: { value: 2, reason: null }, y: { value: 100, reason: null }, active_weeks: { value: 2, reason: null } },
    { group: BRAND_B, iso_year: 2025, x: { value: null, reason: 'no_qualifying_weeks' }, y: { value: null, reason: 'no_defined_aww' }, active_weeks: { value: 0, reason: null } },
    { group: POOLED, iso_year: 2025, x: { value: 1, reason: null }, y: { value: 50, reason: null }, active_weeks: { value: 1, reason: null } },
    { group: BRAND_A, iso_year: 2024, x: { value: 1, reason: null }, y: { value: 60, reason: null }, active_weeks: { value: 1, reason: null } },
    { group: BRAND_B, iso_year: 2024, x: { value: 3, reason: null }, y: { value: 90, reason: null }, active_weeks: { value: 3, reason: null } },
    { group: POOLED, iso_year: 2024, x: { value: 2, reason: null }, y: { value: 40, reason: null }, active_weeks: { value: 2, reason: null } },
  ]

  const scatterResult = result({
    chart_id: 'weekly-weight-scatter',
    scope: scope({
      iso_year: 2025,
      iso_week_start: 1,
      iso_week_end: 12,
      current_partial_week: true,
      date_start: '2024-12-30', date_end: '2025-03-20',
      prior_date_start: '2024-01-01', prior_date_end: '2024-03-24',
    }),
    groups: [BRAND_A, BRAND_B, POOLED],
    scatter_points: scatterPoints,
    scatter_summaries: [
      { iso_year: 2025, mean_aww: { value: 75, reason: null }, mean_active_weeks: { value: 1, reason: null } },
      { iso_year: 2024, mean_aww: { value: 63.333, reason: null }, mean_active_weeks: { value: 2, reason: null } },
    ],
  })

  const scatterChart = chart({
    id: 'weekly-weight-scatter',
    code: 'G11',
    kind: 'scatter',
    period: 'current_iso_ytd',
    denominator: 'qualifying_weeks',
    prior_to_current_arrows: true,
  })

  it('draws prior and current marker traces with the supplied coordinates', () => {
    const { figure } = renderFigure(scatterChart, scatterResult)
    const markers = figure.data as (Data & { name?: string })[]
    // Prior year 2024 (three groups) then current 2025 excluding the undefined B.
    expect(markers).toHaveLength(2)
    const prior = markers[0] as unknown as { x: number[]; y: number[]; text: string[] }
    const current = markers[1] as unknown as { x: number[]; y: number[]; text: string[] }
    expect(prior.x).toEqual([1, 3, 2])
    expect(prior.y).toEqual([60, 90, 40])
    expect(current.x).toEqual([2, 1])
    expect(current.y).toEqual([100, 50])
    // Years are distinguished in the per-point names.
    expect(current.text).toContain('A (2025)')
    expect(prior.text).toContain('A (2024)')
  })

  it('draws an arrow only when both endpoints are numerical', () => {
    const { figure } = renderFigure(scatterChart, scatterResult)
    const arrowed = (figure.layout.annotations ?? []).filter((a) => a.showarrow)
    // A, B and pooled prior→current; B has no numerical current endpoint -> 2.
    expect(arrowed).toHaveLength(2)
    for (const arrow of arrowed) {
      expect(typeof arrow.x).toBe('number')
      expect(typeof arrow.ax).toBe('number')
    }
  })

  it('keeps one consistent color per group identity across both years', () => {
    const { figure } = renderFigure(scatterChart, scatterResult)
    const markers = figure.data as unknown as {
      marker: { color: string[] }
    }[]
    const priorColors = markers[0].marker.color
    const currentColors = markers[1].marker.color
    // A and pooled keep the same color; B is absent from the current trace.
    expect(priorColors[0]).toBe(currentColors[0])
    expect(priorColors[2]).toBe(currentColors[1])
  })

  it('renders two year-specific summary boxes with the supplied means', () => {
    const { figure, view } = renderFigure(scatterChart, scatterResult)
    const boxes = (figure.layout.annotations ?? []).filter(
      (a) => typeof a.text === 'string' && a.text.includes('mean AWW'),
    )
    expect(boxes).toHaveLength(2)
    const texts = boxes.map((box) => String(box.text))
    expect(texts.some((text) => text.startsWith('2025: mean AWW 75'))).toBe(true)
    expect(texts.some((text) => text.startsWith('2024: mean AWW 63'))).toBe(true)
    expect(boxes[0]).toMatchObject({ y: 1, yshift: 152, yanchor: 'top' })
    expect(boxes[1]).toMatchObject({ y: 1, yshift: 88, yanchor: 'top' })
    expect(view.getByTestId('managed-chart-plot-weekly-weight-scatter')).toHaveStyle({ height: '488px' })
    expect(view.getByTestId('managed-chart-weekly-weight-scatter').style.height).toBe('')
    expect(figure.data).toMatchObject([
      { name: '2024', showlegend: true, marker: { symbol: 'circle-open' } },
      { name: '2025', showlegend: true, marker: { symbol: 'circle' } },
    ])
  })

  it('shows an unavailable group reason and its known active 0 outside the marks', () => {
    const { figure, view } = renderFigure(scatterChart, scatterResult)
    expect(view.getByRole('list', { name: 'Unavailable chart points' })).toHaveTextContent(
      'B (2025): no defined average weekly weight; active weeks 0',
    )
    expect((figure.layout.annotations ?? []).some((annotation) => String(annotation.text).includes('active weeks 0'))).toBe(false)
  })

  it('renders long HTML-like unavailable labels as wrapping React text below the fixed-height plot', () => {
    const label = '<img src=x onerror=alert(1)> A very long brand label with no defined weekly weight'
    const group: GroupIdentity = { kind: 'brand', id: brandGroupId(label), value: label, label }
    const fixture = result({
      chart_id: 'long-note', scope: scope({ iso_year: 2025 }), groups: [group],
      scatter_points: [{ group, iso_year: 2025, x: { value: null, reason: 'no_qualifying_weeks' }, y: { value: null, reason: 'no_defined_aww' }, active_weeks: { value: 0, reason: null } }],
    })
    const { figure, view } = renderFigure(chart({ id: 'long-note', kind: 'scatter', period: 'current_iso_ytd' }), fixture)
    const list = view.getByRole('list', { name: 'Unavailable chart points' })
    const plot = view.getByTestId('managed-chart-plot-long-note')

    expect(list).toHaveTextContent(`${label} (2025): no defined average weekly weight; active weeks 0`)
    expect(list).toHaveStyle({ overflowWrap: 'anywhere' })
    expect(plot.nextElementSibling).toBe(list)
    expect(plot).toHaveStyle({ height: '320px' })
    expect(view.getByTestId('managed-chart-long-note').style.height).toBe('')
    expect(view.queryByRole('img')).not.toBeInTheDocument()
    expect(figure.data).toHaveLength(0)
  })

  it('never highlights a focal group', () => {
    const { figure } = renderFigure(scatterChart, scatterResult)
    const markers = figure.data as unknown as { marker: { size?: number | number[] } }[]
    for (const trace of markers) {
      expect(Array.isArray(trace.marker.size)).toBe(false)
    }
  })

  it('treats an all-undefined AWW result as unavailable, not a zero point', () => {
    const allUndefined = result({
      chart_id: 'weekly-weight-scatter',
      status: 'complete',
      scope: scope({ iso_year: 2025, iso_week_start: 1, iso_week_end: 12, date_start: '2024-12-30', date_end: '2025-03-23', current_partial_week: false, prior_date_start: '2024-01-01', prior_date_end: '2024-03-24' }),
      groups: [BRAND_A],
      scatter_points: [
        { group: BRAND_A, iso_year: 2025, x: { value: null, reason: 'no_qualifying_weeks' }, y: { value: null, reason: 'no_defined_aww' }, active_weeks: { value: 0, reason: null } },
        { group: BRAND_A, iso_year: 2024, x: { value: null, reason: 'no_prior_data' }, y: { value: null, reason: 'no_defined_aww' }, active_weeks: { value: null, reason: 'no_prior_data' } },
      ],
    })
    const { figure, view } = renderFigure(scatterChart, allUndefined)
    expect(figure.data).toHaveLength(0)
    expect(view.getByTestId('managed-chart-state-weekly-weight-scatter')).toBeInTheDocument()
    expect(view.getByText('A (2025): no defined average weekly weight; active weeks 0')).toBeVisible()
    expect(view.getByText('A (2024): no defined average weekly weight; active weeks unavailable (no prior-period data)')).toBeVisible()
  })

  it('never relabels a historical year as current when no current year is declared', () => {
    const historical = result({
      chart_id: 'weekly-weight-scatter',
      scope: scope({ iso_year: null }),
      groups: [BRAND_A],
      scatter_points: [
        { group: BRAND_A, iso_year: 2023, x: { value: 2, reason: null }, y: { value: 80, reason: null }, active_weeks: { value: 2, reason: null } },
        { group: BRAND_A, iso_year: 2024, x: { value: 3, reason: null }, y: { value: 90, reason: null }, active_weeks: { value: 3, reason: null } },
      ],
    })
    const { figure } = renderFigure(scatterChart, historical)
    const names = (figure.data as unknown as { text: string[] }[]).flatMap((trace) => trace.text)
    expect(names).toContain('A (2023)')
    expect(names).toContain('A (2024)')
    // No arrow is drawn without an explicit current/prior role.
    expect((figure.layout.annotations ?? []).filter((a) => a.showarrow)).toHaveLength(0)
  })

  it('carries a missing prior ISO week 53 as an explicit note without an arrow', () => {
    const week53 = result({
      chart_id: 'weekly-weight-scatter',
      scope: scope({ iso_year: 2026, iso_week_start: 1, iso_week_end: 53, date_start: '2025-12-29', date_end: '2026-12-31', current_partial_week: true, prior_date_start: null, prior_date_end: null, prior_reason: 'missing_iso_week' }),
      groups: [BRAND_A],
      scatter_points: [
        { group: BRAND_A, iso_year: 2026, x: { value: 4, reason: null }, y: { value: 70, reason: null }, active_weeks: { value: 4, reason: null } },
        { group: BRAND_A, iso_year: 2025, x: { value: null, reason: 'missing_iso_week' }, y: { value: null, reason: 'missing_iso_week' }, active_weeks: { value: null, reason: 'missing_iso_week' } },
      ],
    })
    const { figure, view } = renderFigure(scatterChart, week53)
    expect((figure.layout.annotations ?? []).filter((a) => a.showarrow)).toHaveLength(0)
    expect(figure.data).toMatchObject([{ name: '2026', x: [4], y: [70] }])
    expect(view.getByText('A (2025): missing ISO week; active weeks unavailable (missing ISO week)')).toBeVisible()
  })
})

describe('ManagedChartRenderer — explicit chart states', () => {
  it('leaves an OUTPUT_LIMIT body silent, because the card states the refusal once', () => {
    // The refusal sentence belongs to the card's status area. The body used to
    // repeat it as a caption and, on V1, as a figure annotation, so one card
    // showed the same sentence up to three times.
    const { figure, view } = renderFigure(
      chart({ id: 'limited', code: 'G01' }),
      result({
        chart_id: 'limited',
        status: 'output_limit',
        true_row_count: 9000,
        returned_row_count: 0,
        output_limit: 2000,
        unavailable_reason: 'output_limit',
      }),
    )
    expect(figure.data).toHaveLength(0)
    expect(figure.layout.annotations ?? []).toHaveLength(0)
    expect(view.queryByTestId('managed-chart-state-limited')).not.toBeInTheDocument()
    expect(view.container.textContent ?? '').not.toContain('data points')
    expect(view.container.textContent ?? '').not.toContain('Narrow the filters')
  })

  it('distinguishes empty, zero-denominator and missing-ISO-week states', () => {
    const empty = renderFigure(
      chart({ id: 'e' }),
      result({ chart_id: 'e', status: 'empty' }),
    )
    expect(empty.view.getByTestId('managed-chart-state-e').textContent).toBe(
      'No data available for this chart',
    )

    const zero = renderFigure(
      chart({ id: 'z', kind: 'share_bar', denominator: 'eligible_year' }),
      result({
        chart_id: 'z',
        rows: [
          row({ year: 2024, group: BRAND_A.id }, { share: { value: null, reason: 'zero_denominator' } }),
        ],
      }),
    )
    expect(zero.view.getByTestId('managed-chart-state-z').textContent).toContain(
      'denominator is zero',
    )

    const missing = renderFigure(
      chart({ id: 'm', kind: 'bar_line', period: 'iso_week_previous_year' }),
      result({
        chart_id: 'm',
        rows: [
          row({ iso_year: 2025, iso_week: 53, group: BRAND_A.id }, { value: { value: null, reason: 'missing_iso_week' } }),
        ],
      }),
    )
    expect(missing.view.getByTestId('managed-chart-state-m').textContent).toContain(
      'ISO week is missing',
    )
  })

  it('preserves a known zero value as a real point, not a gap', () => {
    const { figure, view } = renderFigure(
      chart({ id: 'zero', code: 'G03', kind: 'grouped_bar' }),
      result({
        chart_id: 'zero',
        groups: [BRAND_A],
        rows: [
          row({ year: 2024, group: BRAND_A.id }, { value: { value: 0, reason: null } }),
          row({ year: 2025, group: BRAND_A.id }, { value: { value: 0, reason: null } }),
        ],
      }),
    )
    expect(figure.data).toMatchObject([
      { name: '2024', x: ['brand:A'], y: [0] },
      { name: '2025', x: ['brand:A'], y: [0] },
    ])
    expect(view.getByTestId('managed-chart-plot-zero')).toHaveStyle({ height: '320px' })
  })
})

describe('ManagedChartRenderer — capability dispatch', () => {
  beforeEach(() => {
    plotProps.last = null
  })

  it('dispatches on declared capabilities, never on chart id or code', () => {
    const renamed = chart({ id: 'not-g01', code: 'ZZ' })
    const { figure } = renderFigure(
      renamed,
      result({
        chart_id: 'not-g01',
        groups: [BRAND_A],
        rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })],
      }),
    )
    expect(figure.data).toHaveLength(1)
    expect((figure.data[0] as unknown as { type: string }).type).toBe('bar')
    expect(figure.layout.barmode).toBe('stack')
  })

  it('keeps the C1 G04 prior-line behavior with the solid black comparison line', () => {
    const { figure } = renderFigure(
      chart({ id: 'weekly', kind: 'bar_line', period: 'iso_week_previous_year' }),
      result({
        chart_id: 'weekly',
        groups: [BRAND_A],
        rows: [
          row({ iso_year: 2025, iso_week: 1, group: BRAND_A.id }, { value: { value: 30, reason: null } }),
          row({ iso_year: 2025, iso_week: 2, group: BRAND_A.id }, { value: { value: 20, reason: null } }),
        ],
        comparisons: [
          { key: { iso_year: 2025, iso_week: 1, group: BRAND_A.id }, values: { prior: { value: 40, reason: null } } },
          { key: { iso_year: 2025, iso_week: 2, group: BRAND_A.id }, values: { prior: { value: null, reason: 'missing_iso_week' } } },
        ],
      }),
    )
    const prior = figure.data[figure.data.length - 1] as unknown as {
      type?: string
      mode?: string
      name: string
      x?: string[]
      y: unknown[]
      connectgaps?: boolean
      line: { color: string; dash?: string; width?: number }
      marker?: unknown
    }
    expect(prior.type).toBe('scatter')
    expect(prior.mode).toBe('lines')
    expect(prior.name).toBe('Prior ISO year total')
    expect(prior.x).toEqual(['2025-W01', '2025-W02'])
    expect(prior.y).toEqual([40, null])
    expect(prior.connectgaps).toBe(false)
    expect(prior.line.color).toBe(COMPARISON_LINE_COLOR)
    expect(prior.line.color).toBe('#000000')
    expect(prior.line.width).toBe(2)
    expect(prior.line.dash).toBeUndefined()
    expect(prior.marker).toBeUndefined()
  })

  it('renders a card testid anchor for the given chart id', () => {
    render(
      <ManagedChartRenderer
        chart={chart({ id: 'annual-brand-volume', code: 'G01' })}
        result={result({
          chart_id: 'annual-brand-volume',
          groups: [BRAND_A],
          rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })],
        })}
      />,
    )
    expect(screen.getByTestId('managed-chart-annual-brand-volume')).toBeInTheDocument()
    expect(screen.getByTestId('plotly-stub')).toBeInTheDocument()
  })
})

describe('weekly axis labels and bar alignment (G04)', () => {
  // Task 310: the axis text becomes each ISO week's true Monday while every other
  // trace keeps the ISO key. Pinning the category range moves the bar geometry by
  // design, so "aligned" is asserted as the new pinned geometry: the bars, their
  // hover and the prior line stay keyed to the same weeks, and only the drawn text
  // changes between the `week_start` and fallback sources.
  const TEST_WEEKS = [
    { isoYear: 2026, isoWeek: 52, weekStart: '2026-12-21', effectiveStart: '2026-12-27' },
    { isoYear: 2026, isoWeek: 53, weekStart: '2026-12-28', effectiveStart: '2026-12-28' },
  ] as const

  function definition() {
    return chart({ id: 'theiss-g04', code: 'G04', kind: 'bar_line', period: 'iso_week_previous_year', show_totals: true })
  }

  function weekPeriods(): QueryWeekScope[] {
    return TEST_WEEKS.map((week) => ({
      iso_year: week.isoYear, iso_week: week.isoWeek, week_start: week.weekStart,
      week_end: week.weekStart, effective_start: week.effectiveStart, effective_end: week.weekStart,
      current_partial_week: week.effectiveStart !== week.weekStart,
      prior_start: null, prior_end: null, prior_reason: null,
    }))
  }

  function g04(weeklyPeriods: QueryWeekScope[]) {
    return result({
      chart_id: 'theiss-g04',
      scope: scope({ weekly_periods: weeklyPeriods }),
      groups: [BRAND_A],
      rows: TEST_WEEKS.map((week) => row(
        { iso_year: week.isoYear, iso_week: week.isoWeek, group: BRAND_A.id },
        { value: { value: 10, reason: null } },
      )),
      comparisons: [
        { key: { iso_year: 2026, iso_week: 52, group: BRAND_A.id }, values: { prior: { value: 5, reason: null } } },
        { key: { iso_year: 2026, iso_week: 53, group: BRAND_A.id }, values: { prior: { value: null, reason: 'missing_iso_week' } } },
      ],
      annotations: TEST_WEEKS.map((week) => ({
        key: `stack:${week.isoYear}:${week.isoWeek}`, kind: 'stack_total',
        dimensions: { iso_year: week.isoYear, iso_week: week.isoWeek }, value: { value: 10, reason: null },
      })),
    })
  }

  it('draws week-start dates on the axis while bars, hover and the prior line stay keyed by ISO week', () => {
    const withStarts = renderFigureV2(definition(), g04(weekPeriods()))
    const withStartsFigure = withStarts.figure
    withStarts.view.unmount()
    const fallbackFigure = renderFigureV2(definition(), g04([])).figure

    const axis = withStartsFigure.layout.xaxis as {
      categoryarray: string[]; tickvals: string[]; ticktext: string[]; tickangle?: number; range?: number[]
    }
    const fallbackAxis = fallbackFigure.layout.xaxis as { tickvals: string[]; ticktext: string[] }
    // The ISO key is the drawn tick id; the text is the canonical Monday.
    expect(axis.tickvals).toEqual(['2026-W52', '2026-W53'])
    expect(axis.ticktext).toEqual(['21/12/2026', '28/12/2026'])
    expect(axis.tickangle).toBe(-90)
    expect(axis.range).toEqual([-0.5, 1.5])
    // The midweek effective start (27/12) is never the label; the fallback key
    // derivation prints the same true Monday, so only the source changes.
    expect(fallbackAxis.tickvals).toEqual(axis.tickvals)
    expect(fallbackAxis.ticktext).toEqual(axis.ticktext)

    type Trace = { x: string[]; y: Array<number | null>; customdata: string[] }
    const bars = withStartsFigure.data[0] as unknown as Trace
    const fallbackBars = fallbackFigure.data[0] as unknown as Trace
    const prior = withStartsFigure.data.at(-1) as unknown as Trace
    const fallbackPrior = fallbackFigure.data.at(-1) as unknown as Trace

    // Same weeks everywhere: bar x, prior x, values and hover are unchanged by the
    // date text, and the new geometry is the pinned [-0.5, N - 0.5] range above.
    expect(bars.x).toEqual(['2026-W52', '2026-W53'])
    expect(bars.y).toEqual(fallbackBars.y)
    expect(bars.customdata).toEqual(fallbackBars.customdata)
    expect(bars.customdata.at(-1)).toContain('Total 10')
    expect(prior.x).toEqual(bars.x)
    expect(prior.y).toEqual(fallbackPrior.y)
    expect(prior.customdata).toEqual(fallbackPrior.customdata)
    const priorStyle = prior as unknown as {
      mode?: string; marker?: unknown; line?: { color?: string; dash?: string; width?: number }
    }
    expect(priorStyle.mode).toBe('lines')
    expect(priorStyle.marker).toBeUndefined()
    expect(priorStyle.line).toMatchObject({ color: '#000000', width: 2 })
    expect(priorStyle.line?.dash).toBeUndefined()
    // The drawn totals keep their positions and numbers.
    expect(withStartsFigure.layout.annotations).toEqual(fallbackFigure.layout.annotations)
  })
})

describe('ManagedChartRenderer — modebar ownership', () => {
  const fixture = () => result({
    groups: [BRAND_A],
    rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })],
  })

  // The V1 figure's config is Plotly's default modebar: no removal, no override.
  // A frozen literal, so a V2-only modebar change can never silently agree with
  // itself here.
  const V1_CONFIG = Object.freeze({ responsive: true, displayModeBar: 'hover' })

  it('leaves the V1 Plotly config and converted figure untouched', () => {
    const definition = chart({ id: 'v1', code: 'G01' })
    const chartResult = fixture()
    const expected = convertManagedChartPresentation(definition, chartResult)
    expect(expected.figure.config).toEqual(V1_CONFIG)
    expect(expected.figure.config).not.toHaveProperty('modeBarButtonsToRemove')

    render(<ManagedChartRenderer chart={definition} result={chartResult} />)
    expect(plotProps.last?.data).toEqual(expected.figure.data)
    expect(plotProps.last?.layout).toEqual(expected.figure.layout)
    // The renderer never mutates the definition or the result it was handed.
    expect(chartResult).toEqual(fixture())
  })

  it('removes only Plotly’s built-in PNG button when the card replaces it on a drawable V2 plot', () => {
    const definition = chart({ id: 'v2-replace', code: 'G01' })
    render(<ManagedChartRenderer chart={definition} result={fixture()} v2={v2} replacePngModeBarButton />)
    expect(plotProps.last?.config).toMatchObject({ displayModeBar: 'hover', modeBarButtonsToRemove: ['toImage'] })
    // The canonical `toImage` button is the only one removed; nothing else changes.
    expect(plotProps.last?.config?.modeBarButtonsToRemove).toEqual(['toImage'])
    expect(convertManagedChartPresentation(definition, fixture(), v2).figure.config).toEqual(V1_CONFIG)
  })

  it('keeps the default modebar for a V2 plot whose card offers no action', () => {
    render(<ManagedChartRenderer chart={chart({ id: 'v2-no-action' })} result={fixture()} v2={v2} />)
    expect(plotProps.last?.config).toEqual(V1_CONFIG)
    expect(plotProps.last?.config).not.toHaveProperty('modeBarButtonsToRemove')
  })

  it('ignores the replace flag for a V1 plot, so unmanaged modebars stay untouched', () => {
    render(<ManagedChartRenderer chart={chart({ id: 'v1-flag' })} result={fixture()} replacePngModeBarButton />)
    expect(plotProps.last?.config).toEqual(V1_CONFIG)
    expect(plotProps.last?.config).not.toHaveProperty('modeBarButtonsToRemove')
  })
})

describe('ManagedChartRenderer — HTML-like literal label', () => {
  it('never injects HTML from a resource label into hover text', () => {
    const htmlLabel = '<b>Bold</b> & Co'
    const htmlGroup: GroupIdentity = {
      kind: 'brand',
      value: htmlLabel,
      id: brandGroupId(htmlLabel),
      label: htmlLabel,
    }
    const { figure } = renderFigure(
      chart({ id: 'html', code: 'G03', kind: 'grouped_bar' }),
      result({
        chart_id: 'html',
        groups: [htmlGroup],
        rows: [row({ year: 2024, group: htmlGroup.id }, { value: { value: 10, reason: null } })],
      }),
    )
    expect(figure.data[0]).toMatchObject({
      name: '2024',
      x: [htmlGroup.id],
      hovertext: ['&lt;b&gt;Bold&lt;/b&gt; &amp; Co'],
    })
    expect(figure.layout.xaxis).toMatchObject({ tickvals: [htmlGroup.id], ticktext: ['&lt;b&gt;Bold&lt;/b&gt; &amp; Co'] })
  })
})

describe('ManagedChartRenderer — long labels', () => {
  it('keeps a very long segment label intact as a usable trace name', () => {
    const longLabel = 'Channel ' + 'x'.repeat(120)
    const { figure } = renderFigure(
      chart({
        id: 'long',
        kind: 'share_bar',
        orientation: 'h',
        period: 'profile_year',
        denominator: 'display_group',
        segment_field: 'channel',
        segment_labels: 'percent',
      }),
      result({
        chart_id: 'long',
        groups: [BRAND_A],
        rows: [
          row({ group: BRAND_A.id, segment: longLabel }, { share: { value: 0.3, reason: null } }),
          row({ group: BRAND_A.id, segment: 'Other' }, { share: { value: 0.7, reason: null } }),
        ],
      }),
    )
    expect((figure.data[0] as unknown as { name: string }).name).toBe(longLabel)
  })

  it('hands the V2 duration figure’s wrapped tick and reserved gutter to Plotly unchanged', () => {
    const longBrand: GroupIdentity = {
      kind: 'brand', value: 'long-brand', id: brandGroupId('long-brand'),
      label: 'Синтетический бренд с длинным названием для проверки легенды',
    }
    const definition = chart({
      id: 'duration-mix', code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent',
      show_duration_average: true,
    })
    const fixture = result({
      chart_id: 'duration-mix', groups: [longBrand],
      rows: [
        row({ group: longBrand.id, segment: '10' }, { value: { value: 100, reason: null }, share: { value: 0.25, reason: null } }),
        row({ group: longBrand.id, segment: '20' }, { value: { value: 300, reason: null }, share: { value: 0.75, reason: null } }),
      ],
      annotations: [{ key: longBrand.id, kind: 'duration_average', dimensions: { group: longBrand.id }, value: { value: 17.5, reason: null } }],
    })
    // The builder's own figure is the single source of truth; the renderer may only pass it through.
    const { figure } = renderFigureV2(definition, fixture)

    expect(figure.layout.yaxis).toEqual(convertManagedChartPresentation(definition, fixture, v2).figure.layout.yaxis)
    expect(figure.layout.margin).toEqual(convertManagedChartPresentation(definition, fixture, v2).figure.layout.margin)
    expect(figure.layout.margin).toMatchObject({ r: 96 })
    const ticktext = (figure.layout.yaxis as { ticktext?: string[] }).ticktext ?? []
    expect(ticktext[0].replaceAll('<br>', '')).toBe(longBrand.label)
    expect(ticktext[0]).not.toBe(longBrand.label)
  })

  it('hands the V2 scatter figure’s wrapped point text and per-point placement to Plotly unchanged', () => {
    const label = 'Synthetic long brand name for legend check one'
    const edge = { kind: 'brand', value: label, id: brandGroupId(label), label } as const
    const centre: GroupIdentity = { kind: 'brand', value: 'Centre', id: brandGroupId('Centre'), label: 'Centre' }
    const far: GroupIdentity = { kind: 'brand', value: 'Far', id: brandGroupId('Far'), label: 'Far' }
    const definition = chart({ id: 'weekly-weight-scatter', code: 'G11', kind: 'scatter', period: 'profile_year', denominator: 'observed_weeks' })
    const fixture = result({
      chart_id: 'weekly-weight-scatter', groups: [edge, centre, far],
      profile_scatter: {
        year: 2026, x_center: { value: 7.5, reason: null }, y_center: { value: 100, reason: null },
        points: [
          { group: edge, observed_weeks: 1, total_rating: 100, aww: 100 },
          { group: centre, observed_weeks: 7.5, total_rating: 750, aww: 100 },
          { group: far, observed_weeks: 14, total_rating: 1400, aww: 100 },
        ],
      },
    })
    const { figure } = renderFigureV2(definition, fixture)
    const expected = convertManagedChartPresentation(definition, fixture, v2).figure

    // The builder's figure reaches the Plotly boundary byte-for-byte unchanged, captions included.
    expect(figure.data).toEqual(expected.data)
    expect(figure.layout.annotations).toEqual(expected.layout.annotations)
    const trace = figure.data[0] as unknown as { mode: string; text?: string[]; textposition?: string[] }
    // Labels are annotations now: the marker trace carries no text, and the label
    // annotation round-trips the full identity.
    expect(trace.mode).toBe('markers')
    expect(trace.text).toBeUndefined()

    // Recompute the expected positions independently from the padded domains the
    // figure draws; the placer must keep every label inside that frame.
    const [xLow, xHigh] = (figure.layout.xaxis?.range ?? []).map(Number)
    const [yLow, yHigh] = (figure.layout.yaxis?.range ?? []).map(Number)
    const positionOf = (weeks: number) => {
      const fx = (weeks - xLow) / (xHigh - xLow)
      const fy = yHigh === yLow ? 0.5 : 0
      const horizontal = fx <= 0.15 ? 'right' : fx >= 0.85 ? 'left' : 'center'
      return `${fy >= 0.85 ? 'bottom' : 'top'} ${horizontal}`
    }
    expect([1, 7.5, 14].map(positionOf)).toEqual(['top right', 'top center', 'top left'])
    // One label annotation per point, each a distinct placed rectangle.
    const labels = (figure.layout.annotations ?? []).filter((annotation) => annotation.showarrow === false
      && !String(annotation.text ?? '').startsWith('AWW') && annotation.text !== 'Количество недель в эфире')
    expect(labels).toHaveLength(3)
    for (const labelAnnotation of labels) {
      expect(labelAnnotation.xref).toBe('paper')
      expect(labelAnnotation.yref).toBe('paper')
      expect(Number(labelAnnotation.x)).toBeGreaterThan(0)
      expect(Number(labelAnnotation.x)).toBeLessThan(1)
    }
    expect(labels.map((annotation) => String(annotation.text).replaceAll('<br>', ''))).toEqual(['Synthetic long brand name for legend check one', 'Centre', 'Far'])

    // The captions are paper annotations in reserved bands, and the axes carry no title:
    // the design's bottom week caption and the rotated left measure-unit caption,
    // vertically centred in its band (task 161 repair).
    expect((figure.layout.annotations ?? []).slice(0, 2)).toMatchObject([
      { text: 'Количество недель в эфире', xref: 'paper', yref: 'paper', x: 0.5, y: 0, xanchor: 'center', yanchor: 'top', showarrow: false },
      { text: 'AWW', xref: 'paper', yref: 'paper', x: 0, y: 0.5, xanchor: 'left', yanchor: 'middle', textangle: '-90', showarrow: false },
    ])
    expect(figure.layout.xaxis?.title).toBeUndefined()
    expect(figure.layout.yaxis?.title).toBeUndefined()
    expect(figure.layout.margin).toMatchObject({ t: 64, b: 72, l: 96 })

    // The numeric ticks reach Plotly on the outer rails, and the free axes keep only the line.
    expect(figure.layout.xaxis).toMatchObject({ anchor: 'free', showticklabels: false, showline: true })
    expect(figure.layout.yaxis).toMatchObject({ anchor: 'free', showticklabels: false, showline: true })
    expect(figure.layout.xaxis2).toMatchObject({ overlaying: 'x', anchor: 'y', side: 'bottom', showticklabels: true })
    expect(figure.layout.yaxis2).toMatchObject({ overlaying: 'y', anchor: 'x', side: 'left', showticklabels: true })
    expect(figure.layout.xaxis2?.range).toEqual(figure.layout.xaxis?.range)
    expect(figure.layout.yaxis2?.range).toEqual(figure.layout.yaxis?.range)

    // The rails are registered by a trace, not by the layout alone: Plotly drops an axis no
    // trace references. The renderer must hand that trace through unchanged.
    const rail = (figure.data as Array<{ xaxis?: string; yaxis?: string }>).find((trace) => trace.xaxis === 'x2')
    expect(rail).toMatchObject({ xaxis: 'x2', yaxis: 'y2' })
    expect(figure.data[0]).toEqual(expected.data[0])
  })
})

describe('ManagedChartRenderer — pooled others identity collision', () => {
  it('keeps a real brand named OTHERS distinct from the pooled group', () => {
    const { figure } = renderFigure(
      chart({ id: 'collide', code: 'G03', kind: 'grouped_bar' }),
      result({
        chart_id: 'collide',
        groups: [BRAND_OTHERS, POOLED],
        rows: [
          row({ year: 2024, group: BRAND_OTHERS.id }, { value: { value: 5, reason: null } }),
          row({ year: 2024, group: POOLED.id }, { value: { value: 7, reason: null } }),
        ],
      }),
    )
    const trace = figure.data[0] as unknown as { marker: { color: string[] }; y: number[] }
    expect(trace.y).toEqual([5, 7])
    expect(trace.marker.color[0]).not.toBe(trace.marker.color[1])
    expect(figure.data[0]).toMatchObject({ x: ['brand:OTHERS', 'others'], hovertext: ['OTHERS', 'OTHERS (pooled)'] })
    expect(figure.layout.xaxis).toMatchObject({ categoryarray: ['brand:OTHERS', 'others'], tickvals: ['brand:OTHERS', 'others'], ticktext: ['OTHERS', 'OTHERS'] })
  })
})

describe('paired frame geometry follows the measured card width (task 160 recheck)', () => {
  const longLabels = [
    'Синтетический длинный бренд один с наименованием',
    'Синтетический длинный бренд два с наименованием',
    'Синтетический длинный бренд три с наименованием',
    'Синтетический длинный бренд четыре с наименованием',
  ]
  const groups = longLabels.map((label, index): GroupIdentity => ({
    kind: 'brand', id: brandGroupId(`pair-${index}`), value: String(index), label,
  }))
  const definition = chart({
    id: 'segment-share', code: 'G06', kind: 'share_bar', orientation: 'h', period: 'profile_year',
    denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent',
  })
  const chartResult = result({
    chart_id: 'segment-share', groups,
    rows: groups.map((group) => row({ group: group.id, segment: 'A' }, { value: { value: 1, reason: null }, share: { value: 1, reason: null } })),
  })

  beforeEach(() => {
    observer.reset()
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: (typeof observer.instances)[number]
      constructor(callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void) {
        this.entry = { callback, observer: this, targets: [] }
        observer.instances.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets = this.entry.targets.filter((item) => item !== target) }
      disconnect() { this.entry.targets = [] }
    })
  })

  afterEach(() => { vi.unstubAllGlobals() })

  it('re-wraps the group labels when the measured card width changes', () => {
    // The production wiring: the view resolves ONE frame from the measured slot
    // width and forwards it, so the renderer is driven here with a frame resolved
    // at that same real width (never the 620 default).
    const sources = new Map([
      [definition.id, { result: { chart_id: definition.id, groups }, definition: { id: definition.id, orientation: 'h' } }],
      ['segment-mix', { result: { chart_id: 'segment-mix', groups }, definition: { id: 'segment-mix', orientation: 'h' } }],
    ])
    const layout = { sections: [{ id: 'structure', chart_ids: [definition.id, 'segment-mix'], filter_ids: [] }] }
    const frameAt = (slotWidth: number) => {
      const frame = pairFramesFor(layout, sources, MANAGED_SCREEN_FIGURE_TYPE, slotWidth).get(definition.id)
      if (!frame) throw new Error('the paired section produced no frame')
      return frame
    }
    const ticktext = () => ((plotProps.last?.layout.yaxis as { ticktext?: string[] }).ticktext ?? [])
    const longest = () => Math.max(...ticktext().map((line) => Math.max(...line.split('<br>').map((part) => Array.from(part).length))))
    const gutter = () => (plotProps.last?.layout.margin as { l?: number }).l ?? 0

    render(<ManagedChartRenderer chart={definition} result={chartResult} v2={{ ...v2, pairFrame: frameAt(700) }} />)
    act(() => observer.emit(700, 460))
    const wideLongest = longest()
    const wideGutter = gutter()

    render(<ManagedChartRenderer chart={definition} result={chartResult} v2={{ ...v2, pairFrame: frameAt(320) }} />)
    act(() => observer.emit(320, 460))
    // The measured narrow card wraps the same labels into shorter lines and so
    // reserves a smaller gutter, instead of the constant slot geometry.
    expect(longest()).toBeLessThan(wideLongest)
    expect(gutter()).toBeLessThan(wideGutter)
    expect(gutter()).toBeGreaterThanOrEqual(20)
    // Nothing is dropped: the wrapped tick rebuilds the full label.
    expect(ticktext()[0].replaceAll('<br>', '')).toBe(longLabels[0])
  })

  it('keeps a usable bar area beside the Av rail on a narrow G05 card', () => {
    const durationDefinition = chart({
      id: 'duration-mix', code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent',
      show_duration_average: true,
    })
    const durationGroups = longLabels.slice(0, 2).map((label, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`d-${index}`), value: label, label,
    }))
    const durationResult = result({
      chart_id: 'duration-mix', groups: durationGroups,
      rows: durationGroups.flatMap((group) => [
        row({ group: group.id, segment: '10' }, { value: { value: 100, reason: null }, share: { value: 0.25, reason: null } }),
        row({ group: group.id, segment: '20' }, { value: { value: 300, reason: null }, share: { value: 0.75, reason: null } }),
      ]),
      annotations: durationGroups.map((group) => ({
        key: group.id, kind: 'duration_average', dimensions: { group: group.id }, value: { value: 17.5, reason: null },
      })),
    })
    const frame = pairFramesFor(
      { sections: [{ id: 'structure', chart_ids: ['duration-mix', 'segment-mix'], filter_ids: [] }] },
      new Map([
        ['duration-mix', { result: { chart_id: 'duration-mix', groups: durationGroups }, definition: { id: 'duration-mix', orientation: 'h' } }],
        ['segment-mix', { result: { chart_id: 'segment-mix', groups }, definition: { id: 'segment-mix', orientation: 'h' } }],
      ]),
      MANAGED_SCREEN_FIGURE_TYPE,
      320,
    )
    const narrow = frame.get('duration-mix')
    if (!narrow) throw new Error('the paired section produced no frame')
    render(<ManagedChartRenderer chart={durationDefinition} result={durationResult} v2={{ ...v2, pairFrame: narrow }} />)
    act(() => observer.emit(320, 460))

    const margin = plotProps.last?.layout.margin as { l?: number; r?: number }
    // The Av rail stays and the bar area left of it is far wider than a sliver.
    expect(margin.r).toBe(96)
    expect(320 - (margin.l ?? 0) - 96).toBeGreaterThanOrEqual(120)
    // The absolute bar values and the rail are unchanged by the narrow frame.
    const bars = (plotProps.last?.data ?? []) as Array<{ x?: number[] }>
    expect(bars.map((trace) => trace.x)).toEqual([[100, 100], [300, 300]])
    expect(plotProps.last?.layout.annotations).toMatchObject([
      { x: 1.025, xref: 'paper', xanchor: 'left', text: 'Av 18 s' },
      { x: 1.025, xref: 'paper', xanchor: 'left', text: 'Av 18 s' },
    ])
  })

  it('gives every wrapped group label its own row band at 390, with zero adjacent overlaps', () => {
    // Codex's 390 witness: 30 ordinary brands, a 332 px card, both members of the
    // duration/ad-type pair. The pre-repair figures placed one 24 px row per group
    // while each two-line label was 46.2 px tall, so every neighbour pair
    // overlapped (29 per chart).
    const ordinary = Array.from({ length: 30 }, (_, index): GroupIdentity => ({
      kind: 'brand', id: brandGroupId(`ordinary-${index}`), value: String(index), label: `Обычный бренд ${index + 1} компании`,
    }))
    const durationDefinitionLocal = chart({
      id: 'duration-mix', code: 'G05', kind: 'stacked_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'duration_seconds', segment_labels: 'percent',
    })
    const adTypeDefinition = chart({
      id: 'ad-type-mix', code: 'G06', kind: 'share_bar', orientation: 'h', period: 'profile_year',
      denominator: 'display_group', segment_field: 'ad_type', segment_labels: 'percent',
    })
    const chartResultLocal = (id: string, segment: string) => result({
      chart_id: id, groups: ordinary,
      rows: ordinary.map((group) => row({ group: group.id, segment },
        { value: { value: 100, reason: null }, share: { value: 100, reason: null } })),
    })
    const frame = pairFramesFor(
      { sections: [{ id: 'structure', chart_ids: [durationDefinitionLocal.id, adTypeDefinition.id], filter_ids: [] }] },
      new Map([
        [durationDefinitionLocal.id, { result: { chart_id: durationDefinitionLocal.id, groups: ordinary }, definition: { id: durationDefinitionLocal.id, orientation: 'h' } }],
        [adTypeDefinition.id, { result: { chart_id: adTypeDefinition.id, groups: ordinary }, definition: { id: adTypeDefinition.id, orientation: 'h' } }],
      ]),
      MANAGED_SCREEN_FIGURE_TYPE,
      620,
    )
    const pairFrame = frame.get(durationDefinitionLocal.id)
    if (!pairFrame) throw new Error('the paired section produced no frame')

    /** Every full tick label rectangle, reconstructed from the figure the renderer handed Plotly. */
    interface TickRectangle {
      readonly centre: number
      readonly top: number
      readonly bottom: number
      readonly lines: number
    }

    /**
     * Every full tick label rectangle, reconstructed from the figure the renderer
     * handed Plotly. plotly.js centres each tick on its category band and its
     * `automargin` widens the gutter, never the band, so a label taller than its
     * band overlaps its neighbours.
     */
    const tickRectangles = (figure: { layout: Partial<Layout> }): TickRectangle[] => {
      const layout = figure.layout
      const axis = layout.yaxis as { ticktext?: string[]; tickfont?: { size?: number } }
      const margin = layout.margin as { t?: number; b?: number }
      const plotTop = margin.t ?? 0
      const plotHeight = Number(layout.height) - (margin.b ?? 0) - plotTop
      const texts = axis.ticktext ?? []
      const fontPx = axis.tickfont?.size ?? MANAGED_SCREEN_FIGURE_TYPE.axisPx
      return texts.map((text, index) => {
        const centre = plotTop + ((index + 0.5) * plotHeight) / texts.length
        const lines = text.split('<br>').length
        const labelHeight = lines * Math.ceil(fontPx * 1.3)
        return { centre, top: centre - labelHeight / 2, bottom: centre + labelHeight / 2, lines }
      })
    }
    /** The bands one row band per group: the plot span divided by the category count. */
    const rowPitch = (figure: { layout: Partial<Layout> }) => {
      const margin = figure.layout.margin as { t?: number; b?: number }
      const texts = ((figure.layout.yaxis as { ticktext?: string[] }).ticktext ?? []).length
      return (Number(figure.layout.height) - (margin.b ?? 0) - (margin.t ?? 0)) / texts
    }
    const adjacentOverlaps = (rects: readonly TickRectangle[]) =>
      rects.reduce((count, rect, index) =>
        (index === 0 ? count : count + (rects[index - 1].bottom > rect.top ? 1 : 0)), 0)
    for (const [definitionLocal, resultLocal] of [
      [durationDefinitionLocal, chartResultLocal(durationDefinitionLocal.id, '10')],
      [adTypeDefinition, chartResultLocal(adTypeDefinition.id, 'A')],
    ] as const) {
      const { unmount } = render(
        <ManagedChartRenderer chart={definitionLocal} result={resultLocal} v2={{ ...v2, pairFrame }} />,
      )
      act(() => observer.emit(620, 460))
      const figure = plotProps.last
      if (!figure) throw new Error('no figure was handed to Plotly')
      const rects = tickRectangles(figure)
      // Every full label survives, one tick per source group.
      expect(rects).toHaveLength(ordinary.length)
      expect((figure.layout.yaxis as { ticktext?: string[] }).ticktext?.map((text) => text.replaceAll('<br>', '')))
        .toEqual(ordinary.map((group) => group.label))
      // The rows wrapped to more than one line, so a fixed 24 px pitch cannot hold them.
      expect(Math.max(...rects.map((rect) => rect.lines))).toBeGreaterThanOrEqual(2)
      expect(rowPitch(figure)).toBeGreaterThan(24)
      // The pitch is one line ADVANCE per rendered line plus the 4 px gap — the real
      // 46.2 px class box pays `lines x ceil(12 x 1.3)`, never a doubled line box.
      const tallestLines = Math.max(...rects.map((rect) => rect.lines))
      const lineAdvance = Math.ceil(MANAGED_SCREEN_FIGURE_TYPE.axisPx * 1.3)
      // The row band holds the full block plus the 4 px gap (the plotted span rounds
      // the margin arithmetic, so compare at whole-pixel resolution). It is a floor now:
      // the in-bar label band (task 160 d2fb5359) may raise it further, never lower it.
      expect(rowPitch(figure)).toBeGreaterThanOrEqual(tallestLines * lineAdvance + 4)
      // The pitch owner still answers with one line advance per rendered line (plus the
      // 4 px gap) for these labels, never the pre-repair doubled line box.
      expect(groupRowPitch((figure.layout.yaxis as { ticktext?: string[] }).ticktext ?? [], MANAGED_SCREEN_FIGURE_TYPE))
        .toBe(tallestLines * lineAdvance + 4)
      // Every adjacent pair of FULL label rectangles is disjoint.
      expect(adjacentOverlaps(rects)).toBe(0)
      // The pre-repair fixed-24 rule would have overlapped every neighbor pair.
      const fixedPitchOverlaps = rects.reduce((count, rect, index) => {
        if (index === 0) return count
        const height = rect.lines * Math.ceil(MANAGED_SCREEN_FIGURE_TYPE.axisPx * 1.3)
        return count + (height > 24 ? 1 : 0)
      }, 0)
      expect(fixedPitchOverlaps).toBe(ordinary.length - 1)
      unmount()
    }
  })
})

/*
 * Task 356: the weekly axis follows the visible window. The renderer owns the
 * window per chart, reads it from `plotly_relayout` and feeds it into the figure
 * input, so the pure model re-derives the tick subset and the pinned range for
 * the visible pitch. Every payload shape the library emits is exercised below;
 * rendered proof of zoom/pan/reset stays with task 316.
 */
describe('weekly axis follows the plotly_relayout window (task 356)', () => {
  const WEEKS = 130
  /** The six weeks of the `[20.3, 26.4]` window: `ceil`/`floor` of the ordinals. */
  const SIX_WEEKS = ['2024-W22', '2024-W23', '2024-W24', '2024-W25', '2024-W26', '2024-W27']
  const SIX_MONDAYS = ['27/05/2024', '03/06/2024', '10/06/2024', '17/06/2024', '24/06/2024', '01/07/2024']

  function weeklyDefinition(): PackageChartDefinition {
    return chart({
      id: 'theiss-g04', code: 'G04', kind: 'bar_line', period: 'iso_week_previous_year', show_totals: true,
    })
  }

  /** The dense 130-week G04 slice: 2024-W01 .. 2026-W26, one brand, one total per week. */
  function denseG04(): ChartResult {
    const rows: TypedRow[] = []
    const annotations: ChartResult['annotations'] = []
    let index = 0
    for (const year of [2024, 2025, 2026]) {
      for (let week = 1; week <= 52 && index < WEEKS; week += 1) {
        rows.push(row({ iso_year: year, iso_week: week, group: BRAND_A.id }, { value: { value: 10, reason: null } }))
        annotations.push({
          key: `stack:${year}:${week}`, kind: 'stack_total',
          dimensions: { iso_year: year, iso_week: week }, value: { value: 10, reason: null },
        })
        index += 1
      }
    }
    return result({ chart_id: 'theiss-g04', groups: [BRAND_A], rows, annotations })
  }

  interface Axis {
    readonly categoryarray: string[]
    readonly tickvals: string[]
    readonly ticktext: string[]
    readonly range?: number[]
  }

  function axis(): Axis {
    return plotProps.last?.layout.xaxis as Axis
  }

  function relayout(): (event: Record<string, unknown>) => void {
    const handler = plotProps.last?.onRelayout
    if (!handler) throw new Error('the weekly chart handed no relayout seam to Plotly')
    return handler
  }

  /** The figure the same builder produces at one measured width, with no window. */
  function fullRangeLayout(width: number): Partial<Layout> {
    return convertManagedChartPresentation(
      weeklyDefinition(), denseG04(), { ...v2, viewport: { width, sizing: 'content' } },
    ).figure.layout
  }

  function renderWeekly(): void {
    render(<ManagedChartRenderer chart={weeklyDefinition()} result={denseG04()} v2={v2} />)
    act(() => observer.emit(1838, 460))
  }

  beforeEach(() => {
    observer.reset()
    plotProps.renders = 0
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: (typeof observer.instances)[number]
      constructor(callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void) {
        this.entry = { callback, observer: this, targets: [] }
        observer.instances.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets = this.entry.targets.filter((item) => item !== target) }
      disconnect() { this.entry.targets = [] }
    })
  })

  afterEach(() => { vi.unstubAllGlobals() })

  it('moves the window from the attribute-path payload and re-derives the labels', () => {
    renderWeekly()
    expect(axis().range).toEqual([-0.5, 129.5])

    act(() => relayout()({ 'xaxis.range[0]': 20.3, 'xaxis.range[1]': 26.4 }))

    // The axis range is the window, so the drawn pitch is the visible one, and the
    // six centre-visible weeks are the ones Plotly would draw.
    expect(axis().range).toEqual([20.3, 26.4])
    expect(axis().tickvals).toEqual(SIX_WEEKS)
    expect(axis().ticktext).toEqual(SIX_MONDAYS)
    // Only the ticks are budgeted: every category, bar and total is still drawn.
    expect(axis().categoryarray).toHaveLength(WEEKS)
    expect((plotProps.last?.data[0] as { x: string[] }).x).toHaveLength(WEEKS)
  })

  it('accepts the range-array payload the reset arm delivers', () => {
    renderWeekly()
    act(() => relayout()({ 'xaxis.range': [20.3, 26.4] }))
    expect(axis().range).toEqual([20.3, 26.4])
    expect(axis().tickvals).toEqual(SIX_WEEKS)
    expect(axis().ticktext).toEqual(SIX_MONDAYS)
  })

  it('re-pins the full range when Plotly reports autorange', () => {
    renderWeekly()
    const pinned = axis().tickvals
    act(() => relayout()({ 'xaxis.range[0]': 20.3, 'xaxis.range[1]': 26.4 }))
    expect(axis().range).toEqual([20.3, 26.4])

    // The addressed `xaxis.autorange: true` unpins the axis to Plotly's padded
    // range; the app translates it back to the pinned full range instead.
    act(() => relayout()({ 'xaxis.autorange': true }))

    expect(axis().range).toEqual([-0.5, 129.5])
    expect(axis().tickvals).toEqual(pinned)
    expect(plotProps.last?.layout).toEqual(fullRangeLayout(1838))
  })

  it('ignores a payload that carries no x range', () => {
    renderWeekly()
    act(() => relayout()({ 'xaxis.range[0]': 20.3, 'xaxis.range[1]': 26.4 }))
    const zoomed = plotProps.last
    const renders = plotProps.renders

    // A pan also edits the hidden y axis; a legend click or a `dragmode` change
    // carries no x range at all. Neither is an x-window statement.
    act(() => relayout()({ 'yaxis.range[0]': 0, 'yaxis.range[1]': 3026.821705426357 }))
    act(() => relayout()({ dragmode: 'pan' }))

    expect(plotProps.last).toBe(zoomed)
    expect(plotProps.renders).toBe(renders)
    expect(axis().range).toEqual([20.3, 26.4])
    expect(axis().tickvals).toEqual(SIX_WEEKS)
  })

  it('does not re-apply an identical range, so no update loop is generated', () => {
    renderWeekly()
    act(() => relayout()({ 'xaxis.range[0]': 20.3, 'xaxis.range[1]': 26.4 }))
    const applied = plotProps.last
    const renders = plotProps.renders

    act(() => {
      // The same gesture, then a sub-thousandth jitter that rounds onto it: both
      // reduce to the recorded signature and must not recompile the figure.
      relayout()({ 'xaxis.range[0]': 20.3, 'xaxis.range[1]': 26.4 })
      relayout()({ 'xaxis.range[0]': 20.30004, 'xaxis.range[1]': 26.39996 })
    })

    expect(plotProps.renders).toBe(renders)
    expect(plotProps.last).toBe(applied)
  })

  it('recompiles at the new measured width with the zoomed window', () => {
    renderWeekly()
    act(() => relayout()({ 'xaxis.range[0]': 20.4, 'xaxis.range[1]': 46.6 }))
    // 26 visible weeks fit the 1838 px card's 1610 px plot.
    expect(axis().tickvals).toHaveLength(26)

    // A card resize is an application recompile, not a Plotly event: the window is
    // already part of the figure input, so the subset is re-derived for the new
    // width instead of snapping back to the full range.
    act(() => observer.emit(390, 460))

    expect(plotProps.last?.layout.width).toBe(390)
    expect(axis().range).toEqual([20.4, 46.6])
    expect(axis().tickvals).toHaveLength(7)
    expect(axis().tickvals[0]).toBe('2024-W22')
    expect(axis().tickvals.at(-1)).toBe('2024-W47')
  })

  it('hands a non-weekly managed chart no relayout seam at all', () => {
    const definition = chart({ id: 'annual-mix', code: 'G01', kind: 'stacked_bar', period: 'calendar_year' })
    const annual = result({
      chart_id: 'annual-mix', groups: [BRAND_A],
      rows: [row({ year: 2024, group: BRAND_A.id }, { value: { value: 100, reason: null } })],
    })
    render(<ManagedChartRenderer chart={definition} result={annual} v2={v2} />)
    act(() => observer.emit(1366, 460))

    const figure = plotProps.last
    expect(figure?.onRelayout).toBeUndefined()
    // The figure is the plain measured-width build: no window, no range pin.
    expect(figure?.layout).toEqual(convertManagedChartPresentation(
      definition, annual, { ...v2, viewport: { width: 1366, sizing: 'content' } },
    ).figure.layout)
    expect((figure?.layout.xaxis as { range?: number[] }).range).toBeUndefined()
  })
})

/*
 * Task 478: the zoomed weekly window belongs to the accepted week domain, not
 * just to the chart id. A retained 100..110 range from a long accepted result
 * collapsed a replacement three-week result to [2.5, 2.5] and hid all but its
 * last Monday label. The regression below mounts the same chart id and replaces
 * the accepted result, so the reset is proven on the renderer's public seam.
 */
describe('weekly window resets when the accepted week domain changes (task 478)', () => {
  const THREE_WEEKS = ['2024-W22', '2024-W23', '2024-W24']
  const THREE_MONDAYS = ['27/05/2024', '03/06/2024', '10/06/2024']

  function weeklyDefinition(): PackageChartDefinition {
    return chart({
      id: 'theiss-g04', code: 'G04', kind: 'bar_line', period: 'iso_week_previous_year', show_totals: true,
    })
  }

  function weekRow(year: number, week: number): TypedRow {
    return row({ iso_year: year, iso_week: week, group: BRAND_A.id }, { value: { value: 10, reason: null } })
  }

  /** A long accepted weekly result: 130 contiguous weeks, 2024-W01 .. 2026-W26. */
  function longWeekly(): ChartResult {
    const rows: TypedRow[] = []
    for (const year of [2024, 2025, 2026]) {
      for (let week = 1; week <= 52 && rows.length < 130; week += 1) rows.push(weekRow(year, week))
    }
    return result({ chart_id: 'theiss-g04', groups: [BRAND_A], rows })
  }

  /** A three-week accepted result whose scope carries each week's canonical Monday. */
  function threeWeek(
    year: number, firstWeek: number, weekStarts: readonly [string, string, string],
  ): ChartResult {
    const weeks = [firstWeek, firstWeek + 1, firstWeek + 2]
    return result({
      chart_id: 'theiss-g04',
      scope: scope({
        iso_year: year,
        iso_week_start: weeks[0],
        iso_week_end: weeks[2],
        weekly_periods: weeks.map((week, index) => ({
          iso_year: year,
          iso_week: week,
          week_start: weekStarts[index],
          week_end: weekStarts[index],
          effective_start: weekStarts[index],
          effective_end: weekStarts[index],
          current_partial_week: false,
          prior_start: null,
          prior_end: null,
          prior_reason: null,
        })),
      }),
      groups: [BRAND_A],
      rows: weeks.map((week) => weekRow(year, week)),
    })
  }

  interface Axis {
    readonly categoryarray: string[]
    readonly tickvals: string[]
    readonly ticktext: string[]
    readonly range?: number[]
  }

  function axis(): Axis {
    return plotProps.last?.layout.xaxis as Axis
  }

  function relayout(): (event: Record<string, unknown>) => void {
    const handler = plotProps.last?.onRelayout
    if (!handler) throw new Error('the weekly chart handed no relayout seam to Plotly')
    return handler
  }

  function viewFor(chartResult: ChartResult) {
    return <ManagedChartRenderer chart={weeklyDefinition()} result={chartResult} v2={v2} />
  }

  beforeEach(() => {
    observer.reset()
    plotProps.renders = 0
    vi.stubGlobal('ResizeObserver', class {
      private readonly entry: (typeof observer.instances)[number]
      constructor(callback: (entries: Array<{ contentRect: { width: number; height: number } }>) => void) {
        this.entry = { callback, observer: this, targets: [] }
        observer.instances.push(this.entry)
      }
      observe(target: Element) { this.entry.targets.push(target) }
      unobserve(target: Element) { this.entry.targets = this.entry.targets.filter((item) => item !== target) }
      disconnect() { this.entry.targets = [] }
    })
  })

  afterEach(() => { vi.unstubAllGlobals() })

  it('falls back to the full range of the three-week result after a 100..110 zoom on a long result', () => {
    const view = render(viewFor(longWeekly()))
    act(() => observer.emit(1838, 460))
    act(() => relayout()({ 'xaxis.range[0]': 100, 'xaxis.range[1]': 110 }))
    // The zoom is a valid window on the 130-week domain and is kept while that domain is accepted.
    expect(axis().range).toEqual([100, 110])

    // Same mounted chart id, replaced accepted result: the new domain owns its viewport.
    // Pre-fix the retained ordinals clamped the three-week axis to [2.5, 2.5] and drew one label.
    view.rerender(viewFor(threeWeek(2024, 22, ['2024-05-27', '2024-06-03', '2024-06-10'])))

    expect(axis().range).toEqual([-0.5, 2.5])
    expect(axis().tickvals).toEqual(THREE_WEEKS)
    expect(axis().ticktext).toEqual(THREE_MONDAYS)
    expect(axis().categoryarray).toEqual(THREE_WEEKS)
  })

  it('resets a same-size replacement whose week keys differ, because ordinal validity alone cannot identify the domain', () => {
    const view = render(viewFor(threeWeek(2024, 22, ['2024-05-27', '2024-06-03', '2024-06-10'])))
    act(() => observer.emit(1838, 460))
    act(() => relayout()({ 'xaxis.range[0]': 0.5, 'xaxis.range[1]': 1.5 }))
    expect(axis().range).toEqual([0.5, 1.5])
    expect(axis().tickvals).toEqual(['2024-W23'])

    // The replacement has the same three-category ordinal space, so 0.5..1.5 stays
    // valid; only the ordered week keys identify that the accepted domain changed.
    view.rerender(viewFor(threeWeek(2025, 1, ['2024-12-30', '2025-01-06', '2025-01-13'])))

    expect(axis().range).toEqual([-0.5, 2.5])
    expect(axis().tickvals).toEqual(['2025-W01', '2025-W02', '2025-W03'])
    expect(axis().ticktext).toEqual(['30/12/2024', '06/01/2025', '13/01/2025'])
  })

  it('retains zoom through resize and an unchanged-domain rerender, then zooms and resets on the new domain', () => {
    const view = render(viewFor(longWeekly()))
    act(() => observer.emit(1838, 460))
    act(() => relayout()({ 'xaxis.range[0]': 100, 'xaxis.range[1]': 110 }))
    expect(axis().range).toEqual([100, 110])

    // An unrelated rerender with the same ordered week keys keeps the window.
    view.rerender(viewFor(longWeekly()))
    expect(axis().range).toEqual([100, 110])

    // A card resize recompiles at the new width and still keeps the window.
    act(() => observer.emit(390, 460))
    expect(plotProps.last?.layout.width).toBe(390)
    expect(axis().range).toEqual([100, 110])

    // A new accepted domain drops the window and draws its full range.
    view.rerender(viewFor(threeWeek(2024, 22, ['2024-05-27', '2024-06-03', '2024-06-10'])))
    expect(axis().range).toEqual([-0.5, 2.5])
    expect(axis().tickvals).toEqual(THREE_WEEKS)

    // A fresh zoom on the new domain applies, the same-range guard holds, and reset returns to its full range.
    act(() => relayout()({ 'xaxis.range[0]': 0.5, 'xaxis.range[1]': 1.5 }))
    expect(axis().range).toEqual([0.5, 1.5])
    expect(axis().tickvals).toEqual(['2024-W23'])
    const zoomed = plotProps.last
    const renders = plotProps.renders
    act(() => relayout()({ 'xaxis.range[0]': 0.5, 'xaxis.range[1]': 1.5 }))
    expect(plotProps.last).toBe(zoomed)
    expect(plotProps.renders).toBe(renders)

    act(() => relayout()({ 'xaxis.autorange': true }))
    expect(axis().range).toEqual([-0.5, 2.5])
    expect(axis().tickvals).toEqual(THREE_WEEKS)
    expect(axis().ticktext).toEqual(THREE_MONDAYS)
  })
})

describe('chart-level cutoff rendering (task 465)', () => {
  const known = (value: number) => ({ value, reason: null })
  const observed = (end: string | null) => ({
    coverage: 'observed_only' as const,
    observed_start: '2026-01-01',
    observed_end: end,
  })
  function weeklyResult(end: string | null = '2026-11-30'): ChartResult {
    return result({
      chart_id: 'weekly',
      scope: scope({ date_start: '2026-01-01', date_end: '2026-12-15' }),
      groups: [BRAND_A],
      rows: [
        row({ iso_year: 2026, iso_week: 1, group: BRAND_A.id }, { value: known(10) }),
        row({ iso_year: 2026, iso_week: 2, group: BRAND_A.id }, { value: known(20) }),
      ],
      observed_range: observed(end),
    })
  }
  const weeklyChart = chart({ id: 'weekly', kind: 'bar_line', period: 'iso_week_previous_year' })

  it('renders the exact fallback caption for a chart without a year label', () => {
    renderFigure(weeklyChart, weeklyResult())
    const caption = screen.getByTestId('managed-chart-cutoff-weekly')
    expect(caption).toBeVisible()
    expect(caption.textContent).toBe('2026 (по 30.11)')
  })

  it('renders the same fallback caption on the marked V2 path', () => {
    renderFigureV2(weeklyChart, weeklyResult())
    expect(screen.getByTestId('managed-chart-cutoff-weekly').textContent).toBe('2026 (по 30.11)')
  })

  it('shows a complete year as plain YYYY in the fallback caption', () => {
    renderFigure(weeklyChart, weeklyResult('2026-12-31'))
    expect(screen.getByTestId('managed-chart-cutoff-weekly').textContent).toBe('2026')
  })

  it('passes the cutoff year label to the plot for a year-axis chart', () => {
    const annualChart = chart({ id: 'annual', kind: 'stacked_bar', period: 'calendar_year' })
    const annualResult = result({
      chart_id: 'annual',
      groups: [BRAND_A],
      rows: [
        row({ year: 2024, group: BRAND_A.id }, { value: known(10) }),
        row({ year: 2026, group: BRAND_A.id }, { value: known(20) }),
      ],
      observed_range: observed('2026-11-30'),
    })
    const { figure } = renderFigureV2(annualChart, annualResult)
    expect((figure.layout.xaxis as { ticktext?: string[] }).ticktext)
      .toEqual(['2024', '2026 (по 30.11)'])
    // A year-axis chart carries the label in the plot, not as a duplicate caption.
    expect(screen.queryByTestId('managed-chart-cutoff-annual')).not.toBeInTheDocument()
  })

  it('omits the caption for unknown, uncomputed, legacy and empty chart states', () => {
    const legacy = { ...weeklyResult(), observed_range: undefined }
    const first = renderFigureV2(weeklyChart, legacy)
    expect(screen.queryByTestId('managed-chart-cutoff-weekly')).not.toBeInTheDocument()
    first.view.unmount()

    const second = renderFigureV2(weeklyChart, {
      ...weeklyResult(),
      observed_range: { coverage: 'uncomputed', observed_start: null, observed_end: null },
    })
    expect(screen.queryByTestId('managed-chart-cutoff-weekly')).not.toBeInTheDocument()
    second.view.unmount()

    renderFigureV2(weeklyChart, { ...weeklyResult(), status: 'empty', rows: [] })
    expect(screen.queryByTestId('managed-chart-cutoff-weekly')).not.toBeInTheDocument()
  })

  it('derives the caption from the accepted chart range, not the client clock', () => {
    vi.useFakeTimers()
    try {
      vi.setSystemTime(new Date('2031-04-05T23:59:59Z'))
      renderFigure(weeklyChart, weeklyResult('2026-11-30'))
      expect(screen.getByTestId('managed-chart-cutoff-weekly').textContent).toBe('2026 (по 30.11)')
    } finally {
      vi.useRealTimers()
    }
  })
})
