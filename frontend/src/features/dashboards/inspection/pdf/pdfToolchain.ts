/**
 * The typed availability probe of the PDF inspection tool chain (task 085).
 *
 * Poppler is absent from this host and from every image the repository builds,
 * so "the oracle cannot run" is the normal case, not an error path bolted on
 * afterwards. This module resolves the three tools and turns every way a tool
 * can be unusable into a typed {@link PdfToolUnavailable} value — never an
 * exception, never a silent pass.
 *
 * Resolution order for each tool:
 *
 * 1. `MKOBI_POPPLER_BIN` (a directory) — an operator-installed build that is not
 *    on `PATH`;
 * 2. a `PATH` lookup, which is platform-native and therefore needs no shell;
 * 3. nothing — the verdict is `tool_missing` naming the tool.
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
  for (const tool of PDF_INSPECTION_TOOLS) {
    const executable = executableName(tool, input.platform)
    if (bin !== undefined && bin.trim() !== '') {
      const joined = input.platform === 'win32' ? `${bin.replace(/[\\/]+$/, '')}\\${executable}` : `${bin.replace(/\/+$/, '')}/${executable}`
      // The directory form is a *candidate*, not a proof: the entry point checks
      // that the executable exists and demotes an absent one to `tool_missing`,
      // so a stale environment variable never reports a runnable tool.
      statuses[tool] = { ok: true, tool, command: joined }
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
