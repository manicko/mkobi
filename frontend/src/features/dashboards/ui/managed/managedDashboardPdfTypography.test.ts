/**
 * Behaviour contract for the separated screen/PDF figure typography (task 038).
 *
 * The dashboard design draws its charts at 11–12 px on screen, and the live chart
 * and the per-chart PNG must keep that design. The dashboard PDF instead places
 * the same figure into an A3 slot, where the screen sizes fall under the 9 pt
 * floor, so it compiles the *same* chart data with its own profile through the
 * same builder. These tests prove the split at its real boundaries:
 *
 * - the approved screen tokens are exactly 12 px axes/legends and 11 px labels,
 *   and the real figure builder draws them;
 * - the PDF adapter passes its own profile through the figure builder and hands
 *   the planner that profile, not the screen one;
 * - the dashboard PDF command compiles its figures at the PDF profile while an
 *   identical PNG command keeps the screen profile, with everything except the
 *   four text sizes equal;
 * - a default coherent eleven-chart PDF clears the 9 pt floor and 032's geometry,
 *   and an impossible placement still refuses instead of clamping.
 */

import { describe, expect, it } from 'vitest'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type { ChartResult, GroupIdentity } from '../../../../shared/types/managedDashboard.types'
import type { ManagedExportSnapshotV1 } from '../../model/managedDashboardExport'
import { MANAGED_EXPORT_SNAPSHOT_VERSION, type ManagedExportPosition } from '../../model/managedDashboardExportSnapshot'
import {
  MANAGED_PDF_PAGE,
  MANAGED_PDF_TYPE,
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
  type ManagedPdfPlanResult,
} from '../../model/managedDashboardPdfPlan'
import {
  MANAGED_PDF_FIGURE_TYPE,
  MANAGED_SCREEN_FIGURE_TYPE,
  type ManagedFigureTypography,
} from '../charts/managedChartFigureType'
import { convertManagedChartPresentation } from '../charts/managedChartConversion'
import { MANAGED_V2_FIGURE_TYPE, convertManagedV2Figure } from '../charts/managedChartV2Figure'
import {
  MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX,
  MANAGED_DASHBOARD_PDF_FIGURE_TYPE,
  MANAGED_DASHBOARD_PDF_VIEWPORT,
  managedDashboardPdfGeometry,
  planManagedDashboardPdf,
} from './managedDashboardPdfPlan'

// ---------------------------------------------------------------------------
// Fixture: the design's frozen rows [1,2] [3] [4] [5,6] [7,8] [9] [10] [11].
// ---------------------------------------------------------------------------

const ROW_CHART_COUNTS = [2, 1, 1, 2, 2, 1, 1, 1] as const
const TITLES = [
  'Динамика объемов', 'Динамика доли', 'YTD объемы', 'Недельная динамика',
  'Хронометражи', 'Тип ролика', 'Распространение', 'Прайм-тайм',
  'Позиция в рекламном блоке', 'Распределение по телеканалам', 'Недельные веса YTD vs YA',
] as const

function chartAt(index: number): PackageChartDefinition {
  return {
    id: `chart-${index + 1}`,
    code: `G${String(index + 1).padStart(2, '0')}`,
    title: TITLES[index],
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
  }
}

function bindingOf(): DashboardPackageBinding {
  const charts: PackageChartDefinition[] = []
  const sections: DashboardPackageBinding['snapshot']['layout']['sections'] = []
  let next = 0
  ROW_CHART_COUNTS.forEach((count, row) => {
    const rowCharts = Array.from({ length: count }, () => chartAt(next++))
    charts.push(...rowCharts)
    sections.push({ id: `row-${row + 1}`, chart_ids: rowCharts.map((entry) => entry.id), filter_ids: [] })
  })
  const definition: DashboardPackageDefinition = {
    manifest: {
      key: 'theiss', schema_version: 1, version: '2.0.0', title: 'Theiss',
      processor: 'theiss_v2', processor_version: 2, required_capabilities: ['entity_scope_v2'],
      files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
    },
    processing: {
      delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
      fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
      eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
      ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
    },
    metrics: {
      default: 'RtgPerSum', duration_scale_seconds: 30, duration_families: [],
      measures: [{ id: 'RtgPerSum', label: 'Rtg', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
    },
    charts,
    filters: [],
    layout: { top_filter_ids: [], sections, stack_on_narrow_screens: true },
  }
  return {
    package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
    processor_version: 2, fingerprint: 'fp', data_contract_fingerprint: 'contract',
    definition_revision: 1, runtime_ids: {}, snapshot: definition,
  }
}

const BINDING = bindingOf()

function resultOf(chartId: string): ChartResult {
  return {
    chart_id: chartId,
    status: 'complete',
    scope: {
      audience: 'Взрослые 18+', category: null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: 2026,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд А' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 1379, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
}

function snapshotOf(): ManagedExportSnapshotV1 {
  const positions: ManagedExportPosition[] = BINDING.snapshot.layout.sections.flatMap((section) =>
    section.chart_ids.map((chartId) => {
      const source = BINDING.snapshot.charts.find((entry) => entry.id === chartId) as PackageChartDefinition
      return { chartId, sectionId: section.id, label: source.title, code: source.code, kind: 'chart' as const, state: { kind: 'ready' } as const }
    }),
  )
  const results: Record<string, ChartResult> = {}
  for (const position of positions) results[position.chartId] = resultOf(position.chartId)
  return {
    metadata: {
      version: MANAGED_EXPORT_SNAPSHOT_VERSION, dimension_mode: 'brand', category_ids: [], date_from: '2026-01-01', date_to: '2026-01-31',
      audience_id: 'Взрослые 18+', rating_type: 'RtgPerSum', entity_ids: [], structure_year: 2026, palette_id: 'D',
      labels: {
        palette: 'Палитра D', dimension_mode: 'brand', categories: 'Категории', audience: 'Аудитория',
        measure: 'Рейтинг', rating_type: 'Рейтинг', profile_year: 'Год',
        sections: BINDING.snapshot.layout.sections.map((section) => ({ id: section.id, heading: section.heading ?? null })),
        charts: positions.map((position) => ({ chart_id: position.chartId, code: position.code, title: position.label })),
      },
      generation: {
        fingerprint: 'fp', definition_revision: 1, published_revision: 1, reset_epoch: 0,
        schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract',
      },
    },
    serialized: '{"version":1,"label":"Рынок и динамика"}',
    figureInput: { paletteId: 'D', dimensionMode: 'brand' },
    queryIdentity: { actor_id: 'a', session_revision: 0, dashboard_id: 'd', generation: 'g', market: 'm', structure: 's' },
    positions,
    results,
  }
}

/** A figure for one declared chart, compiled through the real builder. */
function figureOf(chartId: string, type?: ManagedFigureTypography) {
  const definition = BINDING.snapshot.charts.find((chart) => chart.id === chartId) as PackageChartDefinition
  return convertManagedV2Figure(definition, resultOf(chartId), snapshotOf().figureInput, type)
}

/** Every font size a figure draws. */
function textSizes(figure: unknown): number[] {
  const sizes: number[] = []
  const visit = (node: unknown): void => {
    if (Array.isArray(node)) { for (const entry of node) visit(entry); return }
    if (node === null || typeof node !== 'object') return
    for (const [key, value] of Object.entries(node as Record<string, unknown>)) {
      if (/^(font|textfont|tickfont|insidetextfont|outsidetextfont|titlefont)$/.test(key) &&
        typeof value === 'object' && value !== null && typeof (value as { size?: unknown }).size === 'number') {
        sizes.push((value as { size: number }).size)
      }
      visit(value)
    }
  }
  visit(figure)
  return sizes
}

/** A figure without its text sizes, so two profiles can be compared for content. */
function withoutSizes(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(withoutSizes)
  if (value === null || typeof value !== 'object') return value
  const copy: Record<string, unknown> = {}
  for (const [key, entry] of Object.entries(value as Record<string, unknown>)) {
    if ((key === 'size' || key === 'minsize') && typeof entry === 'number') continue
    copy[key] = withoutSizes(entry)
  }
  return copy
}

// ---------------------------------------------------------------------------
// The approved screen design
// ---------------------------------------------------------------------------

describe('managed V2 typography — the approved screen design', () => {
  it('draws 12 px axes/legends and 11 px bar labels through the real figure builder', () => {
    expect(MANAGED_SCREEN_FIGURE_TYPE).toEqual({ axisPx: 12, labelPx: 11 })
    // The live chart keeps the screen profile.
    expect(MANAGED_V2_FIGURE_TYPE).toBe(MANAGED_SCREEN_FIGURE_TYPE)
    for (const position of snapshotOf().positions) {
      const figure = figureOf(position.chartId)
      const sizes = textSizes(figure)
      expect(sizes.length).toBeGreaterThan(0)
      expect(new Set(sizes)).toEqual(new Set([12, 11]))
      // The bar label hiding floor is one pixel under the label font.
      expect((figure.layout as { uniformtext?: { minsize?: number } }).uniformtext?.minsize).toBe(10)
    }
  })
})

// ---------------------------------------------------------------------------
// The PDF profile through the same builder
// ---------------------------------------------------------------------------

describe('managed V2 typography — the PDF profile through the same builder', () => {
  it('compiles the same chart at 17 px with identical data, palette and layout anchors', () => {
    expect(MANAGED_PDF_FIGURE_TYPE).toEqual({ axisPx: 17, labelPx: 17 })
    for (const position of snapshotOf().positions) {
      const screen = figureOf(position.chartId)
      const pdf = figureOf(position.chartId, MANAGED_PDF_FIGURE_TYPE)
      expect(new Set(textSizes(pdf))).toEqual(new Set([17]))
      // Every non-text attribute is identical: values, semantic colors, palette,
      // axis anchors, trace order and config.
      expect(withoutSizes(pdf.layout)).toEqual(withoutSizes(screen.layout))
      expect(withoutSizes(pdf.data)).toEqual(withoutSizes(screen.data))
      expect(pdf.config).toEqual(screen.config)
    }
  })

  it('passes the PDF profile through the presentation converter the commands use', () => {
    const presentation = convertManagedChartPresentation(
      BINDING.snapshot.charts[0], resultOf('chart-1'), snapshotOf().figureInput, MANAGED_PDF_FIGURE_TYPE,
    )
    expect(presentation.state).toEqual({ kind: 'ready' })
    expect(new Set(textSizes(presentation.figure))).toEqual(new Set([17]))
  })

  it('hands the planner only the PDF profile, never the screen one', () => {
    expect(MANAGED_DASHBOARD_PDF_FIGURE_TYPE).toBe(MANAGED_PDF_FIGURE_TYPE)
    expect(MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX).toBe(17)
    expect(MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX).not.toBe(MANAGED_SCREEN_FIGURE_TYPE.labelPx)

    const geometry = managedDashboardPdfGeometry(snapshotOf())
    expect(Object.keys(geometry)).toHaveLength(11)
    for (const entry of Object.values(geometry)) {
      expect(entry.typography).toBe(MANAGED_PDF_FIGURE_TYPE)
      expect(entry.width).toBe(MANAGED_DASHBOARD_PDF_VIEWPORT.width)
      expect(entry.height).toBe(MANAGED_DASHBOARD_PDF_VIEWPORT.height)
    }
  })

  it('plans the default coherent eleven-chart PDF above the 9 pt floor with 032 geometry', () => {
    const plan = planManagedDashboardPdf(BINDING, snapshotOf())
    expect(plan.ok, JSON.stringify(plan)).toBe(true)
    if (!plan.ok) return
    const contentWidth = MANAGED_PDF_PAGE.widthPt - 2 * MANAGED_PDF_PAGE.marginPt
    const placed: number[] = []
    for (const page of plan.pages) {
      for (const block of page.blocks) {
        if (block.kind !== 'chart') continue
        placed.push(block.image.scaledLabelPt)
        expect(block.image.scaledLabelPt).toBeGreaterThanOrEqual(MANAGED_PDF_TYPE.chartLabelFloorPt)
        expect(block.image.widthPt).toBeLessThanOrEqual(contentWidth + 1e-9)
        expect(block.image.widthPt / block.image.heightPt).toBeCloseTo(
          block.image.sourceWidth / block.image.sourceHeight, 6,
        )
      }
    }
    expect(placed).toHaveLength(11)
  })

  it('refuses an impossible placement instead of clamping the profile below the floor', () => {
    // The same PDF profile, but measured against a source so large that a full
    // content-width slot shrinks 17 px under the 9 pt floor: the planner must
    // refuse rather than shrink or clamp it silently.
    const snapshot = snapshotOf()
    const charts: Record<string, ManagedPdfChartGeometry> = {}
    for (const position of snapshot.positions) {
      charts[position.chartId] = { width: 4200, height: 650, typography: MANAGED_PDF_FIGURE_TYPE }
    }
    const plan: ManagedPdfPlanResult = planManagedPdfPages({ snapshot, binding: BINDING, charts })
    expect(plan.ok).toBe(false)
    if (plan.ok) return
    expect(plan.reason).toBe('chart_label_floor')
    expect(plan.chartCodes.length).toBeGreaterThan(0)
  })
})

// ---------------------------------------------------------------------------
// Segment marker colours: screen/PDF parity and the truncated population
// ---------------------------------------------------------------------------

describe('managed V2 segment marker colours — screen, PDF and the truncated population', () => {
  const SEGMENTS = ['ПЕРВЫЙ', 'РОССИЯ 1', 'РОССИЯ 24', 'НТВ', 'ТНТ', 'СТС']

  function groupsOf(count: number): GroupIdentity[] {
    return Array.from({ length: count }, (_, index) => ({
      kind: 'brand', id: `brand:${index}`, value: `B${index}`, label: `Бренд ${index}`,
    }))
  }

  function channelChart(): PackageChartDefinition {
    return {
      ...chartAt(9),
      id: 'channel', code: 'G10', title: TITLES[9],
      kind: 'share_bar', orientation: 'v', period: 'profile_year', denominator: 'display_group',
      segment_field: 'channel', segment_labels: 'percent',
    }
  }

  function channelResult(groups: readonly GroupIdentity[]): ChartResult {
    return {
      ...resultOf('channel'),
      groups: [...groups],
      rows: groups.flatMap((group) => SEGMENTS.map((segment) => ({
        key: { group: group.id, segment },
        values: { value: { value: 1, reason: null }, share: { value: 1 / SEGMENTS.length, reason: null } },
      }))),
      segment_order: [...SEGMENTS],
      true_row_count: groups.length * SEGMENTS.length,
      returned_row_count: groups.length * SEGMENTS.length,
    }
  }

  function fills(figure: ReturnType<typeof convertManagedV2Figure>): string[] {
    return figure.data.filter((trace) => trace.type === 'bar')
      .map((trace) => (trace as { marker?: { color?: string } }).marker?.color ?? '')
  }

  it('draws the same segment marker colours at screen and PDF typography', () => {
    const fixture = channelResult(groupsOf(6))
    const screen = convertManagedV2Figure(channelChart(), fixture, snapshotOf().figureInput)
    const pdf = convertManagedV2Figure(channelChart(), fixture, snapshotOf().figureInput, MANAGED_PDF_FIGURE_TYPE)
    expect(fills(pdf)).toEqual(fills(screen))
    expect(fills(screen)).toHaveLength(SEGMENTS.length)
    expect(new Set(fills(screen)).size).toBe(SEGMENTS.length)
  })

  it('keeps every surviving channel fill when the PDF population is truncated in canonical order', () => {
    const full = channelResult(groupsOf(6))
    const truncated = channelResult(groupsOf(6).slice(0, 3))
    const fullFills = fills(convertManagedV2Figure(channelChart(), full, snapshotOf().figureInput, MANAGED_PDF_FIGURE_TYPE))
    const truncatedFills = fills(convertManagedV2Figure(channelChart(), truncated, snapshotOf().figureInput, MANAGED_PDF_FIGURE_TYPE))
    // The walk list is the declared `segment_order`, so dropping groups cannot move a channel fill.
    expect(truncatedFills).toEqual(fullFills)
  })
})
