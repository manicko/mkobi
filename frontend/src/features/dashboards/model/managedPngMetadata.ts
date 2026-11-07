/**
 * Bounded PNG snapshot-metadata writer for the managed V2 dashboard export
 * (task 006).
 *
 * One pure, dependency-free callable takes a rendered PNG data URL and the
 * captured projection, and returns a new PNG data URL whose single uncompressed
 * `iTXt` chunk carries `snapshot.serialized` **verbatim** into the file's bytes.
 * The projection itself, its key and its version are imported from 004 — this
 * module never re-declares the snapshot shape or the JSON key, which is what
 * keeps the PNG writer and the PDF writer (010) byte-compatible.
 *
 * Contract (plan 26, DV2-4B):
 *
 * - **Signature.** The input must start with the eight-byte PNG signature and
 *   be a base64 `image/png` data URL.
 * - **Bounded framing.** Every chunk length is checked against the remaining
 *   bytes *before* any slice is taken, so a hostile length can never drive an
 *   allocation. A chunk that does not fit is `bad_length` when its length field
 *   itself is impossible and `truncated` when the buffer simply ends early.
 * - **Input CRCs.** Every existing chunk's CRC is recomputed and compared;
 *   a mismatch refuses `bad_crc` and nothing is released.
 * - **One terminal IEND.** `IEND` must be the last chunk and its length must be
 *   zero. Trailing bytes are `trailing_data`; a well-formed chunk after `IEND`
 *   is `chunk_after_iend`.
 * - **Ordering.** `IHDR` must be first and exactly one `IHDR` may exist; while
 *   here an `IDAT`-then-`IHDR` or a second `IHDR` is refused as `bad_length`,
 *   because no writer may "repair" such a file.
 * - **No duplicate keyword.** An input that already carries `iTXt`/`tEXt`/`zTXt`
 *   under {@link MANAGED_EXPORT_SNAPSHOT_KEY} is refused `duplicate_metadata`.
 * - **Metadata ceiling.** The complete chunk payload is measured in UTF-8 bytes
 *   against {@link MANAGED_PNG_MAX_METADATA_BYTES} (256 KiB, plan 26) before the
 *   output buffer is allocated.
 * - **Byte preservation.** Every other chunk's type, data and CRC bytes are
 *   copied unchanged, so the image data is identical and only one chunk is
 *   inserted, immediately before `IEND`.
 *
 * The iTXt payload is `keyword` NUL `compressionFlag=0` `compressionMethod=0`
 * (empty language tag) NUL (empty translated keyword) NUL (UTF-8 JSON text) —
 * the uncompressed form, so an independent reader needs no zlib.
 */

import { MANAGED_EXPORT_SNAPSHOT_KEY, type ManagedExportSnapshotV1 } from './managedDashboardExportSnapshot'

/** The PNG metadata ceiling from plan 26's shared export contract. */
export const MANAGED_PNG_MAX_METADATA_BYTES = 256 * 1024

/** The eight-byte PNG signature every valid input starts with. */
const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a] as const

/** Length field + type + CRC around a chunk's data. */
const CHUNK_OVERHEAD_BYTES: number = 12

/** The ISO 8859-1 encoding every PNG chunk type and keyword uses. */
const LATIN1 = 'iso-8859-1' as const

/** Every contract breach the writer can report. */
export const MANAGED_PNG_METADATA_REFUSALS = [
  'not_png',
  'bad_length',
  'bad_crc',
  'truncated',
  'no_iend',
  'trailing_data',
  'chunk_after_iend',
  'metadata_limit',
  'duplicate_metadata',
  'invalid_metadata',
] as const

export type ManagedPngMetadataRefusalReason = (typeof MANAGED_PNG_METADATA_REFUSALS)[number]

const REFUSAL_MESSAGES: Record<ManagedPngMetadataRefusalReason, string> = {
  not_png: 'The rendered image is not a PNG file, so its export metadata was not written.',
  bad_length: 'The rendered PNG is structurally invalid, so its export metadata was not written.',
  bad_crc: 'The rendered PNG is corrupted, so its export metadata was not written.',
  truncated: 'The rendered PNG is incomplete, so its export metadata was not written.',
  no_iend: 'The rendered PNG is incomplete, so its export metadata was not written.',
  trailing_data: 'The rendered PNG contains data after its end marker, so its export metadata was not written.',
  chunk_after_iend: 'The rendered PNG contains a chunk after its end marker, so its export metadata was not written.',
  metadata_limit: 'The export description is too large to embed in the image.',
  duplicate_metadata: 'The rendered PNG already carries export metadata, so it was not written again.',
  invalid_metadata: 'The export description cannot be stored in the image, so the export was cancelled.',
}

/** The refusal messages, exposed so a caller can show one and a test can check them. */
export const MANAGED_PNG_METADATA_REFUSAL_MESSAGES: Readonly<Record<ManagedPngMetadataRefusalReason, string>> =
  Object.freeze(REFUSAL_MESSAGES)

/** The actionable refusal returned instead of bytes. */
export interface ManagedPngMetadataRefusal {
  ok: false
  reason: ManagedPngMetadataRefusalReason
  message: string
}

export interface ManagedPngMetadataSuccess {
  ok: true
  /** A `data:image/png;base64,` URL of the rewritten image. */
  dataUrl: string
  /** The exact UTF-8 bytes of the embedded snapshot JSON. */
  metadataBytes: number
}

export type ManagedPngMetadataResult = ManagedPngMetadataSuccess | ManagedPngMetadataRefusal

function refuse(reason: ManagedPngMetadataRefusalReason): ManagedPngMetadataRefusal {
  return Object.freeze({ ok: false as const, reason, message: REFUSAL_MESSAGES[reason] })
}

/** One validated input chunk, addressing the source bytes it occupies. */
interface SourceChunk {
  type: string
  /** Offset of the chunk's length field. */
  start: number
  /** Offset one past the chunk's CRC. */
  end: number
}

// ---------------------------------------------------------------------------
// CRC32 (IEEE 802.3, the PNG polynomial), computed with a 256-entry table.
// ---------------------------------------------------------------------------

const CRC_TABLE: Uint32Array = (() => {
  const table = new Uint32Array(256)
  for (let index = 0; index < 256; index += 1) {
    let value = index
    for (let bit = 0; bit < 8; bit += 1) {
      value = (value & 1) === 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1
    }
    table[index] = value >>> 0
  }
  return table
})()

/**
 * CRC32 over `bytes[start, end)`, seeded with `seed`.
 *
 * The seed lets the writer chain the chunk type and the chunk data without
 * concatenating them into a temporary buffer; a hash of a whole region uses the
 * default seed.
 */
function crc32(bytes: Uint8Array, start: number, end: number, seed = 0xffffffff): number {
  let crc = seed
  for (let index = start; index < end; index += 1) {
    crc = CRC_TABLE[(crc ^ bytes[index]) & 0xff] ^ (crc >>> 8)
  }
  return crc >>> 0
}

/** The final CRC value of `bytes[start, end)`. */
function crcOf(bytes: Uint8Array, start: number, end: number): number {
  return (crc32(bytes, start, end) ^ 0xffffffff) >>> 0
}

function readU32(bytes: Uint8Array, offset: number): number {
  return ((bytes[offset] << 24) | (bytes[offset + 1] << 16) | (bytes[offset + 2] << 8) | bytes[offset + 3]) >>> 0
}

function writeU32(bytes: Uint8Array, offset: number, value: number): void {
  bytes[offset] = (value >>> 24) & 0xff
  bytes[offset + 1] = (value >>> 16) & 0xff
  bytes[offset + 2] = (value >>> 8) & 0xff
  bytes[offset + 3] = value & 0xff
}

/** Copy a four-character ASCII PNG chunk type into `target` at `offset`. */
function writeType(target: Uint8Array, offset: number, type: string): void {
  for (let index = 0; index < type.length; index += 1) target[offset + index] = type.charCodeAt(index)
}

// ---------------------------------------------------------------------------
// Data URL boundary
// ---------------------------------------------------------------------------

const PNG_DATA_URL_PREFIX = /^data:image\/png;base64,/i

/** Decode an `image/png` base64 data URL, or `null` when it is not one. */
function decodePngDataUrl(dataUrl: string): Uint8Array | null {
  if (!PNG_DATA_URL_PREFIX.test(dataUrl)) return null
  const payload = dataUrl.slice(dataUrl.indexOf(',') + 1)
  let binary: string
  try {
    binary = atob(payload)
  } catch {
    return null
  }
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes
}

/** Encode bytes as an `image/png` base64 data URL, in bounded chunks. */
function encodePngDataUrl(bytes: Uint8Array): string {
  const CHUNK = 0x8000
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += CHUNK) {
    binary += String.fromCharCode(...bytes.subarray(offset, Math.min(offset + CHUNK, bytes.length)))
  }
  return `data:image/png;base64,${btoa(binary)}`
}

// ---------------------------------------------------------------------------
// Input validation
// ---------------------------------------------------------------------------

function hasSignature(bytes: Uint8Array): boolean {
  if (bytes.length < PNG_SIGNATURE.length) return false
  return PNG_SIGNATURE.every((value, index) => bytes[index] === value)
}

type ChunkTableResult = { ok: true; chunks: SourceChunk[] } | ManagedPngMetadataRefusal

/**
 * Last chunk start in `bytes[end, limit)`, or `null` when no chunk header fits.
 *
 * Used only on the bytes after `IEND`, to tell a well-formed chunk from plain
 * garbage. A misplaced chunk must be complete, because a `tEXt`-shaped header
 * followed by nothing is indistinguishable from garbage.
 */
function misplacedChunkStart(bytes: Uint8Array, end: number): number | null {
  if (bytes.length - end < CHUNK_OVERHEAD_BYTES) return null
  const length = readU32(bytes, end)
  if (length > 0x7fffffff || end + CHUNK_OVERHEAD_BYTES + length !== bytes.length) return null
  const type = bytes.subarray(end + 4, end + 8)
  const isLetter = (value: number) => (value | 0x20) >= 0x61 && (value | 0x20) <= 0x7a
  if (![...type].every(isLetter)) return null
  return end
}

/**
 * Walk the chunk table, validating framing and every input CRC.
 *
 * Each length is compared with the bytes left before the slice is taken, so a
 * hostile length allocates nothing. `IEND` must terminate the file exactly.
 */
function readChunks(bytes: Uint8Array): ChunkTableResult {
  const chunks: SourceChunk[] = []
  let offset: number = PNG_SIGNATURE.length
  while (offset < bytes.length) {
    if (bytes.length - offset < CHUNK_OVERHEAD_BYTES) return refuse('truncated')
    const length = readU32(bytes, offset)
    if (length > 0x7fffffff) return refuse('bad_length')
    const declaredEnd = offset + CHUNK_OVERHEAD_BYTES + length
    if (declaredEnd > bytes.length) return refuse('truncated')
    const typeEnd = offset + 8
    const dataEnd = typeEnd + length
    const type = String.fromCharCode(...bytes.subarray(offset + 4, typeEnd))
    if (crcOf(bytes, offset + 4, dataEnd) !== readU32(bytes, dataEnd)) return refuse('bad_crc')
    chunks.push({ type, start: offset, end: declaredEnd })
    offset = declaredEnd
    if (type === 'IEND') break
  }
  return { ok: true, chunks }
}

/** Whether an input chunk's keyword field is {@link MANAGED_EXPORT_SNAPSHOT_KEY}. */
function carriesApplicationKeyword(bytes: Uint8Array, chunk: SourceChunk): boolean {
  if (chunk.type !== 'iTXt' && chunk.type !== 'tEXt' && chunk.type !== 'zTXt') return false
  const keywordStart = chunk.start + 8
  const keywordEnd = bytes.indexOf(0, keywordStart)
  if (keywordEnd < 0 || keywordEnd >= chunk.end - 4) return false
  return new TextDecoder(LATIN1).decode(bytes.subarray(keywordStart, keywordEnd)) === MANAGED_EXPORT_SNAPSHOT_KEY
}

// ---------------------------------------------------------------------------
// iTXt payload
// ---------------------------------------------------------------------------

interface ItxtPayload {
  /** The full chunk data: keyword, flags, tags and the UTF-8 text. */
  data: Uint8Array
  textBytes: number
}

/**
 * Build the uncompressed iTXt payload for one snapshot.
 *
 * The text must be non-empty UTF-8 without NUL (the field separator); a PNG
 * whose only metadata is empty would not describe an export. Any violation is
 * `invalid_metadata` rather than a silently lossy file.
 */
function buildItxtPayload(serialized: string): ItxtPayload | ManagedPngMetadataRefusal {
  if (serialized.length === 0 || serialized.includes('\u0000')) return refuse('invalid_metadata')

  const text = new TextEncoder().encode(serialized)
  const keyword: number[] = []
  for (let index = 0; index < MANAGED_EXPORT_SNAPSHOT_KEY.length; index += 1) {
    const code = MANAGED_EXPORT_SNAPSHOT_KEY.charCodeAt(index)
    if (code > 0xff) return refuse('invalid_metadata')
    keyword.push(code)
  }

  const data = new Uint8Array([
    ...keyword,
    0, // keyword terminator
    0, // compression flag: uncompressed
    0, // compression method
    0, // empty language tag
    0, // empty translated keyword
    ...text,
  ])
  return { data, textBytes: text.length }
}

// ---------------------------------------------------------------------------
// Entry point
// ---------------------------------------------------------------------------

/**
 * Insert the captured snapshot into a rendered PNG.
 *
 * A pure function: the input data URL and snapshot are never mutated, and
 * nothing is returned except a complete, validated artifact or a typed refusal.
 * On any refusal the caller receives no bytes.
 */
export function insertManagedPngSnapshotMetadata(
  pngDataUrl: string,
  snapshot: ManagedExportSnapshotV1,
): ManagedPngMetadataResult {
  const bytes = decodePngDataUrl(pngDataUrl)
  if (bytes === null || !hasSignature(bytes)) return refuse('not_png')

  const table = readChunks(bytes)
  if (!table.ok) return table
  const { chunks } = table

  const end = chunks[chunks.length - 1]
  if (!end || end.type !== 'IEND' || end.end - end.start !== CHUNK_OVERHEAD_BYTES) return refuse('no_iend')
  const first = chunks[0]
  if (!first || first.type !== 'IHDR') return refuse('bad_length')
  if (chunks.filter((chunk) => chunk.type === 'IHDR').length !== 1) return refuse('bad_length')
  if (end.end < bytes.length) {
    return refuse(misplacedChunkStart(bytes, end.end) === null ? 'trailing_data' : 'chunk_after_iend')
  }

  if (chunks.some((chunk) => carriesApplicationKeyword(bytes, chunk))) return refuse('duplicate_metadata')

  const payload = buildItxtPayload(snapshot.serialized)
  if (!('data' in payload)) return payload
  const { data } = payload
  if (data.length > MANAGED_PNG_MAX_METADATA_BYTES) return refuse('metadata_limit')

  const output = new Uint8Array(bytes.length + CHUNK_OVERHEAD_BYTES + data.length)
  output.set(bytes.subarray(0, end.start), 0)

  const chunkStart = end.start
  writeU32(output, chunkStart, data.length)
  writeType(output, chunkStart + 4, 'iTXt')
  output.set(data, chunkStart + 8)
  writeU32(output, chunkStart + 8 + data.length, crcOf(output, chunkStart + 4, chunkStart + 8 + data.length))

  const iendStart = chunkStart + CHUNK_OVERHEAD_BYTES + data.length
  output.set(bytes.subarray(end.start), iendStart)

  return Object.freeze({ ok: true as const, dataUrl: encodePngDataUrl(output), metadataBytes: payload.textBytes })
}
