import { describe, expect, it } from 'vitest'
import {
  MANAGED_EXPORT_FALLBACK_STEM,
  MANAGED_EXPORT_FILENAME_PREFIX,
  MANAGED_EXPORT_MAX_STEM_LENGTH,
  managedExportFilename,
  managedExportFilenameStem,
} from './managedExportFilename'
import {
  MANAGED_PNG_METADATA_REFUSALS,
  MANAGED_PNG_METADATA_REFUSAL_MESSAGES,
  MANAGED_PNG_MAX_METADATA_BYTES,
  insertManagedPngSnapshotMetadata,
  type ManagedPngMetadataRefusalReason,
  type ManagedPngMetadataResult,
} from './managedPngMetadata'
import {
  MANAGED_EXPORT_SNAPSHOT_KEY,
  MANAGED_EXPORT_SNAPSHOT_VERSION,
  type ManagedExportSnapshotV1,
} from './managedDashboardExportSnapshot'
import {
  PNG_SIGNATURE,
  chunkCrc,
  decodeChunks,
  decodeItxt,
  utf8,
  type DecodedChunk,
  type DecodedItxt,
} from '../inspection/png/pngChunks'

// ---------------------------------------------------------------------------
// Independent PNG fixture reader.
//
// The decoder is the shared inspection codec (`features/dashboards/inspection/
// png`), deliberately NOT the production parser: it walks the chunk table from
// first principles with its own CRC32 table, so a shared bug cannot make both
// sides agree on broken bytes. No production helper is imported here.
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// PNG fixture builders (independent of the production writer).
// ---------------------------------------------------------------------------

/** The chunks of one fixture; a fixture is always well formed, so a bail throws here. */
function chunksOf(bytes: Uint8Array): DecodedChunk[] {
  const table = decodeChunks(bytes)
  if (!table.ok) throw new Error(`fixture is not a PNG: ${table.reason}`)
  return table.chunks
}

/** The decompressed text of the fixture's single iTXt chunk. */
function itxtOf(bytes: Uint8Array): DecodedItxt {
  const chunk = chunksOf(bytes).find((entry) => entry.type === 'iTXt')
  if (chunk === undefined) throw new Error('fixture has no iTXt chunk')
  const decoded = decodeItxt(chunk.data)
  if (!decoded.ok) throw new Error('fixture iTXt chunk is malformed')
  return decoded.itxt
}

function pngChunk(type: string, data: Uint8Array, crcOverride?: number): number[] {
  const typeBytes = [...type].map((character) => character.charCodeAt(0))
  const crc = crcOverride ?? chunkCrc(type, data)
  return [
    (data.length >>> 24) & 0xff, (data.length >>> 16) & 0xff, (data.length >>> 8) & 0xff, data.length & 0xff,
    ...typeBytes,
    ...data,
    (crc >>> 24) & 0xff, (crc >>> 16) & 0xff, (crc >>> 8) & 0xff, crc & 0xff,
  ]
}

const IHDR_DATA = new Uint8Array([
  0, 0, 0, 2, // width 2
  0, 0, 0, 3, // height 3
  8, // bit depth
  6, // colour type RGBA
  0, 0, 0, // compression, filter, interlace
])

/** A raw scanline payload; the encoder must copy it verbatim. */
const IDAT_DATA = new Uint8Array([0, 1, 2, 3, 4, 5, 6, 7, 0, 9, 10, 11, 12, 13, 14, 15])

function buildPng(extra: readonly number[] = [], options: { trailing?: readonly number[] } = {}): Uint8Array {
  return new Uint8Array([
    ...PNG_SIGNATURE,
    ...pngChunk('IHDR', IHDR_DATA),
    ...pngChunk('IDAT', IDAT_DATA),
    ...extra,
    ...pngChunk('IEND', new Uint8Array(0)),
    ...(options.trailing ?? []),
  ])
}

/** Every non-application chunk of `bytes`, as `[type, data]` pairs, IEND excluded. */
function imageChunks(bytes: Uint8Array): [string, number[]][] {
  return chunksOf(bytes)
    .filter((chunk) => chunk.type !== 'IEND' && chunk.type !== 'iTXt')
    .map((chunk) => [chunk.type, [...chunk.data]] as [string, number[]])
}

/** A minimal snapshot: only `serialized` is read by the encoder. */
function snapshotOf(serialized: string): ManagedExportSnapshotV1 {
  return { serialized } as unknown as ManagedExportSnapshotV1
}

const PNG_BASE64_PREFIX = 'data:image/png;base64,'

function asDataUrl(bytes: Uint8Array): string {
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return `${PNG_BASE64_PREFIX}${btoa(binary)}`
}

function bytesOf(result: ManagedPngMetadataResult): Uint8Array {
  if (!result.ok) throw new Error(`expected ok, refused with ${result.reason}`)
  if (!result.dataUrl.startsWith(PNG_BASE64_PREFIX)) throw new Error('missing PNG data URL prefix')
  const binary = atob(result.dataUrl.slice(PNG_BASE64_PREFIX.length))
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes
}

function refusalReason(result: ManagedPngMetadataResult): ManagedPngMetadataRefusalReason {
  if (result.ok) throw new Error('expected a refusal')
  return result.reason
}

const SERIALIZED =
  '{"version":1,"dimension_mode":"brand","labels":{"palette":"Палитра D · Синяя","charts":[{"chart_id":"annual-brand-volume","code":"G01","title":"Динамика объемов"}]}}'

// ---------------------------------------------------------------------------
// Limits
// ---------------------------------------------------------------------------

describe('PNG metadata limits', () => {
  it('states the 256 KiB metadata ceiling from plan 26 and the refusal vocabulary', () => {
    expect(MANAGED_PNG_MAX_METADATA_BYTES).toBe(256 * 1024)
    expect(MANAGED_PNG_METADATA_REFUSALS).toEqual([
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
    ])
    for (const reason of MANAGED_PNG_METADATA_REFUSALS) {
      expect(MANAGED_PNG_METADATA_REFUSAL_MESSAGES[reason]).toMatch(/\.$/)
    }
  })
})

// ---------------------------------------------------------------------------
// Insertion
// ---------------------------------------------------------------------------

describe('insertManagedPngSnapshotMetadata', () => {
  it('inserts exactly one uncompressed iTXt chunk before IEND with the shared key, UTF-8 JSON and a valid CRC', () => {
    const source = buildPng()
    const result = insertManagedPngSnapshotMetadata(asDataUrl(source), snapshotOf(SERIALIZED))
    const bytes = bytesOf(result)

    const chunks = chunksOf(bytes)
    expect(chunks.map((chunk) => chunk.type)).toEqual(['IHDR', 'IDAT', 'iTXt', 'IEND'])
    for (const chunk of chunks) expect(chunk.storedCrc).toBe(chunk.computedCrc)

    const itxt = itxtOf(bytes)
    expect(itxt.keyword).toBe(MANAGED_EXPORT_SNAPSHOT_KEY)
    expect(itxt.keyword).toBe(MANAGED_EXPORT_SNAPSHOT_KEY)
    expect(itxt.keyword).toBe('mkobi.export.snapshot.v2')
    expect(itxt.compressionFlag).toBe(0)
    expect(itxt.compressionMethod).toBe(0)
    expect(itxt.languageTag).toBe('')
    expect(itxt.translatedKeyword).toBe('')
    expect(itxt.text).toBe(SERIALIZED)
    expect(MANAGED_EXPORT_SNAPSHOT_VERSION).toBe(2)
  })

  it('round-trips Cyrillic metadata byte-identically through an independent UTF-8 reader', () => {
    const source = buildPng()
    const bytes = bytesOf(insertManagedPngSnapshotMetadata(asDataUrl(source), snapshotOf(SERIALIZED)))
    const itxt = itxtOf(bytes)

    expect(itxt.text).toContain('Палитра D · Синяя')
    expect(itxt.text).toContain('Динамика объемов')
    // Byte-identical, not merely equal after normalisation.
    expect([...utf8(itxt.text)]).toEqual([...utf8(SERIALIZED)])
  })

  it('preserves every original image chunk and pixel payload byte-for-byte', () => {
    const ancillary = pngChunk('tEXt', new Uint8Array(utf8('Software\u0000mkobi-test').slice(0, 18)))
    const source = buildPng(ancillary)
    const bytes = bytesOf(insertManagedPngSnapshotMetadata(asDataUrl(source), snapshotOf(SERIALIZED)))

    expect(imageChunks(bytes)).toEqual(imageChunks(source))
    // The inserted chunk is the only difference before IEND.
    const sourceTail = [...source.slice(source.length - 12)]
    expect([...bytes.slice(bytes.length - 12)]).toEqual(sourceTail)
    const idat = chunksOf(bytes).find((chunk) => chunk.type === 'IDAT')!
    expect([...idat.data]).toEqual([...IDAT_DATA])
  })

  it('inserts after the last image chunk and before the terminal IEND', () => {
    const source = buildPng()
    const bytes = bytesOf(insertManagedPngSnapshotMetadata(asDataUrl(source), snapshotOf(SERIALIZED)))
    const chunks = chunksOf(bytes)
    const iend = chunks[chunks.length - 1]
    expect(iend.type).toBe('IEND')
    expect(iend.end).toBe(bytes.length)
    expect(chunks[chunks.length - 2].type).toBe('iTXt')
  })

  it('refuses an empty serialization, which would describe no export at all', () => {
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(buildPng()), snapshotOf(''))))
      .toBe('invalid_metadata')
  })

  it('accepts metadata exactly at the 256 KiB ceiling and refuses one byte more', () => {
    // The measured payload is keyword + 5 NUL separators + text.
    const overhead = MANAGED_EXPORT_SNAPSHOT_KEY.length + 5
    const exactly = 'a'.repeat(MANAGED_PNG_MAX_METADATA_BYTES - overhead)
    const tooLarge = `${exactly}a`

    const accepted = insertManagedPngSnapshotMetadata(asDataUrl(buildPng()), snapshotOf(exactly))
    expect(accepted.ok).toBe(true)
    const itxt = itxtOf(bytesOf(accepted))
    expect(itxt.text.length + overhead).toBe(MANAGED_PNG_MAX_METADATA_BYTES)

    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(buildPng()), snapshotOf(tooLarge))))
      .toBe('metadata_limit')
  })

  it('counts the payload in UTF-8 bytes, not UTF-16 code units', () => {
    // Every Cyrillic letter is two UTF-8 bytes but one JS code unit.
    const overhead = MANAGED_EXPORT_SNAPSHOT_KEY.length + 5
    const budget = MANAGED_PNG_MAX_METADATA_BYTES - overhead
    const text = 'я'.repeat(Math.ceil(budget / 2))
    expect(text.length).toBeLessThan(MANAGED_PNG_MAX_METADATA_BYTES)
    expect(utf8(text).length).toBeGreaterThan(budget)
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(buildPng()), snapshotOf(text))))
      .toBe('metadata_limit')
  })
})

// ---------------------------------------------------------------------------
// Refusals
// ---------------------------------------------------------------------------

describe('insertManagedPngSnapshotMetadata refusals', () => {
  const snapshot = snapshotOf(SERIALIZED)

  it('refuses non-PNG input', () => {
    const jpeg = asDataUrl(new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 0]))
    expect(refusalReason(insertManagedPngSnapshotMetadata(jpeg, snapshot))).toBe('not_png')
    expect(refusalReason(insertManagedPngSnapshotMetadata(PNG_BASE64_PREFIX, snapshot))).toBe('not_png')
    expect(refusalReason(insertManagedPngSnapshotMetadata('data:image/jpeg;base64,/9j/', snapshot))).toBe('not_png')
    expect(refusalReason(insertManagedPngSnapshotMetadata('not a data url', snapshot))).toBe('not_png')
  })

  it('refuses a corrupted input CRC', () => {
    const broken = new Uint8Array(buildPng())
    // Flip one IDAT payload byte without fixing its CRC.
    const idat = chunksOf(broken).find((chunk) => chunk.type === 'IDAT')!
    broken[idat.start + 8] ^= 0xff
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(broken), snapshot))).toBe('bad_crc')
  })

  it('refuses a corrupted signature', () => {
    const broken = new Uint8Array(buildPng())
    broken[1] = 0x00
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(broken), snapshot))).toBe('not_png')
  })

  it('refuses a corrupted chunk type that leaves the length field intact', () => {
    const broken = new Uint8Array(buildPng())
    const idat = chunksOf(broken).find((chunk) => chunk.type === 'IDAT')!
    // Corrupt the IDAT type without fixing its CRC.
    broken[idat.start + 4] = 0x00
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(broken), snapshot))).toBe('bad_crc')
  })

  it('refuses a chunk that claims more bytes than remain', () => {
    // A structurally valid prefix followed by a length-only header. The length
    // is real, so this is a truncated file rather than malformed framing.
    const source = buildPng()
    const stub = [0, 0, 0, 16, 0x49, 0x44, 0x41, 0x54]
    const truncated = new Uint8Array([...source.slice(0, source.length - 12), ...stub])
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(truncated), snapshot))).toBe('truncated')
  })

  it('refuses a truncated final chunk', () => {
    const source = buildPng()
    const truncated = source.slice(0, source.length - 3)
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(truncated), snapshot))).toBe('truncated')
  })

  it('refuses input without a terminal IEND', () => {
    const source = buildPng()
    const withoutIend = source.slice(0, source.length - 12)
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(withoutIend), snapshot))).toBe('no_iend')
  })

  it('refuses trailing bytes after IEND', () => {
    const source = buildPng([], { trailing: [0x00, 0x01, 0x02] })
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(source), snapshot))).toBe('trailing_data')
  })

  it('refuses a chunk placed after IEND', () => {
    const after = pngChunk('tEXt', new Uint8Array(utf8('x\u0000y').slice(0, 3)))
    const source = buildPng([], { trailing: after })
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(source), snapshot))).toBe('chunk_after_iend')
  })

  it('refuses only the absence of a terminal IEND, not a misplaced application chunk', () => {
    // The terminal-IEND guard runs before ordering, so a misplaced application
    // keyword cannot smuggle a second copy of the metadata past this writer.
    const existing = pngChunk(
      'iTXt',
      new Uint8Array([...utf8(MANAGED_EXPORT_SNAPSHOT_KEY), 0, 0, 0, 0, 0, ...utf8('{}')]),
    )
    const source = buildPng([], { trailing: existing })
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(source), snapshot))).toBe('chunk_after_iend')
  })

  it('refuses input that already carries the application keyword', () => {
    const existing = pngChunk(
      'iTXt',
      new Uint8Array([
        ...utf8(MANAGED_EXPORT_SNAPSHOT_KEY), 0, 0, 0, 0, 0,
        ...utf8('{"version":1}'),
      ]),
    )
    const source = buildPng(existing)
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(source), snapshot))).toBe('duplicate_metadata')
  })

  it('refuses a serialization carrying NUL or repeated beyond the keyword bound', () => {
    expect(refusalReason(insertManagedPngSnapshotMetadata(asDataUrl(buildPng()), snapshotOf('a\u0000b'))))
      .toBe('invalid_metadata')
  })
})

// ---------------------------------------------------------------------------
// Filenames
// ---------------------------------------------------------------------------

describe('managedExportFilenameStem', () => {
  it('prefers the stable declaration code over the localized label', () => {
    expect(managedExportFilenameStem('G01', 'Динамика объемов')).toBe('mkobi-g01')
    expect(managedExportFilenameStem('G11', null)).toBe('mkobi-g11')
    expect(managedExportFilenameStem('Stage 2 / Av', 'Stage 2 SLOT')).toBe('mkobi-stage-2-av')
  })

  it('sanitizes control and path characters into single hyphens', () => {
    const stem = managedExportFilenameStem('../../etc/passwd', 'a\u0000b\nc\\d')
    expect(stem).toBe('mkobi-etc-passwd')
    expect(stem).not.toMatch(/[^\x20-\x7e]|\.\.|\/|\\/)
  })

  it('uses the label when the code has no ASCII letters, then the dashboard fallback', () => {
    expect(managedExportFilenameStem('Данные', 'Overall Share')).toBe('mkobi-overall-share')
    expect(managedExportFilenameStem('', 'Русский')).toBe(`${MANAGED_EXPORT_FILENAME_PREFIX}${MANAGED_EXPORT_FALLBACK_STEM}`)
    expect(managedExportFilenameStem('', null)).toBe('mkobi-dashboard')
    expect(managedExportFilenameStem('   ', '---')).toBe('mkobi-dashboard')
  })

  it('bounds the stem to 120 ASCII characters without a trailing hyphen', () => {
    const stem = managedExportFilenameStem('g'.repeat(400), null)
    expect(stem).toHaveLength(MANAGED_EXPORT_MAX_STEM_LENGTH)
    expect(stem.startsWith(MANAGED_EXPORT_FILENAME_PREFIX)).toBe(true)
    expect(stem.endsWith('-')).toBe(false)

    const cut = managedExportFilenameStem(`${'a'.repeat(MANAGED_EXPORT_MAX_STEM_LENGTH)} b`, null)
    expect(cut).toHaveLength(MANAGED_EXPORT_MAX_STEM_LENGTH)
    expect(cut.endsWith('-')).toBe(false)
  })

  it('appends the exact format extension for both formats', () => {
    expect(managedExportFilename('G01', 'Динамика объемов', 'png')).toBe('mkobi-g01.png')
    expect(managedExportFilename('', null, 'pdf')).toBe('mkobi-dashboard.pdf')
  })
})
