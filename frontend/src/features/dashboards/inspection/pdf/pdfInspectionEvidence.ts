/**
 * The sanitized evidence vocabulary of the dashboard PDF inspection surface
 * (task 085).
 *
 * An inspection report is machine-readable evidence for an acceptance record, so
 * it is deliberately split into blocks that never mix (plan 38 §4.8 AC3, task 085
 * revision instruction 5):
 *
 * - {@link PdfInspectionArtifactFacts} — what the *file* is: digest, byte count,
 *   the PDF version and the page box the tool chain reports.
 * - {@link PdfInspectionMeasuredFacts} — what Poppler **measured**: the page count
 *   and box it read out of the file, and whether that page is landscape.
 * - {@link PdfInspectionFontFacts} — what `pdffonts` *measured*: one row per
 *   embedded font, its type, its encoding and its embedding flag.
 * - {@link PdfInspectionLayoutFacts} — what the caller *expected*: the planned
 *   page count, box, line digests and the planned label sizes.
 * - {@link PdfInspectionRasterTypographyFacts} — what is **not** measured here: the
 *   raster type size needs a rendering/captured-placement gate, so the planned
 *   `label_pt` is never reported as a measured font floor.
 *
 * Nothing here ever carries a dashboard label, a caption text, a snapshot body
 * or a `queryIdentity` value: text is digested and counted, never echoed. The
 * report can therefore be pasted into a shared acceptance record.
 */

/**
 * How an inspection ended.
 *
 * `unavailable` is a first-class outcome, not an error: when a required Poppler
 * tool cannot be found or cannot run, the inspector says so and names the tool
 * instead of passing or guessing.
 */
export const PdfInspectionOutcomes = {
  Pass: 'pass',
  Refusal: 'refusal',
  Unavailable: 'unavailable',
} as const

export type PdfInspectionOutcome = (typeof PdfInspectionOutcomes)[keyof typeof PdfInspectionOutcomes]

/** The three tools the inspection needs; `pdftoppm` adds nothing the checks require. */
export const PDF_INSPECTION_TOOLS = ['pdfinfo', 'pdffonts', 'pdftotext'] as const

export type PdfInspectionTool = (typeof PDF_INSPECTION_TOOLS)[number]

/**
 * Why a check could not run.
 *
 * These mirror the typed refusals of the other inspection surfaces: a missing
 * tool is a named, reportable verdict, never a thrown error and never a pass.
 */
export const PDF_INSPECTION_UNAVAILABLE_REASONS = [
  'tool_missing',
  'tool_not_executable',
  'tool_timeout',
  'tool_failed',
  'output_unparseable',
] as const

export type PdfInspectionUnavailableReason = (typeof PDF_INSPECTION_UNAVAILABLE_REASONS)[number]

/** The human-readable form of each unavailability reason; none quotes artifact content. */
export const PDF_INSPECTION_UNAVAILABLE_MESSAGES: Readonly<Record<PdfInspectionUnavailableReason, string>> = Object.freeze({
  tool_missing: 'A required PDF inspection tool is not installed, so the check could not run.',
  tool_not_executable: 'A required PDF inspection tool was found but could not be executed.',
  tool_timeout: 'A required PDF inspection tool did not finish in time, so the check could not run.',
  tool_failed: 'A required PDF inspection tool failed, so the check could not run.',
  output_unparseable: 'A required PDF inspection tool produced output the inspector cannot read.',
})

/**
 * Every reason an inspection can refuse, including the one that judges the
 * request rather than the artifact.
 *
 * `evidence_aliases_input` (task 091) is the first: an inspection must never
 * overwrite what it inspects, so a destination that resolves to one of its own
 * inputs is refused before any tool runs and before any write.
 *
 * `pdf_too_large` and `expectation_too_large` (task 085) are the input bounds:
 * the export contract caps a PDF at 64 MiB and its embedded metadata at 256 KiB,
 * and the inspector refuses an input past either ceiling before reading more than
 * the ceiling plus one byte.
 */
export const PDF_INSPECTION_REFUSALS = [
  'evidence_aliases_input',
  'pdf_too_large',
  'expectation_too_large',
  'unreadable_pdf',
  'unreadable_expectation',
  'malformed_expectation',
  'not_pdf',
  'page_count_mismatch',
  'page_geometry_mismatch',
  'font_not_embedded',
  'font_missing',
  'font_set_mismatch',
  'text_mismatch',
  'label_missing',
  'clipping',
  'snapshot_missing',
  'snapshot_mismatch',
] as const

export type PdfInspectionRefusalReason = (typeof PDF_INSPECTION_REFUSALS)[number]

/** The human-readable form of each refusal; none quotes artifact content. */
export const PDF_INSPECTION_REFUSAL_MESSAGES: Readonly<Record<PdfInspectionRefusalReason, string>> = Object.freeze({
  evidence_aliases_input: 'The evidence destination is an inspected input file, so the evidence was not written.',
  pdf_too_large: 'The inspected PDF is larger than the 64 MiB export ceiling, so it was not parsed.',
  expectation_too_large: 'The layout expectation is larger than the 256 KiB export ceiling, so it was not parsed.',
  unreadable_pdf: 'The inspected PDF file could not be read.',
  unreadable_expectation: 'The layout expectation file could not be read.',
  malformed_expectation: 'The layout expectation file is not a valid expectation document.',
  not_pdf: 'The inspected file is not a PDF document.',
  page_count_mismatch: 'The PDF has a different number of pages than the dashboard plan declares.',
  page_geometry_mismatch: 'The PDF page is not the declared A3 landscape page.',
  font_not_embedded: 'The PDF draws text with a font that is not embedded in the file.',
  font_missing: 'The PDF does not embed a font family the dashboard export declares.',
  font_set_mismatch: 'The PDF embeds a font the dashboard export does not declare.',
  text_mismatch: 'The text drawn in the PDF is not the text of the dashboard plan.',
  label_missing: 'The PDF does not draw a label the dashboard plan declares.',
  clipping: 'The PDF draws text outside the declared page content box.',
  snapshot_missing: 'The PDF carries no dashboard export snapshot.',
  snapshot_mismatch: 'The embedded dashboard export snapshot does not match the expected one.',
})

/** The digest and framing facts of the inspected file. */
export interface PdfInspectionArtifactFacts {
  /** The file path as the caller gave it. */
  path: string
  /** SHA-256 of the file bytes, lower-case hex. */
  fileSha256: string | null
  fileBytes: number | null
  /** The `%PDF-1.x` header version, or `null` when the file is not a PDF. */
  pdfVersion: string | null
  /** The version lines of the tools that ran, keyed by tool name. */
  toolVersions: Readonly<Record<string, string>>
}

/**
 * What Poppler measured about the page.
 *
 * Kept apart from {@link PdfInspectionLayoutFacts} on purpose: these values were
 * read out of the file by `pdfinfo`, whereas the layout block is what the plan
 * intended. A report that printed both in one block could not tell a measurement
 * from an expectation, and the two only look alike when the artifact is right.
 */
export interface PdfInspectionMeasuredFacts {
  /** `Pages:` as `pdfinfo` measured it; `null` when no tool ran. */
  pageCount: number | null
  /** The first page box in points; `null` when no tool ran or the tool reported none. */
  pageSizePt: { width: number; height: number } | null
  /** Whether the measured box is wider than it is tall. */
  landscape: boolean | null
}

/**
 * What this inspection does NOT measure: the rendered type size.
 *
 * The planner's `label_pt` is a layout input. The size a reader actually sees
 * depends on rasterisation and placement, which needs the browser/captured
 * placement gate at `G-EXPORT`; the inspector records that the fact is unverified
 * instead of reporting the planned value as a measured font floor.
 */
export const PdfRasterTypographyStatuses = {
  /** The raster type size was not measured by this inspection. */
  Unverified: 'unverified',
} as const

export type PdfRasterTypographyStatus = (typeof PdfRasterTypographyStatuses)[keyof typeof PdfRasterTypographyStatuses]

/** The explicit "not measured here" record for the raster type size. */
export interface PdfInspectionRasterTypographyFacts {
  status: PdfRasterTypographyStatus
  /** Always `null`: this inspection never measures a font floor. */
  measuredFontFloorPt: number | null
  /** Where the required measurement lives. */
  requiredGate: 'G-EXPORT'
}

/** One `pdffonts` row: what the file actually embeds. */
export interface PdfInspectionFontRow {
  /** The font name as `pdffonts` prints it (a subset-prefixed PostScript name). */
  name: string
  type: string
  encoding: string
  embedded: boolean
  subset: boolean
  /** `uni` column; `null` when the tool prints an empty cell. */
  unicode: boolean | null
}

/** The measured font summaries: the rows plus the derived family facts. */
export interface PdfInspectionFontFacts {
  /** Every row `pdffonts` printed, in file order. */
  rows: readonly PdfInspectionFontRow[]
  /** The distinct `emb == yes` family names (subset prefix removed), lower-case. */
  embeddedFamilies: readonly string[]
  /** The declared families that were not found among the embedded ones. */
  missingFamilies: readonly string[]
  /** Rows whose `emb` column is `no`. */
  unembedded: readonly string[]
}

/** One expected block: its planned page and the digest of its lines. */
export interface PdfInspectionExpectedBlock {
  page: number
  /** `title` | `heading` | `context` | `caption` | `status`. */
  kind: string
  /** SHA-256 of the block's lines joined with `\n`, lower-case hex. */
  textSha256: string
  /** The planned post-fit label size, when the block is a chart. */
  labelPt: number | null
}

/** One expected chart label: its digest and the planner's post-fit size. */
export interface PdfInspectionExpectedLabel {
  /** The layout code of the chart the label belongs to. */
  chartId: string
  /** The planner's own post-fit label size; a layout input, never a measurement. */
  labelPt: number | null
  /** SHA-256 of the label line the extraction must contain. */
  labelSha256: string
}

/** What the caller expected; never derived from the artifact under inspection. */
export interface PdfInspectionLayoutFacts {
  pageCount: number
  pageSizePt: { width: number; height: number }
  /** The tolerance in points applied to every planned measurement. */
  tolerancePt: number
  expectedFonts: readonly string[]
  /** SHA-256 of the newline-joined extracted lines of the whole document. */
  expectedTextSha256: string
  blocks: readonly PdfInspectionExpectedBlock[]
  expectedLabels: readonly PdfInspectionExpectedLabel[]
  snapshotSha256: string
  snapshotBytes: number
}

/** How one check ended. */
export const PdfInspectionCheckStatuses = {
  Pass: 'pass',
  Fail: 'fail',
  /** The check could not run because a required tool is unavailable. */
  Skipped: 'skipped',
} as const

export type PdfInspectionCheckStatus = (typeof PdfInspectionCheckStatuses)[keyof typeof PdfInspectionCheckStatuses]

/** The checks the inspector performs, in report order. */
export const PDF_INSPECTION_CHECKS = [
  'page_count',
  'page_geometry',
  'fonts_embedded',
  'fonts_declared',
  'fonts_set',
  'text',
  'labels',
  'clipping',
  'snapshot',
] as const

export type PdfInspectionCheckName = (typeof PDF_INSPECTION_CHECKS)[number]

/** What one check found. `detail` carries numbers and digests only. */
export interface PdfInspectionCheck {
  name: PdfInspectionCheckName
  status: PdfInspectionCheckStatus
  /** The refusal reason when the check failed. */
  reason?: PdfInspectionRefusalReason
  detail: Readonly<Record<string, number | string | boolean | null>>
}

/** The typed "could not run" verdict. */
export interface PdfInspectionUnavailable {
  ok: false
  reason: PdfInspectionUnavailableReason
  /** The tool that produced the verdict. */
  tool: PdfInspectionTool
  message: string
  /** For `tool_timeout`. */
  seconds?: number
  /** For `tool_failed`. */
  exitCode?: number
}

/** The sanitized report; `reason` is present only on a refusal or unavailability. */
export interface PdfInspectionReport {
  kind: 'pdf'
  outcome: PdfInspectionOutcome
  /** The first failing refusal reason, or the unavailability reason. */
  reason?: PdfInspectionRefusalReason
  message?: string
  /** Set only for the `unavailable` outcome. */
  unavailable?: PdfInspectionUnavailable
  artifact: PdfInspectionArtifactFacts
  /** What Poppler measured about the page; `null` fields when no tool ran. */
  measured: PdfInspectionMeasuredFacts
  fonts: PdfInspectionFontFacts
  layoutExpected: PdfInspectionLayoutFacts
  rasterTypography: PdfInspectionRasterTypographyFacts
  checks: readonly PdfInspectionCheck[]
}

/**
 * The serializable evidence JSON.
 *
 * Field names are snake_case because the record is data, not code, matching the
 * acceptance JSON the PNG inspector emits.
 */
export interface PdfInspectionEvidenceJson {
  kind: 'pdf'
  outcome: PdfInspectionOutcome
  reason?: PdfInspectionRefusalReason
  unavailable?: {
    reason: PdfInspectionUnavailableReason
    tool: string
    seconds?: number
    exit_code?: number
  }
  artifact: {
    file_sha256: string | null
    file_bytes: number | null
    pdf_version: string | null
    tool_versions: Readonly<Record<string, string>>
  }
  /** What Poppler measured; never mixed with `layout_expected`. */
  measured: {
    geometry: {
      page_count: number | null
      page_size_pt: { width: number; height: number } | null
      landscape: boolean | null
    }
  }
  fonts: {
    rows: readonly {
      name: string
      type: string
      encoding: string
      embedded: boolean
      subset: boolean
      unicode: boolean | null
    }[]
    embedded_families: readonly string[]
    missing_families: readonly string[]
    unembedded: readonly string[]
  }
  layout_expected: {
    page_count: number
    page_size_pt: { width: number; height: number }
    tolerance_pt: number
    expected_fonts: readonly string[]
    expected_text_sha256: string
    blocks: readonly {
      page: number
      kind: string
      text_sha256: string
      label_pt: number | null
    }[]
    expected_labels: readonly {
      chart_id: string
      label_pt: number | null
      label_sha256: string
    }[]
    snapshot_sha256: string
    snapshot_bytes: number
  }
  /** What this inspection does not measure: the rendered type size. */
  raster_typography: {
    status: PdfRasterTypographyStatus
    measured_font_floor_pt: number | null
    required_gate: 'G-EXPORT'
  }
  checks: readonly {
    name: PdfInspectionCheckName
    status: PdfInspectionCheckStatus
    reason?: PdfInspectionRefusalReason
    detail: Readonly<Record<string, number | string | boolean | null>>
  }[]
}

/** Project a report onto its serializable evidence JSON. The paths are never echoed. */
export function pdfInspectionEvidence(report: PdfInspectionReport): PdfInspectionEvidenceJson {
  const unavailable = report.unavailable
  return {
    kind: report.kind,
    outcome: report.outcome,
    ...(report.reason === undefined ? {} : { reason: report.reason }),
    ...(unavailable === undefined
      ? {}
      : {
          unavailable: {
            reason: unavailable.reason,
            tool: unavailable.tool,
            ...(unavailable.seconds === undefined ? {} : { seconds: unavailable.seconds }),
            ...(unavailable.exitCode === undefined ? {} : { exit_code: unavailable.exitCode }),
          },
        }),
    artifact: {
      file_sha256: report.artifact.fileSha256,
      file_bytes: report.artifact.fileBytes,
      pdf_version: report.artifact.pdfVersion,
      tool_versions: report.artifact.toolVersions,
    },
    measured: {
      geometry: {
        page_count: report.measured.pageCount,
        page_size_pt: report.measured.pageSizePt,
        landscape: report.measured.landscape,
      },
    },
    fonts: {
      rows: report.fonts.rows.map((row) => ({
        name: row.name,
        type: row.type,
        encoding: row.encoding,
        embedded: row.embedded,
        subset: row.subset,
        unicode: row.unicode,
      })),
      embedded_families: report.fonts.embeddedFamilies,
      missing_families: report.fonts.missingFamilies,
      unembedded: report.fonts.unembedded,
    },
    layout_expected: {
      page_count: report.layoutExpected.pageCount,
      page_size_pt: report.layoutExpected.pageSizePt,
      tolerance_pt: report.layoutExpected.tolerancePt,
      expected_fonts: report.layoutExpected.expectedFonts,
      expected_text_sha256: report.layoutExpected.expectedTextSha256,
      blocks: report.layoutExpected.blocks.map((block) => ({
        page: block.page,
        kind: block.kind,
        text_sha256: block.textSha256,
        label_pt: block.labelPt,
      })),
      expected_labels: report.layoutExpected.expectedLabels.map((label) => ({
        chart_id: label.chartId,
        label_pt: label.labelPt,
        label_sha256: label.labelSha256,
      })),
      snapshot_sha256: report.layoutExpected.snapshotSha256,
      snapshot_bytes: report.layoutExpected.snapshotBytes,
    },
    raster_typography: {
      status: report.rasterTypography.status,
      measured_font_floor_pt: report.rasterTypography.measuredFontFloorPt,
      required_gate: report.rasterTypography.requiredGate,
    },
    checks: report.checks.map((check) => ({
      name: check.name,
      status: check.status,
      ...(check.reason === undefined ? {} : { reason: check.reason }),
      detail: check.detail,
    })),
  }
}
