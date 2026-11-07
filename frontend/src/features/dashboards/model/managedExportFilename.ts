/**
 * Portable artifact filenames for the managed V2 dashboard export (task 006).
 *
 * One pure helper derives the suggested file name for both artifact formats.
 * It has no dependency, reads no browser state and never throws, so a headless
 * caller and the UI derive exactly the same name.
 *
 * Contract (plan 26, DV2-4B):
 *
 * - The stem is ASCII and starts with `mkobi-`.
 * - Only `a-z`, `0-9` and `-` survive; every other run (Cyrillic letters, path
 *   separators, control characters, dots) collapses to one hyphen. A name can
 *   therefore never carry `..`, `/`, `\` or a control character.
 * - The stem is at most 120 characters, including the `mkobi-` prefix.
 * - A declaration that sanitizes to nothing falls back to the generic
 *   `dashboard` stem, so an export never produces an extension-only name.
 * - The exact format extension is appended by the caller: `.png` or `.pdf`.
 */

/** The suggested filename stem every artifact starts with. */
export const MANAGED_EXPORT_FILENAME_PREFIX = 'mkobi-' as const

/** The stem used when a declaration carries no usable ASCII text. */
export const MANAGED_EXPORT_FALLBACK_STEM = 'dashboard' as const

/** The maximum filename stem length the shared contract allows. */
export const MANAGED_EXPORT_MAX_STEM_LENGTH = 120 as const

/**
 * Sanitize one declaration into a lowercase ASCII filename stem.
 *
 * The code is preferred over the label because it is stable across locales:
 * `managedExportFilenameStem('G01', 'Динамика объемов')` is `mkobi-g01`. The
 * label is only contributing text when the code sanitizes to nothing.
 */
export function managedExportFilenameStem(code: string, label: string | null): string {
  const body = [code, label ?? '']
    .map((part) =>
      part
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, ''),
    )
    .find((part) => part.length > 0)
  const full = `${MANAGED_EXPORT_FILENAME_PREFIX}${body ?? MANAGED_EXPORT_FALLBACK_STEM}`
  return full.length <= MANAGED_EXPORT_MAX_STEM_LENGTH
    ? full
    : full.slice(0, MANAGED_EXPORT_MAX_STEM_LENGTH).replace(/-+$/g, '')
}

/**
 * The suggested file name for an artifact of `extension` (without the dot).
 *
 * The caller passes the exact format extension — `png` or `pdf` — and this
 * helper only appends it, so a refused or oversized export can never produce a
 * different name for the formats.
 */
export function managedExportFilename(
  code: string,
  label: string | null,
  extension: 'png' | 'pdf',
): string {
  return `${managedExportFilenameStem(code, label)}.${extension}`
}
