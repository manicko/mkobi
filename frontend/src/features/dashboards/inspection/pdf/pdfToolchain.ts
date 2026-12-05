/**
 * The typed availability probe of the PDF inspection tool chain (task 085).
 *
 * Poppler is absent from this host and from every image the repository builds,
 * so "the oracle cannot run" is the normal case, not an error path bolted on
 * afterwards. This module resolves the three tools and turns every way a tool
 * can be unusable into a typed {@link PdfToolUnavailable} value — never an
 * exception, never a silent pass.
 *
 * Resolution is directory-coherent, so a host carrying several Poppler-derived
 * builds never mixes them:
 *
 * 1. `MKOBI_POPPLER_BIN` (a directory) — an operator-installed build that is not
 *    on `PATH`; it is authoritative whenever it is set, and the entry point
 *    demotes an executable it does not carry to `tool_missing`;
 * 2. otherwise the first `PATH` directory that provides *all three* tools, so the
 *    inspection always reads one build. Git for Windows puts an Xpdf-derived
 *    `pdftotext` on `PATH` (no `-bbox-layout`, exit 99) next to a real Poppler
 *    elsewhere, and a per-tool first hit would mix them (task 255);
 * 3. only when no `PATH` directory carries the whole set, a per-tool first-hit
 *    `PATH` lookup, so a legitimate split install still resolves;
 * 4. nothing — the verdict is `tool_missing` naming the tool.
 *
 * The module has no opinion about *where* the tools came from. A container
 * fallback is deliberately not implemented: every `FROM` in `docker/Dockerfile`
 * is digest-pinned and no image the repository builds carries `poppler-utils`,
 * so a host install is the documented path and a container is an operator-run
 * decision recorded with its own digest.
 */

import { PDF_INSPECTION_TOOLS, type PdfInspectionTool } from './pdfInspectionEvidence.ts'
/** Why one tool could not be used. */
export interface PdfToolUnavailable {
  ok: false
  tool: PdfInspectionTool
  reason: 'tool_missing' | 'tool_not_executable'
  /** Where the probe looked, for the `tool_missing` verdict. */
  searchPath: string
}

/** Where one tool resolved. */
export interface PdfToolResolved {
  ok: true
  tool: PdfInspectionTool
  /** The executable the probe found. */
  command: string
}

export type PdfToolStatus = PdfToolResolved | PdfToolUnavailable

/** The platform surface the probe reads; the twin supplies it directly. */
export interface PdfToolProbeInput {
  /** The environment variable block (`process.env` at the entry point). */
  env: Readonly<Record<string, string | undefined>>
  /** The platform `node:path` semantics belong to. */
  platform: NodeJS.Platform
  /** Resolve one `PATH` entry against a bare command name. */
  resolveOnPath: (command: string, searchPath: string) => string | null
}

/** The environment variable an operator sets to point at a Poppler bin directory. */
export const POPPLER_BIN_ENV = 'MKOBI_POPPLER_BIN' as const

/** The executable suffix each platform's Poppler build carries. */
function executableName(tool: PdfInspectionTool, platform: NodeJS.Platform): string {
  return platform === 'win32' ? `${tool}.exe` : tool
}

/** The environment's `PATH`, as the probe reports it. */
function searchPathOf(env: Readonly<Record<string, string | undefined>>): string {
  return env.PATH ?? env.Path ?? ''
}

/** The platform's `PATH` separator, without importing `node:path` (the module stays pure). */
function pathDelimiter(platform: NodeJS.Platform): string {
  return platform === 'win32' ? ';' : ':'
}

/** The non-empty entries of a `PATH`-like string, in order. */
function searchPathEntries(searchPath: string, platform: NodeJS.Platform): string[] {
  return searchPath.split(pathDelimiter(platform)).filter((entry) => entry !== '')
}

/** Join one directory and an executable name with the platform's separator. */
function joinDirectory(directory: string, executable: string, platform: NodeJS.Platform): string {
  return platform === 'win32'
    ? `${directory.replace(/[\\/]+$/, '')}\\${executable}`
    : `${directory.replace(/\/+$/, '')}/${executable}`
}

/**
 * The absolute commands of every tool when `directory` provides all of them, or
 * `null` when any one is absent.
 *
 * The injected lookup is asked about the single directory, so a directory is
 * coherent only if it carries the whole set — a partial build never stands in
 * for a toolchain. The returned commands are the paths the lookup resolved
 * inside that directory, so they are absolute and toolchain-coherent.
 */
function coherentCommandsInDirectory(
  input: PdfToolProbeInput,
  directory: string,
): Readonly<Record<PdfInspectionTool, string>> | null {
  const commands = {} as Record<PdfInspectionTool, string>
  for (const tool of PDF_INSPECTION_TOOLS) {
    const resolved = input.resolveOnPath(executableName(tool, input.platform), directory)
    if (resolved === null) return null
    commands[tool] = resolved
  }
  return commands
}

/** The first `PATH` directory that provides the whole toolchain, or `null`. */
function firstCoherentOnPath(
  input: PdfToolProbeInput,
  searchPath: string,
): Readonly<Record<PdfInspectionTool, string>> | null {
  for (const directory of searchPathEntries(searchPath, input.platform)) {
    const commands = coherentCommandsInDirectory(input, directory)
    if (commands !== null) return commands
  }
  return null
}

/**
 * Resolve every tool the inspection needs.
 *
 * The returned record is keyed by tool name, so the caller can name exactly
 * which check cannot run. Resolution performs no execution and no I/O of its
 * own: the caller supplies the `PATH` lookup, so this function is a pure
 * decision the twin can assert without touching the host.
 */
export function resolvePdfTools(input: PdfToolProbeInput): Readonly<Record<PdfInspectionTool, PdfToolStatus>> {
  const searchPath = searchPathOf(input.env)
  const bin = input.env[POPPLER_BIN_ENV]
  const statuses = {} as Record<PdfInspectionTool, PdfToolStatus>

  // The override is authoritative whenever it is set: it is returned as
  // candidate paths and the entry point demotes an executable it does not carry
  // to `tool_missing`. This keeps a stale or partial variable from silently
  // borrowing half a toolchain off `PATH`.
  if (bin !== undefined && bin.trim() !== '') {
    for (const tool of PDF_INSPECTION_TOOLS) {
      const executable = executableName(tool, input.platform)
      statuses[tool] = { ok: true, tool, command: joinDirectory(bin, executable, input.platform) }
    }
    return Object.freeze(statuses)
  }

  // Otherwise one `PATH` directory must provide all three tools, so the
  // inspection never mixes two Poppler-derived builds (task 255).
  const coherent = firstCoherentOnPath(input, searchPath)
  for (const tool of PDF_INSPECTION_TOOLS) {
    const executable = executableName(tool, input.platform)
    if (coherent !== null) {
      statuses[tool] = { ok: true, tool, command: coherent[tool] }
      continue
    }
    const resolved = input.resolveOnPath(executable, searchPath)
    statuses[tool] = resolved === null
      ? { ok: false, tool, reason: 'tool_missing', searchPath }
      : { ok: true, tool, command: resolved }
  }
  return Object.freeze(statuses)
}

/** Every tool that could not be resolved, in the inspection's tool order. */
export function missingPdfTools(statuses: Readonly<Record<PdfInspectionTool, PdfToolStatus>>): PdfToolUnavailable[] {
  return PDF_INSPECTION_TOOLS.flatMap((tool) => {
    const status = statuses[tool]
    return status.ok ? [] : [status]
  })
}
