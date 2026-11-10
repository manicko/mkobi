/**
 * The independent inline reader of a PDF document-information value (task 085).
 *
 * `pdfinfo` is the primary source of the embedded export snapshot, but its
 * rendering of a custom, dotted info key (here `mkobi.export.snapshot.v1`) is not
 * guaranteed across Poppler builds. When Poppler prints nothing for that key, the
 * inspector reads the value straight out of the PDF object graph instead — the
 * info dictionary is a PDF-standard structure, not a pdfmake-only one, so this
 * is still an independent read rather than a reuse of the writer's assumptions.
 *
 * The reader implements exactly the object syntax a PDF writer emits for a text
 * metadata value:
 *
 * - a direct string (`(text)` with escapes, or `<hex>`);
 * - an indirect string (`14 0 R` → `14 0 obj (text) endobj`);
 * - a stream object whose decoded stream *is* the value (pdfmake 0.3.13 writes
 *   the snapshot as an unfiltered or `FlateDecode` stream);
 * - an object stream (`/Type /ObjStm`) whose contained object is the string.
 *
 * Anything it cannot read yields `null`, and the caller reports the typed
 * `snapshot_missing` check failure. It never throws.
 */

/** What the reader needs from the compressed layer; injected so the twin can supply `zlib`. */
export type Inflate = (bytes: Uint8Array) => Uint8Array | null

interface PdfObjects {
  /** Object number → the raw body between `obj` and `endobj`. */
  bodies: Map<number, string>
  /** The raw file text, kept for the trailer dictionaries. */
  source: string
}

/** Decode PDF byte text (a latin1 string) as UTF-8, since a PDF string holds bytes. */
function utf8Bytes(bytes: Uint8Array): string {
  return new TextDecoder('utf-8', { fatal: false }).decode(bytes)
}

/** The latin1 bytes of one PDF string slice; each character is one byte. */
function latin1Bytes(text: string): Uint8Array {
  const bytes = new Uint8Array(text.length)
  for (let index = 0; index < text.length; index += 1) bytes[index] = text.charCodeAt(index) & 0xff
  return bytes
}

/** The latin1 view of decoded bytes, which the object readers walk. */
function latin1String(bytes: Uint8Array): string {
  return new TextDecoder('latin1').decode(bytes)
}

/** Split `latin1` text into object bodies; a malformed tail is simply ignored. */
function objectBodies(source: string): Map<number, string> {
  const bodies = new Map<number, string>()
  const object = /(\d+)\s+\d+\s+obj\b([\s\S]*?)endobj/g
  for (const match of source.matchAll(object)) {
    const number = Number(match[1])
    // A later definition of the same object wins: that is an incremental update.
    bodies.set(number, match[2])
  }
  return bodies
}

/** Read a PDF literal string body (already positioned after the opening parenthesis). */
function literalString(text: string, start: number): string | null {
  let depth = 1
  let value = ''
  for (let index = start; index < text.length; index += 1) {
    const character = text[index]
    if (character === '\\') {
      const next = text[index + 1]
      if (next === undefined) return null
      if (next === 'n') value += '\n'
      else if (next === 'r') value += '\r'
      else if (next === 't') value += '\t'
      else if (next === '\r') {
        index += 1
        if (text[index + 1] === '\n') index += 1
      } else if (next === '\n') {
        // A line continuation contributes nothing.
      } else if (/[0-7]/.test(next)) {
        let digits = ''
        while (digits.length < 3 && /[0-7]/.test(text[index + 1] ?? '')) {
          digits += text[index + 1]
          index += 1
        }
        value += String.fromCharCode(Number.parseInt(digits, 8))
        continue
      } else value += next
      index += 1
      continue
    }
    if (character === '(') depth += 1
    if (character === ')') {
      depth -= 1
      if (depth === 0) return value
    }
    value += character
  }
  return null
}

/** Read a hex string body as the bytes it names. */
function hexString(body: string): Uint8Array {
  const digits = body.replace(/[^0-9a-fA-F]/g, '')
  const padded = digits.length % 2 === 0 ? digits : `${digits}0`
  const bytes = new Uint8Array(padded.length / 2)
  for (let index = 0; index < bytes.length; index += 1) {
    bytes[index] = Number.parseInt(padded.slice(index * 2, index * 2 + 2), 16)
  }
  return bytes
}

/** The decoded stream of one object body, or `null` when it is not a readable stream. */
function streamBytes(body: string, inflate: Inflate): Uint8Array | null {
  const at = body.search(/\bstream\r?\n/)
  if (at < 0) return null
  const open = body.indexOf('\n', at + 'stream'.length)
  const close = body.lastIndexOf('endstream')
  if (open < 0 || close < open) return null
  const raw = latin1Bytes(body.slice(open + 1, close))
  const flate = /\/Filter\s*\/FlateDecode/.test(body.slice(0, at))
  return flate ? inflate(raw) : raw
}

/** One string value: either a literal or a hex body. */
function stringValue(body: string): string | null {
  const trimmed = body.trim()
  if (trimmed.startsWith('(')) return utf8Bytes(latin1Bytes(literalString(trimmed, 1) ?? ''))
  if (trimmed.startsWith('<') && !trimmed.startsWith('<<')) {
    return utf8Bytes(hexString(trimmed.slice(1, trimmed.indexOf('>'))))
  }
  return null
}

/** Objects inside every object stream the file carries, merged into the table. */
function expandObjectStreams(objects: PdfObjects, inflate: Inflate): void {
  for (const body of [...objects.bodies.values()]) {
    if (!/\/Type\s*\/ObjStm/.test(body)) continue
    const decoded = streamBytes(body, inflate)
    if (decoded === null) continue
    const pairs = /\/N\s+(\d+)/.exec(body)
    const first = /\/First\s+(\d+)/.exec(body)
    if (pairs === null || first === null) continue
    const count = Number(pairs[1])
    const start = Number(first[1])
    const text = latin1String(decoded)
    const header = text.slice(0, start).trim().split(/\s+/).map(Number)
    for (let index = 0; index < count; index += 1) {
      const number = header[index * 2]
      const offset = header[index * 2 + 1]
      const next = index + 1 < count ? header[(index + 1) * 2 + 1] : undefined
      if (number === undefined || offset === undefined) continue
      const end = next === undefined ? text.length : next
      const value = text.slice(start + offset, start + end).trim()
      if (!objects.bodies.has(number)) objects.bodies.set(number, value)
    }
  }
}

/** Resolve an indirect reference (`14 0 R`) to the string it names. */
function referencedValue(number: number, objects: PdfObjects, inflate: Inflate): string | null {
  const body = objects.bodies.get(number)
  if (body === undefined) return null
  const direct = stringValue(body)
  if (direct !== null) return direct
  const decoded = streamBytes(body, inflate)
  return decoded === null ? null : utf8Bytes(decoded)
}

/** Every `/Key … R` reference of an info dictionary body. */
function infoReferences(infoBody: string): Map<string, number> {
  const references = new Map<string, number>()
  const entry = /\/([^\s/<>[\]()]+)\s+(\d+)\s+\d+\s+R/g
  for (const match of infoBody.matchAll(entry)) references.set(match[1], Number(match[2]))
  return references
}

/** The inline `(…)` value an info dictionary maps a key directly to, if any. */
function infoInline(infoBody: string, key: string): string | null {
  const at = infoBody.indexOf(`/${key}`)
  if (at < 0) return null
  const after = infoBody.slice(at + key.length + 1).trimStart()
  return after.startsWith('(') ? stringValue(after) : null
}

/**
 * Read the value of one document-information key from the raw PDF bytes.
 *
 * Returns `null` when the file has no such key, when the value is not a string,
 * or when the syntax is outside what this reader implements. The caller treats
 * every `null` as "the snapshot could not be read", never as a pass.
 */
export function readInlineInfoValue(
  bytes: Uint8Array,
  key: string,
  inflate: Inflate,
): string | null {
  const source = latin1String(bytes)
  const objects: PdfObjects = { bodies: objectBodies(source), source }
  expandObjectStreams(objects, inflate)

  // Prefer the trailer's `/Info` dictionary, then the last `/Info … R` seen.
  const infoRef = [...source.matchAll(/\/Info\s+(\d+)\s+\d+\s+R/g)].at(-1)
  const candidates = infoRef === undefined ? [] : [Number(infoRef[1])]
  if (candidates.length === 0) {
    for (const [number, body] of objects.bodies) {
      if (/\/Producer|\/Title|\/Creator/.test(body)) candidates.push(number)
    }
  }
  for (const number of candidates) {
    const infoBody = objects.bodies.get(number)
    if (infoBody === undefined) continue
    const reference = infoReferences(infoBody).get(key)
    if (reference !== undefined) {
      const value = referencedValue(reference, objects, inflate)
      if (value !== null) return value
    }
    const inline = infoInline(infoBody, key)
    if (inline !== null) return inline
  }
  // A direct `(…)` value anywhere in the file is the last resort: the key is
  // application-unique, so a match outside the info dictionary is not a risk.
  // The boundary group stops the key matching a longer name that merely starts
  // with it (`…snapshot.v` inside `…snapshot.vx`).
  const direct = new RegExp(`/${key.replace(/\./g, '\\.')}(?![\\w.])[\\s\\S]{0,3}?\\(`).exec(source)
  return direct === null ? null : stringValue(source.slice(direct.index + direct[0].length - 1))
}
