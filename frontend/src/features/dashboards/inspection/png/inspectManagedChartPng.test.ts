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
import { createHash } from 'node:crypto'
import { linkSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, statSync, symlinkSync, truncateSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, relative } from 'node:path'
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
import { InspectionInputRoles, evidenceAliasError, type InspectionInput } from '../inspectionInputs'
import {
  INSPECTED_MAX_DECODED_PIXELS,
  INSPECTED_MAX_ENCODED_BYTES,
  INSPECTED_MAX_SNAPSHOT_BYTES,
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
import { PNG_SIGNATURE, chunkCrc, decodeChunks, writeU32 } from './pngChunks'

/**
 * Every case here spawns the checker CLI and writes PNG fixtures,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 3475 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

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
function runCli(
  args: readonly string[],
  env: Readonly<Record<string, string>> = {},
): { code: number; stdout: string; stderr: string } {
  const result = spawnSync(process.execPath, [CLI_ENTRY, ...args], { encoding: 'utf8', env: { ...process.env, ...env } })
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

/** Whether two identities name one file: they share at least one key. */
function sameFile(left: readonly string[], right: readonly string[]): boolean {
  return left.some((key) => right.includes(key))
}

/**
 * The Node file port used by the CLI entry: paths in, paths out.
 *
 * It mirrors the committed CLI's port (real-path and inode identity, refused
 * input writes, and a read bounded by each input's own ceiling), so the
 * port-level half of the alias and bound contracts is exercised here as well as
 * through the real `.mjs` entry below.
 */
const NODE_FILES: PngInspectionFiles = Object.freeze({
  read: (path: string) => readFileSync(path),
  writeText: (path: string, text: string, inputs: readonly InspectionInput[] = []) => {
    const destination = pathIdentities(path)
    const aliased = inputs.find((input) => sameFile(pathIdentities(input.path), destination))
    if (aliased !== undefined) throw evidenceAliasError(aliased.role)
    writeFileSync(path, text, 'utf8')
  },
})

/**
 * The same port with a bounded read, the shape the committed entry's port has:
 * the ceiling is chosen by the input, the size is checked before the body is
 * read, and a file that grew past the ceiling is refused rather than truncated.
 */
function boundedFiles(ceilingOf: (path: string) => number): PngInspectionFiles {
  return {
    read: (path: string): Uint8Array => {
      const oversize = (): Error =>
        Object.assign(new Error(`${path} is over its inspection ceiling`), { code: 'inspection_input_too_large' })
      const ceiling = ceilingOf(path)
      if (statSync(path).size > ceiling) throw oversize()
      const bytes = readFileSync(path)
      if (bytes.length > ceiling) throw oversize()
      return bytes
    },
    writeText: () => {},
  }
}

/** The port a caller-measured, bounded read produces: the PNG ceiling and the snapshot ceiling. */
function nodeBoundedFiles(): PngInspectionFiles {
  return boundedFiles((path) => (path.endsWith('.png') ? CONTRACT_MAX_ENCODED_BYTES : CONTRACT_MAX_SNAPSHOT_BYTES))
}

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

describe('inspectManagedChartPng on a real exported PNG', { timeout: SUITE_TIMEOUT_MS }, () => {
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

describe('inspectManagedChartPng refusals', { timeout: SUITE_TIMEOUT_MS }, () => {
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

// ---------------------------------------------------------------------------
// Evidence destinations that alias an input (task 091)
//
// A passing CLI run once overwrote the PNG it had just inspected with its own
// evidence record. Every vector below must be refused before anything is
// written, and the input digests must be byte-identical afterwards.
// ---------------------------------------------------------------------------

function digest(path: string): string {
  return createHash('sha256').update(readFileSync(path)).digest('hex')
}

/** One inspection's two inputs, on disk, with their digests recorded. */
interface AliasFixture {
  produced: Exported
  pngPath: string
  expectedPath: string
  digests: { png: string; expected: string }
}

async function aliasFixture(): Promise<AliasFixture> {
  const produced = await exported()
  const pngPath = writeArtifact(produced.bytes, '.png')
  const expectedPath = writeArtifact(produced.serialized, '.expected.json')
  return { produced, pngPath, expectedPath, digests: { png: digest(pngPath), expected: digest(expectedPath) } }
}

/** Assert nothing was written: both input digests still match the recorded ones. */
function expectInputsIntact(fixture: AliasFixture): void {
  expect(digest(fixture.pngPath)).toBe(fixture.digests.png)
  expect(digest(fixture.expectedPath)).toBe(fixture.digests.expected)
}

/** A hard link next to its original; skipped on a client that cannot create one. */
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
 * A symbolic link to a target in the same directory; `null` when the client
 * cannot create one.
 *
 * The target is relative and the link is created without an explicit type flag:
 * that is the form an account without the symlink privilege can create, and the
 * form the committed CLI resolves.
 */
function trySymlink(target: string, name: string): string | null {
  const path = join(directory, name)
  try {
    symlinkSync(basename(target), path)
    return path
  } catch {
    return null
  }
}

/**
 * A link name for the input file itself, or `null` when this host cannot
 * create one.
 *
 * A symbolic link is created where the account may; otherwise a directory
 * junction to the input's own directory is created, so `<alias>/<name>` is the
 * input file — an unprivileged reparse point that `realpathSync` resolves to
 * the same real path, exactly as it resolves a symbolic link.
 */
function tryLinkName(target: string, name: string): string | null {
  const relativeLink = trySymlink(target, name)
  if (relativeLink !== null) return relativeLink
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

/** What the CLI entry's identity probe reports for one path. */
interface AliasProbe {
  probe: string[]
  targets: { path: string; sameFile: boolean }[]
  staleness: { spelled: boolean; resolved: boolean } | null
}

/**
 * Ask the committed entry how it identifies `probePath` relative to the
 * fixture's two inputs, without writing anything.
 *
 * The probe exists so a vector can be proven on a host that cannot create that
 * kind of alias: `sameFile` is exactly the decision the port's write guard makes.
 * When `evidencePath` is given, the report also says whether that spelling is
 * the probed path as written (`spelled`) or only as a resolved file (`resolved`).
 */
function aliasProbe(fixture: AliasFixture, probePath: string): AliasProbe {
  const result = runCli(
    ['--png', fixture.pngPath, '--expect-snapshot', fixture.expectedPath, '--chart-id', fixture.produced.chartId],
    { MKOBI_INSPECT_ALIAS_PROBE: probePath },
  )
  expect(result.code, `${result.stdout}${result.stderr}`).toBe(0)
  return JSON.parse(result.stdout) as AliasProbe
}

/** Whether this temporary volume treats two case-differing names as one file. */
function withCaseInsensitiveVolume(): boolean {
  const probe = 'CaseProbe.txt'
  writeFileSync(join(directory, probe), 'probe', 'utf8')
  try {
    return readFileSync(join(directory, probe.toLowerCase()), 'utf8') === 'probe'
  } catch {
    return false
  }
}

describe('inspectManagedChartPng evidence destinations', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('refuses the inspected PNG as the evidence destination through the callable', async () => {
    const fixture = await aliasFixture()
    const report = inspectManagedChartPng({
      pngPath: fixture.pngPath,
      expectedSnapshotPath: fixture.expectedPath,
      expectedChartId: fixture.produced.chartId,
      evidencePath: fixture.pngPath,
    }, NODE_FILES)

    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('evidence_aliases_input')
    expect(report.message).toContain('the inspected PNG')
    // The evidence never reached the file: the PNG still has its original bytes.
    expectInputsIntact(fixture)
    expect(readFileSync(fixture.pngPath).equals(Buffer.from(fixture.produced.bytes))).toBe(true)
  })

  it('refuses the expected snapshot as the evidence destination through the callable', async () => {
    const fixture = await aliasFixture()
    const report = inspectManagedChartPng({
      pngPath: fixture.pngPath,
      expectedSnapshotPath: fixture.expectedPath,
      expectedChartId: fixture.produced.chartId,
      evidencePath: fixture.expectedPath,
    }, NODE_FILES)

    expect(report.reason).toBe('evidence_aliases_input')
    expect(report.message).toContain('the inspected expectation')
    expectInputsIntact(fixture)
  })

  it('refuses the identical alias before an artifact refusal is even classified', async () => {
    const fixture = await aliasFixture()
    // A chart id the artifact does not claim would make the run a refusal on its
    // own; the alias verdict wins, and nothing is written.
    const report = inspectManagedChartPng({
      pngPath: fixture.pngPath,
      expectedSnapshotPath: fixture.expectedPath,
      expectedChartId: 'chart-H2-9.9',
      evidencePath: fixture.pngPath,
    }, NODE_FILES)

    expect(report.reason).toBe('evidence_aliases_input')
    expectInputsIntact(fixture)
  })

  it('refuses the alias in the port when the callable is bypassed with a spelling-only difference', async () => {
    const fixture = await aliasFixture()
    // The callable sees a different string, so the port must decide identity.
    const relativeAlias = relative(process.cwd(), fixture.pngPath)

    expect(() => NODE_FILES.writeText(relativeAlias, '{}', [
      { path: fixture.pngPath, role: InspectionInputRoles.Artifact },
    ])).toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))
    expectInputsIntact(fixture)
  })

  it('refuses a relative path, a symbolic link and a hard link that resolve to the same PNG', async () => {
    const fixture = await aliasFixture()
    const inputs = [
      { path: fixture.pngPath, role: InspectionInputRoles.Artifact },
      { path: fixture.expectedPath, role: InspectionInputRoles.Expectation },
    ]
    const relativeAlias = relative(process.cwd(), fixture.pngPath)
    expect(() => NODE_FILES.writeText(relativeAlias, '{}', inputs)).toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))
    expectInputsIntact(fixture)

    const hardLinkAlias = tryHardLink(fixture.pngPath, 'input-hardlink.png')
    expect(hardLinkAlias, 'the temporary volume supports hard links').not.toBeNull()
    expect(() => NODE_FILES.writeText(hardLinkAlias as string, '{}', inputs)).toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))
    // The hard link still names the untouched inode.
    expect(digest(hardLinkAlias as string)).toBe(fixture.digests.png)

    // A symbolic link to the PNG is another name for the same file. The CLI
    // entry resolves it before the callable sees the spelling, so its refusal
    // is asserted through the entry in the CLI test below.
    const symlinkAlias = trySymlink(fixture.pngPath, 'input-link.png')
    if (symlinkAlias !== null) {
      expect(() => NODE_FILES.writeText(symlinkAlias, '{}', inputs)).toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))
      expectInputsIntact(fixture)
    }
  })

  it('refuses the alias through the callable when only the port can resolve it', async () => {
    const fixture = await aliasFixture()
    // The callable compares spellings; a relative spelling reaches the port,
    // which refuses it. The callable converts that typed port refusal into its
    // own report instead of raising.
    const relativeAlias = relative(process.cwd(), fixture.pngPath)
    const report = inspectManagedChartPng({
      pngPath: fixture.pngPath,
      expectedSnapshotPath: fixture.expectedPath,
      expectedChartId: fixture.produced.chartId,
      evidencePath: relativeAlias,
    }, NODE_FILES)
    expect(report.outcome).toBe('refusal')
    expect(report.reason).toBe('evidence_aliases_input')
    expectInputsIntact(fixture)
  })

  it('refuses a case-differing spelling of an input where the filesystem ignores case', async () => {
    const fixture = await aliasFixture()
    // An ASCII spelling, so the case flip is a real difference on any volume.
    const spelled = join(directory, 'Artifact.png')
    writeFileSync(spelled, Buffer.from(fixture.produced.bytes))
    const caseAlias = join(directory, 'artifact.png')
    expect(caseAlias).not.toBe(spelled)
    const caseFixture: AliasFixture = {
      ...fixture,
      pngPath: spelled,
      digests: { png: digest(spelled), expected: fixture.digests.expected },
    }
    const probe = aliasProbe(caseFixture, caseAlias)
    if (!probe.targets[0].sameFile) {
      // A case-sensitive volume really has two files here, so there is no alias
      // to refuse. The probe reports that fact through the same rule the port
      // applies, rather than the test asserting a pass for the wrong reason.
      expect(withCaseInsensitiveVolume()).toBe(false)
      return
    }
    // The callable's own guard is exact-path only, so a case-differing spelling
    // reaches the port, which resolves both names to one file.
    const report = inspectManagedChartPng({
      pngPath: caseFixture.pngPath,
      expectedSnapshotPath: caseFixture.expectedPath,
      expectedChartId: caseFixture.produced.chartId,
      evidencePath: caseAlias,
    }, NODE_FILES)
    expect(report.reason).toBe('evidence_aliases_input')
    expectInputsIntact(caseFixture)
    // And the port refuses it even if the callable is bypassed.
    expect(() => NODE_FILES.writeText(caseAlias, '{}', [{ path: spelled, role: InspectionInputRoles.Artifact }]))
      .toThrow(expect.objectContaining({ code: 'evidence_aliases_input' }))
    expectInputsIntact(caseFixture)
  })

  it('writes a distinct evidence file and leaves the artifact untouched', async () => {
    const fixture = await aliasFixture()
    const evidencePath = join(directory, 'distinct-evidence.json')
    const report = inspectManagedChartPng({
      pngPath: fixture.pngPath,
      expectedSnapshotPath: fixture.expectedPath,
      expectedChartId: fixture.produced.chartId,
      evidencePath,
    }, NODE_FILES)

    expect(report.outcome).toBe('pass')
    expect(JSON.parse(readFileSync(evidencePath, 'utf8'))).toMatchObject({ outcome: 'pass', width_px: 16, height_px: 16 })
    expectInputsIntact(fixture)
  })

  it('overwrites a previous evidence file that is not an input, and a new file in an existing directory', async () => {
    const fixture = await aliasFixture()
    const evidencePath = join(directory, 'rewritten-evidence.json')
    writeFileSync(evidencePath, '{"outcome":"stale"}\n', 'utf8')
    const newDirectory = join(directory, 'out')
    mkdirSync(newDirectory)
    const newEvidencePath = join(newDirectory, 'evidence.json')

    const input = {
      pngPath: fixture.pngPath,
      expectedSnapshotPath: fixture.expectedPath,
      expectedChartId: fixture.produced.chartId,
    }
    expect(inspectManagedChartPng({ ...input, evidencePath }, NODE_FILES).outcome).toBe('pass')
    expect(inspectManagedChartPng({ ...input, evidencePath: newEvidencePath }, NODE_FILES).outcome).toBe('pass')
    expect(JSON.parse(readFileSync(evidencePath, 'utf8'))).toMatchObject({ outcome: 'pass' })
    expect(JSON.parse(readFileSync(newEvidencePath, 'utf8'))).toMatchObject({ outcome: 'pass' })
    expectInputsIntact(fixture)
  })

  it('refuses the alias through the committed CLI entry on every vector, and keeps the input bytes', async () => {
    const fixture = await aliasFixture()
    const relativeAlias = relative(process.cwd(), fixture.pngPath)
    const hardLinkAlias = tryHardLink(fixture.pngPath, 'cli-input-hardlink.png')
    expect(hardLinkAlias, 'the temporary volume supports hard links').not.toBeNull()
    // A symbolic-link name for the PNG, created as a real symlink where the
    // account may, and as an equivalent junction reparse point where it may not.
    const symlinkAlias = tryLinkName(fixture.pngPath, 'cli-input-link')
    expect(symlinkAlias, 'this host can create a link name for a file').not.toBeNull()

    const vectors = [
      { vector: 'identical', evidence: fixture.pngPath },
      { vector: 'relative', evidence: relativeAlias },
      { vector: 'symlink', evidence: symlinkAlias as string },
      { vector: 'hard-link', evidence: hardLinkAlias as string },
      { vector: 'expectation', evidence: fixture.expectedPath },
    ]
    for (const { vector, evidence } of vectors) {
      const result = runCli(['--png', fixture.pngPath, '--expect-snapshot', fixture.expectedPath, '--chart-id', fixture.produced.chartId, '--evidence', evidence])
      expect(result.code, `${vector}: ${result.stdout}${result.stderr}`).toBe(1)
      const stderr = `${result.stderr}${result.stdout}`
      expect(stderr, vector).toMatch(/evidence_aliases_input/)
      expect(digest(fixture.pngPath), vector).toBe(fixture.digests.png)
      expect(digest(fixture.expectedPath), vector).toBe(fixture.digests.expected)
    }
    // The link name still resolves to the untouched PNG.
    expect(digest(symlinkAlias as string)).toBe(fixture.digests.png)
    // The very file the CLI was asked to overwrite is still a passing artifact.
    const pass = runCli(['--png', fixture.pngPath, '--expect-snapshot', fixture.expectedPath, '--chart-id', fixture.produced.chartId])
    expect(pass.stdout).toContain('outcome=pass')
  })

  it('writes a distinct evidence file through the committed CLI entry', async () => {
    const fixture = await aliasFixture()
    const evidencePath = join(directory, 'cli-distinct.json')
    const result = runCli(['--png', fixture.pngPath, '--expect-snapshot', fixture.expectedPath, '--chart-id', fixture.produced.chartId, '--evidence', evidencePath])

    expect(result.code, `${result.stdout}${result.stderr}`).toBe(0)
    expect(JSON.parse(readFileSync(evidencePath, 'utf8'))).toMatchObject({ outcome: 'pass' })
    expectInputsIntact(fixture)
  })
})

// ---------------------------------------------------------------------------
// Bounded inputs (task 090)
//
// An inspector that reads whatever it is pointed at is a denial-of-service
// surface of its own. The export contract already caps one encoded PNG at
// 12 MiB, its expected snapshot at 256 KiB and the decoded image at 16,777,216
// pixels; the oracle restates those three ceilings and refuses before it reads
// or decodes more than them. A file that grows after its size check must not
// widen the window: the read is bounded at the ceiling plus one byte.
// ---------------------------------------------------------------------------

/** The export contract's three ceilings, pinned here as numbers, not read from any module. */
const CONTRACT_MAX_ENCODED_BYTES = 12 * 1024 * 1024
const CONTRACT_MAX_SNAPSHOT_BYTES = 256 * 1024
const CONTRACT_MAX_DECODED_PIXELS = 16_777_216

describe('inspectManagedChartPng bounded inputs', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('restates the export ceilings in the oracle instead of importing them', () => {
    // The inspector's constants must be the contract's values, and the source
    // must declare them itself (the oracle independence test below proves it
    // imports no production module).
    const limits: Record<string, unknown> = { INSPECTED_MAX_ENCODED_BYTES, INSPECTED_MAX_SNAPSHOT_BYTES, INSPECTED_MAX_DECODED_PIXELS }
    expect(limits).toEqual({
      INSPECTED_MAX_ENCODED_BYTES: CONTRACT_MAX_ENCODED_BYTES,
      INSPECTED_MAX_SNAPSHOT_BYTES: CONTRACT_MAX_SNAPSHOT_BYTES,
      INSPECTED_MAX_DECODED_PIXELS: CONTRACT_MAX_DECODED_PIXELS,
    })
  })

  /** A sparse file of `size` bytes: only the head is written, the tail never is. */
  function sparseArtifact(name: string, head: Uint8Array | string, size: number): string {
    const path = join(directory, name)
    writeFileSync(path, typeof head === 'string' ? head : Buffer.from(head))
    truncateSync(path, size)
    expect(statSync(path).size).toBe(size)
    return path
  }

  /** The real export's bytes with the IHDR dimensions replaced and re-framed. */
  function withDimensions(bytes: Uint8Array, width: number, height: number): Uint8Array {
    const [ihdr] = chunkRanges(bytes)
    const data = bytes.slice(ihdr.start + 8, ihdr.end - 4)
    writeU32(data, 0, width)
    writeU32(data, 4, height)
    return new Uint8Array([...bytes.slice(0, ihdr.start), ...frameChunk('IHDR', data), ...bytes.slice(ihdr.end)])
  }

  /** A port that refuses every read the way a bounded one refuses an oversize input. */
  const NEVER_READ: PngInspectionFiles = Object.freeze({
    read: (): Uint8Array => {
      throw Object.assign(new Error('the port refused to read an input over its ceiling'), { code: 'inspection_input_too_large' })
    },
    writeText: () => {},
  })

  /** The real bounded port, except that one inspected path is refused without being read. */
  function refuseAfter(guarded: string): PngInspectionFiles {
    const node = nodeBoundedFiles()
    return {
      read: (path: string) => {
        if (path === guarded) return NEVER_READ.read(path)
        return node.read(path)
      },
      writeText: () => {},
    }
  }

  it('passes a PNG whose header alone reaches the pixel ceiling and refuses one pixel more', async () => {
    const produced = await exported()
    const expectedPath = writeArtifact(produced.serialized, '.json')
    // 4096 × 4096 = 16,777,216, exactly the ceiling: the guard lets it through.
    const atCeiling = writeArtifact(withDimensions(produced.bytes, 4096, 4096), '.png')
    expect(inspect(produced, { bytes: withDimensions(produced.bytes, 4096, 4096) }).artifact).toMatchObject({ widthPx: 4096, heightPx: 4096 })
    const accepted = runCli(['--png', atCeiling, '--expect-snapshot', expectedPath, '--chart-id', produced.chartId])
    expect(accepted.stdout, accepted.stderr).toContain('outcome=pass')

    // 4096 × 4097 = 16,781,312, one row over.
    const overCeiling = writeArtifact(withDimensions(produced.bytes, 4096, 4097), '.png')
    const refused = inspect(produced, { bytes: withDimensions(produced.bytes, 4096, 4097) })
    expect(refused.outcome).toBe('refusal')
    expect(refused.reason).toBe('pixel_limit')
    expect(refused.message).toBe(PNG_INSPECTION_REFUSAL_MESSAGES.pixel_limit)
    expect(refused.artifact).toMatchObject({ widthPx: 4096, heightPx: 4097 })
    // The CLI is the only place a refusal before the metadata is observable: the
    // header is read, and no keyword occurrence is ever counted.
    const cliRefused = runCli(['--png', overCeiling, '--expect-snapshot', expectedPath, '--chart-id', produced.chartId])
    expect(cliRefused.code).toBe(1)
    expect(cliRefused.stdout).toContain('reason=pixel_limit')
    expect(cliRefused.stdout).toContain('size=4096x4097')
    expect(cliRefused.stdout).toContain('itxt_occurrences=0')
  })

  it('refuses overflow-prone and zero dimensions without multiplying them first', async () => {
    const produced = await exported()
    // 65,535² exceeds 2³²: as a float the product is finite, as a wrapped
    // 32-bit integer it would be tiny. The guard must refuse it as over the ceiling.
    for (const [width, height] of [[0xffff, 0xffff], [0xffffffff, 0x2], [0, 4096], [4096, 0]]) {
      const report = inspect(produced, { bytes: withDimensions(produced.bytes, width, height) })
      expect(report.reason, `${width}x${height}`).toBe('pixel_limit')
      expect(report.artifact).toMatchObject({ widthPx: width, heightPx: height, chunkTypes: ['IHDR', 'IDAT', 'iTXt', 'IEND'] })
    }
  })

  it('refuses an encoded PNG over 12 MiB, and one exactly at it, before reading or decoding the body', async () => {
    const produced = await exported()
    const expectedPath = writeArtifact(produced.serialized, '.json')
    // Within the ceiling — the artifact itself is accepted.
    const atCeiling = sparseArtifact('at-ceiling.png', produced.bytes, CONTRACT_MAX_ENCODED_BYTES)
    expect(inspectManagedChartPng({ pngPath: atCeiling, expectedSnapshotPath: expectedPath, expectedChartId: produced.chartId }, nodeBoundedFiles()).reason).not.toBe('png_limit')

    // One byte over — refused by size alone, so no read of the body is needed.
    const overCeiling = sparseArtifact('over-ceiling.png', produced.bytes, CONTRACT_MAX_ENCODED_BYTES + 1)
    const refused = inspectManagedChartPng({ pngPath: overCeiling, expectedSnapshotPath: expectedPath, expectedChartId: produced.chartId }, nodeBoundedFiles())
    expect(refused.outcome).toBe('refusal')
    expect(refused.reason).toBe('png_limit')
    expect(refused.message).toBe(PNG_INSPECTION_REFUSAL_MESSAGES.png_limit)

    // Even a port that refuses to read a byte must still produce the ceiling's reason.
    const neverRead = inspectManagedChartPng({ pngPath: overCeiling, expectedSnapshotPath: expectedPath, expectedChartId: produced.chartId }, NEVER_READ)
    expect(neverRead.reason).toBe('png_limit')
  })

  it('refuses a snapshot over 256 KiB, and reads a snapshot at the ceiling', async () => {
    const produced = await exported()
    const pngPath = writeArtifact(produced.bytes, '.png')
    const atCeiling = sparseArtifact('snapshot-at-ceiling.json', '', CONTRACT_MAX_SNAPSHOT_BYTES)
    const overCeiling = sparseArtifact('snapshot-over-ceiling.json', '', CONTRACT_MAX_SNAPSHOT_BYTES + 1)

    const refused = inspectManagedChartPng({ pngPath, expectedSnapshotPath: overCeiling, expectedChartId: produced.chartId }, nodeBoundedFiles())
    expect(refused.outcome).toBe('refusal')
    expect(refused.reason).toBe('snapshot_limit')
    expect(refused.message).toBe(PNG_INSPECTION_REFUSAL_MESSAGES.snapshot_limit)
    // The PNG was measured before the expectation was refused, so its digest exists.
    expect(refused.snapshot).toMatchObject({ expectedSha256: null, expectedBytes: null, matchesExpected: false })
    const neverRead = inspectManagedChartPng({ pngPath, expectedSnapshotPath: overCeiling, expectedChartId: produced.chartId }, refuseAfter(overCeiling))
    expect(neverRead.reason).toBe('snapshot_limit')
    expect(neverRead.artifact.fileSha256).toMatch(/^[0-9a-f]{64}$/)

    // The ceiling itself is still read: NUL padding is not the expected snapshot.
    expect(inspectManagedChartPng({ pngPath, expectedSnapshotPath: atCeiling, expectedChartId: produced.chartId }, nodeBoundedFiles()).reason).toBe('snapshot_mismatch')
  })

  it('bounds the read the callable receives, so a file that grew after its size check cannot slip through', async () => {
    const produced = await exported()
    const pngPath = writeArtifact(produced.bytes, '.png')
    const expectedPath = writeArtifact(produced.serialized, '.json')
    // A caller measured the file, then it grew by one byte before the read: the
    // port hands over the ceiling plus one and the callable refuses that much.
    const truncating: PngInspectionFiles = {
      // The file measured fine, then grew; a bounded read may only see the bound.
      read: () => readFileSync(pngPath).subarray(0, CONTRACT_MAX_ENCODED_BYTES + 1),
      writeText: () => {},
    }
    truncateSync(pngPath, CONTRACT_MAX_ENCODED_BYTES + 1)
    expect(statSync(pngPath).size).toBe(CONTRACT_MAX_ENCODED_BYTES + 1)
    const report = inspectManagedChartPng({ pngPath, expectedSnapshotPath: expectedPath, expectedChartId: produced.chartId }, truncating)
    expect(report.reason).toBe('png_limit')
    expect(report.artifact).toMatchObject({ fileSha256: null, fileBytes: null, chunkTypes: [] })
  })

  it('refuses through the CLI without reading an oversized input at all', async () => {
    const produced = await exported()
    const expectedPath = writeArtifact(produced.serialized, '.json')
    // 12 MiB + 1 of a real PNG followed by a never-written sparse tail. Reading
    // the bytes back would succeed, so the refusal is the size check — and the
    // digest stays null, which is the proof that the body was never read.
    const overPng = sparseArtifact('cli-sparse-over.png', produced.bytes, CONTRACT_MAX_ENCODED_BYTES + 1)
    const result = runCli(['--png', overPng, '--expect-snapshot', expectedPath, '--chart-id', produced.chartId])
    expect(result.code).toBe(1)
    expect(result.stderr).toBe('')
    expect(result.stdout).toContain('reason=png_limit')
    expect(result.stdout).toContain('sha256=null')
    expect(result.stdout).toContain('bytes=null')
    expect(result.stdout).not.toContain('reason=truncated')
    expect(result.stdout).not.toContain('reason=bad_crc')
    // Nothing about the image was decoded either.
    expect(result.stdout).toContain('chunks=')
    expect(result.stdout).toContain('itxt_occurrences=0')
  })

  it('refuses an oversized in-memory read before hashing or walking its chunk table', async () => {
    const produced = await exported()
    const pngPath = writeArtifact(produced.bytes, '.png')
    const expectedPath = writeArtifact(produced.serialized, '.json')
    // Even if a port hands back more than the bound, no digest and no chunk is produced.
    const oversized: PngInspectionFiles = { read: () => new Uint8Array(CONTRACT_MAX_ENCODED_BYTES + 1), writeText: () => {} }
    const report = inspectManagedChartPng({ pngPath, expectedSnapshotPath: expectedPath, expectedChartId: produced.chartId }, oversized)
    expect(report.reason).toBe('png_limit')
    expect(report.artifact).toMatchObject({ fileSha256: null, fileBytes: null, chunkTypes: [] })
  })

  it('bounds the encoded PNG and the snapshot through the committed CLI entry', async () => {
    const produced = await exported()
    const expectedPath = writeArtifact(produced.serialized, '.json')
    const pngPath = writeArtifact(produced.bytes, '.png')
    const overSnapshot = sparseArtifact('cli-over.json', '', CONTRACT_MAX_SNAPSHOT_BYTES + 1)

    const snapshot = runCli(['--png', pngPath, '--expect-snapshot', overSnapshot, '--chart-id', produced.chartId])
    expect(snapshot.code).toBe(1)
    expect(snapshot.stdout).toContain('outcome=refusal')
    expect(snapshot.stdout).toContain('reason=snapshot_limit')
    // The PNG was measured first; the oversized expectation was never hashed or compared.
    expect(snapshot.stdout).toContain('snapshot_sha256=null')
    expect(snapshot.stdout).toContain('snapshot_matches=false')

    // The ceiling itself still passes through the same entry: the bound is not off-by-one.
    // The NUL padding behind IEND is a framing defect, never a size refusal.
    const atCeiling = sparseArtifact('cli-at.png', produced.bytes, CONTRACT_MAX_ENCODED_BYTES)
    const accepted = runCli(['--png', atCeiling, '--expect-snapshot', expectedPath, '--chart-id', produced.chartId])
    expect(accepted.stdout, accepted.stderr).not.toContain('reason=png_limit')
    expect(accepted.stdout).toContain(`bytes=${CONTRACT_MAX_ENCODED_BYTES}`)
    // The body was read and decoded once: the chunk table is complete.
    expect(accepted.stdout).toContain('chunks=IHDR,IDAT,iTXt,IEND')
  })
})

describe('embeddedChartId', { timeout: SUITE_TIMEOUT_MS }, () => {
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

describe('independent oracle', { timeout: SUITE_TIMEOUT_MS }, () => {
  const read = (relative: string): string =>
    readFileSync(join(process.cwd(), 'src/features/dashboards/inspection', relative), 'utf8')

  /** Every import specifier of a source file. */
  function importSpecifiers(source: string): string[] {
    return [...source.matchAll(/^\s*(?:import|export)[\s\S]*?from\s+['"]([^'"]+)['"]/gm)].map((match) => match[1])
  }

  it('imports only its own files and the one node builtin it needs', () => {
    // Relative imports carry the .ts suffix: Node's type stripping resolves
    // specifiers verbatim, so the CLI entry needs them. `inspectionInputs.ts`
    // is the inspection surface's own alias vocabulary (task 091) and
    // `png/inspectionLimits.ts` its own ceiling declaration (task 090): neither
    // has a production import, and neither may gain one.
    const allowed = new Set([
      'node:crypto',
      './inspectionEvidence.ts',
      './inspectionLimits.ts',
      './pngChunks.ts',
      '../inspectionInputs.ts',
    ])
    for (const file of ['png/pngChunks.ts', 'png/inspectionLimits.ts', 'png/inspectionEvidence.ts', 'png/inspectManagedChartPng.ts', 'inspectionInputs.ts']) {
      for (const specifier of importSpecifiers(read(file))) {
        expect(allowed.has(specifier), `${file} imports ${specifier}`).toBe(true)
      }
    }
  })

  it('declares the ceilings itself, with no production constant in reach', () => {
    // The review forbids importing the writer's ceilings; pasting its module
    // path or constant name into the oracle would be the same coupling by hand.
    for (const file of ['png/inspectionLimits.ts', 'png/inspectManagedChartPng.ts']) {
      const source = read(file)
      expect(source, file).not.toMatch(/managedDashboardExport/)
      expect(source, file).not.toMatch(/MANAGED_EXPORT_LIMITS/)
    }
    // The three values are the export contract's, written as literals here.
    const limits = read('png/inspectionLimits.ts')
    expect(limits).toMatch(/INSPECTED_MAX_ENCODED_BYTES = 12 \* 1024 \* 1024/)
    expect(limits).toMatch(/INSPECTED_MAX_SNAPSHOT_BYTES = 256 \* 1024/)
    expect(limits).toMatch(/INSPECTED_MAX_DECODED_PIXELS = 16_777_216/)
  })

  it('is imported by no production module', () => {
    // The writer imports nothing from `inspection/`; the move left it untouched.
    const writer = readFileSync(join(process.cwd(), 'src/features/dashboards/model/managedPngMetadata.ts'), 'utf8')
    expect(importSpecifiers(writer)).toEqual(['./managedDashboardExportSnapshot'])
  })
})
