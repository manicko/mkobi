/**
 * The independent dashboard PDF export inspector (task 085).
 *
 * One callable reads an exported dashboard PDF and the expectation its plan
 * produced, runs the Poppler tools over the file and reports whether the
 * artifact is the export the dashboard intended.
 *
 * Independence (plan 38 §4.8 (c)). Nothing from the export path is imported
 * here: every fact comes from Poppler's own output, parsed by
 * `pdfPopplerOutput.ts`, with a raw-bytes fallback (`pdfInlineInfo.ts`) for the
 * snapshot value when Poppler does not print the custom info key. The planner and
 * the encoder are used by the *fixture generator* only.
 *
 * Typed unavailability (plan 38 §6). Poppler is absent from this host and from
 * every image the repository builds, so a missing tool is the ordinary case: the
 * report says `unavailable`, names the tool and the reason, marks the checks that
 * needed it `skipped` and never claims a pass.
 *
 * Sanitized evidence. The report carries digests, byte counts, the page box, the
 * font rows and per-check verdicts. It never carries a dashboard label, a caption,
 * a snapshot body or a `queryIdentity` value. The evidence record is never
 * written over an input: a destination that resolves to the PDF or the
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
  pdfInspectionEvidence,
  type PdfInspectionArtifactFacts,
  type PdfInspectionCheck,
  type PdfInspectionCheckName,
  type PdfInspectionFontFacts,
  type PdfInspectionFontRow,
  type PdfInspectionLayoutFacts,
  type PdfInspectionRefusalReason,
  type PdfInspectionReport,
  type PdfInspectionTool,
  type PdfInspectionUnavailable,
  type PdfInspectionUnavailableReason,
} from './pdfInspectionEvidence.ts'
import { readInlineInfoValue, type Inflate } from './pdfInlineInfo.ts'
import {
  fontFamily,
  parsePdfBbox,
  parsePdfFonts,
  parsePdfInfo,
  type PdfBboxPage,
  type PdfInfoFacts,
} from './pdfPopplerOutput.ts'

export type { PdfInspectionReport }

/** The document-information key the dashboard PDF carries its snapshot under. */
export const INSPECTED_PDF_SNAPSHOT_KEY = 'mkobi.export.snapshot.v1' as const

/** The content margin of the A3 landscape page, from the export contract. */
export const INSPECTED_PDF_MARGIN_PT = 24 as const

/** What one tool run produced, or why it could not run. */
export type PdfToolRun =
  | { ok: true; stdout: string }
  | { ok: false; reason: PdfInspectionUnavailableReason; exitCode?: number }

/** The process surface the inspector reads; no process is spawned here. */
export interface PdfInspectionToolRunner {
  /** Run `tool` with `args` and return its stdout. */
  run: (tool: PdfInspectionTool, args: readonly string[]) => PdfToolRun
}

/** The file surface the inspector reads and writes. */
export interface PdfInspectionFiles {
  read: (path: string) => Uint8Array | null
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
  /** Decompress a `FlateDecode` stream; `node:zlib` at the entry point. */
  inflate: Inflate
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
  /** The decoded snapshot the artifact carries, or `null` when it carries none. */
  snapshot: string | null
  /** Which read produced the snapshot value. */
  metadataSource: 'pdfinfo' | 'inline'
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
  pdfinfo: (path) => [path],
  pdffonts: (path) => [path],
  pdftotext: (path) => ['-raw', path, '-'],
  pdftotext_bbox: (path) => ['-bbox-layout', path, '-'],
})

/**
 * Collect the raw tool output for one PDF and its parsed form.
 *
 * Returns the first typed unavailability instead of a partial capture: a report
 * built from two of three tools would be indistinguishable from a pass.
 */
function capture(
  pdf: Uint8Array,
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

  const printed = info.info[INSPECTED_PDF_SNAPSHOT_KEY]
  const snapshot = printed ?? readInlineInfoValue(pdf, INSPECTED_PDF_SNAPSHOT_KEY, engine.inflate)
  return {
    info,
    fonts,
    pages: bbox.pages,
    text,
    snapshot,
    metadataSource: printed === undefined ? 'inline' : 'pdfinfo',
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
  artifact: PdfInspectionArtifactFacts,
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
  const geometryDetail = {
    width_pt: info.pageSizePt?.width ?? null,
    height_pt: info.pageSizePt?.height ?? null,
    expected_width_pt: expected.width,
    expected_height_pt: expected.height,
    tolerance_pt: layout.tolerancePt,
    landscape,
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

  const lines = captured.text.split(/\r?\n/).map((line) => line.trim()).filter((line) => line.length > 0)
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
  const snapshotDetail = { source: captured.metadataSource, bytes: captured.snapshot === null ? null : new TextEncoder().encode(captured.snapshot).length, sha256: snapshotSha }
  checks.push(
    snapshotSha === null
      ? failed('snapshot', 'snapshot_missing', snapshotDetail)
      : snapshotSha === layout.snapshotSha256
        ? passed('snapshot', snapshotDetail)
        : failed('snapshot', 'snapshot_mismatch', { ...snapshotDetail, expected_sha256: layout.snapshotSha256 }),
  )

  // The artifact facts are carried in the report's own block; the parameter is
  // accepted so callers cannot forget to measure the file before checking it.
  void artifact
  return checks
}

// ---------------------------------------------------------------------------
// The callable
// ---------------------------------------------------------------------------

function emptyArtifact(
  path: string,
  versions: PdfInspectionArtifactFacts['toolVersions'] = {},
): PdfInspectionArtifactFacts {
  return { path, fileSha256: null, fileBytes: null, pdfVersion: null, pageCount: null, pageSizePt: null, toolVersions: versions }
}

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
): PdfInspectionReport {
  return {
    kind: 'pdf',
    outcome: PdfInspectionOutcomes.Refusal,
    reason,
    message: PDF_INSPECTION_REFUSAL_MESSAGES[reason],
    artifact,
    fonts: emptyFonts(),
    layoutExpected: layout,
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
 * Inspect one exported dashboard PDF against its plan's expectation.
 *
 * Never throws for an artifact defect and never throws for a missing tool: an
 * unreadable file, a malformed expectation, a wrong page count, a non-embedded
 * font, clipped or missing text and a snapshot mismatch are typed outcomes. Only
 * an unwritable evidence path raises.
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
  const pdf = (() => {
    try {
      return engine.files.read(input.pdfPath)
    } catch {
      return null
    }
  })()
  if (pdf === null) return refusal('unreadable_pdf', emptyArtifact(input.pdfPath, engine.versions), emptyLayout())

  const artifact = emptyArtifact(input.pdfPath, engine.versions)
  artifact.fileSha256 = sha256Bytes(pdf)
  artifact.fileBytes = pdf.length
  artifact.pdfVersion = pdfHeaderVersion(pdf)
  if (artifact.pdfVersion === null) return refusal('not_pdf', artifact, emptyLayout())

  const expectationText = (() => {
    try {
      return engine.files.read(input.expectationPath)
    } catch {
      return null
    }
  })()
  if (expectationText === null) return refusal('unreadable_expectation', artifact, emptyLayout())
  const layout = parsePdfExpectation(new TextDecoder().decode(expectationText))
  if (layout === null) return refusal('malformed_expectation', artifact, emptyLayout())

  const captured = capture(pdf, input.pdfPath, engine)
  if (!('text' in captured)) {
    return {
      kind: 'pdf',
      outcome: PdfInspectionOutcomes.Unavailable,
      unavailable: captured,
      artifact,
      fonts: emptyFonts(),
      layoutExpected: layout,
      checks: skippedChecks([captured]),
    }
  }

  artifact.pageCount = captured.info.pages
  artifact.pageSizePt = captured.info.pageSizePt
  if (captured.info.pdfVersion !== null) artifact.pdfVersion = captured.info.pdfVersion
  const checks = evaluatePdfChecks(captured, artifact, layout)
  const firstFailure = checks.find((entry) => entry.status === PdfInspectionCheckStatuses.Fail)
  const outcome = firstFailure === undefined ? PdfInspectionOutcomes.Pass : PdfInspectionOutcomes.Refusal
  return {
    kind: 'pdf',
    outcome,
    ...(firstFailure?.reason === undefined
      ? {}
      : { reason: firstFailure.reason, message: PDF_INSPECTION_REFUSAL_MESSAGES[firstFailure.reason] }),
    artifact,
    fonts: fontFacts(captured.fonts, layout.expectedFonts),
    layoutExpected: layout,
    checks,
  }
}
