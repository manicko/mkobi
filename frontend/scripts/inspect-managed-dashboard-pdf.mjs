#!/usr/bin/env node
/**
 * CLI entry for the independent dashboard PDF export inspector (task 085).
 *
 * Usage:
 *   npm --prefix frontend run inspect:pdf -- \
 *     --pdf <file.pdf> --expect <file.expect.json> [--evidence <out.json>]
 *
 * The whole check lives in the typed callable
 * `src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.ts`; this
 * file only resolves the Poppler tools, parses arguments, runs the callable and
 * maps the report onto an exit code. It imports node builtins only, and the
 * `src/` modules once, lazily, through `file://` URLs (bare specifiers and alias
 * resolution are unavailable outside the bundler).
 *
 * Exit codes:
 *   0  pass           — the artifact is the export the plan declares
 *   1  refusal        — the artifact is wrong (page count, fonts, text, snapshot, …)
 *   2  unavailable    — a required Poppler tool is missing or unusable
 *   3  usage or I/O   — the command itself could not run
 *
 * Poppler is not installed on every host that runs this project, and it is not
 * in any image the repository builds. `unavailable` is therefore the ordinary
 * answer on such a host: the code names the missing tool instead of pretending
 * the artifact passed or polling for a container.
 */

import { spawnSync } from 'node:child_process'
import { closeSync, existsSync, openSync, readSync, realpathSync, statSync, writeFileSync } from 'node:fs'
import { delimiter, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const EXIT_PASS = 0
const EXIT_REFUSAL = 1
const EXIT_UNAVAILABLE = 2
const EXIT_USAGE = 3

/** The timeout a single tool run is allowed; the twin's recipes finish in well under it. */
const TOOL_TIMEOUT_MS = 60_000

/**
 * The most bytes one tool may print before the run is treated as unreadable.
 *
 * The bbox extraction of a dense A3 page is the largest output and stays well
 * under 16 MiB; a tool that prints more than this is not describing the artifact
 * under inspection, so its output is refused rather than buffered without a bound.
 */
const TOOL_MAX_OUTPUT_BYTES = 16 * 1024 * 1024

const SRC = [fileURLToPath(new URL('.', import.meta.url)), '..', 'src', 'features', 'dashboards', 'inspection', 'pdf']
const INSPECTOR = join(...SRC, 'inspectManagedDashboardPdf.ts')
const EVIDENCE = join(...SRC, 'pdfInspectionEvidence.ts')
const TOOLCHAIN = join(...SRC, 'pdfToolchain.ts')
const ALIAS_VOCABULARY = join(...SRC, '..', 'inspectionInputs.ts')

const USAGE = 'usage: inspect:pdf --pdf <file> --expect <file.expect.json> [--evidence <file>]\n'

/** The platforms whose default volume treats two case-differing names as one file. */
const CASE_INSENSITIVE_VOLUMES = ['win32', 'darwin']

/**
 * The identity keys of a path on this filesystem, or a spelling-only identity
 * when the path does not exist yet.
 *
 * An existing path is identified by its real path, so a relative spelling, a
 * directory junction or a symbolic link to a file all resolve to the file they
 * name. A case-insensitive volume (Windows) spells that one real path however
 * the caller likes, so a path is also identified in lower case there. Where the
 * platform reports inode numbers, the `device:inode` pair joins them: two
 * different names for one inode — a hard link, or any case-differing spelling —
 * share a pair. An identity is a list of keys; two paths are the same file when
 * any key of one is a key of the other.
 */
function pathIdentities(path) {
  const absolute = resolve(path)
  let real = absolute
  let resolved = true
  try {
    real = realpathSync.native(absolute)
  } catch {
    // The destination does not exist yet (or its tail does not): fall back to the spelling.
    resolved = false
  }
  const keys = resolved && CASE_INSENSITIVE_VOLUMES.includes(process.platform) ? [real, real.toLowerCase()] : [real]
  try {
    const status = statSync(real)
    if (status.ino !== 0 || status.dev !== 0) keys.push(`inode:${status.dev}:${status.ino}`)
  } catch {
    // No inode to add; the path keys are the identity.
  }
  return keys
}

/** Whether two identities name one file: they share at least one key. */
function sameFile(left, right) {
  return left.some((key) => right.includes(key))
}

/**
 * Read at most `maxBytes + 1` bytes of `path`.
 *
 * The ceiling is handed to the port so an oversized input is refused after one
 * byte past it, never after the whole file is buffered. The extra byte is what
 * lets the callable tell "exactly at the ceiling" from "one byte over"; anything
 * larger is reported at `maxBytes + 1`, which is all the refusal needs.
 */
function readBounded(path, maxBytes) {
  const size = statSync(path).size
  const wanted = Math.min(size, maxBytes + 1)
  const buffer = Buffer.alloc(wanted)
  const handle = openSync(path, 'r')
  try {
    let read = 0
    while (read < wanted) {
      const count = readSync(handle, buffer, read, wanted - read, read)
      if (count === 0) break
      read += count
    }
    return buffer.subarray(0, read)
  } finally {
    closeSync(handle)
  }
}

/**
 * The Node file port: the inspector performs no filesystem access of its own.
 *
 * `read` stops one byte past the ceiling the callable passes, so an oversized
 * input is never loaded whole (task 085). `writeText` resolves the destination
 * and every input the report is about to their filesystem identity and refuses a
 * write to an existing input (task 091), so no caller of the callable can turn an
 * evidence path into an input overwrite. The inspector already refuses the exact
 * alias; this is the layer that also recognises relative, symbolic-link,
 * hard-link and case-differing spellings.
 *
 * The refusal is the shared typed error (`aliasError`), so the callable returns
 * its typed refusal instead of raising, and the entry's pre-check prints the
 * same message.
 */
function nodeFiles(aliasError) {
  return Object.freeze({
    read: (path, maxBytes) => readBounded(path, maxBytes),
    writeText: (path, text, inputs = []) => {
      const destination = pathIdentities(path)
      const aliased = inputs.find((input) => sameFile(pathIdentities(input.path), destination))
      if (aliased !== undefined) throw aliasError(aliased.role)
      writeFileSync(path, text, 'utf8')
    },
  })
}

/**
 * The `PATH` lookup the availability probe uses.
 *
 * `where`/`which` are avoided so the probe is the same on every platform: each
 * `PATH` entry is joined with the executable name and tested for existence,
 * using the platform's own `PATHEXT` when one is set (Windows).
 *
 * Intentionally duplicated in
 * `src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.test.ts`
 * (the gate); keep the two in sync (task 255 review) so they cannot disagree
 * about `PATHEXT`.
 */
function resolveOnPath(command, searchPath) {
  const suffixes = process.platform === 'win32'
    ? ['', ...(process.env.PATHEXT ?? '.EXE;.CMD;.BAT;.COM').split(';').filter((entry) => entry !== '').map((entry) => entry.toLowerCase())]
    : ['']
  for (const directory of searchPath.split(delimiter)) {
    if (directory === '') continue
    for (const suffix of suffixes) {
      const candidate = join(directory, `${command}${suffix}`)
      if (existsSync(candidate)) return candidate
    }
  }
  return null
}

/** Run one tool, mapping every way it can fail onto the inspector's typed result. */
function makeRunner(resolved) {
  return {
    run: (tool, args) => {
      const status = resolved[tool]
      if (status === undefined || !status.ok) return { ok: false, reason: 'tool_missing' }
      // Both the wall-clock time and the printed size are finite: a tool that hangs
      // or floods stdout is a failed run, never unbounded memory.
      const result = spawnSync(status.command, args, { encoding: 'utf8', timeout: TOOL_TIMEOUT_MS, maxBuffer: TOOL_MAX_OUTPUT_BYTES, windowsHide: true })
      if (result.error !== undefined) {
        const code = result.error.code
        if (code === 'ETIMEDOUT') return { ok: false, reason: 'tool_timeout' }
        if (code === 'ENOENT' || code === 'EACCES') return { ok: false, reason: 'tool_not_executable' }
        return { ok: false, reason: 'tool_failed' }
      }
      if (result.status !== 0) return { ok: false, reason: 'tool_failed', exitCode: result.status ?? -1 }
      const stdout = result.stdout ?? ''
      if (Buffer.byteLength(stdout, 'utf8') > TOOL_MAX_OUTPUT_BYTES) return { ok: false, reason: 'output_unparseable' }
      return { ok: true, stdout }
    },
  }
}

/** The version line of one tool (`pdfinfo -v` prints it on stderr); empty when unreadable. */
function toolVersion(status) {
  if (status === undefined || !status.ok) return ''
  const result = spawnSync(status.command, ['-v'], { encoding: 'utf8', timeout: TOOL_TIMEOUT_MS, windowsHide: true })
  const text = `${result.stdout ?? ''}${result.stderr ?? ''}`
  return text.split(/\r?\n/).map((line) => line.trim()).find((line) => line.length > 0) ?? ''
}

/** Parse the required options; `{ exit }` means stop with that code. */
function parseCli(argv) {
  let values
  try {
    ;({ values } = parseArgs({
      args: argv,
      options: {
        pdf: { type: 'string' },
        expect: { type: 'string' },
        evidence: { type: 'string' },
        help: { type: 'boolean', short: 'h' },
      },
      strict: true,
      allowPositionals: false,
    }))
  } catch (error) {
    process.stderr.write(`${error.message}\n${USAGE}`)
    return { exit: EXIT_USAGE }
  }
  if (values.help) {
    process.stdout.write(USAGE)
    return { exit: EXIT_PASS }
  }
  const missing = ['pdf', 'expect'].filter((key) => values[key] === undefined)
  if (missing.length > 0) {
    process.stderr.write(`missing required option(s): ${missing.map((key) => `--${key}`).join(', ')}\n${USAGE}`)
    return { exit: EXIT_USAGE }
  }
  for (const key of ['pdf', 'expect']) {
    if (!existsSync(values[key])) {
      process.stderr.write(`file not found: ${values[key]}\n`)
      return { exit: EXIT_USAGE }
    }
  }
  return { options: values }
}

/**
 * Refuse an evidence destination that resolves to an input before any tool
 * runs and before any write, with the same typed verdict the callable and the
 * port produce.
 *
 * The check is unconditional: it precedes the tool probe, so an `unavailable`
 * verdict cannot be reached with a destination that would overwrite an input.
 */
function refusedEvidence(options, aliasedInput, evidenceAliasMessage, roles) {
  if (options.evidence === undefined) return null
  const inputs = [
    { path: options.pdf, role: 'the inspected PDF' },
    { path: options.expect, role: roles.Expectation },
  ]
  const role = aliasedInput(options.evidence, inputs)
  if (role === null) return null
  process.stderr.write(`evidence_aliases_input: ${evidenceAliasMessage(role)}\n`)
  return EXIT_REFUSAL
}

/** One evidence line: numbers, digests and verdicts only, never label text. */
function evidenceLine(evidence) {
  const artifact = evidence.artifact
  const geometry = evidence.measured?.geometry
  const failed = evidence.checks === undefined ? [] : evidence.checks.filter((check) => check.status === 'fail')
  return [
    `outcome=${evidence.outcome}`,
    evidence.reason === undefined ? null : `reason=${evidence.reason}`,
    evidence.unavailable === undefined ? null : `tool=${evidence.unavailable.tool}`,
    evidence.unavailable === undefined ? null : `cause=${evidence.unavailable.reason}`,
    `sha256=${artifact.file_sha256}`,
    `bytes=${artifact.file_bytes}`,
    `pdf_version=${artifact.pdf_version}`,
    // The page count and box are measurements, named as such.
    geometry === undefined ? null : `measured_pages=${geometry.page_count}`,
    geometry === undefined || geometry.page_size_pt === null ? null : `measured_box=${geometry.page_size_pt.width}x${geometry.page_size_pt.height}`,
    `checks=${evidence.checks === undefined ? 0 : evidence.checks.length}`,
    failed.length === 0 ? null : `failed=${failed.map((check) => check.name).join(',')}`,
  ]
    .filter((field) => field !== null)
    .join(' ')
}

async function main(argv) {
  const parsed = parseCli(argv)
  if (parsed.exit !== undefined) return parsed.exit
  const options = parsed.options

  let inspectManagedDashboardPdf
  let pdfInspectionEvidence
  let resolvePdfTools
  let aliasedInput
  let evidenceAliasMessage
  let evidenceAliasError
  let roles
  try {
    ;({ inspectManagedDashboardPdf } = await import(pathToFileURL(INSPECTOR).href))
    ;({ pdfInspectionEvidence } = await import(pathToFileURL(EVIDENCE).href))
    ;({ resolvePdfTools } = await import(pathToFileURL(TOOLCHAIN).href))
    ;({ aliasedInput, evidenceAliasError, evidenceAliasMessage, InspectionInputRoles: roles } = await import(pathToFileURL(ALIAS_VOCABULARY).href))
  } catch (error) {
    process.stderr.write(`inspector unavailable: ${error.message}\n`)
    return EXIT_USAGE
  }

  // Before the probe and before any write: a destination that resolves to an
  // input is refused on every verdict path, including `unavailable`.
  const refused = refusedEvidence(options, aliasedInput, evidenceAliasMessage, roles)
  if (refused !== null) return refused

  // The resolver is directory-coherent: every `PATH` tool comes from one
  // directory that carries all three, so `pdftotext` cannot come from a different
  // (Xpdf-derived) build than `pdfinfo`/`pdffonts` (task 255). The absolute
  // command of each tool is what `makeRunner` spawns.
  const probe = resolvePdfTools({ env: process.env, platform: process.platform, resolveOnPath })
  // A `MKOBI_POPPLER_BIN` override is a directory, not a proof the tool exists:
  // demote an override whose executable is absent to the same typed `tool_missing`
  // verdict `PATH` lookup produces, so a stale variable never masquerades as a
  // runnable tool.
  const resolved = {}
  for (const [tool, status] of Object.entries(probe)) {
    resolved[tool] = status.ok && !existsSync(status.command)
      ? { ok: false, tool, reason: 'tool_missing', searchPath: status.command }
      : status
  }
  const versions = Object.fromEntries(
    Object.entries(resolved).map(([tool, status]) => [tool, toolVersion(status)]).filter(([, version]) => version !== ''),
  )
  const engine = {
    tools: makeRunner(resolved),
    files: nodeFiles(evidenceAliasError),
    versions,
  }

  const report = inspectManagedDashboardPdf({
    pdfPath: options.pdf,
    expectationPath: options.expect,
    evidencePath: options.evidence,
  }, engine)
  const evidence = pdfInspectionEvidence(report)
  process.stdout.write(`${evidenceLine(evidence)}\n`)

  if (report.outcome === 'pass') return EXIT_PASS
  if (report.outcome === 'unavailable') {
    process.stderr.write(`unavailable: ${report.unavailable?.tool} — ${report.unavailable?.message ?? ''}\n`)
    return EXIT_UNAVAILABLE
  }
  return EXIT_REFUSAL
}

main(process.argv.slice(2)).then(
  (code) => {
    process.exitCode = code
  },
  (error) => {
    process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`)
    // The port's typed refusal is a verdict about the request, not a usage error.
    process.exitCode = error?.code === 'evidence_aliases_input' ? EXIT_REFUSAL : EXIT_USAGE
  },
)
