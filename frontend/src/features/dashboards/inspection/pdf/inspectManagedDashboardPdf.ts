/**
 * The independent dashboard PDF export inspector (task 085).
 *
 * One callable reads an exported dashboard PDF and the expectation its plan
 * produced, runs the Poppler tools over the file and reports whether the
 * artifact is the export the dashboard intended.
 *
 * Independence (plan 38 §4.8 (c)). Nothing from the export path is imported
 * here: every fact comes from Poppler's own output, parsed by
 * `pdfPopplerOutput.ts`. The snapshot is read from the real `pdfinfo -custom`
 * interface, which prints the dotted application key as a top-level line; there
 * is no handwritten object-graph fallback any more (task 085 retired it once
 * `-custom` removed its last use). The planner and the encoder are used by the
 * *fixture generator* only.
 *
 * Input bounds (task 085). The export contract caps a PDF at 64 MiB and its
 * embedded metadata at 256 KiB. Both ceilings are restated here — not imported —
 * and an input past either ceiling is refused before more than the ceiling plus
 * one byte is read, so a hostile file is never buffered just to discover it is
 * too large.
 *
 * Typed unavailability (plan 38 §6). Poppler is not installed on every host, so a
 * missing tool is an ordinary case: the report says `unavailable`, names the tool
 * and the reason, marks the checks that needed it `skipped` and never claims a
 * pass.
 *
 * Sanitized evidence. The report carries digests, byte counts, the measured page
 * box, the font rows, the planned layout and per-check verdicts — and keeps the
 * measured facts apart from the planned ones. It never carries a dashboard label,
 * a caption, a snapshot body or a `queryIdentity` value. The evidence record is
 * never written over an input: a destination that resolves to the PDF or the
 * expectation is refused before any write (task 091).
 *
 * Text and positions come from two different Poppler modes, because neither mode
 * provides both: `pdftotext -raw` carries the text content (in reading order),
 * `pdftotext -bbox-layout` carries the per-word boxes (but no reliable text). The
 * text check compares the extracted content digest, the position check uses the
 * boxes against the content box, and the label check locates each expected
 * caption in the extracted text.
 */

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
  PDF_INSPECTION_CHECKS,
  PDF_INSPECTION_REFUSAL_MESSAGES,
  PDF_INSPECTION_UNAVAILABLE_MESSAGES,
  PdfInspectionCheckStatuses,
  PdfInspectionOutcomes,
  PdfRasterTypographyStatuses,
  pdfInspectionEvidence,
  type PdfInspectionArtifactFacts,
  type PdfInspectionCheck,
  type PdfInspectionCheckName,
  type PdfInspectionFontFacts,
  type PdfInspectionFontRow,
  type PdfInspectionLayoutFacts,
  type PdfInspectionMeasuredFacts,
  type PdfInspectionRasterTypographyFacts,
  type PdfInspectionRefusalReason,
  type PdfInspectionReport,
  type PdfInspectionTool,
  type PdfInspectionUnavailable,
  type PdfInspectionUnavailableReason,
} from './pdfInspectionEvidence.ts'
import {
  fontFamily,
  parsePdfBbox,
  parsePdfFonts,
  parsePdfInfo,
  splitExtractedLines,
  type PdfBboxPage,
  type PdfInfoFacts,
} from './pdfPopplerOutput.ts'

export type { PdfInspectionReport }

/**
 * The document-information key the dashboard PDF carries its snapshot under
 * (`mkobi.export.snapshot.v2`, task 128's coverage-bearing projection).
 */
export const INSPECTED_PDF_SNAPSHOT_KEY = 'mkobi.export.snapshot.v2' as const

/**
 * The document-information key a PDF written before the v2 projection used.
 *
 * A stored v1 artifact stays inspectable: its snapshot is read under the key it
 * was written with, and it carries no coverage entries.
 */
export const INSPECTED_PDF_SNAPSHOT_KEY_V1 = 'mkobi.export.snapshot.v1' as const

/** The content margin of the A3 landscape page, from the export contract. */
export const INSPECTED_PDF_MARGIN_PT = 24 as const

/**
 * The largest PDF the export writer can produce: 64 MiB.
 *
 * Restated from the export contract (`maxPdfBytes`) rather than imported, for the
 * same reason the margins are: the inspector is the writer's independent oracle,
 * and a shared constant would let a symmetric ceiling defect pass unnoticed.
 */
export const INSPECTED_PDF_MAX_BYTES = 64 * 1024 * 1024

/**
 * The largest serialized snapshot the export writer can embed: 256 KiB.
 *
 * Restated from the export contract (`maxMetadataBytes`); the expectation that
 * carries the planned metadata is held to the same ceiling.
 */
export const INSPECTED_PDF_MAX_EXPECTATION_BYTES = 256 * 1024

/** What one tool run produced, or why it could not run. */
export type PdfToolRun =
  | { ok: true; stdout: string }
  | { ok: false; reason: PdfInspectionUnavailableReason; exitCode?: number }

/** The process surface the inspector reads; no process is spawned here. */
export interface PdfInspectionToolRunner {
  /** Run `tool` with `args` and return its stdout. */
  run: (tool: PdfInspectionTool, args: readonly string[]) => PdfToolRun
}

/**
 * The file surface the inspector reads and writes.
 *
 * `read` is handed the ceiling for the file it is asked to read and must return at
 * most one byte past it — never the whole file — so an oversized input cannot be
 * buffered before it is refused.
 */
export interface PdfInspectionFiles {
  read: (path: string, maxBytes: number) => Uint8Array | null
  /**
   * Write the evidence record. The inputs the report is about are passed along
   * so a port can refuse a destination that resolves to one of them (task 091);
   * the inspector refuses the exact alias before it reaches here.
   */
  writeText: (path: string, text: string, inputs?: readonly InspectionInput[]) => void
}

/** What a caller must supply. */
export interface PdfInspectionInput {
  /** The exported dashboard PDF to inspect. */
  pdfPath: string
  /** The `*.expect.json` the plan produced. */
  expectationPath: string
  /** Where to write the evidence record; omitted means no file is written. */
  evidencePath?: string
}

/** The injected port layer, so a test can drive the checks from recorded output. */
export interface PdfInspectionEngine {
  tools: PdfInspectionToolRunner
  files: PdfInspectionFiles
  /** The version line of each tool; empty when it could not be read. */
  versions: Readonly<Partial<Record<PdfInspectionTool, string>>>
}

/** The raw facts every check is computed from, once all tools have run. */
export interface PdfInspectionCaptured {
  info: PdfInfoFacts
  fonts: readonly PdfInspectionFontRow[]
  /** The `-bbox-layout` pages: per-word boxes, in points. */
  pages: readonly PdfBboxPage[]
  /** The `-raw` text, in reading order. */
  text: string
  /** The snapshot `pdfinfo -custom` printed, or `null` when it printed none. */
  snapshot: string | null
}

function sha256Bytes(bytes: Uint8Array): string {
  return createHash('sha256').update(bytes).digest('hex')
}

/**
 * The digest of a run of extracted lines, joined with `\n`.
 *
 * Declared here, not imported from the fixture-side projection, so this module
 * has no path to the planner at all: the expectation's author and the inspector
 * that verifies it compute the same digest from their own copy of one rule.
 */
export function extractedTextDigest(lines: readonly string[]): string {
  return sha256Bytes(new TextEncoder().encode(lines.join('\n')))
}

/** The `%PDF-x.y` header version, or `null` when the file is not a PDF. */
export function pdfHeaderVersion(bytes: Uint8Array): string | null {
  const head = new TextDecoder('latin1').decode(bytes.subarray(0, 16))
  return /^%PDF-(\d\.\d)/.exec(head)?.[1] ?? null
}

/** The Poppler arguments one tool is always invoked with. */
const TOOL_ARGS: Readonly<Record<PdfInspectionTool | 'pdftotext_bbox', (path: string) => readonly string[]>> = Object.freeze({
  // `-custom` replaces the report with the document-information entries, where
  // the dotted application key is a top-level line — the real interface for the
  // snapshot. A plain `pdfinfo` run has no page count or page box, so both modes
  // are read and merged: the report supplies the geometry, `-custom` the metadata.
  pdfinfo: (path) => [path],
  pdffonts: (path) => [path],
  pdftotext: (path) => ['-raw', path, '-'],
  pdftotext_bbox: (path) => ['-bbox-layout', path, '-'],
})

/** The `pdfinfo -custom` invocation; shares the `pdfinfo` tool slot. */
const CUSTOM_INFO_ARGS = (path: string): readonly string[] => ['-custom', path]

/**
 * Collect the raw tool output for one PDF and its parsed form.
 *
 * Returns the first typed unavailability instead of a partial capture: a report
 * built from two of three tools would be indistinguishable from a pass.
 */
function capture(
  pdfPath: string,
  engine: PdfInspectionEngine,
): PdfInspectionCaptured | PdfInspectionUnavailable {
  const run = (tool: PdfInspectionTool, args: readonly string[]): string | PdfInspectionUnavailable => {
    const result = engine.tools.run(tool, args)
    if (result.ok) return result.stdout
    const verdict: PdfInspectionUnavailable = {
      ok: false,
      reason: result.reason,
      tool,
      message: PDF_INSPECTION_UNAVAILABLE_MESSAGES[result.reason],
      ...(result.exitCode === undefined ? {} : { exitCode: result.exitCode }),
    }
    return verdict
  }

  const infoOutput = run('pdfinfo', TOOL_ARGS.pdfinfo(pdfPath))
  if (typeof infoOutput !== 'string') return infoOutput
  const info = parsePdfInfo(infoOutput)
  if (info === null) return unparseable('pdfinfo')

  // The metadata lives in `-custom` output, which carries no geometry; parse it
  // separately and keep the report's geometry facts from the plain run.
  const customOutput = run('pdfinfo', CUSTOM_INFO_ARGS(pdfPath))
  if (typeof customOutput !== 'string') return customOutput
  const custom = parsePdfInfo(customOutput)
  if (custom === null) return unparseable('pdfinfo')

  const fontsOutput = run('pdffonts', TOOL_ARGS.pdffonts(pdfPath))
  if (typeof fontsOutput !== 'string') return fontsOutput
  const fonts = parsePdfFonts(fontsOutput)
  if (fonts === null) return unparseable('pdffonts')

  const text = run('pdftotext', TOOL_ARGS.pdftotext(pdfPath))
  if (typeof text !== 'string') return text

  const bboxOutput = run('pdftotext', TOOL_ARGS.pdftotext_bbox(pdfPath))
  if (typeof bboxOutput !== 'string') return bboxOutput
  const bbox = parsePdfBbox(bboxOutput)
  if (bbox === null) return unparseable('pdftotext')

  return {
    info: { ...info, info: custom.info },
    fonts,
    pages: bbox.pages,
    text,
    snapshot: custom.info[INSPECTED_PDF_SNAPSHOT_KEY] ?? custom.info[INSPECTED_PDF_SNAPSHOT_KEY_V1] ?? null,
  }
}

function unparseable(tool: PdfInspectionTool): PdfInspectionUnavailable {
  return {
    ok: false,
    reason: 'output_unparseable',
    tool,
    message: PDF_INSPECTION_UNAVAILABLE_MESSAGES.output_unparseable,
  }
}

// ---------------------------------------------------------------------------
// The checks
// ---------------------------------------------------------------------------

function failed(
  name: PdfInspectionCheckName,
  reason: PdfInspectionRefusalReason,
  detail: Record<string, number | string | boolean | null>,
): PdfInspectionCheck {
  return { name, status: PdfInspectionCheckStatuses.Fail, reason, detail }
}

function passed(name: PdfInspectionCheckName, detail: Record<string, number | string | boolean | null>): PdfInspectionCheck {
  return { name, status: PdfInspectionCheckStatuses.Pass, detail }
}

/** The font summary the report carries: rows plus the derived family facts. */
export function fontFacts(rows: readonly PdfInspectionFontRow[], declaring: readonly string[]): PdfInspectionFontFacts {
  const embeddedFamilies = [...new Set(rows.filter((row) => row.embedded).map((row) => fontFamily(row.name)))]
  const declared = declaring.map((family) => family.toLowerCase())
  const missingFamilies = declared.filter((family) => !embeddedFamilies.includes(family))
  return {
    rows,
    embeddedFamilies,
    missingFamilies,
    unembedded: rows.filter((row) => !row.embedded).map((row) => row.name),
  }
}

/** The words of one page that leave the declared content box. */
export function clippedWordCount(page: PdfBboxPage, widthPt: number, heightPt: number): number {
  const tolerance = 0.01
  const left = INSPECTED_PDF_MARGIN_PT
  const right = widthPt - INSPECTED_PDF_MARGIN_PT
  const top = INSPECTED_PDF_MARGIN_PT
  const bottom = heightPt - INSPECTED_PDF_MARGIN_PT
  return page.words.filter(
    (word) => word.xMin < left - tolerance || word.yMin < top - tolerance ||
      word.xMax > right + tolerance || word.yMax > bottom + tolerance,
  ).length
}

/**
 * The checks over one fully captured artifact.
 *
 * Text is compared in two independent ways: the digest of the whole extracted
 * content, and the presence of every expected label line in the extraction. The
 * second turns a *missing label* into a named failure instead of only a digest
 * difference, which is what a reviewer needs to see.
 */
export function evaluatePdfChecks(
  captured: PdfInspectionCaptured,
  layout: PdfInspectionLayoutFacts,
): PdfInspectionCheck[] {
  const { info, fonts, pages } = captured
  const expected = layout.pageSizePt
  const checks: PdfInspectionCheck[] = []

  checks.push(
    info.pages === layout.pageCount
      ? passed('page_count', { actual: info.pages, expected: layout.pageCount })
      : failed('page_count', 'page_count_mismatch', { actual: info.pages, expected: layout.pageCount }),
  )

  const withinSize = info.pageSizePt !== null &&
    Math.abs(info.pageSizePt.width - expected.width) <= layout.tolerancePt &&
    Math.abs(info.pageSizePt.height - expected.height) <= layout.tolerancePt
  const landscape = info.pageSizePt !== null && info.pageSizePt.width > info.pageSizePt.height
  // The measured values and the planned values are named apart in the detail, so
  // a reader can tell what Poppler read from what the plan intended.
  const geometryDetail = {
    measured_width_pt: info.pageSizePt?.width ?? null,
    measured_height_pt: info.pageSizePt?.height ?? null,
    measured_landscape: landscape,
    planned_width_pt: expected.width,
    planned_height_pt: expected.height,
    tolerance_pt: layout.tolerancePt,
  }
  checks.push(
    withinSize && landscape
      ? passed('page_geometry', geometryDetail)
      : failed('page_geometry', 'page_geometry_mismatch', geometryDetail),
  )

  const facts = fontFacts(fonts, layout.expectedFonts)
  checks.push(
    facts.rows.length > 0 && facts.unembedded.length === 0
      ? passed('fonts_embedded', { rows: facts.rows.length })
      : failed('fonts_embedded', 'font_not_embedded', { rows: facts.rows.length, unembedded: facts.unembedded.length }),
  )
  checks.push(
    facts.missingFamilies.length === 0
      ? passed('fonts_declared', { embedded_families: facts.embeddedFamilies.join(','), expected: layout.expectedFonts.length })
      : failed('fonts_declared', 'font_missing', { missing_families: facts.missingFamilies.join(',') }),
  )
  const undeclared = facts.embeddedFamilies.filter(
    (family) => !layout.expectedFonts.some((name) => name.toLowerCase() === family),
  )
  checks.push(
    undeclared.length === 0
      ? passed('fonts_set', { embedded_families: facts.embeddedFamilies.join(',') })
      : failed('fonts_set', 'font_set_mismatch', { undeclared_families: undeclared.join(',') }),
  )

  const lines = splitExtractedLines(captured.text)
  const digest = extractedTextDigest(lines)
  checks.push(
    digest === layout.expectedTextSha256
      ? passed('text', { text_sha256: digest, lines: lines.length })
      : failed('text', 'text_mismatch', { text_sha256: digest, expected_sha256: layout.expectedTextSha256, lines: lines.length }),
  )

  const drawn = new Set(lines.map((line) => extractedTextDigest([line])))
  const missing = layout.expectedLabels.filter((label) => !drawn.has(label.labelSha256))
  checks.push(
    missing.length === 0
      ? passed('labels', { expected: layout.expectedLabels.length, missing: 0 })
      : failed('labels', 'label_missing', {
          expected: layout.expectedLabels.length,
          missing: missing.length,
          missing_chart_ids: missing.map((label) => label.chartId).sort().join(','),
        }),
  )

  const widthPt = info.pageSizePt?.width ?? expected.width
  const heightPt = info.pageSizePt?.height ?? expected.height
  const clipped = pages.reduce((total, page) => total + clippedWordCount(page, widthPt, heightPt), 0)
  checks.push(
    pages.length > 0 && clipped === 0
      ? passed('clipping', { pages: pages.length, clipped_words: 0 })
      : failed('clipping', 'clipping', { pages: pages.length, clipped_words: clipped }),
  )

  const snapshotSha = captured.snapshot === null ? null : sha256Bytes(new TextEncoder().encode(captured.snapshot))
  // The snapshot always comes from `pdfinfo -custom` now that the object-graph
  // fallback is retired (task 085), so the source is the real interface.
  const snapshotDetail = { source: 'pdfinfo_custom', bytes: captured.snapshot === null ? null : new TextEncoder().encode(captured.snapshot).length, sha256: snapshotSha }
  checks.push(
    snapshotSha === null
      ? failed('snapshot', 'snapshot_missing', snapshotDetail)
      : snapshotSha === layout.snapshotSha256
        ? passed('snapshot', snapshotDetail)
        : failed('snapshot', 'snapshot_mismatch', { ...snapshotDetail, expected_sha256: layout.snapshotSha256 }),
  )

  return checks
}

// ---------------------------------------------------------------------------
// The callable
// ---------------------------------------------------------------------------

function emptyArtifact(
  path: string,
  versions: PdfInspectionArtifactFacts['toolVersions'] = {},
): PdfInspectionArtifactFacts {
  return { path, fileSha256: null, fileBytes: null, pdfVersion: null, toolVersions: versions }
}

/** No measurement yet: every measured field is `null` until a tool reports it. */
function emptyMeasured(): PdfInspectionMeasuredFacts {
  return { pageCount: null, pageSizePt: null, landscape: null }
}

/** The fixed record that the raster type size is not measured by this inspection. */
const UNMEASURED_RASTER_TYPOGRAPHY: PdfInspectionRasterTypographyFacts = Object.freeze({
  status: PdfRasterTypographyStatuses.Unverified,
  measuredFontFloorPt: null,
  requiredGate: 'G-EXPORT',
})

function emptyLayout(): PdfInspectionLayoutFacts {
  return {
    pageCount: 0,
    pageSizePt: { width: 0, height: 0 },
    tolerancePt: 0,
    expectedFonts: [],
    expectedTextSha256: '',
    blocks: [],
    expectedLabels: [],
    snapshotSha256: '',
    snapshotBytes: 0,
  }
}

function emptyFonts(): PdfInspectionFontFacts {
  return { rows: [], embeddedFamilies: [], missingFamilies: [], unembedded: [] }
}

/** The checks that could not run, because the named tools are unavailable. */
export function skippedChecks(unavailable: readonly PdfInspectionUnavailable[]): PdfInspectionCheck[] {
  const required: Readonly<Record<PdfInspectionCheckName, PdfInspectionTool>> = {
    page_count: 'pdfinfo',
    page_geometry: 'pdfinfo',
    fonts_embedded: 'pdffonts',
    fonts_declared: 'pdffonts',
    fonts_set: 'pdffonts',
    text: 'pdftotext',
    labels: 'pdftotext',
    clipping: 'pdftotext',
    snapshot: 'pdfinfo',
  }
  const missing = new Set(unavailable.map((verdict) => verdict.tool))
  return PDF_INSPECTION_CHECKS.flatMap((name) => {
    const dependency = required[name]
    return missing.has(dependency)
      ? [{ name, status: PdfInspectionCheckStatuses.Skipped, detail: { tool: dependency } } satisfies PdfInspectionCheck]
      : []
  })
}

/** Parse an `*.expect.json`; `null` when it is not a valid expectation document. */
export function parsePdfExpectation(text: string): PdfInspectionLayoutFacts | null {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    return null
  }
  if (parsed === null || typeof parsed !== 'object') return null
  const document = parsed as Record<string, unknown>
  const size = document.page_size_pt as { width?: unknown; height?: unknown } | undefined
  if (document.format !== 1 || typeof document.page_count !== 'number' || size === undefined) return null
  if (typeof size.width !== 'number' || typeof size.height !== 'number') return null
  if (typeof document.snapshot_sha256 !== 'string') return null
  const blocks = Array.isArray(document.blocks) ? document.blocks : []
  const labels = Array.isArray(document.expected_labels) ? document.expected_labels : []
  return {
    pageCount: document.page_count,
    pageSizePt: { width: size.width, height: size.height },
    tolerancePt: typeof document.tolerance_pt === 'number' ? document.tolerance_pt : 1.5,
    expectedFonts: Array.isArray(document.expected_fonts) ? document.expected_fonts.map(String) : [],
    expectedTextSha256: typeof document.expected_text_sha256 === 'string' ? document.expected_text_sha256 : '',
    blocks: blocks.flatMap((entry) => {
      if (entry === null || typeof entry !== 'object') return []
      const block = entry as Record<string, unknown>
      if (typeof block.page !== 'number' || typeof block.text_sha256 !== 'string') return []
      return [{
        page: block.page,
        kind: typeof block.kind === 'string' ? block.kind : 'unknown',
        textSha256: block.text_sha256,
        labelPt: typeof block.label_pt === 'number' ? block.label_pt : null,
      }]
    }),
    expectedLabels: labels.flatMap((entry) => {
      if (entry === null || typeof entry !== 'object') return []
      const label = entry as Record<string, unknown>
      if (typeof label.label_sha256 !== 'string') return []
      return [{
        chartId: typeof label.chart_id === 'string' ? label.chart_id : '',
        labelPt: typeof label.label_pt === 'number' ? label.label_pt : null,
        labelSha256: label.label_sha256,
      }]
    }),
    snapshotSha256: document.snapshot_sha256,
    snapshotBytes: typeof document.snapshot_bytes === 'number' ? document.snapshot_bytes : 0,
  }
}

function refusal(
  reason: PdfInspectionRefusalReason,
  artifact: PdfInspectionArtifactFacts,
  layout: PdfInspectionLayoutFacts,
  measured: PdfInspectionMeasuredFacts = emptyMeasured(),
): PdfInspectionReport {
  return {
    kind: 'pdf',
    outcome: PdfInspectionOutcomes.Refusal,
    reason,
    message: PDF_INSPECTION_REFUSAL_MESSAGES[reason],
    artifact,
    measured,
    fonts: emptyFonts(),
    layoutExpected: layout,
    rasterTypography: UNMEASURED_RASTER_TYPOGRAPHY,
    checks: [],
  }
}

/** The refusal for an evidence destination that resolves to an input (task 091). */
function aliasRefusal(role: InspectionInputRole, artifact: PdfInspectionArtifactFacts): PdfInspectionReport {
  return {
    ...refusal('evidence_aliases_input', artifact, emptyLayout()),
    message: evidenceAliasMessage(role),
  }
}

/**
 * Read one input under its ceiling.
 *
 * The port is told the ceiling, so it can stop at the ceiling plus one byte
 * instead of loading a hostile file. A read that returns more than one byte past
 * the ceiling is a port contract violation and is treated as oversized, never
 * truncated into a silent pass. The reported byte count is the truncated length,
 * which is the only size this module ever sees for an oversized file.
 */
function readBounded(
  files: PdfInspectionFiles,
  path: string,
  ceiling: number,
  tooLarge: PdfInspectionRefusalReason,
  unreadable: PdfInspectionRefusalReason,
): { ok: true; bytes: Uint8Array } | { ok: false; reason: PdfInspectionRefusalReason; bytes: number | null } {
  let bytes: Uint8Array | null
  try {
    bytes = files.read(path, ceiling)
  } catch {
    return { ok: false, reason: unreadable, bytes: null }
  }
  if (bytes === null) return { ok: false, reason: unreadable, bytes: null }
  // Refuse before the bytes are parsed: one byte past the ceiling is already too large.
  if (bytes.length > ceiling) return { ok: false, reason: tooLarge, bytes: bytes.length }
  return { ok: true, bytes }
}

/**
 * Inspect one exported dashboard PDF against its plan's expectation.
 *
 * Never throws for an artifact defect and never throws for a missing tool: an
 * unreadable file, an oversized file, a malformed or oversized expectation, a
 * wrong page count, a non-embedded font, clipped or missing text and a snapshot
 * mismatch are typed outcomes. Only an unwritable evidence path raises.
 *
 * An evidence destination that resolves to the PDF or the expectation is refused
 * before any tool runs and before any write, so neither an unavailable verdict
 * nor a refusal can destroy an input (task 091).
 */
export function inspectManagedDashboardPdf(input: PdfInspectionInput, engine: PdfInspectionEngine): PdfInspectionReport {
  const inputs = inspectionInputs(input)
  const aliased = input.evidencePath === undefined ? null : aliasedInput(input.evidencePath, inputs)
  if (aliased !== null) return aliasRefusal(aliased, emptyArtifact(input.pdfPath, engine.versions))

  const report = classify(input, engine)
  if (input.evidencePath !== undefined) {
    try {
      engine.files.writeText(input.evidencePath, `${JSON.stringify(pdfInspectionEvidence(report), null, 2)}\n`, inputs)
    } catch (error) {
      // The port resolves identities this module cannot (a relative spelling, a
      // link). Its typed refusal is the same verdict as the exact-path guard.
      const role = evidenceAliasRole(error)
      if (role !== null) return aliasRefusal(role, report.artifact)
      throw error
    }
  }
  return report
}

/** The files this request compares, in the roles an evidence destination may alias. */
function inspectionInputs(input: PdfInspectionInput): readonly InspectionInput[] {
  return [
    { path: input.pdfPath, role: 'the inspected PDF' },
    { path: input.expectationPath, role: InspectionInputRoles.Expectation },
  ]
}

function classify(input: PdfInspectionInput, engine: PdfInspectionEngine): PdfInspectionReport {
  const artifact = emptyArtifact(input.pdfPath, engine.versions)
  const pdf = readBounded(engine.files, input.pdfPath, INSPECTED_PDF_MAX_BYTES, 'pdf_too_large', 'unreadable_pdf')
  if (!pdf.ok) {
    // An oversized PDF still records the truncated size the port returned, so the
    // refusal is evidence rather than a bare error.
    if (pdf.reason === 'pdf_too_large') artifact.fileBytes = pdf.bytes
    return refusal(pdf.reason, artifact, emptyLayout())
  }
  artifact.fileSha256 = sha256Bytes(pdf.bytes)
  artifact.fileBytes = pdf.bytes.length
  artifact.pdfVersion = pdfHeaderVersion(pdf.bytes)
  if (artifact.pdfVersion === null) return refusal('not_pdf', artifact, emptyLayout())

  const expectation = readBounded(
    engine.files,
    input.expectationPath,
    INSPECTED_PDF_MAX_EXPECTATION_BYTES,
    'expectation_too_large',
    'unreadable_expectation',
  )
  if (!expectation.ok) return refusal(expectation.reason, artifact, emptyLayout())
  const layout = parsePdfExpectation(new TextDecoder().decode(expectation.bytes))
  if (layout === null) return refusal('malformed_expectation', artifact, emptyLayout())

  const captured = capture(input.pdfPath, engine)
  if (!('text' in captured)) {
    return {
      kind: 'pdf',
      outcome: PdfInspectionOutcomes.Unavailable,
      unavailable: captured,
      artifact,
      measured: emptyMeasured(),
      fonts: emptyFonts(),
      layoutExpected: layout,
      rasterTypography: UNMEASURED_RASTER_TYPOGRAPHY,
      checks: skippedChecks([captured]),
    }
  }

  const measured: PdfInspectionMeasuredFacts = {
    pageCount: captured.info.pages,
    pageSizePt: captured.info.pageSizePt,
    landscape: captured.info.pageSizePt === null ? null : captured.info.pageSizePt.width > captured.info.pageSizePt.height,
  }
  if (captured.info.pdfVersion !== null) artifact.pdfVersion = captured.info.pdfVersion
  const checks = evaluatePdfChecks(captured, layout)
  const firstFailure = checks.find((entry) => entry.status === PdfInspectionCheckStatuses.Fail)
  const outcome = firstFailure === undefined ? PdfInspectionOutcomes.Pass : PdfInspectionOutcomes.Refusal
  return {
    kind: 'pdf',
    outcome,
    ...(firstFailure?.reason === undefined
      ? {}
      : { reason: firstFailure.reason, message: PDF_INSPECTION_REFUSAL_MESSAGES[firstFailure.reason] }),
    artifact,
    measured,
    fonts: fontFacts(captured.fonts, layout.expectedFonts),
    layoutExpected: layout,
    rasterTypography: UNMEASURED_RASTER_TYPOGRAPHY,
    checks,
  }
}
