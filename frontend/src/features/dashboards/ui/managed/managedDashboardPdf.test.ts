/**
 * Behaviour contract for the lazy browser PDF encoder of the managed V2
 * dashboard export (task 010, plan 26 §DV2-4C).
 *
 * Two pure callables carry almost the whole contract — the document-definition
 * builder and the bundled-font cmap reader — and both are exercised directly.
 * The encoder itself is driven through its one injected port (`loadPdfMake`),
 * so no real PDF bytes and no real `pdfmake` chunk ever run in a unit test.
 *
 * The bundled `pdfmake` TTF files are read from `node_modules` by the tests
 * (research file, not a source dependency): the glyph-coverage proof must come
 * from the bytes the application will actually ship, not from a fixture copied
 * by hand.
 */

import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import type { ManagedChartPresentationState } from '../charts/managedChartConversion'
import type { ManagedExportPosition, ManagedExportSnapshotV1 } from '../../model/managedDashboardExportSnapshot'
import type { ManagedExportPdfRequest } from '../../model/managedDashboardExport'
import {
  MANAGED_PDF_PAGE,
  MANAGED_PDF_TYPE,
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
  type ManagedPdfPagePlan,
} from '../../model/managedDashboardPdfPlan'
import {
  MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY,
  MANAGED_PDF_GLYPH_FILTER,
  MANAGED_PDF_PANEL_FILL,
  MANAGED_PDF_VIEWPORT,
  ManagedPdfRefusalError,
  createManagedDashboardPdfEncoder,
  isManagedPdfFailure,
  managedDashboardPdfBlobPort,
  managedPdfDocumentDefinition,
  missingPdfGlyphs,
  parsePdfFontCmapFormat4,
  type ManagedPdfDocDefinition,
  type ManagedPdfEncodeRequest,
  type ManagedPdfEncoderOptions,
} from './managedDashboardPdf'

const requireFromFrontend = createRequire(join(process.cwd(), 'package.json'))

/** The absolute path of one bundled `pdfmake` asset. */
function bundledPath(relative: string): string {
  return requireFromFrontend.resolve(`pdfmake/${relative}`)
}

/** Read one bundled font as the bytes pdfmake ships. */
function bundledFontBytes(file: 'Roboto-Regular.ttf' | 'Roboto-Medium.ttf'): ArrayBuffer {
  const bytes = readFileSync(bundledPath(`fonts/Roboto/${file}`))
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)
}

const PDF_ADAPTER_SOURCE = join(process.cwd(), 'src/features/dashboards/ui/managed/managedDashboardPdf.ts')

// A 1x1 PNG data URL; the encoder never decodes it, it only passes it through.
const PNG_DATA_URL =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='

// ---------------------------------------------------------------------------
// Fixture: the design's frozen rows [1,2] [3] [4] [5,6] [7,8] [9] [10] [11] —
// eleven positions over eight declared sections, with Cyrillic headings,
// captions and audience labels exactly as the V2 resources carry them.
// ---------------------------------------------------------------------------

const ROW_CHART_COUNTS = [2, 1, 1, 2, 2, 1, 1, 1] as const

const SECTION_HEADINGS = [
  '01 · Динамика объёмов размещения',
  '02 · Хронометражи',
  '03 · Пики просмотра',
  '04 · Структура аудитории',
  '05 · Каналы размещения',
  '06 · Узнаваемость бренда',
  '07 · Еженедельный охват',
  '08 · Итоговые показатели',
] as const

const EMPTY_STATE: ManagedChartPresentationState = { kind: 'empty' }

function chart(code: string, title: string): PackageChartDefinition {
  return {
    id: `chart-${code}`,
    code,
    title,
    kind: 'stacked_bar',
    orientation: 'v',
    period: 'calendar_year',
    dimensions: [],
    measure_ids: [],
    denominator: 'none',
    segment_labels: 'absolute',
  }
}

const POSITION_TITLES = [
  'Динамика объёмов',
  'Рынок и динамика',
  'Хронометражи',
  'Пики просмотра',
  'Структура аудитории',
  'Каналы размещения',
  'Узнаваемость бренда',
  'Еженедельный охват',
  'Итоговые показатели',
  'Ёмкость рынка',
  'доля, %',
] as const

function makeDefinition(): DashboardPackageDefinition {
  const charts: PackageChartDefinition[] = []
  const sections: DashboardPackageDefinition['layout']['sections'] = []
  let next = 0
  ROW_CHART_COUNTS.forEach((count, row) => {
    const rowCharts = Array.from({ length: count }, () => chart(`H2-${row + 1}.${next}`, POSITION_TITLES[next++]))
    charts.push(...rowCharts)
    sections.push({
      id: `row-${row + 1}`,
      chart_ids: rowCharts.map((entry) => entry.id),
      filter_ids: [],
      heading: SECTION_HEADINGS[row],
    })
  })
  return {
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
}

const binding: DashboardPackageBinding = {
  package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
  processor_version: 2, fingerprint: 'fp', data_contract_fingerprint: 'contract',
  definition_revision: 1, runtime_ids: {}, snapshot: makeDefinition(),
}

const definition = binding.snapshot

function declaredPositions(): ManagedExportPosition[] {
  const byId = new Map(definition.charts.map((entry) => [entry.id, entry]))
  return definition.layout.sections.flatMap((section) =>
    section.chart_ids.map((chartId) => {
      const source = byId.get(chartId) as PackageChartDefinition
      return {
        chartId: source.id,
        sectionId: section.id,
        label: source.title,
        code: source.code,
        kind: 'chart' as const,
        state: { kind: 'ready' },
      }
    }),
  )
}

function resultFor(position: ManagedExportPosition): ChartResult {
  return {
    chart_id: position.chartId,
    status: 'complete',
    scope: {
      audience: 'Взрослые 18+', category: null, advertisers: [],
      date_start: '2026-01-01', date_end: '2026-01-31', profile_year: 2026,
      iso_year: null, iso_week_start: null, iso_week_end: null,
      current_partial_week: false, active_week_threshold: null,
      weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд А' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 1, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
}

function snapshot(overrides: Partial<ManagedExportSnapshotV1> = {}): ManagedExportSnapshotV1 {
  const positions = declaredPositions()
  const results: Record<string, ChartResult> = {}
  for (const position of positions) results[position.chartId] = resultFor(position)
  return {
    metadata: {
      version: 1,
      dimension_mode: 'brand',
      category_ids: [],
      date_from: '2026-01-01',
      date_to: '2026-01-31',
      audience_id: 'Взрослые 18+',
      rating_type: 'RtgPerSum',
      entity_ids: [],
      structure_year: 2026,
      palette_id: 'D',
      labels: {
        palette: 'Палитра D', dimension_mode: 'brand', categories: 'Категории', audience: 'Аудитория',
        measure: 'Рейтинг', rating_type: 'Рейтинг', profile_year: 'Год',
        sections: definition.layout.sections.map((section) => ({ id: section.id, heading: section.heading ?? null })),
        charts: positions.map((position) => ({ chart_id: position.chartId, code: position.code, title: position.label })),
      },
      generation: {
        fingerprint: 'fp', definition_revision: 1, published_revision: 1, reset_epoch: 0,
        schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract',
      },
    },
    serialized: JSON.stringify({ frozen: true, label: 'Рынок и динамика' }),
    figureInput: { paletteId: 'D', dimensionMode: 'brand' },
    queryIdentity: { actor_id: 'a', session_revision: 0, dashboard_id: 'd', generation: 'g', market: 'm', structure: 's' },
    positions,
    results,
    ...overrides,
  }
}

function geometriesFor(positions: readonly ManagedExportPosition[]): Record<string, ManagedPdfChartGeometry> {
  const map: Record<string, ManagedPdfChartGeometry> = {}
  for (const position of positions) map[position.chartId] = { width: 1600, height: 650, labelPt: 14 }
  return map
}

function pagePlan(frozen: ManagedExportSnapshotV1): ManagedPdfPagePlan {
  const result = planManagedPdfPages({ snapshot: frozen, binding, charts: geometriesFor(frozen.positions) })
  if (!result.ok) throw new Error(`unexpected planner refusal: ${result.reason}`)
  return result
}

/** One rendered image per planned chart block, in the plan's page order. */
function imageList(
  frozen: ManagedExportSnapshotV1,
  plan: ManagedPdfPagePlan = pagePlan(frozen),
  dataUrl: string = PNG_DATA_URL,
): ManagedExportPdfRequest['images'] {
  return plan.pages
    .flatMap((page) => page.blocks.flatMap((block) => (block.kind === 'chart' ? [block.position.chartId] : [])))
    .map((chartId) => ({ chartId, dataUrl }))
}

/**
 * A real 16x16 RGB PNG: pdfmake's `getBuffer` path compresses PNG pixels with a
 * Web Worker, which the jsdom test environment does not provide, so the real
 * encoder is exercised through `getBuffer` on an image it can split itself.
 */
const REAL_PNG_DATA_URL =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAABjklEQVR42g3LkQJAIQxA0XAYDodhOByG4XAYhuH99PeOn9Ya0ugNbVhjNGbDG9FYjd3IRjVO4zZeozVBhC6oYMIQpuBCCEvYQgolHOEKT/7QkU7vaMc6ozM73onO6uxOdqpzOrfz+h8UUbqiiilDmYoroSxlK6mUcpSrPP2DIUY31DBjGNNwI4xlbCONMo5xjWd/GMigD3RggzGYAx/EYA32IAc1OIM7eOMPE5n0iU5sMiZz4pOYrMme5KQmZ3Inb/7BEac76pgznOm4E85ytpNOOce5zvM/BBL0QAMLRjADDyJYwQ4yqOAEN3jxh4Us+kIXthiLufBFLNZiL3JRi7O4i7f+sJFN3+jGNmMzN76JzdrsTW5qczZ38/YfEkl6ooklI5mJJ5GsZCeZVHKSm7z8QyFFL7SwYhSz8CKKVewiiypOcYtXfzjIoR/0YIdxmAc/xGEd9iEPdTiHe3jnDxe59Ite7DIu8+KXuKzLvuSlLudyL+/+4SGP/tCHPcZjPvwRj/XYj3zU4zzu4z0+C0f4ARbfv+oAAAAASUVORK5CYII='

/** The definition a passing build produces; a builder refusal throws instead. */
function documentOf(result: ReturnType<typeof managedPdfDocumentDefinition>): ManagedPdfDocDefinition {
  if (isManagedPdfFailure(result)) throw new Error('unexpected builder refusal: ' + result.reason)
  return result
}

function build(
  frozen: ManagedExportSnapshotV1 = snapshot(),
  plan: ManagedPdfPagePlan = pagePlan(frozen),
): ManagedPdfDocDefinition {
  return documentOf(managedPdfDocumentDefinition({ plan, snapshot: frozen, images: imageList(frozen, plan) }))
}

/** Containers snapshots no longer need; a plain record is enough here. */
type Node = Record<string, unknown>

function nodes(content: unknown): Node[] {
  return (Array.isArray(content) ? content : [content]).filter(
    (entry): entry is Node => entry !== null && typeof entry === 'object',
  )
}

/** The leaves of one planned page node; a page is a valid `{ stack }` node. */
function pageNodes(node: Node): Node[] {
  return nodes(node.stack)
}

/** Every page node of the document, each asserted to be the valid stack shape. */
function pages(doc: ManagedPdfDocDefinition): Node[] {
  const content = nodes(doc.content)
  for (const page of content) {
    expect(Array.isArray(page.stack)).toBe(true)
    expect(page.content).toBeUndefined()
  }
  return content
}

/** A page's leaves; a page is the valid `{ stack }` node, never a nested content. */
function contentLeaves(page: Node): Node[] {
  return pageNodes(page)
}

function textOf(node: Node): string {
  const text = node.text
  return typeof text === 'string' ? text : ''
}

// ---------------------------------------------------------------------------
// Injected-port harness
// ---------------------------------------------------------------------------

interface FakePdfMake {
  addVirtualFileSystem: (vfs: Record<string, string>) => void
  createPdf: (docDefinition: object) => { getBlob: () => Promise<Blob> }
}

/** A non-empty PDF-shaped blob, so the encoder's own byte check sees real bytes. */
function pdfBlob(): Blob {
  return new Blob(['%PDF-1.7\n'], { type: 'application/pdf' })
}

/** Base64 of the real bundled byte arrays, so the fake VFS behaves like `vfs_fonts`. */
function bundledVfs(): Record<string, string> {
  return {
    'Roboto-Regular.ttf': Buffer.from(bundledFontBytes('Roboto-Regular.ttf')).toString('base64'),
    'Roboto-Medium.ttf': Buffer.from(bundledFontBytes('Roboto-Medium.ttf')).toString('base64'),
  }
}

interface Harness {
  loads: () => number
  vfs: () => Record<string, string> | null
  definitions: () => object[]
  options: ManagedPdfEncoderOptions
}

function harness(getBlob: () => Promise<Blob> = () => Promise.resolve(pdfBlob())): Harness {
  let loads = 0
  let registered: Record<string, string> | null = null
  const captured: object[] = []
  const module: FakePdfMake = {
    addVirtualFileSystem: (vfs) => { registered = vfs },
    createPdf: (docDefinition) => {
      captured.push(docDefinition)
      return { getBlob }
    },
  }
  return {
    loads: () => loads,
    vfs: () => registered,
    definitions: () => captured,
    options: {
      loadPdfMake: () => {
        loads += 1
        return Promise.resolve({ pdfMake: module, fonts: bundledVfs() })
      },
    },
  }
}

/** 005's request plus 009's page plan, as the typed encoder consumes it. */
function request(overrides: Partial<ManagedExportPdfRequest> = {}): ManagedPdfEncodeRequest {
  const frozen = snapshot()
  const plan = pagePlan(frozen)
  return {
    snapshot: frozen,
    images: imageList(frozen, plan),
    viewport: { ...MANAGED_PDF_VIEWPORT },
    plan,
    ...overrides,
  }
}

// ---------------------------------------------------------------------------

describe('managed dashboard PDF — frozen layout constants', () => {
  it('reuses 009\'s A3 landscape page, margin and type scale without duplicating them', () => {
    expect(MANAGED_PDF_VIEWPORT).toEqual({ width: 1600, height: 650 })
    expect(MANAGED_PDF_PAGE).toEqual({
      widthPt: 1190.55, heightPt: 841.89, orientation: 'landscape', marginPt: 24,
    })
    expect(MANAGED_PDF_TYPE.bodyPt).toBe(12)
    expect(MANAGED_PDF_TYPE.chartLabelFloorPt).toBe(9)
    expect(MANAGED_PDF_PANEL_FILL).toBe('#f3f5f8')
    expect(MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY).toBe('mkobi.export.snapshot.v1')
  })

  it('marks every text leaf no-break so a written caption line is never re-wrapped by pdfmake', () => {
    expect(MANAGED_PDF_GLYPH_FILTER.source).toBe('\\p{Cc}|\\p{Cn}')
  })
})

describe('managed dashboard PDF — document definition', () => {
  it('declares A3 landscape with the frozen 24pt margins and bundled Roboto only', () => {
    const doc = build()
    expect(doc.pageSize).toBe('A3')
    expect(doc.pageOrientation).toBe('landscape')
    expect(doc.pageMargins).toBe(MANAGED_PDF_PAGE.marginPt)
    expect(doc.defaultStyle).toMatchObject({
      font: 'Roboto',
      fontSize: MANAGED_PDF_TYPE.bodyPt,
      lineHeight: MANAGED_PDF_TYPE.lineHeight,
    })
    // Only the bundled family: no URL or CDN font reference anywhere.
    expect(JSON.stringify(doc)).not.toMatch(/https?:/)
  })

  it('writes the frozen snapshot JSON verbatim to info.MKOBIExportSnapshotV1', () => {
    const frozen = snapshot()
    const doc = build(frozen)
    const info = doc.info
    expect(info[MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY]).toBe(frozen.serialized)
    // Not a re-serialization of the object: the exact captured string was used.
    expect(info[MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY]).not.toBe(JSON.stringify(frozen.metadata))
    expect(JSON.parse(info[MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY])).toEqual({ frozen: true, label: 'Рынок и динамика' })
  })

  it('renders the headline context, then every page and block in the plan\'s exact order', () => {
    const frozen = snapshot()
    const plan = pagePlan(frozen)
    const doc = build(frozen, plan)
    const content = pages(doc)

    // One page-break separator between consecutive pages, never before the first.
    const breaks = content.filter((node) => node.pageBreak === 'before').length
    expect(breaks).toBe(plan.pageCount - 1)
    expect(content[0].pageBreak).toBeUndefined()
    // Every later page declares its own break explicitly, in plan order.
    expect(content.map((page) => page.pageBreak)).toEqual(
      content.map((_page, index) => (index === 0 ? undefined : 'before')),
    )

    // The context lines open the first page's content, after the document title.
    const firstPageLeaves = contentLeaves(content[0])
    expect(firstPageLeaves.slice(0, 3).map(textOf)).toEqual([
      'Рынок и динамика — панель показателей',
      'Аудитория: Аудитория · Палитра: Палитра D · Год структуры: 2026',
      'Период: 2026-01-01 — 2026-01-31 · Категории: Категории · Показатель: Рейтинг',
    ])

    // Headings and captions keep the planner's order on every page.
    let headings = 0
    const opener = 3 // the document title and the two context lines open page one
    for (const page of plan.pages) {
      const expected: string[] = []
      for (const block of page.blocks) {
        // A heading is one text leaf; a caption is one leaf per planned caption line.
        if (block.kind === 'heading') expected.push(block.heading)
        if (block.kind === 'chart') expected.push(...block.captionLines)
        if (block.kind === 'status') expected.push(...block.captionLines, block.statusText)
      }
      const textLeaves = contentLeaves(content[page.number - 1])
        .filter((leaf) => typeof leaf.text === 'string' && typeof leaf.image !== 'string')
      const actual = textLeaves.slice(page.number === 1 ? opener : 0)
      expect(actual.map(textOf)).toEqual(expected)
      // Every heading leaf is set in the bold title style.
      for (const leaf of actual) {
        if (page.blocks.some((block) => block.kind === 'heading' && block.heading === textOf(leaf))) {
          expect(leaf).toMatchObject({ bold: true, fontSize: MANAGED_PDF_TYPE.titlePt })
          headings += 1
        }
      }
    }
    expect(headings).toBeGreaterThanOrEqual(definition.layout.sections.length)
  })

  it('places exactly one image per drawable position, right after its own caption', () => {
    const frozen = snapshot()
    const plan = pagePlan(frozen)
    const doc = build(frozen, plan)
    const content = nodes(doc.content)

    const planned = plan.pages.flatMap((page) =>
      page.blocks.flatMap((block) => (block.kind === 'chart' ? [block] : [])),
    )
    const allImages: { image: string; preceding: string[] }[] = []
    for (const page of content) {
      const preceding: string[] = []
      for (const leaf of contentLeaves(page)) {
        if (typeof leaf.image === 'string') allImages.push({ image: leaf.image, preceding: [...preceding] })
        else if (typeof leaf.text === 'string') preceding.push(leaf.text)
      }
    }

    expect(allImages).toHaveLength(planned.length)
    expect(planned.length).toBeGreaterThan(0)
    planned.forEach((block, index) => {
      const placed = allImages[index]
      // The image is the one rendered for this chart...
      expect(placed.image).toBe(block.position.chartId)
      // ...and its own full caption is the text leaves immediately above it.
      const tail = placed.preceding.slice(-block.captionLines.length)
      expect(tail).toEqual([...block.captionLines])
      expect(tail.join(' ')).toBe(block.caption)
    })
    // Every image leaf references an image the definition actually registers.
    const images = doc.images
    for (const placed of allImages) expect(images[placed.image]).toBe(PNG_DATA_URL)
  })

  it('fits each image to the planner\'s geometry and never distorts its aspect', () => {
    const frozen = snapshot()
    const plan = pagePlan(frozen)
    const doc = build(frozen, plan)

    // Every planned chart block is placed at exactly its fitted size, ratio intact.
    const planned = plan.pages.flatMap((page) => page.blocks.flatMap((block) => (block.kind === 'chart' ? [block] : [])))
    const rects = pages(doc).flatMap((page) =>
      contentLeaves(page)
        .filter((leaf) => typeof leaf.image === 'string')
        .map((leaf) => {
          const fit = leaf.fit as readonly number[]
          return { width: fit[0], height: fit[1] }
        }),
    )
    expect(rects).toHaveLength(planned.length)
    planned.forEach((block, index) => {
      expect(rects[index].width).toBeCloseTo(block.image.widthPt, 4)
      expect(rects[index].height).toBeCloseTo(block.image.heightPt, 4)
      expect(rects[index].width / rects[index].height).toBeCloseTo(
        block.image.sourceWidth / block.image.sourceHeight,
        4,
      )
    })
  })

  it('renders a non-drawable position as a labelled text card with no image', () => {
    const frozen = snapshot()
    const positions = frozen.positions.map((position, index) =>
      index === 2 ? { ...position, kind: 'placeholder' as const, state: EMPTY_STATE } : position,
    )
    const withPlaceholder = { ...frozen, positions }
    const plan = pagePlan(withPlaceholder)
    const doc = build(withPlaceholder, plan)

    // The card is a filled text panel; its caption and status text are both present.
    const panels = pages(doc)
      .flatMap((page) => contentLeaves(page))
      .filter((leaf) => typeof leaf.text === 'string' && leaf.fillColor === MANAGED_PDF_PANEL_FILL)
    expect(panels).toHaveLength(1)
    expect(textOf(panels[0])).toBe('Хронометражи\nNo data available for this chart')

    // The placeholder's image is not registered.
    const images = doc.images
    expect(images['chart-H2-2.0']).toBeUndefined()
    expect(Object.keys(images).sort()).toEqual(
      plan.positions.filter((position) => position.kind === 'chart').map((position) => position.chartId).sort(),
    )
  })

  it('keeps every caption, heading, status and context leaf as an extractable plain string', () => {
    const frozen = snapshot()
    const doc = build(frozen)
    const strings: string[] = []
    const walk = (value: unknown): void => {
      if (typeof value === 'string') {
        strings.push(value)
        return
      }
      if (Array.isArray(value)) {
        value.forEach(walk)
        return
      }
      if (value !== null && typeof value === 'object') Object.values(value).forEach(walk)
    }
    walk(JSON.parse(JSON.stringify(doc.content)))
    expect(strings).toContain('Рынок и динамика — панель показателей')
    expect(strings).toContain('Хронометражи')
    expect(strings).toContain('Ёмкость рынка')
  })

  it('refuses a plan that leaves a drawable position without a rendered image', () => {
    const frozen = snapshot()
    const plan = pagePlan(frozen)
    const images = imageList(frozen, plan).slice(1)
    const doc = managedPdfDocumentDefinition({ plan, snapshot: frozen, images })
    expect(isManagedPdfFailure(doc)).toBe(true)
    if (!isManagedPdfFailure(doc)) return
    expect(doc.reason).toBe('missing_image')
    expect(doc.chartIds).toEqual([plan.positions[0].chartId])
  })

  it('refuses an image that is not an in-memory PNG data URL', () => {
    const frozen = snapshot()
    const images = imageList(frozen).map((entry) => ({ ...entry, dataUrl: 'https://example.com/chart.png' }))
    const doc = managedPdfDocumentDefinition({ plan: pagePlan(frozen), snapshot: frozen, images })
    expect(isManagedPdfFailure(doc)).toBe(true)
    if (!isManagedPdfFailure(doc)) return
    expect(doc.reason).toBe('external_image')
    expect(doc.chartIds).toEqual([frozen.positions[0].chartId])
  })
})

describe('managed dashboard PDF — bundled Roboto glyph coverage', () => {
  const regular = parsePdfFontCmapFormat4(bundledFontBytes('Roboto-Regular.ttf'))
  const medium = parsePdfFontCmapFormat4(bundledFontBytes('Roboto-Medium.ttf'))

  it('parses a format-4 Unicode cmap from both bundled weights', () => {
    // "format 4, as shipped": the published Roboto carries no format-12 subtable.
    expect(regular.format).toBe(4)
    expect(medium.format).toBe(4)
    expect(regular.platformId).toBe(3)
    expect(regular.encodingId).toBe(1)
    expect(medium.codepoints.size).toBeGreaterThan(900)
    expect(regular.codepoints.size).toBeGreaterThan(900)
  })

  it('covers Russian Cyrillic (А–я, Ё, ё) in Regular and Medium', () => {
    for (const cmap of [regular, medium]) {
      for (let codepoint = 0x0410; codepoint <= 0x044f; codepoint += 1) {
        expect(cmap.codepoints.has(codepoint)).toBe(true)
      }
      expect(cmap.codepoints.has(0x0401)).toBe(true)
      expect(cmap.codepoints.has(0x0451)).toBe(true)
      expect(cmap.codepoints.has(0x00b7)).toBe(true)
    }
    expect(missingPdfGlyphs('Рынок и динамика. Хронометражи. Ёмкость, доля', regular)).toEqual([])
    expect(missingPdfGlyphs('Ёжка ё-моё · 15 c', medium)).toEqual([])
  })

  it('reports the codepoints of characters the bundled font cannot draw', () => {
    // Verified absent from the shipped Roboto cmap: → U+2192 and ✓ U+2713.
    expect(regular.codepoints.has(0x2192)).toBe(false)
    expect(medium.codepoints.has(0x2192)).toBe(false)
    expect(missingPdfGlyphs('→ 15 c', regular)).toEqual([0x2192])
    expect(missingPdfGlyphs('✓', medium)).toEqual([0x2713])
    // Unique, in first-seen order, never duplicated.
    expect(missingPdfGlyphs('✓ㅤ✓ →', regular)).toEqual([0x2713, 0x3164, 0x2192])
    // C0/C1 control characters are reported too, including a lone trailing newline.
    expect(missingPdfGlyphs('line\n', regular)).toEqual([0x0a])
    // Every ASCII letter and digit the product uses is present.
    expect(missingPdfGlyphs('ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz 0123456789', regular)).toEqual([])
  })

  it('refuses to encode a caption the bundled font cannot draw, without creating a PDF', async () => {
    const fake = harness()
    const frozen = snapshot()
    // "→ 15 c" — the arrow U+2192 is not in the shipped Roboto.
    const positions = frozen.positions.map((position, index) =>
      index === 3 ? { ...position, label: '→ 15 c' } : position,
    )
    const contaminated = { ...frozen, positions }
    const contaminatedPlan = pagePlan(contaminated)
    const encoder = createManagedDashboardPdfEncoder(fake.options)

    const outcome = await encoder.encode({
      snapshot: contaminated,
      images: imageList(contaminated, contaminatedPlan),
      viewport: { ...MANAGED_PDF_VIEWPORT },
      plan: contaminatedPlan,
    })
    expect(outcome.ok).toBe(false)
    if (outcome.ok) return
    expect(outcome.reason).toBe('missing_glyph')
    expect(outcome.codepoints).toEqual([0x2192])
    expect(outcome.chartIds).toEqual([contaminated.positions[3].chartId])
    // The font bytes are the shipped ones, so the load happens once; `createPdf` never runs.
    expect(fake.loads()).toBe(1)
    expect(fake.definitions()).toHaveLength(0)
  })

  it('refuses a snapshot metadata value the font cannot draw, without creating a PDF', async () => {
    const fake = harness()
    const frozen = snapshot()
    // The shared projection embeds human labels; one of them carries ✓ U+2713.
    const serialized = JSON.stringify({ labels: { categories: '✓ Категория' } })
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    const outcome = await encoder.encode(request({ snapshot: { ...frozen, serialized } }))
    expect(outcome.ok).toBe(false)
    if (outcome.ok) return
    expect(outcome.reason).toBe('missing_glyph')
    expect(outcome.codepoints).toEqual([0x2713])
    expect(fake.definitions()).toHaveLength(0)
  })
})

describe('managed dashboard PDF — lazy encoder port', () => {
  it('returns a Blob and encodes the captured definition through the injected port', async () => {
    const fake = harness()
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    const req = request()

    const outcome = await encoder.encode(req)
    expect(outcome.ok).toBe(true)
    if (!outcome.ok) return
    expect(outcome.blob).toBeInstanceOf(Blob)
    expect(fake.loads()).toBe(1)
    expect(fake.definitions()).toHaveLength(1)

    const doc = fake.definitions()[0] as unknown as ManagedPdfDocDefinition
    expect(doc.pageSize).toBe('A3')
    expect(doc.pageOrientation).toBe('landscape')
    expect(doc.pageMargins).toBe(24)
    expect(doc.info[MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY]).toBe(req.snapshot.serialized)
    expect(Object.keys(fake.vfs() ?? {}).sort()).toEqual(['Roboto-Medium.ttf', 'Roboto-Regular.ttf'])
  })

  it('loads pdfmake only on the first encode and registers fonts once', async () => {
    const fake = harness()
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    expect(fake.loads()).toBe(0)
    await encoder.encode(request())
    await encoder.encode(request())
    expect(fake.loads()).toBe(1)
    expect(fake.definitions()).toHaveLength(2)
  })

  it('surfaces a typed encode failure when pdfmake rejects and does not produce a second blob', async () => {
    const fake = harness(() => Promise.reject(new Error('disk full')))
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    const outcome = await encoder.encode(request())
    expect(outcome.ok).toBe(false)
    if (outcome.ok) return
    expect(outcome.reason).toBe('encode_failed')
    expect(fake.loads()).toBe(1)
  })

  it('passes the real bundled fonts to the pdfmake font system', async () => {
    const fake = harness()
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    const outcome = await encoder.encode(request())
    expect(outcome.ok).toBe(true)
    const vfs = fake.vfs() ?? {}
    // The base64 payload is the same byte array the application ships.
    expect(Buffer.from(vfs['Roboto-Regular.ttf'], 'base64').equals(Buffer.from(bundledFontBytes('Roboto-Regular.ttf')))).toBe(true)
  })

  it('maps a typed refusal to a rejecting blob port so 005 never releases partial bytes', async () => {
    const fake = harness()
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    const port = managedDashboardPdfBlobPort(encoder, (req) => pagePlan(req.snapshot))
    const frozen = snapshot()
    const positions = frozen.positions.map((position, index) =>
      index === 3 ? { ...position, label: '→ 15 c' } : position,
    )
    const contaminated = { ...frozen, positions }
    const input = {
      snapshot: contaminated,
      images: imageList(contaminated, pagePlan(contaminated)),
      viewport: { ...MANAGED_PDF_VIEWPORT },
    }
    await expect(port(input)).rejects.toBeInstanceOf(ManagedPdfRefusalError)
    expect(fake.definitions()).toHaveLength(0)
  })

  it('surfaces a typed load failure when the pdfmake chunk cannot be imported', async () => {
    let loads = 0
    const encoder = createManagedDashboardPdfEncoder({
      loadPdfMake: () => {
        loads += 1
        return Promise.reject(new Error('chunk unavailable'))
      },
    })
    const outcome = await encoder.encode(request())
    expect(outcome.ok).toBe(false)
    if (outcome.ok) return
    expect(outcome.reason).toBe('load_failed')
    expect(loads).toBe(1)
  })

  it('refuses an unusable viewport before any load', async () => {
    const fake = harness()
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    for (const viewport of [{ width: 0, height: 540 }, { width: 960.5, height: 540 }, { width: 960, height: -1 }]) {
      const outcome = await encoder.encode(request({ viewport }))
      expect(outcome.ok).toBe(false)
      if (!outcome.ok) expect(outcome.reason).toBe('invalid_viewport')
    }
    expect(fake.loads()).toBe(0)
  })

  it('plans from the snapshot itself when the caller hands only 005\'s request', async () => {
    const fake = harness()
    const encoder = createManagedDashboardPdfEncoder(fake.options)
    const frozen = snapshot()
    const outcome = await encoder.encode({
      snapshot: frozen,
      images: imageList(frozen, pagePlan(frozen)),
      viewport: { ...MANAGED_PDF_VIEWPORT },
      binding,
      charts: geometriesFor(frozen.positions),
    })
    expect(outcome.ok).toBe(true)
    const doc = fake.definitions()[0] as unknown as ManagedPdfDocDefinition
    expect(doc.pageSize).toBe('A3')
    expect(doc.info[MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY]).toBe(frozen.serialized)
  })
})

// ---------------------------------------------------------------------------
// Real pdfmake artifact
//
// The injected-port cases above replace the only seam (`loadPdfMake`), so they
// cannot see pdfmake's own document preprocessor — which is exactly where the
// nested `{ content }` page node failed (`Unrecognized document structure`).
// The cases below load the pinned pdfmake 0.3.13 build and its bundled fonts
// for real and assert the encoded PDF bytes and its planned page breaks.
// ---------------------------------------------------------------------------

interface RealPdfMakeBuild {
  createPdf: (definition: object) => { getBlob: () => Promise<Blob> }
  addVirtualFileSystem: (vfs: Record<string, string>) => void
}

/** The rendered PDF page objects, which is what "a break happened" means in bytes. */
function pdfPageCount(bytes: string): number {
  return bytes.match(/\/Type\s*\/Page\b(?!s)/g)?.length ?? 0
}

// pdfmake 0.3.13 compresses PNG bytes through a Web Worker, and the shared jsdom
// environment has none; the pinned build is a browser bundle, so this suite runs
// in the Node environment where the real encoder can produce real PDF bytes.
// @vitest-environment node
describe('managed dashboard PDF — real pdfmake encoder', () => {
  it('encodes a multi-page document through the pinned pdfmake build', async () => {
    const build = requireFromFrontend('pdfmake/build/pdfmake') as RealPdfMakeBuild
    const vfsModule = requireFromFrontend('pdfmake/build/vfs_fonts') as
      | Record<string, string>
      | { default: Record<string, string> }
    const fonts = (vfsModule as { default?: Record<string, string> }).default ?? (vfsModule as Record<string, string>)
    const plan = pagePlan(snapshot())
    // The contract is at least two EXPLICITLY planned pages.
    expect(plan.pageCount).toBeGreaterThanOrEqual(2)

    const loader = () => Promise.resolve({ pdfMake: build, fonts })
    const encoder = createManagedDashboardPdfEncoder({ loadPdfMake: loader })
    const frozen = snapshot()
    const outcome = await encoder.encode({
      snapshot: frozen,
      images: imageList(frozen, plan, REAL_PNG_DATA_URL),
      viewport: { ...MANAGED_PDF_VIEWPORT },
      plan,
    })

    // The public callable encoder resolves a real PDF blob; the nested-content
    // page node made pdfmake 0.3.13 reject every non-empty document.
    expect(outcome.ok).toBe(true)
    if (!outcome.ok) throw new Error(`expected an encoded PDF, got ${JSON.stringify(outcome)}`)

    const bytes = Buffer.from(await outcome.blob.arrayBuffer())
    const text = bytes.toString('latin1')
    expect(bytes.subarray(0, 5).toString('latin1')).toBe('%PDF-')
    // The REAL encoder emitted exactly one PDF page per planned page — that is
    // only possible if every planned `{stack}` page node was accepted and every
    // planned `pageBreak` was honoured. A nested `{content}` node made pdfmake
    // 0.3.13 throw, so a single-page or failed document would fail here.
    expect(pdfPageCount(text)).toBe(plan.pageCount)
    expect(plan.pageCount).toBeGreaterThanOrEqual(2)

    // The document definition the encoder handed pdfmake is the valid node shape:
    // a `stack` per planned page, with an explicit `pageBreak` after the first.
    const definition = managedPdfDocumentDefinition({ plan, snapshot: frozen, images: imageList(frozen, plan) })
    if (isManagedPdfFailure(definition)) throw new Error(definition.reason)
    for (const [index, node] of definition.content.entries()) {
      expect(Array.isArray(node.stack)).toBe(true)
      expect(node.content).toBeUndefined()
      expect(node.pageBreak).toBe(index === 0 ? undefined : 'before')
    }
    expect(definition.info[MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY]).toBe(frozen.serialized)
  })
})

describe('managed dashboard PDF — lazy import source guard', () => {
  const source = readFileSync(PDF_ADAPTER_SOURCE, 'utf8')

  it('has no top-level import of pdfmake or of a font bundle', () => {
    const staticImports = source.match(/^\s*import\s[^\n]*\n/gm) ?? []
    expect(staticImports.filter((line) => /pdfmake|vfs_fonts/.test(line))).toEqual([])
    expect(source).not.toMatch(/^\s*import\s[^\n]*from\s+['"]pdfmake/m)
  })

  it('references pdfmake only through dynamic imports', () => {
    const specifiers = source.match(/import\(['"](pdfmake\/[^'"]+)['"]\)/g) ?? []
    expect(specifiers).toEqual([
      "import('pdfmake/build/pdfmake')",
      "import('pdfmake/build/vfs_fonts')",
    ])
  })
})
