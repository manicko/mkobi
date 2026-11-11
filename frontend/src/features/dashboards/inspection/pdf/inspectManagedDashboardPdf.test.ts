/**
 * @vitest-environment node
 *
 * Behaviour contract for the independent dashboard PDF export inspector
 * (task 085, plan 38 §4.8).
 *
 * Two kinds of proof live here, and they are kept apart on purpose:
 *
 * 1. **The positive case and the typed-unavailable cases.**
 *    A real synthetic A3-landscape PDF is generated from the bundled `pdfmake`
 *    fonts — the production planner and writer are the *fixture generator*, never
 *    the oracle — and the whole inspection is driven with an injected tool runner.
 *    The typed-unavailable probe is exercised for real through the committed
 *    `.mjs` entry, against three explicit host shapes (no Poppler, `pdfinfo`
 *    only, the complete toolchain) built through `MKOBI_POPPLER_BIN`, so the
 *    verdict never depends on what this machine happens to have installed.
 *
 * 2. **The four defect cases are proven against recorded Poppler output.** The
 *    parsers and the checker are pure functions of the tool stdout, so a wrong
 *    page count, a missing embedded font, a clipped/missing label and a
 *    mismatched snapshot are synthesised by editing *recorded output* of a real
 *    `pdfinfo`/`pdffonts`/`pdftotext` run. That keeps `fe-test` green on a bare
 *    host while the oracle stays real: the shapes fed in are exactly what the
 *    tools print.
 *
 * The alternative — requiring Poppler for the test run — would make the suite
 * unrunnable on the only host that exists today and would hide the typed path.
 */

import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, linkSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, symlinkSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { basename, dirname, join, relative } from 'node:path'
import { inflateSync } from 'node:zlib'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { evidenceAliasError, InspectionInputRoles, type InspectionInput } from '../inspectionInputs'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import type { ManagedExportPosition, ManagedExportSnapshotV1 } from '../../model/managedDashboardExportSnapshot'
import {
  MANAGED_PDF_PAGE,
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
  type ManagedPdfPagePlan,
} from '../../model/managedDashboardPdfPlan'
import {
  managedPdfDocumentDefinition,
  type ManagedPdfDocDefinition,
} from '../../ui/managed/managedDashboardPdf'
import {
  inspectManagedDashboardPdf,
  parsePdfExpectation,
  pdfHeaderVersion,
  type PdfInspectionEngine,
  type PdfInspectionInput,
  type PdfToolRun,
} from './inspectManagedDashboardPdf'
import {
  PDF_INSPECTION_REFUSALS,
  PDF_INSPECTION_REFUSAL_MESSAGES,
  PDF_INSPECTION_UNAVAILABLE_MESSAGES,
  pdfInspectionEvidence,
} from './pdfInspectionEvidence'
import { pdfExpectationFromPlan, pdfExpectationJson, pdfTextDigest } from './pdfExpectation'
import { fontFamily, parsePdfBbox, parsePdfFonts, parsePdfInfo } from './pdfPopplerOutput'
import { POPPLER_BIN_ENV, missingPdfTools, resolvePdfTools } from './pdfToolchain'

// ---------------------------------------------------------------------------
// Fixture input: a small two-row dashboard with four charts, as a V2 snapshot
// ---------------------------------------------------------------------------

const PNG_DATA_URL =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAABjklEQVR42g3LkQJAIQxA0XAYDodhOByG4XAYhuH99PeOn9Ya0ugNbVhjNGbDG9FYjd3IRjVO4zZeozVBhC6oYMIQpuBCCEvYQgolHOEKT/7QkU7vaMc6ozM73onO6uxOdqpzOrfz+h8UUbqiiilDmYoroSxlK6mUcpSrPP2DIUY31DBjGNNwI4xlbCONMo5xjWd/GMigD3RggzGYAx/EYA32IAc1OIM7eOMPE5n0iU5sMiZz4pOYrMme5KQmZ3Inb/7BEac76pgznOm4E85ytpNOOce5zvM/BBL0QAMLRjADDyJYwQ4yqOAEN3jxh4Us+kIXthiLufBFLNZiL3JRi7O4i7f+sJFN3+jGNmMzN76JzdrsTW5qczZ38/YfEkl6ooklI5mJJ5GsZCeZVHKSm7z8QyFFL7SwYhSz8CKKVewiiypOcYtXfzjIoR/0YIdxmAc/xGEd9iEPdTiHe3jnDxe59Ite7DIu8+KXuKzLvuSlLudyL+/+4SGP/tCHPcZjPvwRj/XYj3zU4zzu4z0+C0f4ARbfv+oAAAAASUVORK5CYII='

const ROW_TITLES = [
  'Динамика объёмов',
  'Рынок и динамика',
  'Структура аудитории',
  'Каналы размещения',
] as const

const SECTION_HEADINGS = ['01 · Динамика объёмов размещения', '02 · Структура аудитории'] as const

function chart(code: string, title: string): PackageChartDefinition {
  return {
    id: `chart-${code}`, code, title, kind: 'stacked_bar', orientation: 'v', period: 'calendar_year',
    dimensions: [], measure_ids: [], denominator: 'none', segment_labels: 'absolute',
  }
}

function binding(): DashboardPackageBinding {
  const charts = ROW_TITLES.map((title, index) => chart(`H2-1.${index}`, title))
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
      measures: [{ id: 'RtgPerSum', label: 'Рейтинг', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
    },
    charts,
    filters: [],
    layout: {
      top_filter_ids: [],
      sections: [
        { id: 'row-1', chart_ids: [charts[0].id, charts[1].id], filter_ids: [], heading: SECTION_HEADINGS[0] },
        { id: 'row-2', chart_ids: [charts[2].id, charts[3].id], filter_ids: [], heading: SECTION_HEADINGS[1] },
      ],
      stack_on_narrow_screens: true,
    },
  }
  return {
    package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
    processor_version: 2, fingerprint: 'fp-085', data_contract_fingerprint: 'contract-085',
    definition_revision: 2, runtime_ids: {}, snapshot: definition,
  }
}

const PACKAGE = binding()

function positions(): ManagedExportPosition[] {
  const byId = new Map(PACKAGE.snapshot.charts.map((entry) => [entry.id, entry]))
  return PACKAGE.snapshot.layout.sections.flatMap((section) =>
    section.chart_ids.map((chartId) => {
      const source = byId.get(chartId) as PackageChartDefinition
      return { chartId: source.id, sectionId: section.id, label: source.title, code: source.code, kind: 'chart' as const, state: { kind: 'ready' as const } }
    }),
  )
}

function resultFor(position: ManagedExportPosition): ChartResult {
  return {
    chart_id: position.chartId, status: 'complete',
    scope: {
      audience: 'Взрослые 18+', category: null, advertisers: [], date_start: '2026-01-01', date_end: '2026-01-31',
      profile_year: 2026, iso_year: null, iso_week_start: null, iso_week_end: null, current_partial_week: false,
      active_week_threshold: null, weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд А' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 1, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
}

/** The frozen snapshot; its `serialized` text is the real embedded metadata. */
function snapshot(serialized: string = JSON.stringify({ frozen: true, generation: 1 })): ManagedExportSnapshotV1 {
  const declared = positions()
  const results: Record<string, ChartResult> = {}
  for (const position of declared) results[position.chartId] = resultFor(position)
  return {
    metadata: {
      version: 1, dimension_mode: 'brand', category_ids: [], date_from: '2026-01-01', date_to: '2026-01-31',
      audience_id: 'Взрослые 18+', rating_type: 'RtgPerSum', entity_ids: [], structure_year: 2026, palette_id: 'D',
      labels: {
        palette: 'Палитра D', dimension_mode: 'brand', categories: 'Категории', audience: 'Аудитория',
        measure: 'Рейтинг', rating_type: 'Рейтинг', profile_year: 'Год',
        sections: PACKAGE.snapshot.layout.sections.map((section) => ({ id: section.id, heading: section.heading ?? null })),
        charts: declared.map((position) => ({ chart_id: position.chartId, code: position.code, title: position.label })),
      },
      generation: {
        fingerprint: 'fp-085', definition_revision: 2, published_revision: 1, reset_epoch: 0,
        schema_version: 1, version: '2.0.0', data_contract_fingerprint: 'contract-085',
      },
    },
    serialized,
    figureInput: { paletteId: 'D', dimensionMode: 'brand' },
    queryIdentity: { actor_id: 'actor-085', session_revision: 0, dashboard_id: 'dash-085', generation: 'g', market: 'm', structure: 's' },
    positions: declared,
    results,
  }
}

function geometries(): Record<string, ManagedPdfChartGeometry> {
  return Object.fromEntries(positions().map((position) => [position.chartId, { width: 1600, height: 650, labelPt: 14 }]))
}

/** An accepted plan for the fixture. */
function plan(frozen: ManagedExportSnapshotV1 = snapshot()): ManagedPdfPagePlan {
  const result = planManagedPdfPages({ snapshot: frozen, binding: PACKAGE, charts: geometries() })
  if (!result.ok) throw new Error(`unexpected planner refusal: ${result.reason}`)
  return result
}

function documentOf(value: ManagedPdfDocDefinition | { ok: false }): ManagedPdfDocDefinition {
  if ('ok' in value) throw new Error('unexpected document-definition refusal')
  return value
}

/** The production document definition with one rendered image per chart block. */
function definition(frozen: ManagedExportSnapshotV1 = snapshot(), accepted: ManagedPdfPagePlan = plan(frozen)): ManagedPdfDocDefinition {
  const images = accepted.pages
    .flatMap((page) => page.blocks.flatMap((block) => (block.kind === 'chart' ? [block.position.chartId] : [])))
    .map((chartId) => ({ chartId, dataUrl: PNG_DATA_URL }))
  return documentOf(managedPdfDocumentDefinition({ plan: accepted, snapshot: frozen, images }))
}

// ---------------------------------------------------------------------------
// Real PDF bytes: the pinned pdfmake build and the bundled Roboto fonts
// ---------------------------------------------------------------------------

const requireFromFrontend = createRequire(join(process.cwd(), 'package.json'))

interface RealPdfMake {
  createPdf: (definition: object) => { getBuffer: () => Promise<Buffer> }
  addVirtualFileSystem: (vfs: Record<string, string>) => void
}

function realBuild(): RealPdfMake {
  const build = requireFromFrontend('pdfmake/build/pdfmake') as RealPdfMake
  const fontsModule = requireFromFrontend('pdfmake/build/vfs_fonts') as Record<string, string> | { default: Record<string, string> }
  build.addVirtualFileSystem((fontsModule as { default?: Record<string, string> }).default ?? (fontsModule as Record<string, string>))
  return build
}

/** Encode a real PDF through the production document definition. */
async function encodePdf(doc: ManagedPdfDocDefinition): Promise<Uint8Array> {
  const buffer = await realBuild().createPdf(doc).getBuffer()
  return new Uint8Array(buffer)
}

let directory: string

beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), 'mkobi-inspect-085-'))
})

afterEach(() => {
  rmSync(directory, { recursive: true, force: true })
})

let serial = 0

function writeFile(bytes: Uint8Array | string, extension: string): string {
  serial += 1
  const path = join(directory, `artifact-${serial}${extension}`)
  writeFileSync(path, typeof bytes === 'string' ? bytes : Buffer.from(bytes))
  return path
}

// ---------------------------------------------------------------------------
// Recorded Poppler output
//
// The shapes below are verbatim from the tools' documented output: `pdfinfo`'s
// `Key: value` lines and indented `Info:` block, `pdffonts`' fixed header and
// one row per font, `pdftotext -bbox-layout`'s XHTML page/word tags and the
// `-raw` extraction. The fixture encodes these facts *from the real plan* so a
// negative case only changes the one fact it is proving.
// ---------------------------------------------------------------------------

/** The lines the production plan draws, in render order. */
function plannedLines(accepted: ManagedPdfPagePlan): string[] {
  return accepted.pages.flatMap((page) =>
    page.blocks.flatMap((block) => {
      if (block.kind === 'heading') return [block.heading]
      if (block.kind === 'title') return [...block.lines]
      if (block.kind === 'context') return [...block.lines]
      if (block.kind === 'status') return [...block.captionLines, ...block.statusLines]
      return [...block.captionLines]
    }),
  )
}

/** The `pdfinfo` stdout a correct file would produce, formatted as the tool does. */
function recordedPdfInfo(
  accepted: ManagedPdfPagePlan,
  serialized: string,
  options: { pages?: number; width?: number; height?: number } = {},
): string {
  const pages = options.pages ?? accepted.pageCount
  const width = options.width ?? MANAGED_PDF_PAGE.widthPt
  const height = options.height ?? MANAGED_PDF_PAGE.heightPt
  return [
    'Creator:        pdfmake',
    'Producer:       pdfmake',
    'CreationDate:   Tue Nov 10 18:00:00 2026 UTC',
    `Pages:          ${pages}`,
    `Page size:      ${width} x ${height} pts (A3)`,
    'Page rot:       0',
    'File size:      13464 bytes',
    'Optimized:      no',
    'PDF version:    1.3',
    'Info:',
    'Creator:        pdfmake',
    'Producer:       pdfmake',
    'CreationDate:   D:20261110180000Z',
    `mkobi.export.snapshot.v1: ${serialized}`,
    '',
  ].join('\n')
}

/** The `pdffonts` stdout a correct file would produce (two embedded weights). */
function recordedPdfFonts(options: { unembedded?: boolean; families?: readonly string[]; type?: string } = {}): string {
  const families = options.families ?? ['Roboto-Medium', 'Roboto-Regular']
  const rows = families.map(
    (family, index) => `${'ABCDEF'[index] ?? 'A'}ZZZZZ+${family}   ${options.type ?? 'CID TrueType'}  Identity-H  ${options.unembedded && index === 0 ? 'no ' : 'yes'}  yes  yes  11 ${index} 0`,
  )
  return [
    'name                                 type              encoding         emb sub uni object ID',
    '------------------------------------ ----------------- ---------------- --- --- --- ---------',
    ...rows,
    '',
  ].join('\n')
}

/** The `pdftotext -raw` stdout: one line per planned line, as extraction orders it. */
function recordedRawText(lines: readonly string[]): string {
  return [...lines, ''].join('\n')
}

/** The `pdftotext -bbox-layout` stdout: one word box per line, inside the content box. */
function recordedBbox(accepted: ManagedPdfPagePlan, options: { clipFirst?: boolean } = {}): string {
  const pages = accepted.pages.map((page, pageIndex) => {
    const words = plannedLines({ ...accepted, pages: [page], pageCount: 1 })
      .map((_line, index) => {
        const xMin = options.clipFirst && pageIndex === 0 && index === 0 ? -6 : 24
        return `      <word xMin="${xMin.toFixed(2)}" yMin="${(24 + index * 20).toFixed(2)}" xMax="${(xMin + 200).toFixed(2)}" yMax="${(24 + index * 20 + 14).toFixed(2)}">w</word>`
      })
      .join('\n')
    return [
      `<page width="${MANAGED_PDF_PAGE.widthPt.toFixed(2)}" height="${MANAGED_PDF_PAGE.heightPt.toFixed(2)}">`,
      '  <flow>',
      '    <block>',
      '     <line>',
      words,
      '     </line>',
      '    </block>',
      '  </flow>',
      '</page>',
    ].join('\n')
  })
  return ['<?xml version="1.0" encoding="UTF-8"?>', '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">', '<html xmlns="http://www.w3.org/1999/xhtml">', '<body>', ...pages, '</body>', '</html>', ''].join('\n')
}

/** The recorded output of one correct run, over the plan. */
interface Recorded {
  info: string
  fonts: string
  text: string
  bbox: string
}

function recorded(accepted: ManagedPdfPagePlan = plan(), serialized: string = snapshot().serialized): Recorded {
  return {
    info: recordedPdfInfo(accepted, serialized),
    fonts: recordedPdfFonts(),
    text: recordedRawText(plannedLines(accepted)),
    bbox: recordedBbox(accepted),
  }
}

/** A tool runner that answers with recorded output; no process runs. */
function recordedRunner(output: Recorded, overrides: Partial<Record<'pdfinfo' | 'pdffonts' | 'pdftotext', PdfToolRun>> = {}): PdfInspectionEngine['tools'] {
  return {
    run: (tool, args) => {
      const override = overrides[tool]
      if (override !== undefined) return override
      if (tool === 'pdfinfo') return { ok: true, stdout: output.info }
      if (tool === 'pdffonts') return { ok: true, stdout: output.fonts }
      // The bbox extraction is told apart by its flag, exactly as the real command is.
      return { ok: true, stdout: args.includes('-bbox-layout') ? output.bbox : output.text }
    },
  }
}

/** The platforms whose default volume treats two case-differing names as one file. */
const CASE_INSENSITIVE_VOLUMES: readonly string[] = ['win32', 'darwin']

/**
 * The identity keys of a path, resolved the way the committed CLI's port
 * resolves them: the real path, its lower-case spelling on a case-insensitive
 * volume, and the inode pair when the platform reports one.
 */
function pathIdentities(path: string): string[] {
  let real = path
  let resolved = true
  try {
    real = realpathSync.native(path)
  } catch {
    resolved = false
  }
  const keys = resolved && CASE_INSENSITIVE_VOLUMES.includes(process.platform) ? [real, real.toLowerCase()] : [real]
  try {
    const status = statSync(real)
    if (status.ino !== 0 || status.dev !== 0) keys.push(`inode:${status.dev}:${status.ino}`)
  } catch {
    // No inode to add.
  }
  return keys
}

function sameFile(left: readonly string[], right: readonly string[]): boolean {
  return left.some((key) => right.includes(key))
}

/**
 * The Node file port used by the CLI entry: paths in, paths out.
 *
 * It mirrors the committed CLI's port (real-path and inode identity, refused
 * input writes through the shared typed error), so the port-level half of the
 * alias contract is exercised here as well as through the real `.mjs` entry.
 */
const NODE_FILES: PdfInspectionEngine['files'] = Object.freeze({
  read: (path: string) => readFileSync(path),
  writeText: (path: string, text: string, inputs: readonly InspectionInput[] = []) => {
    const destination = pathIdentities(path)
    const aliased = inputs.find((input) => sameFile(pathIdentities(input.path), destination))
    if (aliased !== undefined) throw evidenceAliasError(aliased.role)
    writeFileSync(path, text, 'utf8')
  },
})

function engineWith(tools: PdfInspectionEngine['tools']): PdfInspectionEngine {
  return { tools, files: NODE_FILES, inflate: (bytes) => inflateSync(bytes), versions: {} }
}

/** Inspection input over a real PDF file plus a real expectation file. */
function inputOver(pdf: Uint8Array, expectation: unknown): PdfInspectionInput {
  const pdfPath = writeFile(expectation === undefined ? pdf : pdf, '.pdf')
  const expectationPath = writeFile(JSON.stringify(expectation ?? {}), '.expect.json')
  return { pdfPath, expectationPath }
}

/** The expectation the fixture plan produces. */
function expectationFor(accepted: ManagedPdfPagePlan = plan(), serialized: string = snapshot().serialized): unknown {
  return pdfExpectationJson(pdfExpectationFromPlan(accepted, serialized))
}

// ---------------------------------------------------------------------------
// The positive case: a real synthetic PDF from the bundled fonts passes
// ---------------------------------------------------------------------------

describe('inspectManagedDashboardPdf on a real synthetic PDF', () => {
  it('passes the A3-landscape artifact the production writer encodes', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    expect(pdfHeaderVersion(pdf)).toBe('1.3')
    // The encoded artifact really is the planned A3 landscape page.
    const latin = Buffer.from(pdf).toString('latin1')
    expect(latin).toMatch(/\/MediaBox\s*\[\s*0\s+0\s+1190\.55\s+841\.89\s*\]/)

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(recorded(accepted, frozen.serialized))))

    expect(report.outcome, JSON.stringify(pdfInspectionEvidence(report)).slice(0, 400)).toBe('pass')
    expect(report.reason).toBeUndefined()
    // The report separates artifact metrics, font measurements and layout inputs.
    expect(report.artifact).toMatchObject({ fileBytes: pdf.length, pageCount: accepted.pageCount, pdfVersion: '1.3' })
    expect(report.artifact.pageSizePt).toEqual({ width: 1190.55, height: 841.89 })
    expect([...report.fonts.embeddedFamilies].sort()).toEqual(['roboto-medium', 'roboto-regular'])
    expect(report.fonts.unembedded).toEqual([])
    expect(report.layoutExpected).toMatchObject({ pageCount: accepted.pageCount, expectedFonts: ['Roboto-Regular', 'Roboto-Medium'] })
    expect(report.layoutExpected.expectedLabels.length).toBeGreaterThan(0)
    expect(report.checks.map((check) => check.status)).toEqual(Array(report.checks.length).fill('pass'))
  })

  it('accepts A3 geometry within the documented 1.5pt tolerance', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    const rerounded = { ...recorded(accepted, frozen.serialized), info: recordedPdfInfo(accepted, frozen.serialized, { width: 1191, height: 842 }) }
    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(rerounded)))
    expect(report.outcome).toBe('pass')
  })

  it('writes sanitized evidence that carries no label, no snapshot and no query identity', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    const input = inputOver(pdf, expectationFor(accepted, frozen.serialized))
    const evidencePath = join(directory, 'evidence.json')
    inspectManagedDashboardPdf({ ...input, evidencePath }, engineWith(recordedRunner(recorded(accepted, frozen.serialized))))
    const raw = readFileSync(evidencePath, 'utf8')
    const evidence = JSON.parse(raw) as Record<string, unknown>
    expect(evidence).toMatchObject({ kind: 'pdf', outcome: 'pass' })
    for (const secret of ['Динамика', 'Структура', 'Аудитория', 'Бренд', 'actor-085', 'dash-085', 'Палитра']) {
      expect(raw).not.toContain(secret)
    }
    // The file path is not echoed in the evidence either.
    expect(raw).not.toContain(directory)
  })
})

// ---------------------------------------------------------------------------
// The four defect classes, proven against recorded output
// ---------------------------------------------------------------------------

describe('inspectManagedDashboardPdf defect cases', () => {
  it('fails a wrong page count', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    const wrong = recorded(accepted, frozen.serialized)
    // pdfinfo reports one page fewer than the plan requires.
    wrong.info = recordedPdfInfo(accepted, frozen.serialized, { pages: accepted.pageCount - 1 })

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('page_count_mismatch')
    expect(report.checks.find((check) => check.name === 'page_count')?.detail).toMatchObject({
      actual: accepted.pageCount - 1, expected: accepted.pageCount,
    })
  })

  it('fails a font that is not embedded', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    const wrong = { ...recorded(accepted, frozen.serialized), fonts: recordedPdfFonts({ unembedded: true }) }

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('font_not_embedded')
    expect(report.fonts.unembedded.length).toBeGreaterThan(0)
  })

  it('fails a PDF that embeds one weight where the export declares two', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    const wrong = { ...recorded(accepted, frozen.serialized), fonts: recordedPdfFonts({ families: ['Roboto-Regular'] }) }

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('font_missing')
    expect(report.fonts.missingFamilies).toEqual(['roboto-medium'])
  })

  it('fails a clipped label whose word leaves the content box', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    const wrong = { ...recorded(accepted, frozen.serialized), bbox: recordedBbox(accepted, { clipFirst: true }) }

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('clipping')
    expect(report.checks.find((check) => check.name === 'clipping')?.detail.clipped_words).toBeGreaterThan(0)
  })

  it('fails a missing label that the plan draws but the extraction lacks', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    const lines = plannedLines(accepted)
    const wrong = recorded(accepted, frozen.serialized)
    // Drop one planned caption line from what the tool extracted.
    wrong.text = recordedRawText(lines.filter((line) => line !== ROW_TITLES[2]))

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('text_mismatch')
    expect(report.checks.find((check) => check.name === 'labels')?.status).toBe('fail')
  })

  it('fails a mismatched snapshot even when the text and fonts are correct', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    // The file's bytes carry a snapshot of a *different* generation, glyph-safe
    // and of the same shape, so only the metadata digest can tell them apart.
    const other = JSON.stringify({ frozen: false, generation: 2 })
    const pdf = await encodePdf(definition(snapshot(other), accepted))
    const wrong = recorded(accepted, other)

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('snapshot_mismatch')
    const snapshotCheck = report.checks.find((check) => check.name === 'snapshot')
    expect(snapshotCheck?.status).toBe('fail')
    expect(snapshotCheck?.detail.sha256).not.toBe(snapshotCheck?.detail.expected_sha256)
    expect(JSON.stringify(pdfInspectionEvidence(report))).not.toContain('frozen')
  })

  it('fails a snapshot that is missing entirely', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    // Two independent facts must hold for a real "no snapshot": the printed
    // info block does not carry the key (a Poppler build that does not render
    // the custom field), and the raw bytes do not carry it either. Both are
    // produced below — the bytes by renaming the key in place, the output by
    // recording a document whose info block has no snapshot line.
    const stripped = Buffer.from(pdf)
    const marker = Buffer.from('/mkobi.export.snapshot.v1 ')
    const at = stripped.indexOf(marker)
    expect(at).toBeGreaterThan(0)
    Buffer.from('/mkobi.export.snapshot.vx ').copy(stripped, at)
    const infoWithoutSnapshot = recordedPdfInfo(accepted, frozen.serialized)
      .split('\n')
      .filter((line) => !line.startsWith('mkobi.export.snapshot'))
      .join('\n')
    const wrong = { ...recorded(accepted, frozen.serialized), info: infoWithoutSnapshot }

    const report = inspectManagedDashboardPdf(inputOver(new Uint8Array(stripped), expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('snapshot_missing')
    expect(report.checks.find((check) => check.name === 'snapshot')?.detail.source).toBe('inline')
  })

  it('refuses an unsupported file, a malformed expectation and a missing file', () => {
    const badPdf = writeFile('not a pdf', '.pdf')
    const expectFile = writeFile(JSON.stringify(expectationFor()), '.expect.json')
    const unsupported = inspectManagedDashboardPdf({ pdfPath: badPdf, expectationPath: expectFile }, engineWith(recordedRunner(recorded())))
    expect(unsupported.reason).toBe('not_pdf')

    const goodPdf = writeFile('%PDF-1.3\n', '.pdf')
    const malformed = writeFile('{ not json', '.expect.json')
    expect(inspectManagedDashboardPdf({ pdfPath: goodPdf, expectationPath: malformed }, engineWith(recordedRunner(recorded()))).reason)
      .toBe('malformed_expectation')

    const missing = inspectManagedDashboardPdf({ pdfPath: join(directory, 'nope.pdf'), expectationPath: expectFile }, engineWith(recordedRunner(recorded())))
    expect(missing.reason).toBe('unreadable_pdf')
  })

  it('declares a message for every refusal and never quotes artifact content', () => {
    expect(new Set(PDF_INSPECTION_REFUSALS).size).toBe(PDF_INSPECTION_REFUSALS.length)
    for (const reason of PDF_INSPECTION_REFUSALS) {
      expect(PDF_INSPECTION_REFUSAL_MESSAGES[reason]).toMatch(/\.$/)
      expect(PDF_INSPECTION_REFUSAL_MESSAGES[reason].length).toBeGreaterThan(20)
    }
  })
})

// ---------------------------------------------------------------------------
// Sanitizer: label digests only
// ---------------------------------------------------------------------------

describe('pdfExpectation', () => {
  it('names label digests and planned sizes, never the label text', () => {
    const accepted = plan()
    const json = pdfExpectationJson(pdfExpectationFromPlan(accepted, snapshot().serialized))
    const raw = JSON.stringify(json)
    for (const secret of ['Динамика', 'Структура', 'Каналы', 'Аудитория']) expect(raw).not.toContain(secret)
    expect(json.expected_labels.every((label) => /^[0-9a-f]{64}$/.test(label.label_sha256))).toBe(true)
    expect(json.expected_labels.every((label) => label.chart_id.startsWith('chart-H2-'))).toBe(true)
    // The planned type floor is an expectation, never a measurement.
    const sizes = json.expected_labels.map((label) => label.label_pt ?? 0)
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(9)
  })

  it('digests the joined lines and rejects a document of another format', () => {
    expect(pdfTextDigest(['a', 'b'])).toBe(pdfTextDigest(['a', 'b']))
    expect(pdfTextDigest(['a', 'b'])).not.toBe(pdfTextDigest(['a']))
    expect(parsePdfExpectation(JSON.stringify({ format: 2 }))).toBeNull()
    expect(parsePdfExpectation('not json')).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Parsers: pure functions of tool stdout
// ---------------------------------------------------------------------------

describe('Poppler output parsers', () => {
  it('reads pages, the page box and the dotted info key from pdfinfo output', () => {
    const info = parsePdfInfo(recordedPdfInfo(plan(), '{"frozen":true}'))
    expect(info?.pages).toBe(plan().pageCount)
    expect(info?.pageSizePt).toEqual({ width: 1190.55, height: 841.89 })
    expect(info?.pdfVersion).toBe('1.3')
    expect(info?.info['mkobi.export.snapshot.v1']).toBe('{"frozen":true}')
  })

  it('returns null for output that is not pdfinfo at all', () => {
    expect(parsePdfInfo('garbage')).toBeNull()
    expect(parsePdfInfo('')).toBeNull()
  })

  it('reads one row per font with its embedding flags', () => {
    const rows = parsePdfFonts(recordedPdfFonts())
    expect(rows).toHaveLength(2)
    expect(rows?.map((row) => row.embedded)).toEqual([true, true])
    expect(rows?.map((row) => fontFamily(row.name))).toEqual(['roboto-medium', 'roboto-regular'])
    expect(parsePdfFonts('nope')).toBeNull()
  })

  it('reads the types of a font row that carry a space', () => {
    const rows = parsePdfFonts(recordedPdfFonts({ type: 'Type 1' }))
    expect(rows?.[0].type).toBe('Type 1')
    expect(rows?.[0].name).toMatch(/Roboto-Medium$/)
  })

  it('reads page boxes and word geometry from bbox output', () => {
    const accepted = plan()
    const document = parsePdfBbox(recordedBbox(accepted))
    expect(document?.pages).toHaveLength(accepted.pageCount)
    expect(document?.pages[0].widthPt).toBe(MANAGED_PDF_PAGE.widthPt)
    expect(document?.pages[0].words[0]).toMatchObject({ xMin: 24 })
    expect(parsePdfBbox('<html></html>')).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Typed unavailability, asserted against three host shapes
//
// No test here may infer the toolchain from one executable. The CLI is always
// spawned with the absolute Node executable and an explicit tool directory, so
// the verdict depends on the shape under test and never on what this machine
// happens to have installed — in particular, finding `pdfinfo` must not be read
// as "the whole toolchain is present".
// ---------------------------------------------------------------------------

const CLI_ENTRY = join(process.cwd(), 'scripts/inspect-managed-dashboard-pdf.mjs')

function runCli(
  args: readonly string[],
  env: Readonly<Record<string, string>> = {},
): { code: number; stdout: string; stderr: string } {
  const result = spawnSync(process.execPath, [CLI_ENTRY, ...args], {
    encoding: 'utf8',
    env: { ...process.env, ...env },
  })
  return { code: result.status ?? -1, stdout: result.stdout, stderr: result.stderr }
}

/** A Poppler executable as the CLI's `MKOBI_POPPLER_BIN` override expects it. */
function shimName(tool: string): string {
  return process.platform === 'win32' ? `${tool}.exe` : tool
}

/**
 * Build the `pdfinfo`-only shape: a directory that holds a working `pdfinfo`
 * and no `pdffonts` or `pdftotext`.
 *
 * The `pdfinfo` is a real executable, because npm's own child-process hardening
 * rejects `.cmd`/`.bat` shims spawned without a shell (`EINVAL`), which the CLI
 * would read as a *failed tool* rather than a present one. On Windows the shim
 * is compiled from the embedded C# source below with the .NET Framework
 * compiler every Windows install ships; on a POSIX host it is a `#!/bin/sh`
 * script. Either way the file answers `-v` with a version line and a bare path
 * with a minimal `pdfinfo` report, so the CLI parses it and advances to
 * `pdffonts`, where the absence is the fact under test.
 */
function pdfinfoOnlyDirectory(target: string): void {
  if (process.platform === 'win32') {
    const compiler = findFrameworkCompiler()
    if (compiler === null) throw new Error('no .NET Framework C# compiler is available to build the pdfinfo shim')
    const source = join(target, 'pdfinfo-shim.cs')
    writeFileSync(source, PDFINFO_SHIM_CS, 'utf8')
    const built = spawnSync(compiler, ['/nologo', '/target:exe', `/out:${join(target, shimName('pdfinfo'))}`, source], { encoding: 'utf8' })
    if (built.status !== 0) throw new Error(`pdfinfo shim compilation failed: ${built.stdout}${built.stderr}`)
    rmSync(source, { force: true })
    return
  }
  writeFileSync(join(target, shimName('pdfinfo')), PDFINFO_SHIM_SH, { mode: 0o755 })
}

/** The Framework compiler (`csc.exe`) of the most recent installed runtime. */
function findFrameworkCompiler(): string | null {
  const root = join(process.env.WINDIR ?? 'C:\\Windows', 'Microsoft.NET', 'Framework64')
  let versions: string[]
  try {
    versions = readdirSync(root)
  } catch {
    return null
  }
  const candidates = versions
    .filter((version) => /^v\d+\.\d+\.\d+$/.test(version))
    .sort((left, right) => right.localeCompare(left, 'en', { numeric: true }))
    .map((version) => join(root, version, 'csc.exe'))
  return candidates.find((candidate) => existsSync(candidate)) ?? null
}

/** The C# source of the `pdfinfo`-only shim; it answers the two invocations the CLI makes. */
const PDFINFO_SHIM_CS = [
  'using System;',
  'internal static class Shim {',
  '  private static int Main(string[] args) {',
  '    if (Array.IndexOf(args, "-v") >= 0) { Console.WriteLine("pdfinfo version 0.0.0-shim"); return 0; }',
  '    Console.WriteLine("Creator:        shim");',
  '    Console.WriteLine("Producer:       shim");',
  '    Console.WriteLine("Pages:          1");',
  '    Console.WriteLine("Page size:      1190.55 x 841.89 pts (A3)");',
  '    Console.WriteLine("PDF version:    1.3");',
  '    return 0;',
  '  }',
  '}',
  '',
].join('\n')

/** The POSIX twin of {@link PDFINFO_SHIM_CS}. */
const PDFINFO_SHIM_SH = [
  '#!/bin/sh',
  'if [ "$1" = "-v" ]; then echo "pdfinfo version 0.0.0-shim"; exit 0; fi',
  'echo "Creator:        shim"',
  'echo "Producer:       shim"',
  'echo "Pages:          1"',
  'echo "Page size:      1190.55 x 841.89 pts (A3)"',
  'echo "PDF version:    1.3"',
  'exit 0',
  '',
].join('\n')

/** Whether a real Poppler toolchain — every required executable — is installed. */
function completeToolchainInstalled(): boolean {
  return ['pdfinfo', 'pdffonts', 'pdftotext'].every(
    (tool) => spawnSync(shimName(tool), ['-v'], { encoding: 'utf8', env: process.env }).error === undefined,
  )
}

/** The real PDF and its expectation, so every unavailable shape is asked about a valid artifact. */
async function unavailableInput(): Promise<{ pdfPath: string; expectPath: string }> {
  const frozen = snapshot()
  const accepted = plan(frozen)
  const pdf = await encodePdf(definition(frozen, accepted))
  return {
    pdfPath: writeFile(pdf, '.pdf'),
    expectPath: writeFile(JSON.stringify(expectationFor(accepted, frozen.serialized)), '.expect.json'),
  }
}

describe('typed unavailable', () => {
  it('makes the probe report EVERY missing tool by name, with no exception', () => {
    const statuses = resolvePdfTools({
      env: {}, platform: 'win32', resolveOnPath: () => null,
    })
    const missing = missingPdfTools(statuses)
    expect(missing.map((status) => status.tool)).toEqual(['pdfinfo', 'pdffonts', 'pdftotext'])
    expect(missing.every((status) => status.reason === 'tool_missing')).toBe(true)
  })

  it('refuses with exit 2 and names the missing tool when no Poppler tool resolves', async () => {
    // Shape 1 — no Poppler: an empty tool directory. The probe finds nothing, so
    // the verdict names the first tool in inspection order and the artifact is
    // never judged.
    const emptyDirectory = mkdtempSync(join(tmpdir(), 'mkobi-no-poppler-'))
    try {
      const input = await unavailableInput()
      const evidencePath = join(directory, 'no-poppler.json')

      const result = runCli(['--pdf', input.pdfPath, '--expect', input.expectPath, '--evidence', evidencePath], { [POPPLER_BIN_ENV]: emptyDirectory })

      expect(result.code, `${result.stdout}${result.stderr}`).toBe(2)
      const evidence = JSON.parse(readFileSync(evidencePath, 'utf8')) as Record<string, unknown>
      expect(evidence).toMatchObject({ outcome: 'unavailable', unavailable: { reason: 'tool_missing', tool: 'pdfinfo' } })
      expect(result.stdout).toContain('outcome=unavailable')
      // Never a pass, never a refusal: the artifact was not judged.
      expect(result.stdout).not.toContain('outcome=pass')
      expect(result.stdout).not.toContain('outcome=refusal')
    } finally {
      rmSync(emptyDirectory, { recursive: true, force: true })
    }
  })

  it('stops at the first missing tool when only pdfinfo resolves', async () => {
    // Shape 2 — `pdfinfo`-only: `pdfinfo` really runs and its output parses, then
    // `pdffonts` cannot be resolved. Finding one tool must not be read as finding
    // the toolchain, so the CLI exits 2 naming `pdffonts` instead of judging the
    // artifact its incomplete tool set cannot judge.
    const onlyPdfinfoDirectory = mkdtempSync(join(tmpdir(), 'mkobi-pdfinfo-only-'))
    try {
      pdfinfoOnlyDirectory(onlyPdfinfoDirectory)
      const input = await unavailableInput()
      const evidencePath = join(directory, 'pdfinfo-only.json')

      const result = runCli(['--pdf', input.pdfPath, '--expect', input.expectPath, '--evidence', evidencePath], { [POPPLER_BIN_ENV]: onlyPdfinfoDirectory })

      expect(result.code, `${result.stdout}${result.stderr}`).toBe(2)
      const evidence = JSON.parse(readFileSync(evidencePath, 'utf8')) as Record<string, unknown>
      expect(evidence).toMatchObject({ outcome: 'unavailable', unavailable: { reason: 'tool_missing', tool: 'pdffonts' } })
      expect(result.stdout).toContain('outcome=unavailable')
      expect(result.stdout).not.toContain('outcome=pass')
      expect(result.stdout).not.toContain('outcome=refusal')
    } finally {
      rmSync(onlyPdfinfoDirectory, { recursive: true, force: true })
    }
  })

  it.skipIf(!completeToolchainInstalled())(
    'COMPLETE TOOLCHAIN SMOKE: runs the real inspection when all three tools are installed',
    async () => {
      // Shape 3 — complete toolchain, gated on all three executables. This is the
      // only case that runs Poppler end to end; a host that lacks any of them
      // skips it rather than pretending the artifact was judged.
      const input = await unavailableInput()
      const evidencePath = join(directory, 'complete.json')

      const result = runCli(['--pdf', input.pdfPath, '--expect', input.expectPath, '--evidence', evidencePath])

      // 0 is a pass, 1 a refusal: the artifact was judged either way.
      expect([0, 1], `${result.stdout}${result.stderr}`).toContain(result.code)
      expect(readFileSync(evidencePath, 'utf8')).not.toContain('"unavailable"')
    },
  )

  it('marks the dependent checks skipped and names the tool', () => {
    const report = inspectManagedDashboardPdf(
      inputOver(new Uint8Array(Buffer.from('%PDF-1.3\n')), expectationFor()),
      engineWith({ run: () => ({ ok: false, reason: 'tool_missing' }) }),
    )
    // The file is a header-only stub, but the first tool cannot run, so the
    // verdict is unavailable rather than a refusal about content. The probe is
    // a single verdict: the tool chain reports the first tool it could not run,
    // and every check it feeds is skipped.
    expect(report.outcome).toBe('unavailable')
    expect(report.unavailable).toMatchObject({ reason: 'tool_missing', tool: 'pdfinfo' })
    const requiresPdfinfo = ['page_count', 'page_geometry', 'snapshot']
    const skippedNames = report.checks.map((check) => check.name)
    expect(skippedNames).toEqual(requiresPdfinfo)
    expect(report.checks.every((check) => check.status === 'skipped')).toBe(true)
    expect(report.checks.every((check) => check.detail.tool === 'pdfinfo')).toBe(true)
    expect(PDF_INSPECTION_UNAVAILABLE_MESSAGES.tool_missing).toMatch(/^A required/)
  })

  it('reports a tool that ran and failed as tool_failed, not as a pass', () => {
    const report = inspectManagedDashboardPdf(
      inputOver(new Uint8Array(Buffer.from('%PDF-1.3\n')), expectationFor()),
      engineWith({ run: () => ({ ok: false, reason: 'tool_failed', exitCode: 2 }) }),
    )
    expect(report.outcome).toBe('unavailable')
    expect(report.unavailable).toMatchObject({ reason: 'tool_failed', exitCode: 2 })
  })

  it('reports output the parser cannot read as output_unparseable', () => {
    const report = inspectManagedDashboardPdf(
      inputOver(new Uint8Array(Buffer.from('%PDF-1.3\n')), expectationFor()),
      engineWith({ run: () => ({ ok: true, stdout: 'not tool output' }) }),
    )
    expect(report.outcome).toBe('unavailable')
    expect(report.unavailable).toMatchObject({ reason: 'output_unparseable', tool: 'pdfinfo' })
  })
})

// ---------------------------------------------------------------------------
// The operator override and the CLI surface
// ---------------------------------------------------------------------------

describe('tool resolution and CLI surface', () => {
  it('honours MKOBI_POPPLER_BIN before PATH', () => {
    const statuses = resolvePdfTools({
      env: { [POPPLER_BIN_ENV]: 'C:\\poppler\\bin' }, platform: 'win32', resolveOnPath: () => 'from-path',
    })
    expect(statuses.pdfinfo).toMatchObject({ ok: true, command: 'C:\\poppler\\bin\\pdfinfo.exe' })
    expect(statuses.pdffonts).toMatchObject({ ok: true, command: 'C:\\poppler\\bin\\pdffonts.exe' })
  })

  it('falls back to PATH when the override is absent', () => {
    const statuses = resolvePdfTools({
      env: { PATH: '/usr/bin' }, platform: 'linux', resolveOnPath: (command) => `/usr/bin/${command}`,
    })
    expect(statuses.pdftotext).toMatchObject({ ok: true, command: '/usr/bin/pdftotext' })
    expect(missingPdfTools(statuses)).toEqual([])
  })

  it('publishes the inspector and the fixture generator through package scripts', () => {
    expect(() => readFileSync(CLI_ENTRY, 'utf8')).not.toThrow()
    expect(JSON.parse(readFileSync(join(process.cwd(), 'package.json'), 'utf8'))).toMatchObject({
      scripts: {
        'inspect:pdf': 'node scripts/inspect-managed-dashboard-pdf.mjs',
        'fixture:pdf': 'node scripts/generate-managed-pdf-fixture.mjs',
      },
    })
  })
})

// ---------------------------------------------------------------------------
// Independence: the inspector must not import the writer or the planner
// ---------------------------------------------------------------------------

describe('independent oracle', () => {
  const read = (relative: string): string =>
    readFileSync(join(process.cwd(), 'src/features/dashboards/inspection/pdf', relative), 'utf8')

  function importSpecifiers(source: string): string[] {
    return [...source.matchAll(/^\s*(?:import|export)[\s\S]*?from\s+['"]([^'"]+)['"]/gm)].map((match) => match[1])
  }

  it('imports only its own files and the one node builtin it needs', () => {
    // `inspectionInputs.ts` is the inspection surface's own alias vocabulary
    // (task 091): it has no production import either.
    const allowed = new Set(['node:crypto', './pdfInspectionEvidence.ts', './pdfInlineInfo.ts', './pdfPopplerOutput.ts', './pdfExpectation.ts', '../inspectionInputs.ts'])
    for (const file of ['pdfInspectionEvidence.ts', 'pdfPopplerOutput.ts', 'pdfInlineInfo.ts', 'pdfToolchain.ts', 'inspectManagedDashboardPdf.ts', '../inspectionInputs.ts']) {
      for (const specifier of importSpecifiers(read(file))) expect(allowed.has(specifier)).toBe(true)
    }
  })

  it('never imports the export writer or planner from the checker', () => {
    // `pdfExpectation.ts` is the fixture-side projection and MAY read the plan;
    // every other inspection module must be free of the export path.
    for (const file of ['inspectManagedDashboardPdf.ts', 'pdfPopplerOutput.ts', 'pdfInlineInfo.ts', 'pdfInspectionEvidence.ts', 'pdfToolchain.ts']) {
      expect(importSpecifiers(read(file)).some((specifier) => /managedDashboard/.test(specifier))).toBe(false)
    }
    // The expectation projection is the only bridge, and it imports the plan only.
    const expectation = [...new Set(importSpecifiers(read('pdfExpectation.ts')))]
    expect(expectation.filter((specifier) => /managedDashboard/.test(specifier))).toEqual(['../../model/managedDashboardPdfPlan'])
  })
})

// ---------------------------------------------------------------------------
// Evidence destinations that alias an input (task 091)
//
// A destination that resolves to the PDF or the expectation must be refused
// before any tool runs and before anything is written — on the pass path, on a
// refusal path and on the typed-unavailable path — and both input digests must
// be byte-identical afterwards.
// ---------------------------------------------------------------------------

function digest(path: string): string {
  return createHash('sha256').update(readFileSync(path)).digest('hex')
}

/** One inspection's two inputs, on disk, with their digests recorded. */
interface AliasFixture {
  pdfPath: string
  expectationPath: string
  digests: { pdf: string; expectation: string }
}

/** A real synthetic PDF and its expectation, written under ASCII names. */
async function aliasFixture(): Promise<AliasFixture> {
  const frozen = snapshot()
  const accepted = plan(frozen)
  const pdf = await encodePdf(definition(frozen, accepted))
  const pdfPath = writeFile(pdf, '.pdf')
  const expectationPath = writeFile(JSON.stringify(expectationFor(accepted, frozen.serialized)), '.expect.json')
  return { pdfPath, expectationPath, digests: { pdf: digest(pdfPath), expectation: digest(expectationPath) } }
}

function expectInputsIntact(fixture: AliasFixture): void {
  expect(digest(fixture.pdfPath)).toBe(fixture.digests.pdf)
  expect(digest(fixture.expectationPath)).toBe(fixture.digests.expectation)
}

/** A hard link next to its original; `null` when the client cannot create one. */
function tryHardLink(target: string, name: string): string | null {
  const path = join(directory, name)
  try {
    linkSync(target, path)
    return path
  } catch {
    return null
  }
}

/**
 * A link name for the input file itself, or `null` when this host cannot create
 * one: a symbolic link where the account may, otherwise a directory junction to
 * the input's own directory (which `realpathSync` resolves to the input).
 */
function tryLinkName(target: string, name: string): string | null {
  const link = join(directory, name)
  try {
    symlinkSync(basename(target), link)
    return link
  } catch {
    // Fall through to the junction form.
  }
  const aliasDirectory = join(directory, `${name}-dir`)
  try {
    if (process.platform === 'win32') {
      const result = spawnSync('cmd', ['/c', 'mklink', '/J', aliasDirectory, dirname(target)], { encoding: 'utf8', windowsHide: true })
      if (result.status !== 0) return null
    } else {
      symlinkSync(dirname(target), aliasDirectory, 'dir')
    }
    return join(aliasDirectory, basename(target))
  } catch {
    return null
  }
}

/** A directory the size probe treats as holding no Poppler executable. */
function emptyToolDirectory(): string {
  return mkdtempSync(join(tmpdir(), 'mkobi-no-poppler-091-'))
}

describe('inspectManagedDashboardPdf evidence destinations', () => {
  it('refuses the inspected PDF as the evidence destination through the callable', async () => {
    const fixture = await aliasFixture()
    const report = inspectManagedDashboardPdf(
      { pdfPath: fixture.pdfPath, expectationPath: fixture.expectationPath, evidencePath: fixture.pdfPath },
      engineWith(recordedRunner(recorded())),
    )
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('evidence_aliases_input')
    expect(report.message).toContain('the inspected PDF')
    expectInputsIntact(fixture)
  })

  it('refuses the expectation as the evidence destination through the callable', async () => {
    const fixture = await aliasFixture()
    const report = inspectManagedDashboardPdf(
      { pdfPath: fixture.pdfPath, expectationPath: fixture.expectationPath, evidencePath: fixture.expectationPath },
      engineWith(recordedRunner(recorded())),
    )
    expect(report.reason).toBe('evidence_aliases_input')
    expect(report.message).toContain('the inspected expectation')
    expectInputsIntact(fixture)
  })

  it('refuses the alias on the unavailable verdict path before any tool runs', async () => {
    const fixture = await aliasFixture()
    // A tool runner that would report every tool missing: without the alias
    // guard this run writes an `unavailable` record over the input.
    const engine = engineWith({ run: () => ({ ok: false, reason: 'tool_missing' }) })
    const report = inspectManagedDashboardPdf(
      { pdfPath: fixture.pdfPath, expectationPath: fixture.expectationPath, evidencePath: fixture.pdfPath },
      engine,
    )
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('evidence_aliases_input')
    expectInputsIntact(fixture)
  })

  it('refuses a relative, a hard-link and a link-name alias in the port', async () => {
    const fixture = await aliasFixture()
    const inputs: readonly InspectionInput[] = [
      { path: fixture.pdfPath, role: InspectionInputRoles.Artifact },
      { path: fixture.expectationPath, role: InspectionInputRoles.Expectation },
    ]
    const relativeAlias = relative(process.cwd(), fixture.pdfPath)
    expect(() => NODE_FILES.writeText(relativeAlias, '{}', inputs)).toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))

    const hardLinkAlias = tryHardLink(fixture.pdfPath, 'input-hardlink.pdf')
    expect(hardLinkAlias, 'the temporary volume supports hard links').not.toBeNull()
    expect(() => NODE_FILES.writeText(hardLinkAlias as string, '{}', inputs)).toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))

    const linkAlias = tryLinkName(fixture.pdfPath, 'input-link.pdf')
    expect(linkAlias, 'this host can create a link name for a file').not.toBeNull()
    expect(() => NODE_FILES.writeText(linkAlias as string, '{}', inputs)).toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))
    expectInputsIntact(fixture)
  })

  it('refuses a case-differing spelling of an input where the filesystem ignores case', async () => {
    const fixture = await aliasFixture()
    const spelled = join(directory, 'Artifact.pdf')
    writeFileSync(spelled, readFileSync(fixture.pdfPath))
    const caseAlias = join(directory, 'artifact.pdf')
    expect(caseAlias).not.toBe(spelled)

    if (!pathIdentities(caseAlias).some((key) => key === realpathSync.native(spelled))) return
    const original = digest(spelled)
    const report = inspectManagedDashboardPdf(
      { pdfPath: spelled, expectationPath: fixture.expectationPath, evidencePath: caseAlias },
      engineWith(recordedRunner(recorded())),
    )
    expect(report.reason).toBe('evidence_aliases_input')
    expect(digest(spelled)).toBe(original)
  })

  it('writes a distinct evidence file and leaves both inputs untouched', async () => {
    const fixture = await aliasFixture()
    const evidencePath = join(directory, 'distinct-evidence.json')
    const report = inspectManagedDashboardPdf(
      { pdfPath: fixture.pdfPath, expectationPath: fixture.expectationPath, evidencePath },
      engineWith(recordedRunner(recorded())),
    )
    expect(report.outcome).toBe('pass')
    expect(JSON.parse(readFileSync(evidencePath, 'utf8'))).toMatchObject({ kind: 'pdf', outcome: 'pass' })
    expectInputsIntact(fixture)
  })

  it('refuses the alias through the committed CLI entry on every vector, and keeps the input bytes', async () => {
    const fixture = await aliasFixture()
    const emptyTools = emptyToolDirectory()
    try {
      const relativeAlias = relative(process.cwd(), fixture.pdfPath)
      const hardLinkAlias = tryHardLink(fixture.pdfPath, 'cli-hardlink.pdf')
      const linkAlias = tryLinkName(fixture.pdfPath, 'cli-link.pdf')
      expect(hardLinkAlias).not.toBeNull()
      expect(linkAlias).not.toBeNull()

      const vectors = [
        { vector: 'identical', evidence: fixture.pdfPath },
        { vector: 'relative', evidence: relativeAlias },
        { vector: 'symlink', evidence: linkAlias as string },
        { vector: 'hard-link', evidence: hardLinkAlias as string },
        { vector: 'expectation', evidence: fixture.expectationPath },
      ]
      for (const { vector, evidence } of vectors) {
        // The empty tool directory makes `unavailable` the verdict the run would
        // reach: the alias must still be refused, with exit 1, before any write.
        const result = runCli(['--pdf', fixture.pdfPath, '--expect', fixture.expectationPath, '--evidence', evidence], { [POPPLER_BIN_ENV]: emptyTools })
        expect(result.code, `${vector}: ${result.stdout}${result.stderr}`).toBe(1)
        expect(`${result.stderr}${result.stdout}`, vector).toMatch(/evidence_aliases_input/)
        expect(digest(fixture.pdfPath), vector).toBe(fixture.digests.pdf)
        expect(digest(fixture.expectationPath), vector).toBe(fixture.digests.expectation)
      }

      // A distinct destination still writes, even when the verdict is unavailable.
      const evidencePath = join(directory, 'cli-unavailable.json')
      const distinct = runCli(['--pdf', fixture.pdfPath, '--expect', fixture.expectationPath, '--evidence', evidencePath], { [POPPLER_BIN_ENV]: emptyTools })
      expect(distinct.code, `${distinct.stdout}${distinct.stderr}`).toBe(2)
      expect(JSON.parse(readFileSync(evidencePath, 'utf8'))).toMatchObject({ outcome: 'unavailable' })
      expectInputsIntact(fixture)
    } finally {
      rmSync(emptyTools, { recursive: true, force: true })
    }
  })
})