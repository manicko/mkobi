/**
 * Non-component surface of the managed data actions (024).
 *
 * Kept out of the component module so it exports only React components (the
 * `react-refresh/only-export-components` invariant), exactly as
 * `managedDashboardViewState.ts` is split from `ManagedDashboardView.tsx`.
 *
 * Everything here is pure: the permission gate, the outcome transcript (a
 * per-actor, per-dashboard session record) and its presentation. The component
 * owns the requests; this module owns what a caller may do and what the user
 * sees afterwards.
 */

import { DashboardPermission } from '../../../../shared/types/enums'
import type { ManagedSavedControlStorage } from '../../model/managedDashboardState'

// ---------------------------------------------------------------------------
// Permission gate
// ---------------------------------------------------------------------------

/** The permissions that may change a dashboard's imported data. */
const MUTATING_PERMISSIONS: ReadonlySet<DashboardPermission> = new Set<DashboardPermission>([
  DashboardPermission.EDIT,
  DashboardPermission.ADMIN,
])

/** Whether this permission may upload or reset a dashboard's data. */
export function canMutateDashboardData(permission: DashboardPermission): boolean {
  return MUTATING_PERMISSIONS.has(permission)
}

// ---------------------------------------------------------------------------
// The outcome transcript
// ---------------------------------------------------------------------------

/** How one data action ended, as the user last saw it. */
export type DataActionOutcome =
  | { kind: 'published'; revision: number | null }
  | { kind: 'reset_accepted'; readOnlyRetry: boolean }
  | { kind: 'reset_refused'; message: string }
  | { kind: 'reset_unknown'; message: string }

/**
 * The visible transcript of the last data action.
 *
 * A refusal may be retried only through the explicit confirmation. An unknown
 * outcome is read-only: it can be reconciled, never re-sent.
 */
export interface DataActionRecord {
  outcome: DataActionOutcome
  /** When the outcome was recorded, in epoch milliseconds. */
  at: number
}

function transcriptKey(actorId: string, dashboardId: string): string {
  return `mkobi:managed-data-action:v1:${encodeURIComponent(actorId)}:${encodeURIComponent(dashboardId)}`
}

function isOutcome(value: unknown): value is DataActionOutcome {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Record<string, unknown>
  switch (candidate.kind) {
    case 'published':
      return candidate.revision === null || typeof candidate.revision === 'number'
    case 'reset_accepted':
      return typeof candidate.readOnlyRetry === 'boolean'
    case 'reset_refused':
    case 'reset_unknown':
      return typeof candidate.message === 'string'
    default:
      return false
  }
}

function parseRecord(raw: string | null): DataActionRecord | null {
  if (raw === null) return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null) return null
    const { outcome, at } = parsed as { outcome?: unknown; at?: unknown }
    if (typeof at !== 'number' || !isOutcome(outcome)) return null
    return { outcome, at }
  } catch {
    return null
  }
}

/** Read the last outcome for this actor and dashboard, if one is stored. */
export function readDataActionRecord(
  storage: ManagedSavedControlStorage, actorId: string, dashboardId: string,
): DataActionRecord | null {
  try {
    return parseRecord(storage.getItem(transcriptKey(actorId, dashboardId)))
  } catch {
    return null
  }
}

/** Persist the last outcome for this actor and dashboard. Failures are silent. */
export function writeDataActionRecord(
  storage: ManagedSavedControlStorage, actorId: string, dashboardId: string, record: DataActionRecord,
): void {
  try {
    storage.setItem(transcriptKey(actorId, dashboardId), JSON.stringify(record))
  } catch {
    // Losing a transcript entry must never break the dashboard.
  }
}

// ---------------------------------------------------------------------------
// Messages and presentation
// ---------------------------------------------------------------------------

export const RESET_ACCEPTED_MESSAGE =
  'The imported data was reset. The charts stay empty until new files are uploaded.'

export const RESET_ACCEPTED_READ_ONLY_MESSAGE =
  'The imported data was reset. The dashboard could not be re-read yet; refresh the page to load it.'

export const RESET_REFUSED_MESSAGE = 'The reset was not accepted.'

export const RESET_UNKNOWN_MESSAGE =
  'The reset could not confirm whether it was applied. Nothing was sent again; check the dashboard ' +
  'to read the current state.'

export const UPLOAD_PUBLISHED_MESSAGE = 'The upload published new data.'

export const RECONCILE_FAILED_MESSAGE = 'The dashboard could not be re-read. Try again later.'

/** One human line plus the exactly allowed follow-up for an outcome. */
export interface DataActionView {
  severity: 'success' | 'warning' | 'error' | 'info'
  message: string
  action: 'retry' | 'reconcile' | null
}

export function dataActionView(record: DataActionRecord): DataActionView {
  const outcome = record.outcome
  switch (outcome.kind) {
    case 'published':
      return {
        severity: 'success',
        message: outcome.revision === null
          ? UPLOAD_PUBLISHED_MESSAGE
          : `${UPLOAD_PUBLISHED_MESSAGE} Publication revision ${outcome.revision}.`,
        action: null,
      }
    case 'reset_accepted':
      return {
        severity: 'success',
        message: outcome.readOnlyRetry ? RESET_ACCEPTED_READ_ONLY_MESSAGE : RESET_ACCEPTED_MESSAGE,
        action: null,
      }
    case 'reset_refused':
      return { severity: 'error', message: `${RESET_REFUSED_MESSAGE} ${outcome.message}`, action: 'retry' }
    case 'reset_unknown':
      return { severity: 'warning', message: `${RESET_UNKNOWN_MESSAGE} ${outcome.message}`, action: 'reconcile' }
  }
}

/** Slightly prefixed helper so callers do not restate the prefix. */
export function newConfirmationToken(dashboardId: string): string {
  return `${dashboardId}:${globalThis.crypto.randomUUID()}`
}
