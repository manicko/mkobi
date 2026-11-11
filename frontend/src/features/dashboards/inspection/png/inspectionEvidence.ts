/**
 * The sanitized evidence vocabulary of the managed export inspection surface
 * (task 084).
 *
 * An inspection report is machine-readable evidence: it names the file digest,
 * its size and its image dimensions, and it says whether the embedded snapshot
 * and the embedded chart id are the expected ones. It never carries label text,
 * a snapshot body or a `queryIdentity` value (actor id, dashboard id, …), so a
 * report can be pasted into an acceptance record without leaking data.
 */

/** How an inspection ended. */
export const PngInspectionOutcomes = {
  Pass: 'pass',
  Refusal: 'refusal',
} as const

export type PngInspectionOutcome = (typeof PngInspectionOutcomes)[keyof typeof PngInspectionOutcomes]

/**
 * Every reason an inspection can refuse, including the one that judges the
 * request rather than the artifact.
 *
 * `evidence_aliases_input` (task 091) is the first: an inspection must never
 * overwrite what it inspects, so a destination that resolves to one of its own
 * inputs is refused before any write, whatever the artifact verdict would be.
 *
 * `png_limit`, `snapshot_limit` and `pixel_limit` (task 090) judge the *input*
 * against the export contract's ceilings. They are decided before the bytes are
 * hashed or decoded, so they come before every artifact reason.
 */
export const PNG_INSPECTION_REFUSALS = [
  'evidence_aliases_input',
  'unreadable_png',
  'unreadable_expected_snapshot',
  'png_limit',
  'snapshot_limit',
  'pixel_limit',
  'not_png',
  'bad_length',
  'truncated',
  'no_iend',
  'chunk_after_iend',
  'bad_crc',
  'chunk_order',
  'missing_metadata',
  'duplicate_metadata',
  'malformed_metadata',
  'metadata_encoding',
  'metadata_limit',
  'snapshot_mismatch',
  'chart_id_mismatch',
] as const

export type PngInspectionRefusalReason = (typeof PNG_INSPECTION_REFUSALS)[number]

/** The human-readable form of each refusal; none quotes artifact content. */
export const PNG_INSPECTION_REFUSAL_MESSAGES: Readonly<Record<PngInspectionRefusalReason, string>> = Object.freeze({
  evidence_aliases_input: 'The evidence destination is an inspected input file, so the evidence was not written.',
  unreadable_png: 'The inspected PNG file could not be read.',
  unreadable_expected_snapshot: 'The expected snapshot file could not be read.',
  png_limit: 'The inspected PNG exceeds the 12 MiB encoded size limit of the export contract.',
  snapshot_limit: 'The expected snapshot exceeds the 256 KiB size limit of the export contract.',
  pixel_limit: 'The inspected PNG declares an image size the export contract cannot produce.',
  not_png: 'The inspected file is not a PNG image.',
  bad_length: 'The inspected PNG chunk table is structurally invalid.',
  truncated: 'The inspected PNG file ends before its chunk table is complete.',
  no_iend: 'The inspected PNG file has no terminal end marker.',
  chunk_after_iend: 'The inspected PNG file carries data after its end marker.',
  bad_crc: 'The inspected PNG file has a chunk that does not match its stored checksum.',
  chunk_order: 'The inspected PNG file has an invalid chunk order or image header.',
  missing_metadata: 'The inspected PNG file carries no export metadata chunk.',
  duplicate_metadata: 'The inspected PNG file carries more than one export metadata chunk.',
  malformed_metadata: 'The export metadata chunk is malformed.',
  metadata_encoding: 'The export metadata chunk is not the uncompressed UTF-8 form the export writer emits.',
  metadata_limit: 'The export metadata exceeds the size limit of the export contract.',
  snapshot_mismatch: 'The embedded snapshot does not match the expected snapshot.',
  chart_id_mismatch: 'The embedded chart id does not match the expected chart id.',
})

/** The digest and framing facts of the inspected file. */
export interface PngInspectionArtifact {
  /** The file path as the caller gave it. */
  path: string
  /** SHA-256 of the file bytes, lower-case hex. */
  fileSha256: string | null
  fileBytes: number | null
  widthPx: number | null
  heightPx: number | null
  bitDepth: number | null
  colourType: number | null
  /** Every chunk type in file order, with application chunks collapsed to their type. */
  chunkTypes: readonly string[]
}

/** Booleans and counts only: never the metadata text. */
export interface PngInspectionMetadataFacts {
  /** Whether exactly one metadata chunk carries the application key. */
  keywordOk: boolean
  occurrences: number
  /** How many `iTXt`/`tEXt`/`zTXt` chunks carry any application-key shape. */
  keywordOccurrences: number
  payloadBytes: number | null
  compressionFlag: number | null
  compressionMethod: number | null
}

/** Digests only: never the snapshot text. */
export interface PngInspectionSnapshotFacts {
  sha256: string | null
  bytes: number | null
  expectedSha256: string | null
  expectedBytes: number | null
  matchesExpected: boolean
}

/** The sanitized report; `reason` is present only on a refusal. */
export interface PngInspectionReport {
  kind: 'png'
  outcome: PngInspectionOutcome
  reason?: PngInspectionRefusalReason
  message?: string
  artifact: PngInspectionArtifact
  metadata: PngInspectionMetadataFacts
  snapshot: PngInspectionSnapshotFacts
  chartId: { matchesExpected: boolean }
}

/**
 * The serializable evidence JSON.
 *
 * Field names are snake_case because the record is data, not code: it follows
 * the acceptance JSON the other export inspectors emit.
 */
export interface PngInspectionEvidenceJson {
  kind: 'png'
  outcome: PngInspectionOutcome
  reason?: PngInspectionRefusalReason
  file_sha256: string | null
  file_bytes: number | null
  width_px: number | null
  height_px: number | null
  bit_depth: number | null
  colour_type: number | null
  chunk_types: readonly string[]
  itxt: {
    keyword_ok: boolean
    occurrences: number
    keyword_occurrences: number
    payload_bytes: number | null
    compression_flag: number | null
    compression_method: number | null
  }
  snapshot: {
    sha256: string | null
    bytes: number | null
    expected_sha256: string | null
    expected_bytes: number | null
    matches_expected: boolean
  }
  chart_id: { matches_expected: boolean }
}

/** Project a report onto its serializable evidence JSON. The file path is never echoed. */
export function pngInspectionEvidence(report: PngInspectionReport): PngInspectionEvidenceJson {
  return {
    kind: report.kind,
    outcome: report.outcome,
    ...(report.reason === undefined ? {} : { reason: report.reason }),
    file_sha256: report.artifact.fileSha256,
    file_bytes: report.artifact.fileBytes,
    width_px: report.artifact.widthPx,
    height_px: report.artifact.heightPx,
    bit_depth: report.artifact.bitDepth,
    colour_type: report.artifact.colourType,
    chunk_types: report.artifact.chunkTypes,
    itxt: {
      keyword_ok: report.metadata.keywordOk,
      occurrences: report.metadata.occurrences,
      keyword_occurrences: report.metadata.keywordOccurrences,
      payload_bytes: report.metadata.payloadBytes,
      compression_flag: report.metadata.compressionFlag,
      compression_method: report.metadata.compressionMethod,
    },
    snapshot: {
      sha256: report.snapshot.sha256,
      bytes: report.snapshot.bytes,
      expected_sha256: report.snapshot.expectedSha256,
      expected_bytes: report.snapshot.expectedBytes,
      matches_expected: report.snapshot.matchesExpected,
    },
    chart_id: { matches_expected: report.chartId.matchesExpected },
  }
}
