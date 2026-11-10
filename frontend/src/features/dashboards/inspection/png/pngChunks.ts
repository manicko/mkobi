/**
 * Independent PNG chunk codec for the managed export inspection surface (task
 * 084).
 *
 * Deliberately NOT the production parser of `managedPngMetadata.ts`: it walks
 * the chunk table from first principles with its own CRC32 table, so a shared
 * bug cannot make the writer and its oracle agree on broken bytes. Nothing from
 * the production modules is imported here, and nothing here is imported by them.
 *
 * An inspection oracle reports, it never asserts: every malformation is a typed
 * bail, never a thrown assertion. Chunk lengths are bounded before any slice is
 * taken, so a hostile length allocates nothing.
 */

/** The eight-byte PNG signature every valid file starts with. */
export const PNG_SIGNATURE: readonly number[] = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]

/** Length field + type + CRC around a chunk's data. */
const CHUNK_OVERHEAD_BYTES = 12

/** The largest chunk length the framing accepts. */
const MAX_CHUNK_LENGTH = 0x7fffffff

/** The permissive one-byte decoding the keyword and tag fields use. */
const LATIN1 = 'iso-8859-1' as const

/** One decoded chunk and the byte range it occupies. */
export interface DecodedChunk {
  type: string
  data: Uint8Array
  /** The CRC field as stored in the file. */
  storedCrc: number
  /** The CRC recomputed from type + data. */
  computedCrc: number
  start: number
  end: number
}

/** Why a chunk table could not be walked. */
export type PngChunkDefect = 'not_png' | 'bad_length' | 'truncated'

export type DecodedChunkTable =
  | { ok: true; chunks: DecodedChunk[] }
  | { ok: false; reason: PngChunkDefect; offset: number }

/** An iTXt payload split at its five NUL delimiters. */
export interface DecodedItxt {
  keyword: string
  compressionFlag: number
  compressionMethod: number
  languageTag: string
  translatedKeyword: string
  text: string
}

export type DecodedItxtResult =
  | { ok: true; itxt: DecodedItxt }
  | { ok: false; reason: 'malformed' }

const CRC_TABLE: Uint32Array = (() => {
  const table = new Uint32Array(256)
  for (let entry = 0; entry < 256; entry += 1) {
    let value = entry
    for (let bit = 0; bit < 8; bit += 1) value = (value & 1) === 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1
    table[entry] = value >>> 0
  }
  return table
})()

/** CRC32 (IEEE 802.3) over `bytes`. */
export function pngCrc32(bytes: Uint8Array): number {
  let crc = 0xffffffff
  for (const byte of bytes) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8)
  return (crc ^ 0xffffffff) >>> 0
}

/** The unsigned big-endian 32-bit integer at `offset`. */
export function readU32(bytes: Uint8Array, offset: number): number {
  return ((bytes[offset] << 24) | (bytes[offset + 1] << 16) | (bytes[offset + 2] << 8) | bytes[offset + 3]) >>> 0
}

/** Write `value` as a big-endian 32-bit integer into `target` at `offset`. */
export function writeU32(target: Uint8Array, offset: number, value: number): void {
  target[offset] = (value >>> 24) & 0xff
  target[offset + 1] = (value >>> 16) & 0xff
  target[offset + 2] = (value >>> 8) & 0xff
  target[offset + 3] = value & 0xff
}

/**
 * The CRC one chunk of `type` and `data` must carry.
 *
 * Exported so a caller can rebuild a chunk after editing its bytes without
 * re-implementing the table (the inspection fixture path does exactly that).
 */
export function chunkCrc(type: string, data: Uint8Array): number {
  const body = new Uint8Array(4 + data.length)
  for (let index = 0; index < 4; index += 1) body[index] = type.charCodeAt(index)
  body.set(data, 4)
  return pngCrc32(body)
}

/** Whether `bytes` starts with the PNG signature. */
export function hasPngSignature(bytes: Uint8Array): boolean {
  if (bytes.length < PNG_SIGNATURE.length) return false
  return PNG_SIGNATURE.every((value, index) => bytes[index] === value)
}

/** Walk the chunk table of a PNG file, bounding every length before slicing. */
export function decodeChunks(bytes: Uint8Array): DecodedChunkTable {
  if (!hasPngSignature(bytes)) return { ok: false, reason: 'not_png', offset: 0 }
  const chunks: DecodedChunk[] = []
  let offset = PNG_SIGNATURE.length
  while (offset < bytes.length) {
    if (bytes.length - offset < CHUNK_OVERHEAD_BYTES) return { ok: false, reason: 'truncated', offset }
    const length = readU32(bytes, offset)
    if (length > MAX_CHUNK_LENGTH) return { ok: false, reason: 'bad_length', offset }
    const end = offset + CHUNK_OVERHEAD_BYTES + length
    if (end > bytes.length) return { ok: false, reason: 'truncated', offset }
    const typeBytes = bytes.slice(offset + 4, offset + 8)
    const type = String.fromCharCode(...typeBytes)
    const data = bytes.slice(offset + 8, offset + 8 + length)
    const body = new Uint8Array([...typeBytes, ...data])
    chunks.push({
      type,
      data,
      storedCrc: readU32(bytes, offset + 8 + length),
      computedCrc: pngCrc32(body),
      start: offset,
      end,
    })
    offset = end
    // A PNG file ends at its IEND; bytes after it are the caller's to report.
    if (type === 'IEND') break
  }
  return { ok: true, chunks }
}

/** Split an iTXt payload at its five NUL delimiters, exactly as the spec says. */
export function decodeItxt(data: Uint8Array): DecodedItxtResult {
  const separator = (from: number): number => data.indexOf(0, from)
  const keywordEnd = separator(0)
  if (keywordEnd < 0) return { ok: false, reason: 'malformed' }
  const languageStart = keywordEnd + 3
  const languageEnd = separator(languageStart)
  if (languageEnd < 0) return { ok: false, reason: 'malformed' }
  const translatedStart = languageEnd + 1
  const translatedEnd = separator(translatedStart)
  if (translatedEnd < 0) return { ok: false, reason: 'malformed' }

  const keyword = new TextDecoder(LATIN1).decode(data.slice(0, keywordEnd))
  const compressionFlag = data[keywordEnd + 1]
  const compressionMethod = data[keywordEnd + 2]
  const languageTag = new TextDecoder('utf-8').decode(data.slice(languageStart, languageEnd))
  const translatedKeyword = new TextDecoder('utf-8').decode(data.slice(translatedStart, translatedEnd))
  let text: string
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(data.slice(translatedEnd + 1))
  } catch {
    return { ok: false, reason: 'malformed' }
  }
  return {
    ok: true,
    itxt: { keyword, compressionFlag, compressionMethod, languageTag, translatedKeyword, text },
  }
}

/** UTF-8 encode `value`. */
export function utf8(value: string): Uint8Array {
  return new TextEncoder().encode(value)
}

/** The 13-byte image header fields of an `IHDR` payload. */
export interface DecodedHeader {
  widthPx: number
  heightPx: number
  bitDepth: number
  colourType: number
}

/** The `IHDR` fields of one chunk payload, or `null` when it is not 13 bytes. */
export function decodeHeader(data: Uint8Array): DecodedHeader | null {
  if (data.length !== 13) return null
  return {
    widthPx: readU32(data, 0),
    heightPx: readU32(data, 4),
    bitDepth: data[8],
    colourType: data[9],
  }
}
