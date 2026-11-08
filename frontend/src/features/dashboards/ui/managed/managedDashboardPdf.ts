/**
 * Lazy browser PDF encoder for the managed V2 dashboard (task 010, plan 26
 * §DV2-4C).
 *
 * This module is the production `encode` port of 005's callable export command:
 * `(request: ManagedExportPdfRequest) => Promise<Blob>`. It turns 009's accepted
 * page plan plus 007's in-memory chart images into a pdfmake document definition
 * and encodes it with the bundled Roboto fonts, in the browser, on demand.
 *
 * Contract (plan 26 L667; task 010; research-007-010 Q2):
 *
 * - **Plan, do not re-lay-out.** Page structure, block order, fitted image sizes
 *   and caption lines come from 009 verbatim. This module never re-measures or
 *   re-flows them; it only maps them to PDF content.
 * - **One shared projection.** The snapshot comes from 004 and is embedded by
 *   {@link MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY} as the exact captured string.
 *   It is never re-serialized, so the PDF and the PNG `iTXt` chunk carry
 *   byte-identical metadata.
 * - **Text stays text.** Headings, captions, status text and context lines are
 *   plain string leaves marked `noWrap`, so a reader can extract them and a
 *   written caption line is never re-wrapped by the layout engine.
 * - **Bundled fonts only.** The document declares the Roboto family that
 *   `pdfmake/build/vfs_fonts` registers; no CDN, URL or server font is accepted.
 * - **Glyph refusal before encode.** Every document string — headings, captions,
 *   status text, context lines and the snapshot metadata — is checked against the
 *   **format-4 Unicode cmap** of both bundled weights ("format 4, as shipped":
 *   the published Roboto carries no format-12 subtable). One uncovered codepoint
 *   refuses the whole document with that codepoint, so nothing is ever written
 *   with a missing glyph. The check runs on the bundled font bytes themselves —
 *   after the lazy load, before `createPdf` — and costs no byte of a document.
 * - **Lazy import.** `pdfmake/build/pdfmake` and `pdfmake/build/vfs_fonts` are
 *   imported with `import()` on the **first** encode that needs them, behind the
 *   injected {@link ManagedPdfMakeLoader} port, so the PDF chunk and its ~855 kB
 *   font bundle stay out of the dashboard's initial graph. Every refusal that
 *   needs neither a plan nor fonts is reported without loading anything.
 * - **No partial document.** Any builder, load, glyph or encode failure returns
 *   a typed {@link ManagedPdfFailure} without bytes.
 * - **Error channel.** 005's `encode` port is `Promise<Blob>`, so 011 wires
 *   {@link managedDashboardPdfBlobPort}: a success resolves the blob and a
 *   refusal rejects with {@link ManagedPdfRefusalError} carrying the typed
 *   failure, which 005 reports as `encode_failed` without bytes. The typed
 *   {@link createManagedDashboardPdfEncoder} contract stays available to a
 *   headless caller that wants to read the exact failure.
 *
 * Client-side only: `pdfmake`'s Node 20 requirement (`engines.node >= 20`) is a
 * build-time constraint satisfied by the frontend Docker builder, never a runtime
 * dependency of the browser bundle.
 */

import type { DashboardPackageBinding } from '../../../../shared/types/api.types'
import type { ManagedExportPdfRequest } from '../../model/managedDashboardExport'
import {
  MANAGED_EXPORT_SNAPSHOT_KEY,
  type ManagedExportSnapshotV1,
} from '../../model/managedDashboardExportSnapshot'
import {
  MANAGED_PDF_CHART_GAP_PT,
  MANAGED_PDF_DOCUMENT_TITLE,
  MANAGED_PDF_LIMITS,
  MANAGED_PDF_PAGE,
  MANAGED_PDF_TYPE,
  managedPdfSnapshotContext,
  planManagedPdfPages,
  type ManagedPdfChartBlock,
  type ManagedPdfChartGeometry,
  type ManagedPdfPage,
  type ManagedPdfStatusBlock,
  type ManagedPdfPagePlan,
} from '../../model/managedDashboardPdfPlan'

export { MANAGED_PDF_PAGE, MANAGED_PDF_TYPE }

/** The document-info key both artifacts address the shared projection by (004's key). */
export const MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY: string = MANAGED_EXPORT_SNAPSHOT_KEY

/**
 * The logical size every figure of a document is rendered at (plan 26: the same
 * `scale: 2` adapter as PNG), viewport-independent.
 */
export const MANAGED_PDF_VIEWPORT = Object.freeze({ width: 1600, height: 650 })

/** The fill of a non-drawable position's status card. */
export const MANAGED_PDF_PANEL_FILL = '#f3f5f8'

/**
 * Every character PDF text cannot carry: C0/C1 controls (which pdfmake cannot
 * draw, including a lone `\n`) and unassigned codepoints. Matched *per
 * codepoint* on a string that is already split into code points.
 */
export const MANAGED_PDF_GLYPH_FILTER = /\p{Cc}|\p{Cn}/u

// ---------------------------------------------------------------------------
// Public shapes
// ---------------------------------------------------------------------------

/** One leaf of pdfmake content: text or an image. */
export interface ManagedPdfContentLeaf {
  text?: string
  image?: string
  fit?: readonly [number, number]
  fontSize?: number
  bold?: boolean
  fillColor?: string
  noWrap?: boolean
  preserveLeadingSpaces?: boolean
  lineHeight?: number
  margin?: readonly number[]
  [property: string]: unknown
}

/**
 * One planned page. pdfmake 0.3.13 accepts a page as a `stack` of leaves and
 * rejects a bare `{ content }` node (`Unrecognized document structure`), so the
 * vertical order of a page is modelled as `stack` and this type has no other
 * container shape.
 */
export interface ManagedPdfPageNode {
  stack: ManagedPdfContentLeaf[]
  /** The page explicitly starts a new PDF page; absent on the first page. */
  [property: string]: unknown
}

/** The narrow doc-definition subset this adapter produces and reads. */
export interface ManagedPdfDocDefinition {
  pageSize: 'A3'
  pageOrientation: typeof MANAGED_PDF_PAGE.orientation
  pageMargins: number
  info: Record<string, string>
  defaultStyle: { font: 'Roboto'; fontSize: number; lineHeight: number }
  images: Record<string, string>
  content: ManagedPdfPageNode[]
}

/** The one error a caller must handle; a setup problem, not a data refusal. */
export class ManagedPdfError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'ManagedPdfError'
  }
}

/** Every reason the builder or the encoder can refuse a document. */
export type ManagedPdfFailureReason =
  | 'missing_image'
  | 'duplicate_image'
  | 'unexpected_image'
  | 'external_image'
  | 'missing_glyph'
  | 'invalid_viewport'
  | 'page_limit'
  | 'plan_refused'
  | 'load_failed'
  | 'encode_failed'

const FAILURE_MESSAGES: Record<ManagedPdfFailureReason, string> = {
  missing_image: 'A chart of the dashboard has no image yet, so the PDF was cancelled.',
  duplicate_image: 'A chart image was reported twice, so the PDF was cancelled.',
  unexpected_image: 'An image outside this dashboard was offered for the PDF, so it was cancelled.',
  external_image: 'The PDF accepts only in-memory chart images, so it was cancelled.',
  missing_glyph: 'The dashboard uses characters the bundled font cannot draw, so the PDF was cancelled.',
  invalid_viewport: 'The requested chart size cannot be exported as a PDF.',
  page_limit: 'The dashboard needs more pages than an export may contain.',
  plan_refused: 'The dashboard layout cannot be placed on readable export pages, so the PDF was cancelled.',
  load_failed: 'The PDF writer could not be loaded. Try the export again.',
  encode_failed: 'The PDF file could not be written.',
}

/** The actionable refusal returned instead of a document. */
export interface ManagedPdfFailure {
  ok: false
  reason: ManagedPdfFailureReason
  message: string
  /** The chart ids the refusal concerns, when it concerns positions. */
  chartIds: readonly string[]
  /** The uncovered code points, for `missing_glyph`. */
  codepoints: readonly number[]
}

/** The encoded document, or the typed refusal that replaced it. */
export type ManagedPdfEncodeResult = { ok: true; blob: Blob } | ManagedPdfFailure

function failure(
  reason: ManagedPdfFailureReason,
  chartIds: readonly string[] = [],
  codepoints: readonly number[] = [],
): ManagedPdfFailure {
  return Object.freeze({
    ok: false as const,
    reason,
    message: FAILURE_MESSAGES[reason],
    chartIds: Object.freeze([...chartIds]),
    codepoints: Object.freeze([...codepoints]),
  })
}

/** Whether a builder or encoder outcome is a refusal. */
export function isManagedPdfFailure(value: unknown): value is ManagedPdfFailure {
  return typeof value === 'object' && value !== null && (value as { ok?: unknown }).ok === false
}

// ---------------------------------------------------------------------------
// Font cmap coverage
// ---------------------------------------------------------------------------

/** The character coverage one bundled font face declares in its `cmap` table. */
export interface ManagedPdfFontCoverage {
  /** Always 4: "format 4, as shipped" — the published Roboto has no format-12 subtable. */
  format: 4
  platformId: number
  encodingId: number
  codepoints: ReadonlySet<number>
}

function readU16(view: DataView, offset: number): number {
  return view.getUint16(offset, false)
}

function readU32(view: DataView, offset: number): number {
  return view.getUint32(offset, false)
}

/** One parsed format-4 subtable, addressed in its own byte-relative arrays. */
interface Format4Segments {
  endCodes: readonly number[]
  startCodes: readonly number[]
  idDeltas: readonly number[]
  idRangeOffsets: readonly number[]
  /** Byte offset of the subtree's `idRangeOffset` array, needed for glyph lookups. */
  idRangeOffsetsOffset: number
  view: DataView
}

/** The glyph id one format-4 segment yields for `codepoint`; 0 is the missing glyph. */
function glyphId(segments: Format4Segments, index: number, codepoint: number): number {
  const { startCodes, idDeltas, idRangeOffsets } = segments
  const delta = idDeltas[index]
  if (idRangeOffsets[index] === 0) return (codepoint + delta) & 0xffff
  const address = segments.idRangeOffsetsOffset + index * 2 +
    idRangeOffsets[index] + (codepoint - startCodes[index]) * 2
  const mapped = readU16(segments.view, address)
  return mapped === 0 ? 0 : (mapped + delta) & 0xffff
}

/**
 * Collect every code point with a non-zero glyph in one format-4 subtable.
 *
 * The format-4 encoding addresses a whole 16-bit code space through
 * `endCode`/`startCode`/`idDelta`/`idRangeOffset` segments; a code point maps to
 * glyph 0 — "missing glyph" — when it is outside the segments or its glyph id
 * resolves to 0, so both are excluded. Code points are visited in segment order
 * (segments are sorted by `endCode`), and each run is bounded by its segment's
 * `endCode`, so the scan is a single pass over the declared character runs. A
 * supplementary (non-BMP) character has no format-4 entry and is therefore
 * always uncovered, which is exactly the "format 4, as shipped" behaviour this
 * module documents.
 */
function format4Codepoints(
  view: DataView,
  subtable: number,
  platformId: number,
  encodingId: number,
): ManagedPdfFontCoverage {
  const length = readU16(view, subtable + 2)
  const endCodesOffset = subtable + 14
  const segmentCount = readU16(view, subtable + 6) / 2
  const startCodesOffset = endCodesOffset + segmentCount * 2 + 2
  const idDeltaOffset = startCodesOffset + segmentCount * 2
  const idRangeOffsetsOffset = idDeltaOffset + segmentCount * 2
  if (idRangeOffsetsOffset + segmentCount * 2 > subtable + length) {
    throw new ManagedPdfError('The bundled font declares a truncated format-4 cmap table.')
  }

  const segments: Format4Segments = {
    view,
    endCodes: Array.from({ length: segmentCount }, (_, index) => readU16(view, endCodesOffset + index * 2)),
    startCodes: Array.from({ length: segmentCount }, (_, index) => readU16(view, startCodesOffset + index * 2)),
    idDeltas: Array.from({ length: segmentCount }, (_, index) => readU16(view, idDeltaOffset + index * 2)),
    idRangeOffsets: Array.from({ length: segmentCount }, (_, index) => readU16(view, idRangeOffsetsOffset + index * 2)),
    idRangeOffsetsOffset,
  }

  const codepoints = new Set<number>()
  segments.endCodes.forEach((end, index) => {
    const start = segments.startCodes[index]
    const runEnd = Math.min(end, 0xffff)
    for (let codepoint = start; codepoint <= runEnd; codepoint += 1) {
      if (glyphId(segments, index, codepoint) !== 0) codepoints.add(codepoint)
    }
  })
  return Object.freeze({ format: 4 as const, platformId, encodingId, codepoints })
}

/**
 * Parse a TrueType font's Unicode cmap **format 4** subtable.
 *
 * The bundled Roboto ships only format-4 subtables (platform 3, encoding 1 among
 * them), which is the entire character space pdfmake can address for this
 * family; a format-12 subtable does not exist in the published Font files, so
 * this parser deliberately implements exactly that format and says so.
 */
export function parsePdfFontCmapFormat4(
  data: ArrayBuffer | ArrayBufferView,
  options: { platformId?: number; encodingId?: number } = {},
): ManagedPdfFontCoverage {
  const view = ArrayBuffer.isView(data)
    ? new DataView(data.buffer, data.byteOffset, data.byteLength)
    : new DataView(data)
  if (view.byteLength < 12) throw new ManagedPdfError('The bundled font is too short to be a TrueType file.')
  const tag = String.fromCharCode(
    view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3),
  )
  if (tag !== '\u0000\u0001\u0000\u0000' && tag !== 'true' && tag !== 'ttcf') {
    throw new ManagedPdfError('The bundled font is not a TrueType font.')
  }
  const tables = readU16(view, 4)
  let cmap = -1
  for (let index = 0; index < tables; index += 1) {
    const record = 12 + index * 16
    const tableTag = String.fromCharCode(
      view.getUint8(record), view.getUint8(record + 1), view.getUint8(record + 2), view.getUint8(record + 3),
    )
    if (tableTag === 'cmap') cmap = readU32(view, record + 8)
  }
  if (cmap < 0) throw new ManagedPdfError('The bundled font has no cmap table.')

  const platformId = options.platformId ?? 3
  const encodingId = options.encodingId ?? 1
  const count = readU16(view, cmap + 2)
  let chosen = -1
  for (let index = 0; index < count; index += 1) {
    const record = cmap + 4 + index * 8
    if (readU16(view, record) === platformId && readU16(view, record + 2) === encodingId) {
      chosen = cmap + readU32(view, record + 4)
    }
  }
  if (chosen < 0) {
    throw new ManagedPdfError('The bundled font has no Unicode cmap subtable.')
  }
  const format = readU16(view, chosen)
  if (format !== 4) {
    throw new ManagedPdfError(`The bundled font cmap format ${format} is not the format-4 space this encoder covers.`)
  }
  return format4Codepoints(view, chosen, platformId, encodingId)
}

/**
 * Every code point of `value` the coverage cannot draw, unique and in first-seen
 * order. A supplementary character is split into its two surrogate code units —
 * exactly how it arrives in a JavaScript string — and both are reported, because
 * a format-4 space cannot map either of them.
 */
export function missingPdfGlyphs(
  value: string,
  coverage: Pick<ManagedPdfFontCoverage, 'codepoints'>,
): number[] {
  const missing: number[] = []
  const seen = new Set<number>()
  const report = (codepoint: number): void => {
    if (seen.has(codepoint)) return
    seen.add(codepoint)
    missing.push(codepoint)
  }
  for (const character of value) {
    const codepoint = character.codePointAt(0) as number
    if (codepoint <= 0xffff) {
      if (!coverage.codepoints.has(codepoint)) report(codepoint)
      continue
    }
    const supplementary = codepoint - 0x10000
    for (const unit of [0xd800 + (supplementary >> 10), 0xdc00 + (supplementary & 0x3ff)]) {
      if (!coverage.codepoints.has(unit)) report(unit)
    }
  }
  return missing
}

/** The union coverage of the bundled weights; the encoder checks every document string against it. */
function unionCoverage(
  regular: ManagedPdfFontCoverage,
  medium: ManagedPdfFontCoverage,
): { platformId: number; encodingId: number; codepoints: ReadonlySet<number> } {
  const codepoints = new Set<number>(regular.codepoints)
  for (const codepoint of medium.codepoints) codepoints.add(codepoint)
  return { platformId: regular.platformId, encodingId: regular.encodingId, codepoints }
}

// ---------------------------------------------------------------------------
// Document definition
// ---------------------------------------------------------------------------

/** One page planned by 009, with the rendered image of every chart block. */
export interface ManagedPdfDefinitionInput {
  plan: ManagedPdfPagePlan
  snapshot: ManagedExportSnapshotV1
  /** 007's in-memory PNG data URLs: a chart-id map, or 005's ordered image list. */
  images: ReadonlyMap<string, string> | readonly { chartId: string; dataUrl: string }[]
}

const PNG_DATA_URL = /^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/

/** `Object.prototype.toString` tag; realm- and instrumenter-safe unlike `instanceof`. */
function isTag(value: unknown, tag: string): boolean {
  return value !== null && typeof value === 'object' && Object.prototype.toString.call(value) === `[object ${tag}]`
}

/**
 * Read the rendered images as a plain chart-id map.
 *
 * 005 hands the encoder a `readonly ManagedExportPdfImage[]`; a headless caller
 * may hand a map instead. Both are accepted and told apart by their own `forEach`,
 * because `instanceof Map` can reject a value that crossed a module boundary.
 */
function readImageMap(images: ManagedPdfDefinitionInput['images']): Map<string, string> {
  const entries = new Map<string, string>()
  const asMap = images as ReadonlyMap<string, string>
  if (typeof asMap.forEach === 'function' && !isTag(images, 'Array')) {
    asMap.forEach((dataUrl, chartId) => entries.set(chartId, dataUrl))
    return entries
  }
  for (const image of images as readonly { chartId: string; dataUrl: string }[]) {
    entries.set(image.chartId, image.dataUrl)
  }
  return entries
}

const TITLE_STYLE = Object.freeze({ fontSize: MANAGED_PDF_TYPE.titlePt, bold: true })
const CONTEXT_STYLE = Object.freeze({ fontSize: MANAGED_PDF_TYPE.contextPt })
const CAPTION_STYLE = Object.freeze({ fontSize: MANAGED_PDF_TYPE.chartLabelPt })

/** A caption/context line: plain text that pdfmake must never re-wrap. */
function textLeaf(text: string, style: Partial<ManagedPdfContentLeaf> = {}): ManagedPdfContentLeaf {
  return { text, noWrap: true, ...style }
}

/** A heading: its full declared text, wrapped by pdfmake rather than truncated. */
function headingLeaf(heading: string): ManagedPdfContentLeaf {
  return { ...textLeaf(heading, TITLE_STYLE), noWrap: false }
}

/** A fitted image leaf: the planner's exact size, uniform scale, never cropped. */
function imageLeaf(block: ManagedPdfChartBlock): ManagedPdfContentLeaf {
  return { image: block.position.chartId, fit: [block.image.widthPt, block.image.heightPt] }
}

/**
 * A status card: the state's own message in a filled panel, preceded by its
 * caption, both as separate plain leaves.
 *
 * A non-drawable position is never an empty image: it keeps its declared slot as
 * a filled panel whose text is extractable exactly like a caption. The caption
 * and the status are two leaves rather than one `\n`-joined string, because a
 * control character is not drawable by the bundled font and would refuse the
 * whole document.
 */
function statusCard(block: ManagedPdfStatusBlock): ManagedPdfContentLeaf[] {
  const card = {
    preserveLeadingSpaces: true,
    fontSize: MANAGED_PDF_TYPE.chartLabelPt,
    lineHeight: MANAGED_PDF_TYPE.lineHeight,
    fillColor: MANAGED_PDF_PANEL_FILL,
    margin: [MANAGED_PDF_CHART_GAP_PT, MANAGED_PDF_CHART_GAP_PT],
  }
  return [
    ...block.captionLines.map((line) => ({ text: line, noWrap: true, ...card })),
    ...block.statusLines.map((line) => ({ text: line, noWrap: true, ...card })),
  ]
}

/** The document-info title; the rendered page title is planned content, not this. */
const DOCUMENT_INFO_TITLE = 'Рынок и динамика — панель показателей'

/**
 * The content leaves of one planned page, in the plan's block order.
 *
 * The title, the full context and every caption were measured by the planner
 * into the page's height budget, so this function renders *exactly* the planned
 * content: each title/context/caption line becomes its own `noWrap` leaf at the
 * planned typography, and the encoder never appends a title or context it did
 * not plan (that would overflow the page the plan fitted) and never lets
 * pdfmake re-wrap a caption (that would overflow the caption's reserved space).
 */
function plannedPageLeaves(
  page: ManagedPdfPage,
  images: ReadonlyMap<string, string>,
): ManagedPdfContentLeaf[] {
  const leaves: ManagedPdfContentLeaf[] = []
  for (const block of page.blocks) {
    if (block.kind === 'title') {
      leaves.push(...block.lines.map((line) => textLeaf(line, TITLE_STYLE)))
      continue
    }
    if (block.kind === 'heading') {
      leaves.push(headingLeaf(block.heading))
      continue
    }
    if (block.kind === 'context') {
      leaves.push(...block.lines.map((line) => textLeaf(line, CONTEXT_STYLE)))
      continue
    }
    if (block.kind === 'status') {
      leaves.push(...statusCard(block))
      continue
    }
    const dataUrl = images.get(block.position.chartId)
    if (dataUrl === undefined) throw new ManagedPdfError(`No rendered image for chart ${block.position.chartId}.`)
    leaves.push(...block.captionLines.map((line) => textLeaf(line, CAPTION_STYLE)), imageLeaf(block))
  }
  return leaves
}

/** The refusal an unusable image map produces, or `null`. */
function imageRefusal(
  plan: ManagedPdfPagePlan,
  images: ReadonlyMap<string, string>,
): ManagedPdfFailure | null {
  const expected = new Set(
    plan.pages.flatMap((page) =>
      page.blocks.flatMap((block) => (block.kind === 'chart' ? [block.position.chartId] : [])),
    ),
  )
  for (const chartId of images.keys()) {
    if (!expected.has(chartId)) return failure('unexpected_image', [chartId])
  }
  for (const page of plan.pages) {
    for (const block of page.blocks) {
      if (block.kind !== 'chart') continue
      const dataUrl = images.get(block.position.chartId)
      if (dataUrl === undefined) return failure('missing_image', [block.position.chartId])
      if (!PNG_DATA_URL.test(dataUrl)) return failure('external_image', [block.position.chartId])
    }
  }
  return null
}

/**
 * Build pdfmake's document definition from the accepted page plan.
 *
 * Pure and synchronous: it reads the plan (already ordered, already fitted),
 * the frozen 004 snapshot and 007's in-memory images only. It never re-measures
 * text, never re-flows a page and never touches the DOM or `pdfmake`, so the
 * whole layout contract can be asserted headlessly. An image map that does not
 * describe exactly the plan's drawable positions, or any non-PNG data URL, is a
 * typed refusal rather than a document.
 *
 * The snapshot JSON is passed through as the captured `serialized` string: the
 * projection is frozen and this encoder must not produce a second encoding of it.
 */
export function managedPdfDocumentDefinition(input: ManagedPdfDefinitionInput): ManagedPdfDocDefinition | ManagedPdfFailure {
  // Read the map through its prototype so a value crossing a module (or test)
  // boundary is still recognised; instanceof is not reliable there.
  const images = readImageMap(input.images)
  const refusal = imageRefusal(input.plan, images)
  if (refusal) return refusal

  const registered: Record<string, string> = {}
  for (const [chartId, dataUrl] of images) registered[chartId] = dataUrl

  const content: ManagedPdfPageNode[] = []
  input.plan.pages.forEach((page, index) => {
    const leaves = plannedPageLeaves(page, images)
    // pdfmake 0.3.13 rejects a bare nested `{ content }` node as a page
    // (`Unrecognized document structure`) and accepts a `stack` of leaves, so
    // the planned vertical order of a page is its stack. Every page after the
    // first carries pdfmake's own `pageBreak`, so the boundary is explicit.
    content.push(index === 0 ? { stack: leaves } : { stack: leaves, pageBreak: 'before' })
  })

  return {
    pageSize: 'A3',
    pageOrientation: MANAGED_PDF_PAGE.orientation,
    pageMargins: MANAGED_PDF_PAGE.marginPt,
    info: Object.freeze({
      [MANAGED_DASHBOARD_PDF_SNAPSHOT_KEY]: input.snapshot.serialized,
      Title: DOCUMENT_INFO_TITLE,
    }),
    defaultStyle: Object.freeze({
      font: 'Roboto',
      fontSize: MANAGED_PDF_TYPE.bodyPt,
      lineHeight: MANAGED_PDF_TYPE.lineHeight,
    }),
    images: registered,
    content,
  }
}

// ---------------------------------------------------------------------------
// Glyph scan
// ---------------------------------------------------------------------------

/** Every string a document writes; the metadata string is attributed to no chart. */
interface LeafPosition {
  chartId: string | null
  text: string
}

/** The document strings the bundled font must be able to draw. */
function documentStrings(definition: ManagedPdfDocDefinition): LeafPosition[] {
  const positions: LeafPosition[] = Object.values(definition.info).map((text) => ({ chartId: null, text }))

  const walk = (value: unknown, chartId: string | null): void => {
    if (typeof value === 'string') {
      positions.push({ chartId, text: value })
      return
    }
    if (value === null || typeof value !== 'object') return
    if (isTag(value, 'Array')) {
      for (const entry of value as readonly unknown[]) walk(entry, chartId)
      return
    }
    const node = value as Record<string, unknown>
    // An image leaf names the chart whose caption/status text precedes it.
    const owner = typeof node.image === 'string' ? node.image : chartId
    for (const [key, entry] of Object.entries(node)) {
      if (key === 'image') continue
      walk(entry, owner)
    }
  }
  walk(definition.content, null)
  return positions
}

/**
 * Refuse a document whose text the bundled font cannot draw.
 *
 * The scan covers every heading, caption, status text, context line and the
 * snapshot metadata, against the union of the Regular and Medium cmaps. The
 * refusal names the chart a missing caption belongs to and the exact
 * codepoints, so the caller can report a precise error instead of shipping a
 * document with tofu glyphs.
 */
export function managedPdfGlyphRefusal(
  definition: ManagedPdfDocDefinition,
  coverage: Pick<ManagedPdfFontCoverage, 'codepoints'>,
  chartIdsByText: ReadonlyMap<string, string> = new Map(),
): ManagedPdfFailure | null {
  const codepoints = new Set<number>()
  const chartIds: string[] = []
  for (const leaf of documentStrings(definition)) {
    const missing = new Set(missingPdfGlyphs(leaf.text, coverage))
    // A control character is never drawable, whether or not a face maps it.
    for (const character of leaf.text) {
      if (MANAGED_PDF_GLYPH_FILTER.test(character)) missing.add(character.codePointAt(0) as number)
    }
    if (missing.size === 0) continue
    for (const codepoint of missing) codepoints.add(codepoint)
    const owner = leaf.chartId ?? chartIdsByText.get(leaf.text) ?? null
    if (owner !== null && !chartIds.includes(owner)) chartIds.push(owner)
  }
  if (codepoints.size === 0) return null
  return failure('missing_glyph', chartIds, [...codepoints])
}

// ---------------------------------------------------------------------------
// The encoder port
// ---------------------------------------------------------------------------

/** The pdfmake browser surface this module calls (see `src/pdfmake.d.ts`). */
export interface ManagedPdfMakeModule {
  addVirtualFileSystem(vfs: Record<string, string>): void
  createPdf(documentDefinition: object): { getBlob(): Promise<Blob> }
}

/** What a successful lazy load yields: the pdfmake surface and its font bundle. */
export interface ManagedPdfMakeBundle {
  pdfMake: ManagedPdfMakeModule
  fonts: Record<string, string>
}

/**
 * The injected lazy-import port; the ONLY seam a test replaces.
 *
 * Production loads `pdfmake/build/pdfmake` and `pdfmake/build/vfs_fonts` with
 * `import()`; both are UMD/CJS files, so Vite dev interop and the production
 * chunk may expose the value either as the namespace itself or as `.default`,
 * and both shapes are unwrapped here.
 */
export type ManagedPdfMakeLoader = () => Promise<ManagedPdfMakeBundle>

/** The callable surface this module exposes; the typed encoder 011 wraps for 005. */
export interface ManagedDashboardPdfEncoder {
  encode: (request: ManagedPdfEncodeRequest) => Promise<ManagedPdfEncodeResult>
}

/** Everything one encode needs: 005's request plus 009's accepted page plan. */
export interface ManagedPdfEncodeRequest extends ManagedExportPdfRequest {
  /** 009's accepted plan; absent means the encoder plans from the frozen snapshot itself. */
  plan?: ManagedPdfPagePlan
  /** The trusted binding whose declared layout the fallback plan reads. */
  binding?: DashboardPackageBinding
  /** The caller's measured chart geometry for the fallback plan, per chart id. */
  charts?: Readonly<Record<string, ManagedPdfChartGeometry>>
}

export interface ManagedPdfEncoderOptions {
  /** Replace the lazy pdfmake import (tests and headless callers). */
  loadPdfMake?: ManagedPdfMakeLoader
  /** Replace the bundled font bytes; defaults to the files `vfs_fonts` ships. */
  loadFontBytes?: (fileName: 'Roboto-Regular.ttf' | 'Roboto-Medium.ttf') => ArrayBuffer | ArrayBufferView
}

/**
 * 009's planner over the frozen snapshot, when the caller did not supply a plan.
 *
 * Returns `null` when the request carries no trusted binding or no measured chart
 * geometry — the factory's own encode path is then refused before any PDF work —
 * and otherwise the plan, or `null` when the planner itself refused.
 */
function planFromSnapshot(request: ManagedPdfEncodeRequest): ManagedPdfPagePlan | null {
  const { binding, charts } = request
  if (!binding || !charts) return null
  const result = planManagedPdfPages({
    snapshot: request.snapshot,
    binding,
    charts,
    title: MANAGED_PDF_DOCUMENT_TITLE,
    context: managedPdfSnapshotContext(request.snapshot),
  })
  return result.ok ? result : null
}
/** A lazy load that succeeded: the pdfmake surface and the bundled font coverage. */
interface LoadedPdfMake {
  pdfMake: ManagedPdfMakeModule
  coverage: Pick<ManagedPdfFontCoverage, 'codepoints'>
}

function isUsableViewport(viewport: { width: number; height: number }): boolean {
  return Number.isInteger(viewport.width) && Number.isInteger(viewport.height) &&
    viewport.width > 0 && viewport.height > 0
}

/**
 * Create the lazy dashboard PDF encoder over injected ports.
 *
 * The pdfmake chunk and its font bundle are loaded on the **first** encode that
 * reaches them — after every refusal that needs no fonts — and cached
 * afterwards, so a dashboard mount and a chart PNG never pull the PDF bundle.
 * All failures return a typed {@link ManagedPdfFailure}; no partial document
 * ever leaves this module.
 */
export function createManagedDashboardPdfEncoder(
  options: ManagedPdfEncoderOptions = {},
): ManagedDashboardPdfEncoder {
  const loadPdfMake = options.loadPdfMake ?? loadPdfMakeFromBundle
  const loadFontBytes = options.loadFontBytes
  let pending: Promise<LoadedPdfMake> | null = null

  /** Load pdfmake and both font cmaps once, registering the bundled fonts. */
  function loadOnce(): Promise<LoadedPdfMake> {
    pending ??= (async () => {
      const bundle = await loadPdfMake()
      const fontBytes = (fileName: 'Roboto-Regular.ttf' | 'Roboto-Medium.ttf') =>
        loadFontBytes ? loadFontBytes(fileName) : vfsFontBytes(bundle.fonts, fileName)
      // Both weights are parsed and their union is the coverage every string is
      // checked against, because headings/captions may be drawn in either weight.
      const coverage = unionCoverage(
        parsePdfFontCmapFormat4(fontBytes('Roboto-Regular.ttf')),
        parsePdfFontCmapFormat4(fontBytes('Roboto-Medium.ttf')),
      )
      bundle.pdfMake.addVirtualFileSystem(bundle.fonts)
      return { pdfMake: bundle.pdfMake, coverage }
    })()
    // A rejected load must not poison every later attempt.
    pending.catch(() => { pending = null })
    return pending
  }

  /** Validate, refuse, then encode one document; never releases partial bytes. */
  async function encode(request: ManagedPdfEncodeRequest): Promise<ManagedPdfEncodeResult> {
    if (!isUsableViewport(request.viewport)) return failure('invalid_viewport')
    // 005 hands `{ snapshot, images, viewport }`; the layout comes from 009's
    // planner over the frozen snapshot unless the caller already resolved a plan.
    const plan = request.plan ?? planFromSnapshot(request)
    if (plan === null) return failure('plan_refused')
    if (plan.pageCount > MANAGED_PDF_LIMITS.maxPages) return failure('page_limit')
    const definition = managedPdfDocumentDefinition({
      plan,
      snapshot: request.snapshot,
      images: readImageMap(request.images),
    })
    if (isManagedPdfFailure(definition)) return definition

    let loaded: LoadedPdfMake
    try {
      loaded = await loadOnce()
    } catch {
      return failure('load_failed')
    }

    // Glyph coverage is checked against the font bytes that will actually draw the
    // text, so a character the bundled Roboto cannot draw never reaches `createPdf`.
    // A caption that fails the check is reported with the chart it names.
    const captionOwner = new Map(plan.positions.map((position) => [position.label, position.chartId] as const))
    const glyphRefusal = managedPdfGlyphRefusal(definition, loaded.coverage, captionOwner)
    if (glyphRefusal) return glyphRefusal

    try {
      const blob = await loaded.pdfMake.createPdf(definition).getBlob()
      if (!isTag(blob, 'Blob') || blob.size === 0) return failure('encode_failed')
      return { ok: true, blob }
    } catch {
      return failure('encode_failed')
    }
  }

  return { encode }
}

/**
 * 005's `encode` port shape: `{ snapshot, images, viewport }` in, a Blob out.
 *
 * The adapter maps the request to 009's page plan itself, so task 011 wires
 * `encode` straight into `ManagedExportPorts.encode` without a second layer.
 */
export function managedDashboardPdfBlobPort(
  encoder: ManagedDashboardPdfEncoder,
  planFor: (request: ManagedExportPdfRequest) => ManagedPdfPagePlan,
): (request: ManagedExportPdfRequest) => Promise<Blob> {
  return async (request) => {
    const outcome = await encoder.encode({ ...request, plan: planFor(request) })
    if (outcome.ok) return outcome.blob
    throw new ManagedPdfRefusalError(outcome)
  }
}

/** The typed refusal a {@link managedDashboardPdfBlobPort} rejects with. */
export class ManagedPdfRefusalError extends Error {
  readonly failure: ManagedPdfFailure

  constructor(failure: ManagedPdfFailure) {
    super(failure.message)
    this.name = 'ManagedPdfRefusalError'
    this.failure = failure
  }
}
/**
 * Production loader: the two pdfmake browser modules, imported on first use.
 *
 * `vfs_fonts` re-exports the same file map as its default export and, when
 * loaded as a bare script, registers it with a global — the explicit
 * `addVirtualFileSystem` below is the documented 0.3 form and is what makes the
 * bundled fonts available without any URL or CDN reference.
 */
async function loadPdfMakeFromBundle(): Promise<ManagedPdfMakeBundle> {
  const [module, fonts] = await Promise.all([
    import('pdfmake/build/pdfmake'),
    import('pdfmake/build/vfs_fonts'),
  ])
  const pdfMake = ((module as { default?: ManagedPdfMakeModule }).default ?? module) as ManagedPdfMakeModule
  const vfs = ((fonts as { default?: Record<string, string> }).default ?? fonts) as Record<string, string>
  return { pdfMake, fonts: vfs }
}

/** Decode one bundled base64 TTF from the font map. */
function vfsFontBytes(vfs: Record<string, string>, fileName: string): ArrayBuffer | ArrayBufferView {
  const encoded = vfs[fileName]
  if (!encoded) throw new ManagedPdfError(`The bundled font ${fileName} is missing.`)
  const binary = atob(encoded)
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes
}
