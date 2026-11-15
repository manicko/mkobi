/**
 * The independent PNG export inspector (task 084).
 *
 * One callable reads an exported chart PNG and its expected snapshot from disk
 * and reports whether the file is a well-formed managed export: valid framing,
 * a single uncompressed `iTXt` under the application key, the exact expected
 * snapshot bytes and the expected chart id.
 *
 * It is the oracle of the writer, not a wrapper around it:
 *
 * - `pngChunks.ts` is the only decoder, written from the PNG specification, and
 *   no production module is imported here (the twin asserts the allow-list).
 * - The evidence it emits is sanitized — file digest, byte count, image
 *   dimensions and booleans. Label text, the snapshot body and every
 *   `queryIdentity` value stay out of the report by construction.
 * - Every filesystem operation arrives through {@link PngInspectionFiles}, so
 *   the only Node import of the module is the SHA-256 primitive.
 * - The inputs are bounded by the export contract's own ceilings — one encoded
 *   PNG at 12 MiB, one expected snapshot at 256 KiB, one image at 16,777,216
 *   pixels — and each is refused before the bytes are hashed or decoded
 *   (`inspectionLimits.ts`, task 090).
 * - The evidence record is never written over an input: an evidence
 *   destination that resolves to the PNG or the expected snapshot is refused
 *   before any write (task 091, vocabulary in `inspectionInputs.ts`).
 *
 * The two constants below restate the export contract the writer addresses the
 * artifact by. They are declared here, not imported, for the same reason the
 * CRC table is: a shared constant would let a symmetric defect pass unnoticed.
 *
 * The three input ceilings of task 090 live in `inspectionLimits.ts` for the
 * same independence reason; they are re-exported here because callers reach the
 * contract through this module.
 */

export {
  INSPECTED_MAX_DECODED_PIXELS,
  INSPECTED_MAX_ENCODED_BYTES,
  INSPECTED_MAX_SNAPSHOT_BYTES,
} from './inspectionLimits.ts'

import { createHash } from 'node:crypto'

import {
  aliasedInput,
  evidenceAliasMessage,
  evidenceAliasRole,
  InspectionInputRoles,
  type InspectionInput,
  type InspectionInputRole,
} from '../inspectionInputs.ts'
import {
  decodeChunks,
  decodeHeader,
  decodeItxt,
  type DecodedChunk,
} from './pngChunks.ts'
import {
  INSPECTED_MAX_DECODED_PIXELS,
  INSPECTED_MAX_ENCODED_BYTES,
  INSPECTED_MAX_SNAPSHOT_BYTES,
} from './inspectionLimits.ts'
import {
  PNG_INSPECTION_REFUSAL_MESSAGES,
  PngInspectionOutcomes,
  pngInspectionEvidence,
  type PngInspectionArtifact,
  type PngInspectionMetadataFacts,
  type PngInspectionRefusalReason,
  type PngInspectionReport,
  type PngInspectionSnapshotFacts,
} from './inspectionEvidence.ts'

export type { PngInspectionReport }

/**
 * The keyword both artifact writers address the snapshot by
 * (`mkobi.export.snapshot.v2`, task 128's coverage-bearing projection).
 */
export const INSPECTED_SNAPSHOT_KEY = 'mkobi.export.snapshot.v2' as const

/**
 * The keyword artefacts written before the v2 projection (`mkobi.export.snapshot.v1`).
 *
 * A stored v1 artifact stays inspectable: it is addressed by the key it was
 * written under, and its metadata simply carries no coverage entries.
 */
export const INSPECTED_SNAPSHOT_KEY_V1 = 'mkobi.export.snapshot.v1' as const

/** Whether a PNG keyword is the projection's own (the current key or the readable v1). */
function isApplicationKeyword(keyword: string): boolean {
  return keyword === INSPECTED_SNAPSHOT_KEY || keyword === INSPECTED_SNAPSHOT_KEY_V1
}

/** The metadata ceiling of the shared export contract (plan 26). */
export const INSPECTED_MAX_METADATA_BYTES = 256 * 1024

/** The keyword-carrying chunk types the writer refuses to duplicate. */
const APPLICATION_CHUNK_TYPES: ReadonlySet<string> = new Set(['iTXt', 'tEXt', 'zTXt'])

/** What a caller must supply; both paths are files on disk. */
export interface PngInspectionInput {
  /** The exported PNG to inspect. */
  pngPath: string
  /** The file holding the exact expected `snapshot.serialized` text. */
  expectedSnapshotPath: string
  /** The chart id the artifact must claim. */
  expectedChartId: string
  /** Where to write the evidence record; omitted means no file is written. */
  evidencePath?: string
}

/**
 * The only file access the inspection performs.
 *
 * Both implementations (the Node entry and the vitest twin) satisfy it with
 * `node:fs`, so the inspector itself never imports a filesystem module and a
 * test can feed bytes straight from memory when a path would only add noise.
 *
 * A real port reads at most `boundedReadBytes(ceiling)` bytes, so a file that
 * grows after its size check cannot turn into an unbounded allocation. The
 * callable does not trust the port: it refuses a buffer over the ceiling itself,
 * before hashing it or walking its chunk table (task 090).
 *
 * `writeText` also receives the inputs the report is about, so a port can refuse
 * a destination that resolves to one of them (task 091). The inspector refuses
 * the exact alias itself before it calls the port, on every verdict path.
 */
export interface PngInspectionFiles {
  read: (path: string) => Uint8Array | null
  writeText: (path: string, text: string, inputs?: readonly InspectionInput[]) => void
}

/** The chart id the embedded snapshot claims, or `null` when it claims none. */
export type EmbeddedChartId = string | null

function sha256(bytes: Uint8Array): string {
  return createHash('sha256').update(bytes).digest('hex')
}

function emptyArtifact(path: string): PngInspectionArtifact {
  return {
    path,
    fileSha256: null,
    fileBytes: null,
    widthPx: null,
    heightPx: null,
    bitDepth: null,
    colourType: null,
    chunkTypes: [],
  }
}

function emptyMetadata(): PngInspectionMetadataFacts {
  return {
    keywordOk: false,
    occurrences: 0,
    keywordOccurrences: 0,
    payloadBytes: null,
    compressionFlag: null,
    compressionMethod: null,
  }
}

function emptySnapshot(): PngInspectionSnapshotFacts {
  return {
    sha256: null,
    bytes: null,
    expectedSha256: null,
    expectedBytes: null,
    matchesExpected: false,
  }
}

function refusal(
  reason: PngInspectionRefusalReason,
  parts: Partial<Pick<PngInspectionReport, 'artifact' | 'metadata' | 'snapshot' | 'chartId'>>,
): PngInspectionReport {
  return {
    kind: 'png',
    outcome: PngInspectionOutcomes.Refusal,
    reason,
    message: PNG_INSPECTION_REFUSAL_MESSAGES[reason],
    artifact: parts.artifact ?? emptyArtifact(''),
    metadata: parts.metadata ?? emptyMetadata(),
    snapshot: parts.snapshot ?? emptySnapshot(),
    chartId: parts.chartId ?? { matchesExpected: false },
  }
}

/**
 * The refusal for a destination that resolves to an input (task 091).
 *
 * It names the input in the message so an operator sees which file the
 * evidence would have destroyed.
 */
function aliasRefusal(role: InspectionInputRole): PngInspectionReport {
  return {
    ...refusal('evidence_aliases_input', {}),
    message: evidenceAliasMessage(role),
  }
}

/**
 * The chart id a well-formed `iTXt` payload claims.
 *
 * The projection serializes its metadata object itself, so `chart_id` sits at
 * the document root (a single-chart PNG carries no per-chart label block). Both
 * that shape and a snapshot that nests it under `metadata` (or, for another
 * writer generation, under `metadata.labels.charts[0]`) are read here. The id
 * is compared, never emitted.
 */
export function embeddedChartId(text: string): EmbeddedChartId {
  try {
    const parsed: unknown = JSON.parse(text)
    if (parsed === null || typeof parsed !== 'object') return null
    const root = parsed as { chart_id?: unknown; metadata?: unknown }
    if (typeof root.chart_id === 'string') return root.chart_id
    if (root.metadata === null || typeof root.metadata !== 'object') return null
    const metadata = root.metadata as { chart_id?: unknown; labels?: unknown }
    if (typeof metadata.chart_id === 'string') return metadata.chart_id
    const labels = metadata.labels
    if (labels === null || typeof labels !== 'object') return null
    const charts = (labels as { charts?: unknown }).charts
    if (!Array.isArray(charts)) return null
    const first: unknown = charts[0]
    if (first === null || typeof first !== 'object') return null
    const chartId = (first as { chart_id?: unknown }).chart_id
    return typeof chartId === 'string' ? chartId : null
  } catch {
    return null
  }
}

/** Whether every stored CRC matches its recomputed value. */
function crcDefect(chunks: readonly DecodedChunk[]): DecodedChunk | null {
  return chunks.find((chunk) => chunk.storedCrc !== chunk.computedCrc) ?? null
}

/** Whether the chunk order is the one the writer can produce. */
function chunkOrderDefect(chunkTypes: readonly string[]): boolean {
  const first = chunkTypes[0]
  const last = chunkTypes[chunkTypes.length - 1]
  if (first !== 'IHDR' || last !== 'IEND') return true
  if (chunkTypes.filter((type) => type === 'IHDR').length !== 1) return true
  return chunkTypes.filter((type) => type === 'IEND').length !== 1
}

/** The keyword field of a `tEXt`/`zTXt`/`iTXt` payload, or `null` when it has none. */
function keywordOf(chunk: DecodedChunk): string | null {
  if (!APPLICATION_CHUNK_TYPES.has(chunk.type)) return null
  const end = chunk.data.indexOf(0)
  if (end <= 0) return null
  return new TextDecoder('iso-8859-1').decode(chunk.data.slice(0, end))
}

/** One read of an inspected input. */
type InputRead =
  | { ok: true; bytes: Uint8Array }
  | { ok: false; refusal: PngInspectionRefusalReason }

/**
 * Read one inspected input at its own ceiling.
 *
 * A port that bounds the read reports an oversize with a typed error, which is
 * the ceiling's refusal here. Any other failure is the unreadable-input
 * refusal. A port that hands back more than the ceiling is refused below, in
 * `classify`, before its digest or chunk table is ever touched.
 */
function readInput(
  files: PngInspectionFiles,
  path: string,
  ceiling: number,
  unreadable: PngInspectionRefusalReason,
  oversize: PngInspectionRefusalReason,
): InputRead {
  let bytes: Uint8Array | null
  try {
    bytes = files.read(path)
  } catch (error) {
    return { ok: false, refusal: isOversize(error) ? oversize : unreadable }
  }
  if (bytes === null) return { ok: false, refusal: unreadable }
  if (bytes.length > ceiling) return { ok: false, refusal: oversize }
  return { ok: true, bytes }
}

/**
 * Whether a port reported that a read was bounded and the input is over it.
 *
 * The callable never relies on this flag alone — it also compares the length it
 * received — but a port that refuses to read the body at all must still produce
 * the ceiling's typed refusal rather than an unreadable-file one.
 */
function isOversize(error: unknown): boolean {
  return typeof error === 'object' && error !== null && (error as { code?: unknown }).code === 'inspection_input_too_large'
}

/**
 * Whether `width` × `height` stays inside the decoded-pixel ceiling.
 *
 * The comparison divides instead of multiplying, so no intermediate product
 * exists that could overflow or lose precision: `height` is bounded by
 * `floor(ceiling / width)`. A zero dimension is invalid per the PNG
 * specification, and it would also divide by zero, so it fails closed here.
 */
function pixelsWithinCeiling(width: number, height: number): boolean {
  if (!Number.isInteger(width) || !Number.isInteger(height)) return false
  if (width <= 0 || height <= 0) return false
  if (width > INSPECTED_MAX_DECODED_PIXELS) return false
  return height <= Math.floor(INSPECTED_MAX_DECODED_PIXELS / width)
}

/**
 * Inspect one exported chart PNG against its expected snapshot and chart id.
 *
 * Never throws for an artifact defect: an unreadable file, a broken chunk table,
 * a bad CRC, a duplicate or malformed metadata chunk, and a snapshot or chart-id
 * mismatch are all typed refusals. Only a failure of the process itself (an
 * invalid argument, an unwritable evidence path) raises.
 *
 * An evidence destination that resolves to one of the two inputs is refused
 * before any write and before the artifact is read, so a failed inspection
 * cannot destroy an input either (task 091).
 */
export function inspectManagedChartPng(
  input: PngInspectionInput,
  files: PngInspectionFiles,
): PngInspectionReport {
  const inputs = inspectionInputs(input)
  const aliased = input.evidencePath === undefined ? null : aliasedInput(input.evidencePath, inputs)
  if (aliased !== null) return aliasRefusal(aliased)

  const report = classify(input, files)
  if (input.evidencePath !== undefined) {
    try {
      files.writeText(input.evidencePath, `${JSON.stringify(pngInspectionEvidence(report), null, 2)}\n`, inputs)
    } catch (error) {
      // The port resolves identities this module cannot (a relative spelling, a
      // link). Its typed refusal is the same verdict as the exact-path guard.
      const role = evidenceAliasRole(error)
      if (role !== null) return aliasRefusal(role)
      throw error
    }
  }
  return report
}

/** The files this request compares, in the roles an evidence destination may alias. */
function inspectionInputs(input: PngInspectionInput): readonly InspectionInput[] {
  return [
    { path: input.pngPath, role: 'the inspected PNG' },
    { path: input.expectedSnapshotPath, role: InspectionInputRoles.Expectation },
  ]
}

/**
 * Build the report without writing it.
 *
 * The three input ceilings of task 090 are decided cheapest first: each input's
 * byte size as it is read, then — after the chunk table is framed but before
 * the metadata is decoded — the pixel count the header declares. An oversized
 * buffer is refused before its digest is computed, so no bound is ever spent on
 * it, whichever half of the port produced it.
 */
function classify(input: PngInspectionInput, files: PngInspectionFiles): PngInspectionReport {
  const pngRead = readInput(files, input.pngPath, INSPECTED_MAX_ENCODED_BYTES, 'unreadable_png', 'png_limit')
  if (!pngRead.ok) return refusal(pngRead.refusal, {})
  const png = pngRead.bytes

  const expectedRead = readInput(files, input.expectedSnapshotPath, INSPECTED_MAX_SNAPSHOT_BYTES, 'unreadable_expected_snapshot', 'snapshot_limit')
  if (!expectedRead.ok) {
    return refusal(expectedRead.refusal, {
      artifact: { ...emptyArtifact(input.pngPath), fileSha256: sha256(png), fileBytes: png.length },
      snapshot: { ...emptySnapshot() },
    })
  }
  const expected = expectedRead.bytes

  const artifact: PngInspectionArtifact = {
    ...emptyArtifact(input.pngPath),
    fileSha256: sha256(png),
    fileBytes: png.length,
  }
  const snapshot: PngInspectionSnapshotFacts = { ...emptySnapshot(), expectedSha256: sha256(expected), expectedBytes: expected.length }
  const withArtifact = { artifact, snapshot }

  const table = decodeChunks(png)
  if (!table.ok) return refusal(table.reason, withArtifact)
  const { chunks } = table
  artifact.chunkTypes = chunks.map((chunk) => chunk.type)

  const header = chunks[0]?.type === 'IHDR' ? decodeHeader(chunks[0].data) : null
  if (header !== null) {
    artifact.widthPx = header.widthPx
    artifact.heightPx = header.heightPx
    artifact.bitDepth = header.bitDepth
    artifact.colourType = header.colourType
  }
  if (header !== null && !pixelsWithinCeiling(header.widthPx, header.heightPx)) {
    return refusal('pixel_limit', withArtifact)
  }

  if (chunkOrderDefect(artifact.chunkTypes)) return refusal('chunk_order', withArtifact)
  const terminal = chunks[chunks.length - 1]
  if (terminal.end !== png.length) return refusal('chunk_after_iend', withArtifact)
  if (crcDefect(chunks) !== null) return refusal('bad_crc', withArtifact)
  if (header === null) return refusal('chunk_order', withArtifact)

  const applicationChunks = chunks.filter((chunk) => {
    const keyword = keywordOf(chunk)
    return keyword !== null && isApplicationKeyword(keyword)
  })
  const metadata = emptyMetadata()
  if (applicationChunks.length === 0) return refusal('missing_metadata', { ...withArtifact, metadata })
  if (applicationChunks.length > 1) {
    return refusal('duplicate_metadata', {
      ...withArtifact,
      metadata: { ...metadata, keywordOccurrences: applicationChunks.length },
    })
  }

  const [metadataChunk] = applicationChunks
  metadata.keywordOccurrences = 1
  metadata.payloadBytes = metadataChunk.data.length
  if (metadataChunk.data.length > INSPECTED_MAX_METADATA_BYTES) return refusal('metadata_limit', { ...withArtifact, metadata })
  if (metadataChunk.type !== 'iTXt') return refusal('metadata_encoding', { ...withArtifact, metadata })

  const decoded = decodeItxt(metadataChunk.data)
  if (!decoded.ok) return refusal('malformed_metadata', { ...withArtifact, metadata })
  const { itxt } = decoded
  metadata.compressionFlag = itxt.compressionFlag
  metadata.compressionMethod = itxt.compressionMethod
  metadata.keywordOk = true
  metadata.occurrences = 1
  if (itxt.compressionFlag !== 0 || itxt.compressionMethod !== 0 || itxt.languageTag !== '' || itxt.translatedKeyword !== '') {
    return refusal('metadata_encoding', { ...withArtifact, metadata })
  }

  const text = new TextEncoder().encode(itxt.text)
  snapshot.sha256 = sha256(text)
  snapshot.bytes = text.length
  snapshot.matchesExpected = text.length === expected.length && text.every((byte, index) => byte === expected[index])
  const chartId = { matchesExpected: embeddedChartId(itxt.text) === input.expectedChartId }

  if (!snapshot.matchesExpected) return refusal('snapshot_mismatch', { ...withArtifact, metadata })
  if (!chartId.matchesExpected) return refusal('chart_id_mismatch', { ...withArtifact, metadata })

  return {
    kind: 'png',
    outcome: PngInspectionOutcomes.Pass,
    artifact,
    metadata,
    snapshot,
    chartId,
  }
}
