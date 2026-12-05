/**
 * @vitest-environment node
 *
 * Behaviour contract for the independent dashboard PDF export inspector
 * (task 085, plan 38 §4.8).
 *
 * Three kinds of proof live here, and they are kept apart on purpose:
 *
 * 1. **The real end-to-end inspection (task 085).** A real synthetic
 *    A3-landscape PDF is generated from the bundled `pdfmake` fonts — the
 *    production planner and writer are the *fixture generator*, never the oracle —
 *    and the whole inspection runs through the committed `.mjs` entry against the
 *    *actual* `pdfinfo`/`pdffonts`/`pdftotext` executables. It is the only case
 *    that can accept an artifact with real measurement, and it is gated on all
 *    three executables being installed, exactly as the complete-toolchain smoke
 *    of the typed-unavailable matrix is.
 *
 * 2. **Parser tests.** The parsers are pure functions of tool stdout, so their
 *    cases drive them with stdout *shaped* like the tools print it — the shapes
 *    below are copied from a real Poppler 26.09.0 run, not invented. Parser tests
 *    prove the parser reads a shape; they never stand in for a real inspection,
 *    and they are labelled as parser tests for exactly that reason.
 *
 * 3. **Checker tests on the callable.** The bounds, the snapshot source, the
 *    measured/planned separation and the typed-unavailable verdicts are decided by
 *    the callable, before or beside any tool run, so they are asserted through it
 *    with an in-memory port.
 *
 * The typed-unavailable probe is exercised for real through the committed `.mjs`
 * entry, against three explicit host shapes (no Poppler, `pdfinfo` only, the
 * complete toolchain) built through `MKOBI_POPPLER_BIN`, so the verdict never
 * depends on what this machine happens to have installed.
 */

import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, linkSync, mkdtempSync, readdirSync, readFileSync, realpathSync, rmSync, statSync, symlinkSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { basename, delimiter, dirname, join, relative } from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { evidenceAliasError, InspectionInputRoles, type InspectionInput } from '../inspectionInputs'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type { ChartResult } from '../../../../shared/types/managedDashboard.types'
import { MANAGED_EXPORT_SNAPSHOT_VERSION, type ManagedExportPosition, type ManagedExportSnapshotV1 } from '../../model/managedDashboardExportSnapshot'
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
  INSPECTED_PDF_MAX_BYTES,
  INSPECTED_PDF_MAX_EXPECTATION_BYTES,
  inspectManagedDashboardPdf,
  parsePdfExpectation,
  INSPECTED_PDF_SNAPSHOT_KEY,
  type PdfInspectionEngine,
  type PdfInspectionInput,
  type PdfToolRun,
} from './inspectManagedDashboardPdf'
import {
  PDF_INSPECTION_CHECKS,
  PDF_INSPECTION_REFUSALS,
  PDF_INSPECTION_REFUSAL_MESSAGES,
  PDF_INSPECTION_TOOLS,
  PDF_INSPECTION_UNAVAILABLE_MESSAGES,
  PdfInspectionOutcomes,
  pdfInspectionEvidence,
} from './pdfInspectionEvidence'
import { pdfExpectationFromPlan, pdfExpectationJson, pdfTextDigest } from './pdfExpectation'
import { fontFamily, parsePdfBbox, parsePdfFonts, parsePdfInfo, splitExtractedLines } from './pdfPopplerOutput'
import { POPPLER_BIN_ENV, missingPdfTools, resolvePdfTools } from './pdfToolchain'

// ---------------------------------------------------------------------------
// Fixture input: a small two-row dashboard with four charts, as a V2 snapshot
// ---------------------------------------------------------------------------

/**
 * Every case in this file shells out to the real Poppler binaries and writes
 * fixture files, so the whole file is IO-bound. Measured in the full 73-file
 * gate (15 forked workers, two samples): the slowest case was 5 369 ms, with
 * the surrounding CLI cases at 3.4-4.7 s. 8 s is that maximum with ~1.5x
 * headroom. Applied per describe so no case is left on the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

/**
 * The single real A3 full-pass case, and why it carries a budget of its own.
 *
 * It encodes a fresh A3 fixture and forks the committed CLI four times
 * (`pdfinfo -custom`, `pdffonts`, `pdftotext -raw`, `pdftotext -bbox-layout`)
 * against the real binaries, so it competes for process scheduling with the
 * fourteen other forked workers of the complete gate. Its work did not grow:
 * the measured duration is non-monotonic, so this is a tail under contention,
 * never a regression. Measured in the full covered gate (`fe-test`, 15 workers):
 * 8 178 ms on `554df565`, 10 859 ms on `3f8ae528` (which finished with 1 364
 * passes and this one 8 000 ms timeout), and a quiet full rerun on `554df565`
 * passed. 20 000 ms is the observed maximum with ~9 s of scheduling margin.
 *
 * Applied as the numeric last argument of that one `it`, which overrides the
 * enclosing `describe` budget; every other case in the file keeps
 * `SUITE_TIMEOUT_MS`. The CLI bounds each tool run at 60 s, so a genuinely hung
 * tool still fails the case rather than smuggling past this allowance.
 */
const REAL_POPPLER_CASE_TIMEOUT_MS = 20_000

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
      version: MANAGED_EXPORT_SNAPSHOT_VERSION, dimension_mode: 'brand', category_ids: [], date_from: '2026-01-01', date_to: '2026-01-31',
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
// Poppler stdout, shaped like the real tools print it
//
// The shapes below are copied from a real Poppler 26.09.0 run over the fixture
// this file encodes: `pdfinfo`'s top-level `Key:` lines, `pdfinfo -custom`'s
// dotted key as a top-level line, `pdffonts`' variable-width columns and
// `pdftotext`'s form-feed page separator. They feed the *parser* tests only; a
// shape proves a parser reads that shape, never that an artifact passed.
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

/** The `pdfinfo` stdout a correct file produces, formatted as the tool does. */
function recordedPdfInfo(
  accepted: ManagedPdfPagePlan,
  _serialized: string,
  options: { pages?: number; width?: number; height?: number } = {},
): string {
  const pages = options.pages ?? accepted.pageCount
  const width = options.width ?? MANAGED_PDF_PAGE.widthPt
  const height = options.height ?? MANAGED_PDF_PAGE.heightPt
  return [
    'Creator:         pdfmake',
    'Producer:        pdfmake',
    'CreationDate:    Tue Nov 10 18:00:00 2026 UTC',
    'Custom Metadata: yes',
    'Metadata Stream: no',
    'Tagged:          no',
    'UserProperties:  no',
    'Suspects:        no',
    'Form:            none',
    'JavaScript:      no',
    `Pages:           ${pages}`,
    'Encrypted:       no',
    `Page size:       ${width} x ${height} pts (A3)`,
    'Page rot:        0',
    'File size:       21403 bytes',
    'Optimized:       no',
    'PDF version:     1.3',
    '',
  ].join('\n')
}

/**
 * The `pdfinfo -custom` stdout a correct file produces.
 *
 * `-custom` replaces the report above and prints the document-information
 * entries as top-level `Key: value` lines — there is no `Info:` header — so the
 * dotted application key arrives as `mkobi.export.snapshot.v2:{"…"}` with no
 * separator space after the colon. The snapshot value is echoed verbatim, which
 * is what the real tool does.
 */
function recordedCustomInfo(serialized: string, options: { withSnapshot?: boolean } = {}): string {
  const lines = [
    'Creator:         pdfmake',
    'Producer:        pdfmake',
    'Title:           Recorded title',
  ]
  if (options.withSnapshot !== false) lines.push(`${INSPECTED_PDF_SNAPSHOT_KEY}:${serialized}`)
  return [...lines, ''].join('\n')
}

/**
 * The `pdffonts` stdout a correct file produces (two embedded weights).
 *
 * The columns are aligned but not fixed-width: a cell wider than its rule pushes
 * the rest of the row right, so the spacing changes with the font names. The
 * rows below are copied from a real Poppler 26.09.0 run of the bundled weights,
 * and a case only rewrites the one field it proves.
 */
function recordedPdfFonts(options: { unembedded?: boolean; families?: readonly string[]; type?: string } = {}): string {
  const families = options.families ?? ['Roboto-Medium', 'Roboto-Regular']
  const prefixes = ['BZZZZZ', 'CZZZZZ', 'DZZZZZ', 'EZZZZZ']
  const rules = ['------------------------------------', '-----------------', '----------------', '---', '---', '---', '---------']
  /** One row in the real column layout; `cells` are the last three numbers. */
  const row = (name: string, type: string, encoding: string, embedded: string, object: number, index: number): string =>
    `${name.padEnd(37)}${type.padEnd(18)}${encoding.padEnd(17)}${embedded} yes yes${String(object).padStart(6)}${String(index).padStart(3)}`
  const rows = families.map((family, index) => {
    const name = `${prefixes[index] ?? 'FZZZZZ'}+${family}`
    return row(name, options.type ?? 'CID TrueType', 'Identity-H', options.unembedded === true && index === 0 ? 'no ' : 'yes', 17 + index, 0)
  })
  return [
    `${'name'.padEnd(37)}${'type'.padEnd(18)}${'encoding'.padEnd(17)}emb sub uni object ID`,
    `${rules[0]} ${rules[1]} ${rules[2]} ${rules[3]} ${rules[4]} ${rules[5]} ${rules[6]}`,
    ...rows,
    '',
  ].join('\n')
}

/**
 * The `pdftotext -raw` stdout: one line per planned line, with a form feed
 * between pages.
 *
 * Poppler does not append a newline before it starts a new page, so a form feed
 * is the *only* separator between the last line of one page and the first line
 * of the next: `…Динамика объёмов\f01 ·…`. Every real extraction separates pages
 * this way, which is why the splitter must treat `\f` as a line break.
 */
function recordedRawText(accepted: ManagedPdfPagePlan): string {
  return `${accepted.pages
    .map((page) => plannedLines({ ...accepted, pages: [page], pageCount: 1 }).join('\n'))
    .join('\f')}\f`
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

/** The stdout of one correct run, over the plan. */
interface Recorded {
  info: string
  custom: string
  fonts: string
  text: string
  bbox: string
}

function recorded(accepted: ManagedPdfPagePlan = plan(), serialized: string = snapshot().serialized): Recorded {
  return {
    info: recordedPdfInfo(accepted, serialized),
    custom: recordedCustomInfo(serialized),
    fonts: recordedPdfFonts(),
    text: recordedRawText(accepted),
    bbox: recordedBbox(accepted),
  }
}

/**
 * A tool runner that answers with recorded stdout; no process runs.
 *
 * `pdfinfo` is answered by mode: the plain invocation gets the geometric report,
 * and the `-custom` invocation gets the metadata report — exactly the two shapes
 * the real binary prints for the two argument lists. `pdftotext` is told apart by
 * its flag, as the real command is.
 */
function recordedRunner(output: Recorded, overrides: Partial<Record<'pdfinfo' | 'pdffonts' | 'pdftotext', PdfToolRun>> = {}): PdfInspectionEngine['tools'] {
  return {
    run: (tool, args) => {
      const override = overrides[tool]
      if (override !== undefined) return override
      if (tool === 'pdfinfo') {
        // `-custom` replaces the report with the document-information entries.
        return { ok: true, stdout: args.includes('-custom') ? output.custom : output.info }
      }
      if (tool === 'pdffonts') return { ok: true, stdout: output.fonts }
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
  return { tools, files: NODE_FILES, versions: {} }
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
// The real end-to-end inspection: actual Poppler binaries over the real fixture
//
// This is the task's headline deliverable (Codex 085 revision instruction 1 and
// roadmap 40 §2.5). Nothing is recorded here: the fixture is written to disk and
// the committed CLI runs `pdfinfo -custom`, `pdffonts`, `pdftotext -raw` and
// `pdftotext -bbox-layout` from the host's own Poppler. The cases are gated on
// all three executables, so a host without the toolchain skips them instead of
// claiming a pass it never made.
// ---------------------------------------------------------------------------

/** A real fixture on disk: the PDF, its expectation and their paths. */
interface RealFixture {
  pdfPath: string
  expectPath: string
  accepted: ManagedPdfPagePlan
  serialized: string
}

async function writeRealFixture(frozen: ManagedExportSnapshotV1 = snapshot()): Promise<RealFixture> {
  const accepted = plan(frozen)
  const pdf = await encodePdf(definition(frozen, accepted))
  const pdfPath = writeFile(pdf, '.pdf')
  const expectPath = writeFile(JSON.stringify(expectationFor(accepted, frozen.serialized)), '.expect.json')
  return { pdfPath, expectPath, accepted, serialized: frozen.serialized }
}

/** The parsed evidence a CLI run wrote, and the stdout line it printed. */
function cliEvidence(args: readonly string[], env: Readonly<Record<string, string>> = {}): {
  code: number
  stdout: string
  stderr: string
  evidence: Record<string, unknown>
} {
  const evidencePath = join(directory, `evidence-${++serial}.json`)
  const result = runCli([...args, '--evidence', evidencePath], env)
  const evidence = existsSync(evidencePath)
    ? (JSON.parse(readFileSync(evidencePath, 'utf8')) as Record<string, unknown>)
    : {}
  return { ...result, evidence }
}

interface RealEvidenceJson {
  outcome: string
  artifact: {
    file_bytes: number
    pdf_version: string
    page_count: number
    page_size_pt: { width: number; height: number }
    tool_versions: Record<string, string>
  }
  measured: { geometry: { page_count: number; page_size_pt: { width: number; height: number }; landscape: boolean } }
  fonts: { rows: { name: string; type: string; embedded: boolean; subset: boolean }[]; embedded_families: string[]; unembedded: string[] }
  layout_expected: { page_count: number; page_size_pt: { width: number; height: number }; expected_fonts: string[]; expected_labels: { label_pt: number | null }[] }
  raster_typography: { status: string; measured_font_floor_pt: number | null }
  checks: { name: string; status: string; reason?: string }[]
}

describe.skipIf(!completeToolchainInstalled())('REAL POPPLER: the fixture passes the actual toolchain', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('accepts the real A3 fixture with a full pass and records the tool versions', async () => {
    const fixture = await writeRealFixture()
    const { code, stdout, stderr, evidence } = cliEvidence(['--pdf', fixture.pdfPath, '--expect', fixture.expectPath])
    const transcript = `${stdout}${stderr}`
    expect(code, transcript).toBe(0)

    const real = evidence as unknown as RealEvidenceJson
    expect(real.outcome).toBe('pass')
    // Every check passed against measured output, not a recorded shape.
    expect(real.checks.map((check) => check.name)).toEqual([...PDF_INSPECTION_CHECKS])
    expect(real.checks.every((check) => check.status === 'pass'), transcript).toBe(true)
    // The three tools really ran and reported their version lines.
    expect(Object.keys(real.artifact.tool_versions).sort()).toEqual(['pdffonts', 'pdfinfo', 'pdftotext'])
    for (const version of Object.values(real.artifact.tool_versions)) expect(version).toMatch(/version \d+\.\d+/)
  }, REAL_POPPLER_CASE_TIMEOUT_MS)

  it('separates measured geometry from the planned layout in the evidence', async () => {
    const fixture = await writeRealFixture()
    const { evidence } = cliEvidence(['--pdf', fixture.pdfPath, '--expect', fixture.expectPath])
    const real = evidence as unknown as RealEvidenceJson
    // Measured: what Poppler read out of the file.
    expect(real.measured.geometry.page_count).toBe(fixture.accepted.pageCount)
    expect(real.measured.geometry.page_size_pt).toEqual({ width: 1190.55, height: 841.89 })
    expect(real.measured.geometry.landscape).toBe(true)
    expect(real.fonts.rows.map((row) => row.name).sort()).toEqual(expect.arrayContaining([expect.stringMatching(/Roboto-Medium$/), expect.stringMatching(/Roboto-Regular$/)]))
    expect(real.fonts.unembedded).toEqual([])
    // Planned: what the dashboard intended, kept apart from the measurement.
    expect(real.layout_expected.page_size_pt).toEqual({ width: 1190.55, height: 841.89 })
    expect(real.layout_expected.expected_fonts).toEqual(['Roboto-Regular', 'Roboto-Medium'])
    // The planned label size is a layout input, never reported as a measurement.
    expect(real.layout_expected.expected_labels.length).toBeGreaterThan(0)
    expect(real.layout_expected.expected_labels.every((label) => typeof label.label_pt === 'number')).toBe(true)
    expect(real.raster_typography).toMatchObject({ status: 'unverified', measured_font_floor_pt: null })
  })

  it('reads the snapshot from the real pdfinfo -custom output, with no inline fallback', async () => {
    const fixture = await writeRealFixture()
    const { evidence } = cliEvidence(['--pdf', fixture.pdfPath, '--expect', fixture.expectPath])
    const checks = (evidence as { checks?: { name: string; status: string; detail: Record<string, unknown> }[] }).checks ?? []
    const snapshot = checks.find((check) => check.name === 'snapshot')
    expect(snapshot?.status).toBe('pass')
    // The real interface prints the dotted key as a top-level line of `-custom`.
    expect(snapshot?.detail.source).toBe('pdfinfo_custom')
  })

  it('fails a real artifact whose page count the plan did not declare', async () => {
    const fixture = await writeRealFixture()
    // The same bytes, but the expectation declares one page fewer: the
    // *measured* page count from `pdfinfo` is what fails the check.
    const expectation = JSON.parse(readFileSync(fixture.expectPath, 'utf8')) as Record<string, unknown>
    expectation.page_count = (expectation.page_count as number) - 1
    const wrongExpect = writeFile(JSON.stringify(expectation), '.expect.json')
    const { code, evidence } = cliEvidence(['--pdf', fixture.pdfPath, '--expect', wrongExpect])
    expect(code).toBe(1)
    expect(evidence).toMatchObject({ outcome: 'refusal', reason: 'page_count_mismatch' })
  })

  it('fails a real artifact whose snapshot differs from the expected one', async () => {
    const fixture = await writeRealFixture()
    const other = await writeRealFixture(snapshot(JSON.stringify({ frozen: false, generation: 2 })))
    // A real PDF carrying a different generation, inspected against the first
    // artifact's expectation: only the measured snapshot metadata can tell them apart.
    const { code, evidence } = cliEvidence(['--pdf', other.pdfPath, '--expect', fixture.expectPath])
    expect(code).toBe(1)
    expect(evidence).toMatchObject({ outcome: 'refusal', reason: 'snapshot_mismatch' })
  })
})

// ---------------------------------------------------------------------------
// Parser tests: pure functions of tool stdout, over shapes the tools print
// ---------------------------------------------------------------------------

describe('PARSER TESTS: Poppler output parsers', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('reads pages, the page box and the PDF version from a pdfinfo report', () => {
    const info = parsePdfInfo(recordedPdfInfo(plan(), '{"frozen":true}'))
    expect(info?.pages).toBe(plan().pageCount)
    expect(info?.pageSizePt).toEqual({ width: 1190.55, height: 841.89 })
    expect(info?.pdfVersion).toBe('1.3')
  })

  it('reads the dotted custom key as a top-level line of pdfinfo -custom', () => {
    const info = parsePdfInfo(recordedCustomInfo('{"frozen":true}'))
    // The real `-custom` output has no `Info:` header and no space after the colon.
    expect(info?.info['mkobi.export.snapshot.v2']).toBe('{"frozen":true}')
  })

  it('reads a dotted custom key whose value carries colons and no separator space', () => {
    const serialized = '{"a":1,"b":"12:30","c":[true,false]}'
    const info = parsePdfInfo(recordedCustomInfo(serialized))
    expect(info?.info['mkobi.export.snapshot.v2']).toBe(serialized)
  })

  it('returns null for output that is not pdfinfo at all', () => {
    expect(parsePdfInfo('garbage')).toBeNull()
    expect(parsePdfInfo('')).toBeNull()
  })

  it('reads one row per font from the variable-width pdffonts columns', () => {
    const rows = parsePdfFonts(recordedPdfFonts())
    expect(rows).toHaveLength(2)
    expect(rows?.map((row) => row.embedded)).toEqual([true, true])
    expect(rows?.map((row) => fontFamily(row.name))).toEqual(['roboto-medium', 'roboto-regular'])
    expect(rows?.map((row) => row.type)).toEqual(['CID TrueType', 'CID TrueType'])
    expect(rows?.map((row) => row.encoding)).toEqual(['Identity-H', 'Identity-H'])
    expect(parsePdfFonts('nope')).toBeNull()
  })

  it('keeps a type that carries a space, and a row whose type cell is wider than its rule', () => {
    // `TrueType (CID)` is wider than the header cell, so it pushes the rest of
    // the row right — the case a split on runs of spaces reads as extra columns.
    const rows = parsePdfFonts(recordedPdfFonts({ type: 'TrueType (CID)' }))
    expect(rows?.[0].type).toBe('TrueType (CID)')
    expect(rows?.[0].encoding).toBe('Identity-H')
    expect(rows?.[0].name).toMatch(/Roboto-Medium$/)
    expect(rows?.[0].embedded).toBe(true)
    expect(rows).toHaveLength(2)
  })

  it('reads the emb flag of an unembedded row', () => {
    const rows = parsePdfFonts(recordedPdfFonts({ unembedded: true }))
    expect(rows?.[0].embedded).toBe(false)
  })

  it('splits pages on the form feed pdftotext writes between them', () => {
    const lines = splitExtractedLines(recordedRawText(plan()))
    const expected = plannedLines(plan())
    expect(lines).toEqual(expected)
    expect(lines.join('\n')).not.toContain('\f')
    expect(lines.some((line) => line.includes('\f'))).toBe(false)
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
// Checker tests: each defect class, decided from parsed tool output
//
// These drive the callable with shaped stdout, so they prove the *checker*
// turns a measured difference into the right refusal. They are not a substitute
// for the real inspection above, and the real defects that changed the
// production code were found by that inspection.
// ---------------------------------------------------------------------------

describe('inspectManagedDashboardPdf defect cases (checker tests)', { timeout: SUITE_TIMEOUT_MS }, () => {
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
    const wrong = recorded(accepted, frozen.serialized)
    // Drop one planned caption line from what the tool extracted.
    wrong.text = recordedRawText(accepted).split('\n').filter((line) => !line.startsWith(ROW_TITLES[2])).join('\n')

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
    const wrong = { ...recorded(accepted, frozen.serialized), custom: recordedCustomInfo(other) }

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('snapshot_mismatch')
    const snapshotCheck = report.checks.find((check) => check.name === 'snapshot')
    expect(snapshotCheck?.status).toBe('fail')
    expect(snapshotCheck?.detail.sha256).not.toBe(snapshotCheck?.detail.expected_sha256)
    expect(JSON.stringify(pdfInspectionEvidence(report))).not.toContain('frozen')
  })

  it('fails a snapshot that pdfinfo -custom does not print at all', async () => {
    const frozen = snapshot()
    const accepted = plan(frozen)
    const pdf = await encodePdf(definition(frozen, accepted))
    // The file really carries the key, but the tool prints no line for it. The
    // inspector does not read the object graph itself any more (task 085 retired
    // that fallback), so the honest verdict is "no snapshot": never a pass.
    const wrong = { ...recorded(accepted, frozen.serialized), custom: recordedCustomInfo(frozen.serialized, { withSnapshot: false }) }

    const report = inspectManagedDashboardPdf(inputOver(pdf, expectationFor(accepted, frozen.serialized)), engineWith(recordedRunner(wrong)))
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('snapshot_missing')
    expect(report.checks.find((check) => check.name === 'snapshot')?.detail.source).toBe('pdfinfo_custom')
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
// The input bounds (task 085)
//
// The export contract caps a PDF at 64 MiB and its embedded metadata at
// 256 KiB. The inspector restates both rather than importing them — it is the
// writer's independent oracle — and refuses an oversized input *before* reading
// more than one byte past the ceiling, so a hostile file cannot be buffered just
// to discover it is too large.
// ---------------------------------------------------------------------------

/**
 * A file surface that serves one large input and one small one, recording how
 * many bytes each read asked for.
 *
 * `large` is served with the bounded-read contract (at most one byte past the
 * ceiling); everything else gets `small`, so the second input of a bounds case is
 * never the reason the case fails.
 */
function countingFiles(
  large: Uint8Array | string,
  small: Uint8Array | string = '%PDF-1.3\n',
): { files: PdfInspectionEngine['files']; reads: { path: string; bytes: number }[] } {
  const largeBytes = typeof large === 'string' ? new TextEncoder().encode(large) : large
  const smallBytes = typeof small === 'string' ? new TextEncoder().encode(small) : small
  const reads: { path: string; bytes: number }[] = []
  return {
    reads,
    files: {
      read: (path: string, maxBytes: number) => {
        // A bounded read returns at most one byte past the ceiling, exactly as the
        // committed CLI's `readBounded` does.
        const source = path === 'largest' ? largeBytes : smallBytes
        const wanted = Math.min(source.length, maxBytes + 1)
        reads.push({ path, bytes: wanted })
        return source.subarray(0, wanted)
      },
      writeText: () => {
        // The bounds cases never write evidence.
      },
    },
  }
}

/** A minimal PDF that is `total` bytes long, with a valid header and enough body to be a PDF. */
function sizedPdf(total: number): Uint8Array {
  const bytes = new Uint8Array(total)
  const header = new TextEncoder().encode('%PDF-1.3\n')
  bytes.set(header)
  const tail = new TextEncoder().encode('\n%%EOF\n')
  bytes.set(tail, total - tail.length)
  return bytes
}

describe('inspectManagedDashboardPdf input bounds', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('declares the export contract ceilings it restates', () => {
    // 64 MiB and 256 KiB, restated from the export contract, not imported.
    expect(INSPECTED_PDF_MAX_BYTES).toBe(64 * 1024 * 1024)
    expect(INSPECTED_PDF_MAX_EXPECTATION_BYTES).toBe(256 * 1024)
  })

  it('refuses a PDF of 64 MiB + 1 byte before reading more than the ceiling', () => {
    const ceiling = INSPECTED_PDF_MAX_BYTES
    const { files, reads } = countingFiles(sizedPdf(ceiling + 1))
    const report = inspectManagedDashboardPdf(
      { pdfPath: 'largest', expectationPath: 'small.expect.json' },
      { tools: { run: () => { throw new Error('no tool may run for an oversized PDF') } }, files, versions: {} },
    )
    expect(report.outcome).toBe(PdfInspectionOutcomes.Refusal)
    expect(report.reason).toBe('pdf_too_large')
    // The PDF is read first, and the read asked for exactly one byte past the ceiling.
    expect(reads[0]).toEqual({ path: 'largest', bytes: ceiling + 1 })
    expect(report.artifact.fileBytes).toBe(ceiling + 1)
  })

  it('accepts a PDF of exactly 64 MiB, so the bound is inclusive', () => {
    const ceiling = INSPECTED_PDF_MAX_BYTES
    const { files, reads } = countingFiles(sizedPdf(ceiling))
    const report = inspectManagedDashboardPdf(
      { pdfPath: 'largest', expectationPath: 'small.expect.json' },
      { tools: { run: () => { throw new Error('the synthetic file is not a real PDF, so no tool may run') } }, files, versions: {} },
    )
    // Not refused for its size: the bytes are parsed, and the synthetic file is
    // refused for what it actually is (a header and no valid body), never truncated.
    expect(report.reason).not.toBe('pdf_too_large')
    expect(report.outcome).toBe(PdfInspectionOutcomes.Refusal)
    expect(report.artifact.fileBytes).toBe(ceiling)
    expect(reads[0]).toEqual({ path: 'largest', bytes: ceiling })
  })

  it('refuses an expectation larger than the metadata ceiling', () => {
    const expectation = JSON.stringify({ format: 1, page_count: 1, page_size_pt: { width: 1, height: 1 }, snapshot_sha256: 'x'.repeat(INSPECTED_PDF_MAX_EXPECTATION_BYTES) })
    expect(expectation.length).toBeGreaterThan(INSPECTED_PDF_MAX_EXPECTATION_BYTES)
    const report = inspectManagedDashboardPdf(
      { pdfPath: 'small.pdf', expectationPath: 'oversized.expect.json' },
      {
        tools: { run: () => ({ ok: false, reason: 'tool_missing' }) },
        files: {
          read: (path: string, maxBytes: number) => (path === 'small.pdf' ? new TextEncoder().encode('%PDF-1.3\n') : new TextEncoder().encode(expectation)).subarray(0, maxBytes + 1),
          writeText: () => {
            // The bounds cases never write evidence.
          },
        },
        versions: {},
      },
    )
    expect(report.outcome).toBe(PdfInspectionOutcomes.Refusal)
    expect(report.reason).toBe('expectation_too_large')
  })

  it('accepts an expectation of exactly the metadata ceiling', () => {
    const base = JSON.stringify({ format: 1, page_count: 1, page_size_pt: { width: 1, height: 1 }, snapshot_sha256: '' })
    // Pad to exactly the ceiling with a filler field; the doc stays valid JSON.
    const padding = INSPECTED_PDF_MAX_EXPECTATION_BYTES - base.length - ',"pad":""'.length
    const expectation = `${base.slice(0, -1)},"pad":"${'x'.repeat(padding)}"}`
    expect(expectation.length).toBe(INSPECTED_PDF_MAX_EXPECTATION_BYTES)
    const report = inspectManagedDashboardPdf(
      { pdfPath: 'small.pdf', expectationPath: 'at-ceiling.expect.json' },
      {
        tools: { run: () => ({ ok: false, reason: 'tool_missing' }) },
        files: {
          read: (path: string, maxBytes: number) => (path === 'small.pdf' ? new TextEncoder().encode('%PDF-1.3\n') : new TextEncoder().encode(expectation)).subarray(0, maxBytes + 1),
          writeText: () => {
            // The bounds cases never write evidence.
          },
        },
        versions: {},
      },
    )
    // Not refused for its size: the run reaches the typed-unavailable verdict.
    expect(report.reason).not.toBe('expectation_too_large')
    expect(report.outcome).toBe(PdfInspectionOutcomes.Unavailable)
  })

  it('refuses an oversized PDF and an oversized expectation through the committed CLI', () => {
    const oversized = writeFile(sizedPdf(INSPECTED_PDF_MAX_BYTES + 1), '.pdf')
    const expectFile = writeFile(JSON.stringify(expectationFor()), '.expect.json')
    const viaPdf = cliEvidence(['--pdf', oversized, '--expect', expectFile])
    expect(viaPdf.code, `${viaPdf.stdout}${viaPdf.stderr}`).toBe(1)
    expect(viaPdf.evidence).toMatchObject({ outcome: 'refusal', reason: 'pdf_too_large' })

    const small = writeFile('%PDF-1.3\n', '.pdf')
    const oversizedExpect = writeFile(`{"format":1,"page_count":1,"page_size_pt":{"width":1,"height":1},"snapshot_sha256":"${'x'.repeat(INSPECTED_PDF_MAX_EXPECTATION_BYTES)}"}`, '.expect.json')
    const viaExpect = cliEvidence(['--pdf', small, '--expect', oversizedExpect])
    expect(viaExpect.code, `${viaExpect.stdout}${viaExpect.stderr}`).toBe(1)
    expect(viaExpect.evidence).toMatchObject({ outcome: 'refusal', reason: 'expectation_too_large' })
  })
})

// ---------------------------------------------------------------------------
// Sanitizer: label digests only
// ---------------------------------------------------------------------------

describe('pdfExpectation', { timeout: SUITE_TIMEOUT_MS }, () => {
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

/**
 * The `PATH` lookup the CLI supplies, reproduced here so the test gate reuses
 * the production resolver instead of inferring the toolchain from one executable.
 *
 * Intentionally mirrors `resolveOnPath` in
 * `frontend/scripts/inspect-managed-dashboard-pdf.mjs`; keep the two in sync
 * (task 255 review) so the gate and the CLI cannot disagree about `PATHEXT`.
 */
function resolveOnPath(command: string, searchPath: string): string | null {
  const suffixes = process.platform === 'win32'
    ? ['', ...(process.env.PATHEXT ?? '.EXE;.CMD;.BAT;.COM').split(';').filter((entry) => entry !== '').map((entry) => entry.toLowerCase())]
    : ['']
  for (const directory of searchPath.split(delimiter)) {
    if (directory === '') continue
    for (const suffix of suffixes) {
      const candidate = join(directory, `${command}${suffix}`)
      if (existsSync(candidate)) return candidate
    }
  }
  return null
}

/**
 * Whether a real Poppler toolchain — every required executable, from one
 * coherent directory — is installed.
 *
 * The gate asks the same {@link resolvePdfTools} the CLI uses, then demotes an
 * override candidate that does not exist exactly as the entry point does, so a
 * MIXED `PATH` (Git's Xpdf `pdftotext` beside a real Poppler) is never reported
 * as a complete toolchain. That is the condition the REAL POPPLER cases must be
 * skipped on, not the one they must fail on (task 255).
 */
function completeToolchainInstalled(): boolean {
  const statuses = resolvePdfTools({ env: process.env, platform: process.platform, resolveOnPath })
  return PDF_INSPECTION_TOOLS.every((tool) => {
    const status = statuses[tool]
    return status.ok && existsSync(status.command)
  })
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

describe('typed unavailable', { timeout: SUITE_TIMEOUT_MS }, () => {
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

describe('tool resolution and CLI surface', { timeout: SUITE_TIMEOUT_MS }, () => {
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

describe('independent oracle', { timeout: SUITE_TIMEOUT_MS }, () => {
  const read = (relative: string): string =>
    readFileSync(join(process.cwd(), 'src/features/dashboards/inspection/pdf', relative), 'utf8')

  function importSpecifiers(source: string): string[] {
    return [...source.matchAll(/^\s*(?:import|export)[\s\S]*?from\s+['"]([^'"]+)['"]/gm)].map((match) => match[1])
  }

  it('imports only its own files and the one node builtin it needs', () => {
    // `inspectionInputs.ts` is the inspection surface's own alias vocabulary
    // (task 091): it has no production import either. `pdfInlineInfo.ts` is
    // deliberately absent: task 085 retired it when `pdfinfo -custom` became the
    // supported route to the snapshot.
    const allowed = new Set(['node:crypto', './pdfInspectionEvidence.ts', './pdfPopplerOutput.ts', './pdfExpectation.ts', '../inspectionInputs.ts'])
    for (const file of ['pdfInspectionEvidence.ts', 'pdfPopplerOutput.ts', 'pdfToolchain.ts', 'inspectManagedDashboardPdf.ts', '../inspectionInputs.ts']) {
      for (const specifier of importSpecifiers(read(file))) expect(allowed.has(specifier)).toBe(true)
    }
  })

  it('never imports the export writer or planner from the checker', () => {
    // `pdfExpectation.ts` is the fixture-side projection and MAY read the plan;
    // every other inspection module must be free of the export path.
    for (const file of ['inspectManagedDashboardPdf.ts', 'pdfPopplerOutput.ts', 'pdfInspectionEvidence.ts', 'pdfToolchain.ts']) {
      expect(importSpecifiers(read(file)).some((specifier) => /managedDashboard/.test(specifier))).toBe(false)
    }
    // The expectation projection is the only bridge, and it imports the plan only.
    const expectation = [...new Set(importSpecifiers(read('pdfExpectation.ts')))]
    expect(expectation.filter((specifier) => /managedDashboard/.test(specifier))).toEqual(['../../model/managedDashboardPdfPlan'])
  })

  it('has no handwritten PDF object-graph reader left in the tree', () => {
    // `pdfinfo -custom` prints the dotted key, so the object/stream parser that
    // used to stand in for it is retired rather than left as dead code.
    expect(existsSync(join(process.cwd(), 'src/features/dashboards/inspection/pdf/pdfInlineInfo.ts'))).toBe(false)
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

describe('inspectManagedDashboardPdf evidence destinations', { timeout: SUITE_TIMEOUT_MS }, () => {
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
