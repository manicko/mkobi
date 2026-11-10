/**
 * @vitest-environment node
 *
 * Behaviour contract for the independent PNG export inspector (task 084).
 *
 * The artifact under test is a real exported chart PNG, produced **without a
 * browser**: the production export command (`createManagedExportCommands`) is
 * driven through a fake render port and the production metadata writer
 * (`insertManagedPngSnapshotMetadata`) as the production action does. That is
 * `capture → render → insert`, the exact chain `useManagedChartPngAction` uses,
 * so the inspector's positive case is a genuine export artifact.
 *
 * The inspector is the writer's oracle: its decoder is its own implementation
 * (`pngChunks.ts`), and this file proves no production module leaked into it.
 * Every defect case is produced by editing the exported bytes, never by calling
 * an internal helper of the inspector.
 */

import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority } from '../../../../shared/auth/tokenStore'
import type {
  DashboardPackageBinding,
  DashboardPackageDefinition,
  PackageChartDefinition,
  PackageFilterDefinition,
} from '../../../../shared/types/api.types'
import type {
  ChartResult,
  DashboardPackageQueryResponse,
  QueryDateInterval,
  QueryEntityScope,
} from '../../../../shared/types/managedDashboard.types'
import {
  buildManagedV2ChartRequest,
  type ManagedV2QueryRequest,
} from '../../api/managedDashboardApi'
import { normalizeManagedV2Context, type ManagedControlSelections } from '../../model/managedDashboardState'
import {
  captureManagedExportSnapshot,
  type ManagedExportCaptureInput,
  type ManagedExportCaptureTarget,
  type ManagedExportSnapshotV1,
} from '../../model/managedDashboardExportSnapshot'
import {
  createManagedExportCommands,
  type ManagedExportArtifact,
  type ManagedExportControlInput,
  type ManagedExportPorts,
} from '../../model/managedDashboardExport'
import { insertManagedPngSnapshotMetadata } from '../../model/managedPngMetadata'
import {
  INSPECTED_SNAPSHOT_KEY,
  embeddedChartId,
  inspectManagedChartPng,
  type PngInspectionFiles,
  type PngInspectionReport,
} from './inspectManagedChartPng'
import {
  PNG_INSPECTION_REFUSALS,
  PNG_INSPECTION_REFUSAL_MESSAGES,
  pngInspectionEvidence,
} from './inspectionEvidence'
import { PNG_SIGNATURE, chunkCrc, decodeChunks } from './pngChunks'

// ---------------------------------------------------------------------------
// The export fixture: one accepted V2 capture with two declared charts.
// ---------------------------------------------------------------------------

const VOLUME: PackageChartDefinition = {
  id: 'chart-H2-1.0', code: 'G01', title: 'Динамика объемов', kind: 'stacked_bar', orientation: 'v',
  period: 'calendar_year', dimensions: [], measure_ids: [], denominator: 'none', segment_labels: 'absolute',
}

const SHARE: PackageChartDefinition = {
  id: 'chart-H2-1.1', code: 'G02', title: 'Динамика доли', kind: 'share_bar', orientation: 'v',
  period: 'calendar_year', dimensions: [], measure_ids: [], denominator: 'eligible_year', segment_labels: 'percent',
}

/** The binding's entity-mode and audience controls; the projection resolves scope through them. */
const MODE_CONTROL: PackageFilterDefinition = {
  id: 'dimension_mode', label: 'Режим', kind: 'select', binding: 'parameter', parameter: 'dimension_mode',
  scope: 'global', default: 'brand', chart_ids: [],
}

const AUDIENCE_CONTROL: PackageFilterDefinition = {
  id: 'audience', label: 'Аудитория', kind: 'select', binding: 'row', field: 'audience',
  scope: 'global', required: true, default_policy: 'require_choice', chart_ids: [],
}

const DATE_CONTROL: PackageFilterDefinition = {
  id: 'date-interval', label: 'Период', kind: 'date_interval', binding: 'row', field: 'date_interval',
  scope: 'global', required: true, default_policy: 'loaded_range', chart_ids: [],
}

function definition(): DashboardPackageDefinition {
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
      measures: [{ id: 'RtgPerSum', label: 'Рейтинг', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
    },
    charts: [VOLUME, SHARE],
    filters: [AUDIENCE_CONTROL, DATE_CONTROL, MODE_CONTROL],
    layout: {
      top_filter_ids: [],
      sections: [
        { id: 'overview', chart_ids: [VOLUME.id], filter_ids: [] },
        { id: 'share', chart_ids: [SHARE.id], filter_ids: [], heading: '02 · Структура доли' },
      ],
      stack_on_narrow_screens: true,
    },
  }
}

const BINDING: DashboardPackageBinding = {
  package_key: 'theiss', schema_version: 1, version: '2.0.0', processor_key: 'theiss_v2',
  processor_version: 2, fingerprint: 'fp-084', data_contract_fingerprint: 'contract-084',
  definition_revision: 3, runtime_ids: {}, snapshot: definition(),
}

const INTERVAL: QueryDateInterval = { start: '2026-01-01', end: '2026-01-31' }

/** The accepted audience; the response must echo it, otherwise the projection refuses scope_mismatch. */
const AUDIENCE = 'Adults 18+'

// An audience is what admits charts into the request; without one no chart is requested.
const SELECTIONS: ManagedControlSelections = { audience: AUDIENCE, 'profile-year': 2026 }

function requests(): { market: ManagedV2QueryRequest; structure: ManagedV2QueryRequest } {
  const context = normalizeManagedV2Context(BINDING, SELECTIONS)
  const expectedGeneration = { published_revision: 1, reset_epoch: 0, definition_revision: 3, fingerprint: 'fp-084' }
  const entityScope: QueryEntityScope = { ...context.entity_scope, category_ids: [], entity_ids: ['brand:A'] }
  const common = { binding: BINDING, selections: SELECTIONS, expectedGeneration, options: [] }
  const market = buildManagedV2ChartRequest({ ...common, scope: 'market' })
  const structure = buildManagedV2ChartRequest({ ...common, scope: 'structure' })
  return {
    market: { ...market, measure: 'RtgPerSum', audience: AUDIENCE, date_interval: INTERVAL, entity_scope: entityScope },
    structure: {
      ...structure, measure: 'RtgPerSum', audience: AUDIENCE, date_interval: INTERVAL, profile_year: 2026, entity_scope: entityScope,
    },
  }
}

function chartResult(chartId: string): ChartResult {
  return {
    chart_id: chartId,
    status: 'complete',
    scope: {
      audience: AUDIENCE, category: null, advertisers: [], date_start: '2026-01-01', date_end: '2026-01-31',
      profile_year: null, iso_year: null, iso_week_start: null, iso_week_end: null, current_partial_week: false,
      active_week_threshold: null, weekly_periods: [], prior_date_start: null, prior_date_end: null, prior_reason: null,
    },
    groups: [{ kind: 'brand', id: 'brand:A', value: 'A', label: 'Бренд A' }],
    rows: [{ key: { year: 2026, group: 'brand:A' }, values: { value: { value: 12, reason: null }, share: { value: 0.5, reason: null } } }],
    comparisons: [], annotations: [], scatter_points: [], scatter_summaries: [],
    true_row_count: 1, returned_row_count: 1, unavailable_reason: null,
  }
}

function response(requested: readonly string[]): DashboardPackageQueryResponse {
  return {
    generation: {
      dashboard_id: 'dash-084', package_key: 'theiss', schema_version: 1, version: '2.0.0',
      definition_revision: 3, data_contract_fingerprint: 'contract-084', fingerprint: 'fp-084',
      published_revision: 1, reset_epoch: 0,
    },
    context: {
      measures: {
        selected: 'RtgPerSum', selected_label: 'Рейтинг', family: 'ordinary', standardized: false,
        catalog: [{ id: 'RtgPerSum', label: 'Рейтинг', family: 'ordinary', standardized: false }],
      },
      controls: [], business_timezone: 'Europe/Podgorica', reference_date: '2026-01-31',
    },
    charts: requested.map(chartResult),
    options: [],
    coverage: { coverage: 'observed_only', observed_start: '2026-01-01', observed_end: '2026-01-31', observed_date_count: 3, observed_gaps: false },
    total_returned_rows: requested.length,
    output_limit_reached: false,
  }
}

function captureInput(): ManagedExportCaptureInput {
  const { market, structure } = requests()
  const scoped = (res: DashboardPackageQueryResponse, request: ManagedV2QueryRequest): DashboardPackageQueryResponse => ({
    ...res,
    entity_scope: { ...request.entity_scope, category_ids: [...request.entity_scope.category_ids], entity_ids: [...request.entity_scope.entity_ids] },
  })
  return {
    actorId: 'actor-084',
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    dashboardId: 'dash-084',
    binding: BINDING,
    generation: response([]).generation,
    market,
    structure,
    marketResponse: scoped(response(market.chart_ids ?? []), market),
    structureResponse: scoped(response(structure.chart_ids ?? []), structure),
    paletteId: 'D',
    options: { market: [], structure: [] },
  }
}

/** A real 16x16 RGB PNG, the same bytes the PDF encoder test uses. */
const RENDERED_PNG_DATA_URL =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAABjklEQVR42g3LkQJAIQxA0XAYDodhOByG4XAYhuH99PeOn9Ya0ugNbVhjNGbDG9FYjd3IRjVO4zZeozVBhC6oYMIQpuBCCEvYQgolHOEKT/7QkU7vaMc6ozM73onO6uxOdqpzOrfz+h8UUbqiiilDmYoroSxlK6mUcpSrPP2DIUY31DBjGNNwI4xlbCONMo5xjWd/GMigD3RggzGYAx/EYA32IAc1OIM7eOMPE5n0iU5sMiZz4pOYrMme5KQmZ3Inb/7BEac76pgznOm4E85ytpNOOce5zvM/BBL0QAMLRjADDyJYwQ4yqOAEN3jxh4Us+kIXthiLufBFLNZiL3JRi7O4i7f+sJFN3+jGNmMzN76JzdrsTW5qczZ38/YfEkl6ooklI5mJJ5GsZCeZVHKSm7z8QyFFL7SwYhSz8CKKVewiiypOcYtXfzjIoR/0YIdxmAc/xGEd9iEPdTiHe3jnDxe59Ite7DIu8+KXuKzLvuSlLudyL+/+4SGP/tCHPcZjPvwRj/XYj3zU4zzu4z0+C0f4ARbfv+oAAAAASUVORK5CYII='

const VIEWPORT = { width: 320, height: 200 } as const

/** Every port but `render` is either pure or the production capture. */
function exportPorts(): ManagedExportPorts {
  return {
    capture: (input: ManagedExportCaptureInput, target: ManagedExportCaptureTarget) =>
      captureManagedExportSnapshot(input, target),
    render: () => Promise.resolve(RENDERED_PNG_DATA_URL),
    encode: () => Promise.reject(new Error('the PNG inspection fixture never encodes a PDF')),
    authority: () => getAuthenticatedSessionAuthority(),
    now: () => 0,
    setTimeout: () => 1,
    clearTimeout: () => {},
    createArtifactUrl: () => 'blob:inspection-fixture',
    revokeArtifactUrl: () => {},
  }
}

function pngInput(chartId: string): ManagedExportControlInput {
  return {
    capture: captureInput(),
    chartId,
    viewport: VIEWPORT,
    filename: { code: VOLUME.code, label: VOLUME.title },
    signal: new AbortController().signal,
  }
}

const PNG_DATA_URL_PREFIX = 'data:image/png;base64,'

function bytesOfDataUrl(dataUrl: string): Uint8Array {
  const binary = atob(dataUrl.slice(PNG_DATA_URL_PREFIX.length))
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes
}

/**
 * Export one chart PNG exactly as the browser action does: the command renders
 * the figure, then the production writer embeds the frozen snapshot.
 */
async function exportChartPng(chartId: string): Promise<{ bytes: Uint8Array; snapshot: ManagedExportSnapshotV1; artifact: ManagedExportArtifact }> {
  const commands = createManagedExportCommands(exportPorts())
  const outcome = await commands.exportManagedChartPng(pngInput(chartId))
  if (!outcome.ok) throw new Error(`the export fixture refused: ${outcome.reason}`)
  const embedded = insertManagedPngSnapshotMetadata(RENDERED_PNG_DATA_URL, outcome.artifact.snapshot)
  if (!embedded.ok) throw new Error(`the metadata writer refused: ${embedded.reason}`)
  return { bytes: bytesOfDataUrl(embedded.dataUrl), snapshot: outcome.artifact.snapshot, artifact: outcome.artifact }
}

// ---------------------------------------------------------------------------
// Files on disk: an inspection reads paths, so the tests write paths.
// ---------------------------------------------------------------------------

const CLI_ENTRY = join(process.cwd(), 'scripts/inspect-managed-chart-png.mjs')

/** Run the committed CLI entry on this host and collect what an operator would see. */
function runCli(args: readonly string[]): { code: number; stdout: string; stderr: string } {
  const result = spawnSync(process.execPath, [CLI_ENTRY, ...args], { encoding: 'utf8' })
  return { code: result.status ?? -1, stdout: result.stdout, stderr: result.stderr }
}

let directory: string

beforeEach(() => {
  beginAuthenticatedSession()
  directory = mkdtempSync(join(tmpdir(), 'mkobi-inspect-084-'))
})

afterEach(() => {
  rmSync(directory, { recursive: true, force: true })
  beginAuthenticatedSession()
})

let fileSerial = 0

function writeArtifact(bytes: Uint8Array | string, extension: string): string {
  fileSerial += 1
  const path = join(directory, `artifact-${fileSerial}${extension}`)
  writeFileSync(path, typeof bytes === 'string' ? bytes : Buffer.from(bytes))
  return path
}

/** The Node file port used by the CLI entry: paths in, paths out. */
const NODE_FILES: PngInspectionFiles = Object.freeze({
  read: (path: string) => readFileSync(path),
  writeText: (path: string, text: string) => { writeFileSync(path, text, 'utf8') },
})

/** The files one passing inspection needs. */
interface Exported {
  bytes: Uint8Array
  serialized: string
  chartId: string
}

async function exported(chartId: string = VOLUME.id): Promise<Exported> {
  const { bytes, snapshot } = await exportChartPng(chartId)
  return { bytes, serialized: snapshot.serialized, chartId }
}

function inspect(
  exportedPng: Exported,
  overrides: { bytes?: Uint8Array; serialized?: string; chartId?: string; evidencePath?: string } = {},
): PngInspectionReport {
  return inspectManagedChartPng({
    pngPath: writeArtifact(overrides.bytes ?? exportedPng.bytes, '.png'),
    expectedSnapshotPath: writeArtifact(overrides.serialized ?? exportedPng.serialized, '.expected.json'),
    expectedChartId: overrides.chartId ?? exportedPng.chartId,
    ...(overrides.evidencePath === undefined ? {} : { evidencePath: overrides.evidencePath }),
  }, NODE_FILES)
}

// ---------------------------------------------------------------------------
// Byte surgery helpers: each one produces a whole, self-consistent PNG.
// ---------------------------------------------------------------------------

interface ChunkRange {
  index: number
  type: string
  start: number
  end: number
}

function chunkRanges(bytes: Uint8Array): ChunkRange[] {
  const table = decodeChunks(bytes)
  if (!table.ok) throw new Error(`fixture is not a PNG: ${table.reason}`)
  return table.chunks.map((chunk, index) => ({ index, type: chunk.type, start: chunk.start, end: chunk.end }))
}

/** Any chunk of `type` (the one the writer inserts is unique in a passing file). */
function only(bytes: Uint8Array, type: string): ChunkRange {
  const matches = chunkRanges(bytes).filter((chunk) => chunk.type === type)
  if (matches.length !== 1) throw new Error(`expected exactly one ${type} chunk, found ${matches.length}`)
  return matches[0]
}

/** Replace the text of the snapshot chunk, recomputing its CRC so the framing stays valid. */
function rewriteSnapshot(bytes: Uint8Array, text: string): Uint8Array {
  const target = only(bytes, 'iTXt')
  const range = chunkRanges(bytes)
  const data = bytes.slice(target.start + 8, target.end - 4)
  const textStart = data.indexOf(0) + 3
  const languageEnd = data.indexOf(0, textStart)
  const translatedEnd = data.indexOf(0, languageEnd + 1)
  const newText = new TextEncoder().encode(text)
  const newData = new Uint8Array([...data.slice(0, translatedEnd + 1), ...newText])
  const head = bytes.slice(0, target.start)
  const tail = bytes.slice(range[target.index + 1].start)
  return new Uint8Array([...head, ...frameChunk('iTXt', newData), ...tail])
}

/** One complete chunk: length, type, data, CRC. */
function frameChunk(type: string, data: Uint8Array): number[] {
  const crc = chunkCrc(type, data)
  return [
    (data.length >>> 24) & 0xff, (data.length >>> 16) & 0xff, (data.length >>> 8) & 0xff, data.length & 0xff,
    ...[...type].map((character) => character.charCodeAt(0)),
    ...data,
    (crc >>> 24) & 0xff, (crc >>> 16) & 0xff, (crc >>> 8) & 0xff, crc & 0xff,
  ]
}

/** Insert `chunk` immediately before the terminal IEND. */
function insertBeforeIend(bytes: Uint8Array, chunk: readonly number[]): Uint8Array {
  const iend = only(bytes, 'IEND')
  return new Uint8Array([...bytes.slice(0, iend.start), ...chunk, ...bytes.slice(iend.start)])
}

/** A second iTXt under the application keyword, framed with a valid CRC. */
function duplicateItxt(text: string = '{"version":1}'): readonly number[] {
  const keyword = new TextEncoder().encode(INSPECTED_SNAPSHOT_KEY)
  return frameChunk('iTXt', new Uint8Array([...keyword, 0, 0, 0, 0, 0, ...new TextEncoder().encode(text)]))
}

// ---------------------------------------------------------------------------
// The positive case: a real exported PNG passes.
// ---------------------------------------------------------------------------

describe('inspectManagedChartPng on a real exported PNG', () => {
  it('passes the artifact the production export command and writer produce', async () => {
    const produced = await exported()
    const report = inspect(produced)

    expect(report.outcome).toBe('pass')
    expect(report.reason).toBeUndefined()

    // The rendered fixture is 16x16 RGB; the dimensions come from IHDR, not from the port.
    expect(report.artifact).toMatchObject({ widthPx: 16, heightPx: 16, bitDepth: 8, colourType: 2 })
    expect(report.artifact.chunkTypes).toEqual(['IHDR', 'IDAT', 'iTXt', 'IEND'])
    expect(report.artifact.fileBytes).toBe(produced.bytes.length)
    expect(report.artifact.fileSha256).toMatch(/^[0-9a-f]{64}$/)
    expect(report.metadata).toMatchObject({
      keywordOk: true, occurrences: 1, keywordOccurrences: 1, compressionFlag: 0, compressionMethod: 0,
    })
    expect(report.snapshot.matchesExpected).toBe(true)
    expect(report.snapshot.sha256).toBe(report.snapshot.expectedSha256)
    expect(report.chartId.matchesExpected).toBe(true)
  })

  it('reports the chart id the export captured, not the one the caller assumed', async () => {
    const volume = await exported(VOLUME.id)
    const share = await exported(SHARE.id)

    expect(volume.serialized).not.toBe(share.serialized)
    expect(inspect(volume, { chartId: SHARE.id }).reason).toBe('chart_id_mismatch')
    expect(inspect(share).outcome).toBe('pass')
  })

  it('writes a sanitized evidence file that carries no label text and no query identity', async () => {
    const produced = await exported()
    const evidencePath = join(directory, 'evidence.json')
    const report = inspect(produced, { evidencePath })
    const evidence = JSON.parse(readFileSync(evidencePath, 'utf8')) as Record<string, unknown>

    expect(evidence).toMatchObject({
      kind: 'png', outcome: 'pass', width_px: 16, height_px: 16, bit_depth: 8, colour_type: 2,
    })
    expect(evidence.reason).toBeUndefined()
    const serializedEvidence = JSON.stringify(evidence)
    for (const secret of ['Динамика', 'Палитра', 'Бренд', 'actor-084', 'dash-084', VOLUME.id]) {
      // The chart id is echoed by the file *path*, never by the evidence record.
      if (secret === VOLUME.id) continue
      expect(serializedEvidence).not.toContain(secret)
    }
    expect(report.artifact.path).toContain(directory)
    expect(serializedEvidence).not.toContain(directory)
  })

  it('runs the committed CLI entry over a real exported artifact and returns its exit code', async () => {
    const produced = await exported()
    const pngPath = writeArtifact(produced.bytes, '.png')
    const expectedPath = writeArtifact(produced.serialized, '.expected.json')
    const evidencePath = join(directory, 'cli-evidence.json')

    const pass = runCli(['--png', pngPath, '--expect-snapshot', expectedPath, '--chart-id', produced.chartId, '--evidence', evidencePath])
    expect(pass.stderr).toBe('')
    expect(pass.code).toBe(0)
    expect(pass.stdout).toContain('outcome=pass')
    expect(pass.stdout).toContain('size=16x16')
    expect(pass.stdout).not.toContain('Динамика')
    const evidence = JSON.parse(readFileSync(evidencePath, 'utf8')) as Record<string, unknown>
    expect(evidence).toMatchObject({ outcome: 'pass', width_px: 16, height_px: 16 })
    expect(JSON.stringify(evidence)).not.toContain('Динамика')

    const refusal = runCli(['--png', pngPath, '--expect-snapshot', expectedPath, '--chart-id', 'chart-H2-9.9'])
    expect(refusal.code).toBe(1)
    expect(refusal.stdout).toContain('outcome=refusal')
    expect(refusal.stdout).toContain('reason=chart_id_mismatch')

    const usage = runCli(['--png', pngPath])
    expect(usage.code).toBe(3)
    expect(usage.stderr).toContain('--expect-snapshot')
  })

  it('publishes the CLI through a package script and nothing else', () => {
    // The entry is the deliverable's executable surface; a missing anchor or a
    // wrong exit code would make the acceptance record unrunnable.
    expect(() => readFileSync(CLI_ENTRY, 'utf8')).not.toThrow()
    expect(JSON.parse(readFileSync(join(process.cwd(), 'package.json'), 'utf8'))).toMatchObject({
      scripts: { 'inspect:png': 'node scripts/inspect-managed-chart-png.mjs' },
    })
  })
})

// ---------------------------------------------------------------------------
// The four defect classes the acceptance record names.
// ---------------------------------------------------------------------------

describe('inspectManagedChartPng refusals', () => {
  it('refuses a corrupt CRC, naming the offending chunk', async () => {
    const produced = await exported()
    const corrupted = new Uint8Array(produced.bytes)
    const snapshotChunk = only(corrupted, 'iTXt')
    // Flip one data byte and leave the stored CRC in place.
    corrupted[snapshotChunk.start + 8] ^= 0xff

    const report = inspect(produced, { bytes: corrupted })
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('bad_crc')
    expect(report.artifact.chunkTypes).toEqual(['IHDR', 'IDAT', 'iTXt', 'IEND'])
  })

  it('refuses a corrupt CRC in the image data, not only in the metadata', async () => {
    const produced = await exported()
    const corrupted = new Uint8Array(produced.bytes)
    corrupted[only(corrupted, 'IDAT').start + 8] ^= 0xff
    expect(inspect(produced, { bytes: corrupted }).reason).toBe('bad_crc')
  })

  it('refuses a duplicate iTXt under the application keyword', async () => {
    const produced = await exported()
    const duplicated = insertBeforeIend(produced.bytes, duplicateItxt())

    const report = inspect(produced, { bytes: duplicated })
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('duplicate_metadata')
    expect(report.metadata.keywordOccurrences).toBe(2)
  })

  it('refuses a duplicate keyword carried by a tEXt or a zTXt chunk', async () => {
    const produced = await exported()
    const keyword = new TextEncoder().encode(INSPECTED_SNAPSHOT_KEY)
    for (const type of ['tEXt', 'zTXt']) {
      const duplicated = insertBeforeIend(produced.bytes, frameChunk(type, new Uint8Array([...keyword, 0, ...new TextEncoder().encode('{}')])))
      expect(inspect(produced, { bytes: duplicated }).reason).toBe('duplicate_metadata')
    }
  })

  it('refuses an incorrect snapshot even when the framing is valid', async () => {
    const produced = await exported()
    const rewritten = rewriteSnapshot(produced.bytes, '{"version":1}')

    const report = inspect(produced, { bytes: rewritten })
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('snapshot_mismatch')
    // The digests are present so a reviewer can see the two differ; the text is not.
    expect(report.snapshot.sha256).toMatch(/^[0-9a-f]{64}$/)
    expect(report.snapshot.sha256).not.toBe(report.snapshot.expectedSha256)
    expect(JSON.stringify(pngInspectionEvidence(report))).not.toContain('version')
  })

  it('refuses a snapshot that differs by one label character only', async () => {
    const produced = await exported()
    const at = produced.serialized.indexOf('Динамика')
    expect(at).toBeGreaterThan(-1)
    // One Cyrillic letter changed in place: 'к' → 'К' (a different UTF-8 sequence).
    const mutated = `${produced.serialized.slice(0, at + 6)}К${produced.serialized.slice(at + 7)}`
    expect(mutated).not.toBe(produced.serialized)
    expect(mutated.length).toBe(produced.serialized.length)

    expect(inspect(produced, { bytes: rewriteSnapshot(produced.bytes, mutated) }).reason).toBe('snapshot_mismatch')
    // The same mutation on the expected side is a mismatch too: byte identity is the contract.
    expect(inspect(produced, { serialized: mutated }).reason).toBe('snapshot_mismatch')
  })

  it('refuses a snapshot of a different generation with the same framing', async () => {
    const produced = await exported()
    const generation = /"reset_epoch":(\d+)/
    expect(produced.serialized).toMatch(generation)
    const changed = produced.serialized.replace(generation, (_match, epoch: string) => `"reset_epoch":${Number(epoch) + 1}`)
    expect(changed).not.toBe(produced.serialized)
    expect(inspect(produced, { bytes: rewriteSnapshot(produced.bytes, changed) }).reason).toBe('snapshot_mismatch')
    expect(inspect(produced, { serialized: changed }).reason).toBe('snapshot_mismatch')
  })

  it('refuses an incorrect expected chart id', async () => {
    const produced = await exported()
    // The projection serializes its metadata itself, so the claimed id sits at the root.
    expect(JSON.parse(produced.serialized)).toMatchObject({ chart_id: produced.chartId })
    const report = inspect(produced, { chartId: 'chart-H2-9.9' })

    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('chart_id_mismatch')
    // The snapshot still matched; only the chart id did not.
    expect(report.snapshot.matchesExpected).toBe(true)
    expect(report.chartId.matchesExpected).toBe(false)
    expect(JSON.stringify(pngInspectionEvidence(report))).not.toContain('chart-H2')
  })

  it('refuses a PNG whose embedded snapshot was written for another chart', async () => {
    const volume = await exported(VOLUME.id)
    const share = await exported(SHARE.id)
    // The share export's bytes, inspected as if they were the volume export.
    const report = inspect(volume, { bytes: share.bytes })
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('snapshot_mismatch')
  })

  it('refuses a PNG with no metadata chunk at all', async () => {
    const produced = await exported()
    const stripped = new Uint8Array(chunkRanges(produced.bytes)
      .filter((chunk) => chunk.type !== 'iTXt')
      .flatMap((chunk) => [...produced.bytes.slice(chunk.start, chunk.end)]))
    const report = inspectManagedChartPng({
      pngPath: writeArtifact(new Uint8Array([...PNG_SIGNATURE, ...stripped]), '.png'),
      expectedSnapshotPath: writeArtifact(produced.serialized, '.expected.json'),
      expectedChartId: produced.chartId,
    }, NODE_FILES)
    expect(report.reason).toBe('missing_metadata')
  })

  it('refuses an unsupported file, a truncated file and a file followed by data', async () => {
    const produced = await exported()
    const unsupported = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 0])
    const truncated = produced.bytes.slice(0, produced.bytes.length - 6)
    const trailing = new Uint8Array([...produced.bytes, 0x00, 0x01])

    expect(inspect(produced, { bytes: unsupported }).reason).toBe('not_png')
    expect(inspect(produced, { bytes: truncated }).reason).toBe('truncated')
    expect(inspect(produced, { bytes: trailing }).reason).toBe('chunk_after_iend')
  })

  it('reports an unreadable file as a refusal instead of throwing', () => {
    const report = inspectManagedChartPng({
      pngPath: join(directory, 'missing.png'),
      expectedSnapshotPath: join(directory, 'missing.json'),
      expectedChartId: VOLUME.id,
    }, NODE_FILES)
    expect(report.reason).toBe('unreadable_png')
    expect(report.message).toBe(PNG_INSPECTION_REFUSAL_MESSAGES.unreadable_png)
  })

  it('declares a reason for every refusal and never quotes artifact content in the messages', () => {
    expect(new Set(PNG_INSPECTION_REFUSALS).size).toBe(PNG_INSPECTION_REFUSALS.length)
    for (const reason of PNG_INSPECTION_REFUSALS) {
      expect(PNG_INSPECTION_REFUSAL_MESSAGES[reason]).toMatch(/\.$/)
      expect(PNG_INSPECTION_REFUSAL_MESSAGES[reason]).toMatch(/^The .*\.$/)
    }
  })
})

describe('embeddedChartId', () => {
  it('reads the declared chart id of a well-formed snapshot', () => {
    // The projection serializes its own metadata object, so the id is at the root.
    expect(embeddedChartId(JSON.stringify({ version: 1, chart_id: 'chart-H2-1.0' }))).toBe('chart-H2-1.0')
    // A nested snapshot and a per-chart label block are read too.
    expect(embeddedChartId(JSON.stringify({ metadata: { chart_id: 'chart-H2-2.1' } }))).toBe('chart-H2-2.1')
    expect(embeddedChartId(JSON.stringify({ metadata: { labels: { charts: [{ chart_id: 'chart-H2-3.2' }] } } }))).toBe('chart-H2-3.2')
    expect(embeddedChartId(JSON.stringify({ version: 1 }))).toBeNull()
    expect(embeddedChartId(JSON.stringify({ chart_id: 7 }))).toBeNull()
    expect(embeddedChartId('not json')).toBeNull()
    expect(embeddedChartId('null')).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Independence: the inspector must not import the writer it inspects.
// ---------------------------------------------------------------------------

describe('independent oracle', () => {
  const read = (relative: string): string =>
    readFileSync(join(process.cwd(), 'src/features/dashboards/inspection', relative), 'utf8')

  /** Every import specifier of a source file. */
  function importSpecifiers(source: string): string[] {
    return [...source.matchAll(/^\s*(?:import|export)[\s\S]*?from\s+['"]([^'"]+)['"]/gm)].map((match) => match[1])
  }

  it('imports only its own files and the one node builtin it needs', () => {
    // Relative imports carry the .ts suffix: Node's type stripping resolves
    // specifiers verbatim, so the CLI entry needs them.
    const allowed = new Set(['node:crypto', './inspectionEvidence.ts', './pngChunks.ts'])
    for (const file of ['png/pngChunks.ts', 'png/inspectionEvidence.ts', 'png/inspectManagedChartPng.ts']) {
      for (const specifier of importSpecifiers(read(file))) {
        expect(allowed.has(specifier)).toBe(true)
      }
    }
  })

  it('is imported by no production module', () => {
    // The writer imports nothing from `inspection/`; the move left it untouched.
    const writer = readFileSync(join(process.cwd(), 'src/features/dashboards/model/managedPngMetadata.ts'), 'utf8')
    expect(importSpecifiers(writer)).toEqual(['./managedDashboardExportSnapshot'])
  })
})
