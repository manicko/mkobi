/**
 * Pure dashboard-creation model: two explicit modes, branch validation and
 * request projection. Nothing here imports React or the transport, so the same
 * rules are callable from a form, a CLI or a test.
 *
 * The two modes are structurally disjoint (`mode` discriminant) instead of
 * optional fields, so a state that is half "blank" and half "package" cannot be
 * represented at all.
 */

import { z } from 'zod'
import type {
  CapturedSessionAuthority,
  DashboardPackageCreateRequest,
  DashboardPackageDescriptor,
} from './dashboardPackage.types'
import { DASHBOARD_DESCRIPTION_MAX_LENGTH } from '../../../shared/api/generated/constraints'
import { boundedCodePoints } from '../../../shared/types/formSchemas'

export const DASHBOARD_CREATION_MODES = {
  BLANK: 'blank',
  FROM_PACKAGE: 'from-package',
} as const

export type DashboardCreationMode = (typeof DASHBOARD_CREATION_MODES)[keyof typeof DASHBOARD_CREATION_MODES]

export const PACKAGE_NAME_MIN_LENGTH = 3
export const PACKAGE_NAME_MAX_LENGTH = 100
// Bound to the generated projection of the server-owned dashboard description
// limit, so this copy cannot drift from the contract it mirrors.
export const PACKAGE_DESCRIPTION_MAX_LENGTH = DASHBOARD_DESCRIPTION_MAX_LENGTH

/** What the user typed in each shared field, before any branch interpretation. */
export interface DashboardCreationDraft {
  readonly name: string
  readonly description: string
}

/**
 * The mirror of the generic `createDashboardSchema` (`shared/types/formSchemas`).
 *
 * It is a distinct copy on purpose: package mode must not inherit the generic
 * ASCII-only name regex, and the generic schema stays the owner of its own
 * rules. The description bound is not a second copy: it is the generated
 * `DASHBOARD_DESCRIPTION_MAX_LENGTH` projection, shared through
 * `boundedCodePoints`. `dashboardCreation.test.ts` pins this copy to identical
 * behaviour so the two cannot drift apart unnoticed.
 *
 * `layout` lives here so a real mode change carries it over; only the blank
 * mode ever projects it.
 */
export const genericDashboardDraftSchema = z.object({
  name: z.string()
    .min(3, { error: 'Name must be at least 3 characters' })
    .max(100, { error: 'Name must be at most 100 characters' })
    .regex(/^[a-zA-Z0-9\s-]+$/, {
      error: 'Name can only contain letters, numbers, spaces, and hyphens',
    }),
  description: boundedCodePoints(
    DASHBOARD_DESCRIPTION_MAX_LENGTH,
    `Description must be at most ${DASHBOARD_DESCRIPTION_MAX_LENGTH} characters`,
  ).optional(),
  layout: z.enum(['single-column', 'two-columns', 'grid']).optional(),
})

/**
 * Package-mode rules: the package apply boundary only bounds length (3..100,
 * Unicode allowed). The name is required because a new instance is created.
 */
export const packageDashboardDraftSchema = z.object({
  name: z.string()
    .min(PACKAGE_NAME_MIN_LENGTH, { error: 'Name must be at least 3 characters' })
    .max(PACKAGE_NAME_MAX_LENGTH, { error: 'Name must be at most 100 characters' }),
  description: boundedCodePoints(
    PACKAGE_DESCRIPTION_MAX_LENGTH,
    `Description must be at most ${PACKAGE_DESCRIPTION_MAX_LENGTH} characters`,
  ).optional(),
})

export interface BlankDashboardDraft extends DashboardCreationDraft {
  readonly mode: typeof DASHBOARD_CREATION_MODES.BLANK
  readonly layout: string | undefined
}

export interface FromPackageDashboardDraft extends DashboardCreationDraft {
  readonly mode: typeof DASHBOARD_CREATION_MODES.FROM_PACKAGE
  /** The selected descriptor itself, never a free-text key. */
  readonly package: DashboardPackageDescriptor | null
}

export type DashboardCreationDraftState = BlankDashboardDraft | FromPackageDashboardDraft

/** A closed create payload; a package payload can never carry layout or config. */
export type DashboardCreationRequest =
  | { readonly name: string; readonly description?: string; readonly layout?: string }
  | DashboardPackageCreateRequest

export interface DashboardCreationIssue {
  readonly field: 'package' | 'name' | 'description' | 'layout'
  readonly message: string
}

export type DashboardCreationValidation =
  | { readonly ok: true; readonly request: DashboardCreationRequest }
  | { readonly ok: false; readonly issues: readonly DashboardCreationIssue[] }

/** The model never dispatches; a caller supplies the real client and its capture. */
export type DashboardCreationClient = (
  packageKey: string,
  request: DashboardPackageCreateRequest,
  authority: CapturedSessionAuthority,
) => Promise<{ dashboardId: string }>

export function createBlankDraft(
  name = '',
  description = '',
  layout?: string,
): BlankDashboardDraft {
  return { mode: DASHBOARD_CREATION_MODES.BLANK, name, description, layout }
}

export function createPackageDraft(
  pkg: DashboardPackageDescriptor,
  name: string,
  description = '',
): FromPackageDashboardDraft {
  return { mode: DASHBOARD_CREATION_MODES.FROM_PACKAGE, package: pkg, name, description }
}

const DRAFT_FIELD_NAMES = ['name', 'description', 'layout'] as const

type DraftFieldName = (typeof DRAFT_FIELD_NAMES)[number]

function isDraftField(name: PropertyKey): name is DraftFieldName {
  return typeof name === 'string' && (DRAFT_FIELD_NAMES as readonly string[]).includes(name)
}

function issuesFrom(error: z.ZodError, fallback: DashboardCreationIssue['field']): DashboardCreationIssue[] {
  return error.issues.map((issue) => {
    const field = issue.path[0]
    return { field: isDraftField(field) ? field : fallback, message: issue.message }
  })
}

/** Validate one draft under its own branch rules and project only that branch. */
export function validateDashboardCreation(state: DashboardCreationDraftState): DashboardCreationValidation {
  const shared = { name: state.name, description: state.description }
  if (state.mode === DASHBOARD_CREATION_MODES.BLANK) {
    const parsed = genericDashboardDraftSchema.safeParse({ ...shared, layout: state.layout })
    if (!parsed.success) return { ok: false, issues: issuesFrom(parsed.error, 'name') }
    const request: DashboardCreationRequest = {
      name: parsed.data.name,
      description: parsed.data.description,
      layout: parsed.data.layout,
    }
    return { ok: true, request }
  }

  const issues: DashboardCreationIssue[] = []
  if (state.package === null) {
    issues.push({ field: 'package', message: 'Select a package to create a dashboard from' })
  }
  const parsed = packageDashboardDraftSchema.safeParse(shared)
  if (!parsed.success) {
    issues.push(...issuesFrom(parsed.error, 'name'))
    return { ok: false, issues }
  }
  if (state.package === null) return { ok: false, issues }

  const request: DashboardPackageCreateRequest = parsed.data.description
    ? { name: parsed.data.name, description: parsed.data.description }
    : { name: parsed.data.name }
  return { ok: true, request }
}

/**
 * Switch modes while keeping the common values the user already typed.
 *
 * The hidden branch is what changes: blank -> package drops `layout` and starts
 * with no selection; package -> blank carries no package reference and has no
 * layout to restore.
 */
export function switchCreationMode(
  state: DashboardCreationDraftState,
  mode: DashboardCreationMode,
): DashboardCreationDraftState {
  if (state.mode === mode) return state
  if (mode === DASHBOARD_CREATION_MODES.FROM_PACKAGE) {
    return createPackageDraftWithNoSelection(state.name, state.description)
  }
  const layout = state.mode === DASHBOARD_CREATION_MODES.BLANK ? state.layout : undefined
  return createBlankDraft(state.name, state.description, layout)
}

function createPackageDraftWithNoSelection(
  name: string,
  description: string,
): FromPackageDashboardDraft {
  return { mode: DASHBOARD_CREATION_MODES.FROM_PACKAGE, package: null, name, description }
}

/**
 * Resolve a raw option (a descriptor, a stale row, arbitrary text) to a
 * descriptor that is present in the given catalog. Anything else is `null`.
 */
export function selectPackage(
  catalog: readonly DashboardPackageDescriptor[],
  candidate: unknown,
): DashboardPackageDescriptor | null {
  if (typeof candidate !== 'object' || candidate === null) return null
  const key = (candidate as { key?: unknown }).key
  if (typeof key !== 'string' || key.length === 0) return null
  return catalog.find((descriptor) => descriptor.key === key) ?? null
}

/**
 * Offer the package's title as the instance name.
 *
 * A dirty name (anything the user typed that differs from the previous
 * suggestion) is preserved untouched. An unchanged name is replaced verbatim:
 * the title is never truncated, so an over-long title stays editable and the
 * caller's validation reports it instead of writing a cut-off name.
 */
export function suggestPackageName(
  currentName: string,
  pkg: DashboardPackageDescriptor,
  lastSuggestion?: string,
): string {
  if (currentName.length === 0) return pkg.title
  if (lastSuggestion !== undefined && currentName === lastSuggestion) return pkg.title
  return currentName
}
