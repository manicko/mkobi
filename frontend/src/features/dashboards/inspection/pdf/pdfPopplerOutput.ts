/**
 * Pure parsers for the Poppler output the PDF inspector reads (task 085).
 *
 * The inspector is the oracle of the production PDF writer, so its facts come
 * from Poppler — `pdfinfo`, `pdffonts`, `pdftotext` — and never from the writer's
 * own planner or encoder. This module is the boundary where that raw stdout
 * becomes typed data.
 *
 * Two design rules make the whole inspection testable on a host with no Poppler
 * installed (this one):
 *
 * 1. **Every parser is a pure function of a string.** There is no process, no
 *    filesystem and no clock here; the twin feeds recorded output straight in.
 * 2. **A parse failure is a value, not an exception.** A format the parser cannot
 *    read returns `null`, and the caller reports the typed `output_unparseable`
 *    verdict naming the tool. An oracle must never throw on hostile input.
 *
 * The parsers are written from the tool's documented output, not from any module
 * the export path owns, so a symmetric defect in the writer cannot be imported
 * along with its assumption.
 */

// ---------------------------------------------------------------------------
// pdfinfo
// ---------------------------------------------------------------------------

/** The document facts `pdfinfo` reports that the inspection compares against. */
export interface PdfInfoFacts {
  /** `Pages:` — the published page count. */
  pages: number | null
  /** `Page size:` in points; `null` when absent or unreadable. */
  pageSizePt: { width: number; height: number } | null
  /** `PDF version:`. */
  pdfVersion: string | null
  /**
   * The document-information entries, keyed by their printed key.
   *
   * Poppler prints the info dictionary as `Key: value` lines after an `Info:`
   * header. A key that contains a dot (`mkobi.export.snapshot.v1`) is printed as
   * keys are stored in the file; the parser therefore keeps the raw key text and
   * never normalizes it, so the caller can look up the exact application key.
   */
  info: Readonly<Record<string, string>>
}

const PAGE_SIZE = /^(\d+(?:\.\d+)?)\s+x\s+(\d+(?:\.\d+)?)\s+pts?/i

/** Every `Key: value` line before the `Info:` header, as a record. */
function topLevelEntries(text: string): Map<string, string> {
  const entries = new Map<string, string>()
  for (const line of text.split(/\r?\n/)) {
    if (line.startsWith('Info:')) break
    const at = line.indexOf(':')
    if (at <= 0) continue
    const key = line.slice(0, at).trim()
    const value = line.slice(at + 1).trim()
    if (key === '' || entries.has(key)) continue
    entries.set(key, value)
  }
  return entries
}

/**
 * The entries of the `Info:` block.
 *
 * Poppler renders it as an `Info:` line followed by `Key:       value` lines and
 * terminates the block with a blank line (or the end of the output). The block
 * *repeats* keys that also appear at the top level (`Creator`, `Producer`,
 * `CreationDate` are the common ones), so a known key name cannot be used as a
 * terminator — only a blank line can. The key text is kept verbatim, including a
 * dot, so `mkobi.export.snapshot.v1` is looked up exactly as printed.
 */
function infoEntries(text: string): Map<string, string> {
  const entries = new Map<string, string>()
  const lines = text.split(/\r?\n/)
  const start = lines.findIndex((line) => /^Info:\s*$/.test(line))
  if (start < 0) return entries
  for (const line of lines.slice(start + 1)) {
    if (line.trim() === '') break
    const at = line.indexOf(':')
    if (at <= 0) break
    const key = line.slice(0, at).trim()
    if (key === '' || entries.has(key)) continue
    entries.set(key, line.slice(at + 1).trim())
  }
  return entries
}

/**
 * Parse `pdfinfo` stdout.
 *
 * Returns `null` only when the output is not `pdfinfo` output at all (no
 * `Key: value` line): a report with a missing `Pages:` line is still a parse of
 * *something*, and the caller turns the absence into a check failure rather than
 * an unparseable verdict.
 */
export function parsePdfInfo(text: string): PdfInfoFacts | null {
  const top = topLevelEntries(text)
  if (top.size === 0) return null
  const pages = top.get('Pages')
  const size = top.get('Page size')
  const match = size === undefined ? null : PAGE_SIZE.exec(size)
  return {
    pages: pages !== undefined && /^\d+$/.test(pages) ? Number(pages) : null,
    pageSizePt: match === null ? null : { width: Number(match[1]), height: Number(match[2]) },
    pdfVersion: top.get('PDF version') ?? null,
    info: Object.fromEntries(infoEntries(text)),
  }
}

// ---------------------------------------------------------------------------
// pdffonts
// ---------------------------------------------------------------------------

/** One parsed `pdffonts` row. */
export interface PdfFontRow {
  name: string
  type: string
  encoding: string
  embedded: boolean
  subset: boolean
  unicode: boolean | null
}

const FONT_HEADER = /^\s*name\s+type\s+encoding\s+emb\s+sub\s+uni\s+object\s+ID\s*$/

/** Split a `pdffonts` row on two-or-more spaces, so a type such as `CID TrueType` survives. */
function fontColumns(line: string): string[] {
  return line.trim().split(/\s{2,}/)
}

/**
 * Parse `pdffonts` stdout into its rows.
 *
 * The tool prints a dashed rule, a fixed header, another rule and then one row
 * per font. The rows are whitespace-aligned rather than fixed-width, so the
 * columns are split on runs of two or more spaces; the reported `type` values
 * ("Type 1", "CID TrueType") never contain such a run. `return null` when the
 * header is absent, which is not `pdffonts` output at all.
 */
export function parsePdfFonts(text: string): PdfFontRow[] | null {
  const lines = text.split(/\r?\n/)
  const header = lines.findIndex((line) => FONT_HEADER.test(line))
  if (header < 0) return null
  const rows: PdfFontRow[] = []
  for (const line of lines.slice(header + 1)) {
    if (line.trim() === '') continue
    const columns = fontColumns(line)
    if (columns.length < 6) continue
    const [name, type, encoding] = columns
    const retro = columns.length === 7
    const embedded = columns[retro ? 3 : 4]
    const subset = columns[retro ? 4 : 5]
    const unicode = columns[retro ? 5 : 6]
    if (embedded !== 'yes' && embedded !== 'no') continue
    rows.push({
      name,
      type,
      encoding,
      embedded: embedded === 'yes',
      subset: subset === 'yes',
      unicode: unicode === 'yes' ? true : unicode === 'no' ? false : null,
    })
  }
  return rows
}

/** The subset prefix pdfmake writes before a family name (`ABCDEF+Roboto-Regular`). */
const SUBSET_PREFIX = /^[A-Z]{6}\+/

/**
 * The family a `pdffonts` name declares: the PostScript name with any subset
 * prefix removed and the case folded, so `BZZZZZ+Roboto-Regular` and
 * `Roboto-Regular` name the same family without pretending to know the prefix.
 */
export function fontFamily(name: string): string {
  return name.replace(SUBSET_PREFIX, '').toLowerCase()
}

// ---------------------------------------------------------------------------
// pdftotext -bbox-layout
// ---------------------------------------------------------------------------

/** One word as the XHTML bbox output reports it, in points. */
export interface PdfBboxWord {
  xMin: number
  yMin: number
  xMax: number
  yMax: number
}

/** One `<page>` of the bbox output. */
export interface PdfBboxPage {
  /** 1-based page order. */
  number: number
  widthPt: number
  heightPt: number
  words: readonly PdfBboxWord[]
}

/** Everything the bbox parser reads; `pages` is empty for a page-less document. */
export interface PdfBboxDocument {
  pages: readonly PdfBboxPage[]
}

const PAGE_ATTR = /(\w+)="([^"]*)"/g
const WORD_ATTR = /(\w+)="(-?\d+(?:\.\d+)?)"/g

/** Read the numeric attributes of one tag. */
function attributes(tag: string): Map<string, string> {
  const found = new Map<string, string>()
  for (const match of tag.matchAll(PAGE_ATTR)) found.set(match[1], match[2])
  return found
}

/** Read one `<word>` tag's box, or `null` when any of the four edges is missing. */
function wordBox(tag: string): PdfBboxWord | null {
  const values = new Map<string, number>()
  for (const match of tag.matchAll(WORD_ATTR)) values.set(match[1], Number(match[2]))
  const [xMin, yMin, xMax, yMax] = ['xMin', 'yMin', 'xMax', 'yMax'].map((key) => values.get(key))
  if (xMin === undefined || yMin === undefined || xMax === undefined || yMax === undefined) return null
  return { xMin, yMin, xMax, yMax }
}

/**
 * Parse `pdftotext -bbox-layout` XHTML output.
 *
 * Only geometry is read: the document structure (`<doc>`, `<page>`, `<flow>`,
 * `<block>`, `<line>`, `<word>`) is walked for the `<page>` and `<word>` tags,
 * but no `<word>` text is kept — word positions are evidence, word *content* is
 * dashboard data and never leaves this function. Each word is attributed to the
 * page whose opening tag most recently preceded it, in document order.
 *
 * Returns `null` when the output carries no `<page>` tag at all, which is not
 * bbox output.
 */
export function parsePdfBbox(text: string): PdfBboxDocument | null {
  const pages: PdfBboxPage[] = []
  let current: { widthPt: number; heightPt: number; words: PdfBboxWord[] } | null = null
  let sawPage = false
  const token = /<page\b[^>]*>|<word\b[^>]*>/gi
  for (const match of text.matchAll(token)) {
    const tag = match[0]
    if (tag.startsWith('<page')) {
      sawPage = true
      if (current !== null) pages.push({ number: pages.length + 1, ...current })
      const attrs = attributes(tag)
      current = { widthPt: Number(attrs.get('width') ?? NaN), heightPt: Number(attrs.get('height') ?? NaN), words: [] }
      continue
    }
    const page = current
    if (page === null) continue
    const box = wordBox(tag)
    if (box !== null) page.words.push(box)
  }
  if (current !== null) pages.push({ number: pages.length + 1, ...current })
  return sawPage ? { pages } : null
}
