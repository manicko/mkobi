/**
 * The alias vocabulary shared by the two export inspectors (task 091).
 *
 * An inspection writes its evidence record to a path the caller supplies. When
 * that path resolves to one of the files the inspection read, the write would
 * destroy the artifact the evidence is about — Codex reproduced exactly that by
 * passing a real chart PNG as its own evidence destination. Both inspectors
 * therefore name each input they read in the injected file port, and the port
 * refuses a write whose destination is the same file.
 *
 * "The same file" is decided by filesystem identity, not by string equality:
 * the caller's evidence path is compared against the paths the port was given,
 * and on a host the port may resolve a relative path, a symbolic link, a hard
 * link or a case-differing spelling to the file it really is. A port that
 * cannot resolve identities still gets the exact-path comparison, so the
 * contract holds for every caller and is stricter on the committed CLI.
 */

/** One file an inspection reads, by the role it plays in the request. */
export interface InspectionInput {
  /** The caller's path, exactly as it was passed in. */
  path: string
  /** Which input this is, in the words the refusal message uses. */
  role: InspectionInputRole
}

/**
 * The roles an evidence destination can alias.
 *
 * The two inspectors read different files, so the second role is named for the
 * pair of files the inspection is comparing.
 */
export const InspectionInputRoles = {
  /** The export artifact under inspection (a PNG or a PDF). */
  Artifact: 'the inspected artifact',
  /** The expectation the artifact is compared with (a snapshot or an expectation document). */
  Expectation: 'the inspected expectation',
} as const

/** A file the evidence destination may alias, named as the refusal message names it. */
export type InspectionInputRole = string

/**
 * The role of the input an evidence destination resolves to, or `null` when the
 * destination is not one of the inputs.
 *
 * A port implementation may override this with a filesystem resolver (real
 * paths and inode identity); the default is the exact comparison every port
 * can make without touching the filesystem.
 */
export function aliasedInput(evidencePath: string, inputs: readonly InspectionInput[]): InspectionInputRole | null {
  return inputs.find((input) => input.path === evidencePath)?.role ?? null
}

/** The typed reason both inspectors report for an aliased evidence destination. */
export const EVIDENCE_ALIASES_INPUT = 'evidence_aliases_input' as const

/** The message both inspectors report for an aliased evidence destination. */
export function evidenceAliasMessage(role: InspectionInputRole): string {
  return `The evidence destination is ${role}, so the evidence was not written.`
}

/**
 * The error a file port throws when its destination resolves to an input.
 *
 * The port may be able to resolve identities the inspector cannot (a relative
 * spelling, a symbolic link), so the inspector converts this error into the same
 * typed refusal the exact-path guard returns instead of surfacing an exception.
 * It is a plain `Error` with a `code` so it survives the `.mjs` entries, which
 * import this module under Node's type stripping.
 */
export function evidenceAliasError(role: InspectionInputRole): Error {
  return Object.assign(new Error(evidenceAliasMessage(role)), { code: EVIDENCE_ALIASES_INPUT, role })
}

/** The role an error names, when it is an alias refusal and not another failure. */
export function evidenceAliasRole(error: unknown): InspectionInputRole | null {
  if (!(error instanceof Error)) return null
  const { code, role } = error as { code?: unknown; role?: unknown }
  return code === EVIDENCE_ALIASES_INPUT ? (typeof role === 'string' ? role : InspectionInputRoles.Artifact) : null
}
