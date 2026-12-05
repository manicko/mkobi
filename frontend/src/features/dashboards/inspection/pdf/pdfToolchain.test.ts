/**
 * @vitest-environment node
 *
 * Directory-coherent resolution of the PDF inspection toolchain (task 255).
 *
 * The probe must never mix two Poppler-derived builds. Git for Windows ships an
 * Xpdf-derived `pdftotext` on `PATH` that lacks `-bbox-layout` and answers with
 * exit 99, while `pdfinfo`/`pdffonts` come from a real Poppler build elsewhere;
 * a per-tool first-hit lookup then reports `tool_failed` on six real-toolchain
 * cases whenever the hook runs under Git Bash. These cases assert the smallest
 * fix: a single `PATH` directory that carries all three tools wins, with the
 * `MKOBI_POPPLER_BIN` override still authoritative and a per-tool fallback when
 * no directory carries the whole set.
 *
 * The cases use real temporary directories and the same existence-based lookup
 * the CLI supplies, so the resolver is exercised through its public surface with
 * no host dependency on what this machine happens to have installed.
 */

import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { delimiter, join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
import { PDF_INSPECTION_TOOLS } from './pdfInspectionEvidence'
import { missingPdfTools, POPPLER_BIN_ENV, resolvePdfTools } from './pdfToolchain'

const temporaryDirectories: string[] = []

/** A fresh temporary directory, removed after each case. */
function temporaryDirectory(prefix: string): string {
  const directory = mkdtempSync(join(tmpdir(), prefix))
  temporaryDirectories.push(directory)
  return directory
}

afterEach(() => {
  while (temporaryDirectories.length > 0) {
    rmSync(temporaryDirectories.pop() as string, { recursive: true, force: true })
  }
})

/** The executable file name for one tool on this host. */
function executableName(tool: string): string {
  return process.platform === 'win32' ? `${tool}.exe` : tool
}

/** Create a stand-in executable; the resolver and the entry's probe test existence only. */
function installTool(directory: string, tool: string): void {
  writeFileSync(join(directory, executableName(tool)), '', 'utf8')
}

/** The `PATH` lookup the CLI supplies: join each entry with the name and test existence. */
function resolveOnPath(command: string, searchPath: string): string | null {
  for (const directory of searchPath.split(delimiter)) {
    if (directory === '') continue
    const candidate = join(directory, command)
    if (existsSync(candidate)) return candidate
  }
  return null
}

describe('directory-coherent PDF toolchain resolution', () => {
  it('picks the first PATH directory that provides all three tools, not the first per-tool hit', () => {
    // A MIXED PATH: the earlier directory carries only a (Git-like, Xpdf-derived)
    // `pdftotext`; the later directory carries the complete toolchain.
    const partial = temporaryDirectory('mkobi-partial-')
    installTool(partial, 'pdftotext')
    const complete = temporaryDirectory('mkobi-complete-')
    for (const tool of PDF_INSPECTION_TOOLS) installTool(complete, tool)

    const searchPath = [partial, complete].join(delimiter)
    const statuses = resolvePdfTools({ env: { PATH: searchPath }, platform: process.platform, resolveOnPath })

    expect(missingPdfTools(statuses)).toEqual([])
    // Every tool comes from the coherent directory, `pdftotext` included.
    for (const tool of PDF_INSPECTION_TOOLS) {
      expect(statuses[tool]).toMatchObject({ ok: true, command: join(complete, executableName(tool)) })
    }
  })

  it('prefers MKOBI_POPPLER_BIN over a complete PATH directory', () => {
    const override = temporaryDirectory('mkobi-override-')
    for (const tool of PDF_INSPECTION_TOOLS) installTool(override, tool)
    const pathDirectory = temporaryDirectory('mkobi-path-')
    for (const tool of PDF_INSPECTION_TOOLS) installTool(pathDirectory, tool)

    const statuses = resolvePdfTools({
      env: { [POPPLER_BIN_ENV]: override, PATH: pathDirectory },
      platform: process.platform,
      resolveOnPath,
    })

    for (const tool of PDF_INSPECTION_TOOLS) {
      expect(statuses[tool]).toMatchObject({ ok: true, command: join(override, executableName(tool)) })
    }
  })

  it('keeps an incomplete MKOBI_POPPLER_BIN authoritative, leaving demotion to the entry point', () => {
    // A partial override must not silently borrow tools off a complete PATH: the
    // entry point demotes an executable the override does not carry to
    // `tool_missing`, which is how the shaped-host cases stay deterministic.
    const partialOverride = temporaryDirectory('mkobi-override-partial-')
    installTool(partialOverride, 'pdfinfo')
    const complete = temporaryDirectory('mkobi-path-complete-')
    for (const tool of PDF_INSPECTION_TOOLS) installTool(complete, tool)

    const statuses = resolvePdfTools({
      env: { [POPPLER_BIN_ENV]: partialOverride, PATH: complete },
      platform: process.platform,
      resolveOnPath,
    })

    for (const tool of PDF_INSPECTION_TOOLS) {
      expect(statuses[tool]).toMatchObject({ ok: true, command: join(partialOverride, executableName(tool)) })
    }
  })

  it('falls back to per-tool first-hit resolution when no directory provides all three', () => {
    // A legitimate split install: each tool lives in a different directory, so no
    // single directory is coherent and the historical per-tool lookup must run.
    const info = temporaryDirectory('mkobi-info-')
    const fonts = temporaryDirectory('mkobi-fonts-')
    const text = temporaryDirectory('mkobi-text-')
    installTool(info, 'pdfinfo')
    installTool(fonts, 'pdffonts')
    installTool(text, 'pdftotext')

    const searchPath = [info, fonts, text].join(delimiter)
    const statuses = resolvePdfTools({ env: { PATH: searchPath }, platform: process.platform, resolveOnPath })

    expect(missingPdfTools(statuses)).toEqual([])
    expect(statuses.pdfinfo).toMatchObject({ ok: true, command: join(info, executableName('pdfinfo')) })
    expect(statuses.pdffonts).toMatchObject({ ok: true, command: join(fonts, executableName('pdffonts')) })
    expect(statuses.pdftotext).toMatchObject({ ok: true, command: join(text, executableName('pdftotext')) })
  })
})
