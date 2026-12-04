#!/usr/bin/env node
// Generate the single TypeScript module for the backend OpenAPI contract.
//
// The backend document is exported deterministically from the live application
// by `.ai/tools/export_openapi.py` inside the pinned `test-app` image and
// committed at `.ai/context/openapi.json`. This script is the one host-side
// consumer: it runs the lockfile-pinned `openapi-typescript` in types-only mode
// and writes exactly one module under `src/shared/api/generated/`.
//
//   node scripts/generate-api-types.mjs           # write the module
//   node scripts/generate-api-types.mjs --check   # diff without touching the tree
//
// Both the OpenAPI document and the generated module are generated artifacts;
// never hand-edit either. The generated module carries openapi-typescript's own
// "do not make direct changes" header.

import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import openapiTS from 'openapi-typescript'

const scriptDir = dirname(fileURLToPath(import.meta.url))
const frontendDir = resolve(scriptDir, '..')
const repoRoot = resolve(frontendDir, '..')

const INPUT = join(repoRoot, '.ai', 'context', 'openapi.json')
const OUTPUT = join(frontendDir, 'src', 'shared', 'api', 'generated', 'api.ts')

// Normalise line endings so a CRLF checkout does not report a false drift.
function normalise(text) {
  return text.replace(/\r\n/g, '\n')
}

async function render() {
  let document
  try {
    document = JSON.parse(readFileSync(INPUT, 'utf8'))
  } catch (error) {
    throw new Error(
      `Cannot read the OpenAPI document at ${INPUT}. ` +
        'Export it inside the test-app image with .ai/tools/export_openapi.py first.',
      { cause: error },
    )
  }
  return normalise(await openapiTS(document))
}

async function main() {
  const check = process.argv.includes('--check')
  const generated = await render()

  if (!check) {
    mkdirSync(dirname(OUTPUT), { recursive: true })
    writeFileSync(OUTPUT, generated, 'utf8')
    process.stdout.write(`Wrote generated API types to ${OUTPUT}\n`)
    return
  }

  // Generate into a throwaway directory, then diff against the committed file:
  // the check never writes anywhere inside the repository.
  const tempDir = mkdtempSync(join(tmpdir(), 'mkobi-api-types-'))
  try {
    const tempPath = join(tempDir, 'api.ts')
    writeFileSync(tempPath, generated, 'utf8')
    const fresh = normalise(readFileSync(tempPath, 'utf8'))

    let committed = null
    try {
      committed = normalise(readFileSync(OUTPUT, 'utf8'))
    } catch {
      committed = null
    }

    if (committed === null) {
      process.stderr.write(
        `Generated API types are missing: ${OUTPUT}\n` +
          'Run `npm --prefix frontend run generate` and commit the result.\n',
      )
      process.exitCode = 1
      return
    }
    if (fresh !== committed) {
      process.stderr.write(
        `Generated API types are out of date: ${OUTPUT}\n` +
          'Run `npm --prefix frontend run generate` and commit the result.\n',
      )
      process.exitCode = 1
      return
    }
    process.stdout.write(`Generated API types are current: ${OUTPUT}\n`)
  } finally {
    rmSync(tempDir, { recursive: true, force: true })
  }
}

main().catch((error) => {
  process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`)
  process.exitCode = 1
})
