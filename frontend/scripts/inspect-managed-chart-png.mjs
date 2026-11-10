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
 * exactly once, lazily, through a `file://` URL (bare specifiers and alias
 * resolution are unavailable outside the bundler). The inspector has no
 * runtime import of the production export writer, so it stays the writer's
 * independent oracle.
 *
 * Exit codes: 0 pass · 1 artifact refusal · 3 usage or I/O error.
 */

import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'

const EXIT_PASS = 0
const EXIT_REFUSAL = 1
const EXIT_USAGE = 3

const SRC = [fileURLToPath(new URL('.', import.meta.url)), '..', 'src', 'features', 'dashboards', 'inspection', 'png']
const INSPECTOR = join(...SRC, 'inspectManagedChartPng.ts')
const EVIDENCE = join(...SRC, 'inspectionEvidence.ts')

/** The Node file port: the inspector performs no filesystem access of its own. */
const NODE_FILES = Object.freeze({
  read: (path) => readFileSync(path),
  writeText: (path, text) => { writeFileSync(path, text, 'utf8') },
})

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

async function main(argv) {
  const parsed = parseCli(argv)
  if (parsed.exit !== undefined) return parsed.exit
  const options = parsed.options

  let inspectManagedChartPng
  let pngInspectionEvidence
  try {
    ;({ inspectManagedChartPng } = await import(pathToFileURL(INSPECTOR).href))
    ;({ pngInspectionEvidence } = await import(pathToFileURL(EVIDENCE).href))
  } catch (error) {
    process.stderr.write(`inspector unavailable: ${error.message}\n`)
    return EXIT_USAGE
  }

  const report = inspectManagedChartPng({
    pngPath: options.png,
    expectedSnapshotPath: options['expect-snapshot'],
    expectedChartId: options['chart-id'],
    evidencePath: options.evidence,
  }, NODE_FILES)
  process.stdout.write(`${evidenceLine(pngInspectionEvidence(report))}\n`)
  return report.outcome === 'pass' ? EXIT_PASS : EXIT_REFUSAL
}

main(process.argv.slice(2)).then(
  (code) => {
    process.exitCode = code
  },
  (error) => {
    process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`)
    process.exitCode = EXIT_USAGE
  },
)
