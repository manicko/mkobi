#!/usr/bin/env node
/**
 * CLI entry for the independent managed chart PNG inspector (task 084).
 *
 * Usage:
 *   npm --prefix frontend run inspect:png -- \
 *     --png <file.png> --expect-snapshot <snapshot.json> --chart-id <id> [--evidence <out.json>]
 *
 * The whole check lives in the typed callable
 * `src/features/dashboards/inspection/png/inspectManagedChartPng.ts`; this file
 * only parses arguments, runs it under Node's type stripping, and maps the
 * report onto an exit code. It imports node builtins only and imports `src/`
 * lazily, through `file://` URLs (bare specifiers and alias resolution are
 * unavailable outside the bundler). The inspector has no
 * runtime import of the production export writer, so it stays the writer's
 * independent oracle.
 *
 * Exit codes: 0 pass · 1 artifact refusal · 3 usage or I/O error.
 */

import { closeSync, existsSync, openSync, readSync, realpathSync, statSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const EXIT_PASS = 0
const EXIT_REFUSAL = 1
const EXIT_USAGE = 3

/** The platforms whose default volume treats two case-differing names as one file. */
const CASE_INSENSITIVE_VOLUMES = ['win32', 'darwin']

const SRC = [fileURLToPath(new URL('.', import.meta.url)), '..', 'src', 'features', 'dashboards', 'inspection', 'png']
const INSPECTOR = join(...SRC, 'inspectManagedChartPng.ts')
const LIMITS = join(...SRC, 'inspectionLimits.ts')
const EVIDENCE = join(...SRC, 'inspectionEvidence.ts')
const ALIAS_VOCABULARY = join(...SRC, '..', 'inspectionInputs.ts')

/**
 * The identity of a path on this filesystem, or a spelling-only identity when
 * the path does not exist yet.
 *
 * An existing path is identified by its real path, so a relative spelling, a
 * directory junction or a symbolic link to a file all resolve to the file they
 * name. A case-insensitive volume (Windows) spells that one real path however
 * the caller likes, so a path is also identified in lower case there. Where the
 * platform reports inode numbers, the `device:inode` pair joins them: two
 * different names for one inode — a hard link, or any case-differing spelling —
 * share a pair. Every identity is returned as a list of keys; two paths are the
 * same file when any key of one is a key of the other.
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
 * The Node file port: the inspector performs no filesystem access of its own.
 *
 * `read` never reads more than its input's ceiling plus one byte (task 090). It
 * checks the current size first, so a file already over its ceiling is never
 * opened for reading at all; it then reads at most that many bytes and checks
 * the length it actually got, so a file that grew between the check and the read
 * is refused rather than silently accepted. The ceilings come from
 * `inspectionLimits.ts`, the oracle's own declaration, so the CLI and the
 * callable bound identically.
 *
 * `writeText` resolves the destination and every input the report is about to
 * their filesystem identity and refuses a write to an existing input (task
 * 091), so no caller of the callable can turn an evidence path into an input
 * overwrite. The inspector already refuses the exact alias; this is the layer
 * that also recognises relative, symbolic-link, hard-link and case-differing
 * spellings.
 *
 * The refusal is the shared typed error (`aliasError`), so the callable returns
 * its typed refusal instead of raising, and the entry's pre-check prints the
 * same message.
 *
 * `ceilings` maps each inspected input to its contract ceiling; the port only
 * ever bounds by one of them.
 */
function nodeFiles(ceilings, aliasError) {
  const boundedRead = (path) => {
    const ceiling = ceilings.get(resolve(path))
    if (ceiling === undefined) throw new Error(`no inspection ceiling for ${path}`)
    const status = statSync(path)
    if (status.size > ceiling) throw oversizeError(path, status.size, ceiling)
    const handle = openSync(path, 'r')
    try {
      // The file may have grown since `statSync`; never trust the earlier size.
      const permitted = ceiling + 1
      const buffer = Buffer.allocUnsafe(permitted)
      const read = readSync(handle, buffer, 0, permitted, 0)
      if (read > ceiling) throw oversizeError(path, read, ceiling)
      return read === permitted ? buffer : buffer.subarray(0, read)
    } finally {
      closeSync(handle)
    }
  }

  return Object.freeze({
    read: boundedRead,
    writeText: (path, text, inputs = []) => {
      const destination = pathIdentities(path)
      const aliased = inputs.find((input) => sameFile(pathIdentities(input.path), destination))
      if (aliased !== undefined) throw aliasError(aliased.role)
      writeFileSync(path, text, 'utf8')
    },
  })
}

/**
 * The typed refusal of a file over its ceiling.
 *
 * The callable receives it through `files.read`, recognises `code`, and turns it
 * into the matching typed reason (`png_limit` or `snapshot_limit`). The ceiling
 * the port applied is carried for a developer reading a stack trace, never for
 * a decision: the reason is chosen by which input was being read.
 */
function oversizeError(path, size, ceiling) {
  return Object.assign(new Error(`${path}: ${size} bytes exceeds the ${ceiling}-byte limit`), {
    code: 'inspection_input_too_large',
  })
}

const USAGE = 'usage: inspect:png --png <file> --expect-snapshot <file> --chart-id <id> [--evidence <file>]\n'

/** Parse the required options; `{ exit }` means stop with that code. */
function parseCli(argv) {
  let values
  try {
    ;({ values } = parseArgs({
      args: argv,
      options: {
        png: { type: 'string' },
        'expect-snapshot': { type: 'string' },
        'chart-id': { type: 'string' },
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
  const missing = ['png', 'expect-snapshot', 'chart-id'].filter((key) => values[key] === undefined)
  if (missing.length > 0) {
    process.stderr.write(`missing required option(s): ${missing.map((key) => `--${key}`).join(', ')}\n${USAGE}`)
    return { exit: EXIT_USAGE }
  }
  for (const key of ['png', 'expect-snapshot']) {
    if (!existsSync(values[key])) {
      process.stderr.write(`file not found: ${values[key]}\n`)
      return { exit: EXIT_USAGE }
    }
  }
  return { options: values }
}

/**
 * Refuse an evidence destination that resolves to an input before the
 * inspection runs, with the same typed verdict the callable and the port
 * produce.
 *
 * The callable refuses the exact spelling; this resolves the path the way the
 * port does, so the operator sees the typed refusal line and exit code rather
 * than a thrown port error on a spelling-only difference.
 */
function refusedEvidence(options, aliasedInput, evidenceAliasMessage, roles) {
  if (options.evidence === undefined) return null
  const inputs = [
    { path: options.png, role: 'the inspected PNG' },
    { path: options['expect-snapshot'], role: roles.Expectation },
  ]
  const role = aliasedInput(options.evidence, inputs)
  if (role === null) return null
  process.stderr.write(`evidence_aliases_input: ${evidenceAliasMessage(role)}\n`)
  return EXIT_REFUSAL
}

/**
 * The identity probe (a test seam, never read by a normal run).
 *
 * It reports whether each input is the same file as the probed path and whether
 * the evidence spelling is only a spelling difference. The alias matrix uses it
 * on a host that cannot create one of the alias kinds, so the identity rule is
 * proven by the same code the port applies rather than by a weaker imitation.
 */
function probeAlias(options, probe) {
  const destination = pathIdentities(probe)
  const targets = [options.png, options['expect-snapshot']].map((path) => ({
    path,
    sameFile: sameFile(pathIdentities(path), destination),
  }))
  const staleness = options.evidence === undefined
    ? null
    : { spelled: options.evidence === probe, resolved: sameFile(pathIdentities(options.evidence), destination) }
  process.stdout.write(`${JSON.stringify({ probe: destination, targets, staleness })}\n`)
  return EXIT_PASS
}

/** One evidence line: numbers, digests and booleans only, never label text. */
function evidenceLine(evidence) {
  const { itxt, snapshot, chart_id: chartId } = evidence
  return [
    `outcome=${evidence.outcome}`,
    evidence.reason === undefined ? null : `reason=${evidence.reason}`,
    `sha256=${evidence.file_sha256}`,
    `bytes=${evidence.file_bytes}`,
    `size=${evidence.width_px}x${evidence.height_px}`,
    `bit_depth=${evidence.bit_depth}`,
    `colour_type=${evidence.colour_type}`,
    `chunks=${evidence.chunk_types.join(',')}`,
    `itxt_occurrences=${itxt.occurrences}`,
    `metadata_bytes=${itxt.payload_bytes}`,
    `snapshot_sha256=${snapshot.sha256}`,
    `snapshot_matches=${snapshot.matches_expected}`,
    `chart_id_matches=${chartId.matches_expected}`,
  ]
    .filter((field) => field !== null)
    .join(' ')
}

/**
 * The ceilings of the two inspected inputs, keyed by resolved path.
 *
 * The callable reads both through the port, so the port must know which ceiling
 * each path carries. They come from the oracle's own `inspectionLimits.ts`.
 */
function inspectionCeilings(options, limits) {
  return new Map([
    [resolve(options.png), limits.INSPECTED_MAX_ENCODED_BYTES],
    [resolve(options['expect-snapshot']), limits.INSPECTED_MAX_SNAPSHOT_BYTES],
  ])
}

async function main(argv) {
  const parsed = parseCli(argv)
  if (parsed.exit !== undefined) return parsed.exit
  const options = parsed.options

  let inspectManagedChartPng
  let pngInspectionEvidence
  let aliasedInput
  let evidenceAliasMessage
  let evidenceAliasError
  let roles
  let limits
  try {
    ;({ inspectManagedChartPng } = await import(pathToFileURL(INSPECTOR).href))
    ;({ pngInspectionEvidence } = await import(pathToFileURL(EVIDENCE).href))
    limits = await import(pathToFileURL(LIMITS).href)
    ;({ aliasedInput, evidenceAliasError, evidenceAliasMessage, InspectionInputRoles: roles } = await import(pathToFileURL(ALIAS_VOCABULARY).href))
  } catch (error) {
    process.stderr.write(`inspector unavailable: ${error.message}\n`)
    return EXIT_USAGE
  }

  const refused = refusedEvidence(options, aliasedInput, evidenceAliasMessage, roles)
  if (refused !== null) return refused

  // The identity probe is a test seam and runs only when it is the whole request.
  const probe = process.env.MKOBI_INSPECT_ALIAS_PROBE
  if (probe !== undefined && probe !== '' && options.evidence === undefined) {
    return probeAlias(options, probe)
  }

  const report = inspectManagedChartPng({
    pngPath: options.png,
    expectedSnapshotPath: options['expect-snapshot'],
    expectedChartId: options['chart-id'],
    evidencePath: options.evidence,
  }, nodeFiles(inspectionCeilings(options, limits), evidenceAliasError))
  process.stdout.write(`${evidenceLine(pngInspectionEvidence(report))}\n`)
  return report.outcome === 'pass' ? EXIT_PASS : EXIT_REFUSAL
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
