/**
 * Pure parsers for the Poppler output the PDF inspector reads (task 085).
 *
 * The inspector is the oracle of the production PDF writer, so its facts come
 * from Poppler — `pdfinfo`, `pdfinfo -custom`, `pdffonts`, `pdftotext` — and never
 * from the writer's own planner or encoder. This module is the boundary where
 * that raw stdout becomes typed data.
 *
 * Two design rules keep the whole inspection testable on a host with no Poppler
 * installed:
 *
 * 1. **Every parser is a pure function of a string.** There is no process, no
 *    filesystem and no clock here; the parser tests feed recorded output straight in.
 * 2. **A parse failure is a value, not an exception.** A format the parser cannot
 *    read returns `null`, and the caller reports the typed `output_unparseable`
 *    verdict naming the tool. An oracle must never throw on hostile input.
 *
 * The parsers are written from the tool's *actual* output, captured from a real
 * Poppler 26.09.0 run, not from any module the export path owns, so a symmetric
 * defect in the writer cannot be imported along with its assumption.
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
   * The document-information entries from `pdfinfo -custom`, keyed verbatim.
   *
   * `-custom` prints the document-information dictionary as top-level
   * `Key: value` lines — there is **no** `Info:` header — and an application key
   * that contains a dot (`mkobi.export.snapshot.v1`) is printed exactly as stored.
   * The real tool puts no space after the colon before a dotted application value,
   * so the value is everything after the first `:` with only the padding trim of
   * the standard keys removed.
   */
  info: Readonly<Record<string, string>>
}

const PAGE_SIZE = /^(\d+(?:\.\d+)?)\s+x\s+(\d+(?:\.\d+)?)\s+pts?/i

/**
 * The key/value split of one `Key: value` line, or `null` for a non-entry.
 *
 * The first colon separates the key from the value; the value keeps any later
 * colon (a JSON snapshot can carry `"12:30"`). Leading padding is trimmed — the
 * standard keys are right-padded to a fixed column — and trailing whitespace is
 * removed, because the tools end a line with `\r\n` on Windows.
 */
function entry(line: string): { key: string; value: string } | null {
  const at = line.indexOf(':')
  if (at <= 0) return null
  const key = line.slice(0, at).trim()
  if (key === '' || key === 'Info') return null
  return { key, value: line.slice(at + 1).trim() }
}

/**
 * Every top-level entry of a `pdfinfo` report.
 *
 * Works for both modes: the standard report (`Pages:`, `Page size:`, …) and
 * `-custom` (the document-information entries as top-level lines). When the
 * block mode still prints an `Info:` header, the entries after it are read too,
 * so a build that renders it either way parses the same. The first definition of
 * a key wins, which is what makes the outer `Creator:` win over the info one.
 */
function topLevelEntries(text: string): Map<string, string> {
  const entries = new Map<string, string>()
  for (const line of text.split(/\r?\n/)) {
    const found = entry(line)
    if (found === null) continue
    if (entries.has(found.key)) continue
    entries.set(found.key, found.value)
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
    info: Object.fromEntries(top),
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

/** The header cell names, in the order `pdffonts` prints them. */
const FONT_COLUMNS = ['name', 'type', 'encoding', 'emb', 'sub', 'uni', 'object', 'ID'] as const

/**
 * Where each column of one `pdffonts` row starts and ends.
 *
 * The rule under the header stretches with the widest cell in its column, so the
 * columns are **not** fixed-width: a wide font name pushes every later column
 * right. The header line is therefore the template — each cell name starts at a
 * known offset — and a data row is read from those same offsets. The header start
 * is the right boundary for a field that may be longer than its header
 * (`CID TrueType` in a `type` column), because the tool pads at least one space
 * after each field and the next field always starts at its own header offset.
 */
function columnLayout(header: string): Map<(typeof FONT_COLUMNS)[number], { start: number; next: number }> {
  const starts = FONT_COLUMNS.map((name) => ({ name, start: header.indexOf(name) })).filter((column) => column.start >= 0)
  const layout = new Map<(typeof FONT_COLUMNS)[number], { start: number; next: number }>()
  for (const [index, column] of starts.entries()) {
    const next = starts[index + 1]?.start ?? Number.MAX_SAFE_INTEGER
    layout.set(column.name, { start: column.start, next })
  }
  return layout
}

/**
 * Parse `pdffonts` stdout into its rows.
 *
 * The tool prints a dashed rule, a fixed header, another rule and then one row
 * per font. The rows are aligned to the header but not fixed-width — a `type`
 * cell such as `CID TrueType` carries a space, and the `type`/`encoding` cells can
 * be wider than their header — so a row is read at the header's own column
 * offsets instead of being split on runs of spaces, which would read
 * `CID  TrueType` as two columns and lose the embedding flag as well.
 *
 * Returns `null` when the header is absent, which is not `pdffonts` output at all.
 */
export function parsePdfFonts(text: string): PdfFontRow[] | null {
  const lines = text.split(/\r?\n/)
  const headerIndex = lines.findIndex((line) => FONT_HEADER.test(line))
  if (headerIndex < 0) return null
  const layout = columnLayout(lines[headerIndex])
  /** The text of one free-form cell, from its header start to the next header start. */
  const cell = (line: string, name: (typeof FONT_COLUMNS)[number]): string => {
    const column = layout.get(name)
    if (column === undefined) return ''
    return line.slice(column.start, Math.min(column.next, line.length)).trim()
  }
  /** The first token of a narrow cell (`yes`, `no`, a number), read from its header start. */
  const token = (line: string, name: (typeof FONT_COLUMNS)[number], pattern: RegExp): string | null => {
    const column = layout.get(name)
    if (column === undefined) return null
    return pattern.exec(line.slice(column.start))?.[0] ?? null
  }
  const yesNo = /^(yes|no)\b/
  const rows: PdfFontRow[] = []
  for (const line of lines.slice(headerIndex + 1)) {
    if (line.trim() === '') continue
    // A rule line is only dashes and spaces, and is not a row.
    if (/^[\s-]+$/.test(line)) continue
    const name = cell(line, 'name')
    const type = cell(line, 'type')
    const embedded = token(line, 'emb', yesNo)
    // A row must name a font and carry its embedding flag; anything else is a
    // wrapped continuation or a foreign line, not a font the file embeds.
    if (name === '' || type === '' || embedded === null) continue
    const unicode = token(line, 'uni', yesNo)
    rows.push({
      name,
      type,
      encoding: cell(line, 'encoding'),
      embedded: embedded === 'yes',
      subset: token(line, 'sub', yesNo) === 'yes',
      unicode: unicode === null ? null : unicode === 'yes',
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
// pdftotext -raw
// ---------------------------------------------------------------------------

/**
 * Split extracted text into its non-empty, trimmed lines.
 *
 * `pdftotext` separates pages with a form feed (`\f`) and does **not** write a
 * newline before it: the last line of page 1 and the first line of page 2 are
 * one `\r\n`-terminated run as far as a `\r?\n` splitter is concerned
 * (`…Динамика объёмов\f01 ·…`). Ignoring the form feed therefore merges two drawn
 * lines into one, which changed the whole-document digest and hid caption lines
 * from the label check on a real artifact. The form feed is a line break, so
 * this splitter treats it as one along with `\r\n`, `\r` and `\n`.
 */
export function splitExtractedLines(text: string): string[] {
  return text
    .split(/[\r\n\f]/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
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
