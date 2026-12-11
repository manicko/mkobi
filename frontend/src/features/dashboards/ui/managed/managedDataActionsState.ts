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

import { DashboardPermission, IngestionBatchStatus, PackageDataStatus } from '../../../../shared/types/enums'
import type { DataActionReason } from '../../../../shared/types/managedDashboard.types'
import type { ManagedSavedControlStorage } from '../../model/managedDashboardState'
import type { ManagedBatchPhase, ManagedBatchSnapshot } from '../../../upload'

// Re-exported so dashboard modules and tests keep one import site while the
// definition itself lives in the shared typed contract.
export type { DataActionReason }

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
// Data-action capabilities
// ---------------------------------------------------------------------------

/**
 * The lane phases in which this lane holds admitted work of its own.
 *
 * `observing` is a held batch still being read; `starting`/`uploading`/
 * `finalizing` are the admission itself. `draft`, `idle` and the safety phases
 * (`disposed`, `revoked`) are reported separately.
 */
const ACTIVE_LANE_PHASES: ReadonlySet<ManagedBatchPhase> = new Set<ManagedBatchPhase>([
  'starting',
  'uploading',
  'finalizing',
  'observing',
])

/**
 * The authoritative batch statuses that mean the producer is still working.
 *
 * The confirmation gate is reported separately: an `AWAITING_CONFIRMATION`
 * batch is not progressing, it is waiting for the user.
 */
const IN_PROGRESS_BATCH_STATUSES: ReadonlySet<IngestionBatchStatus> = new Set<IngestionBatchStatus>([
  IngestionBatchStatus.ADMITTING,
  IngestionBatchStatus.QUEUED,
  IngestionBatchStatus.PREPARING,
  IngestionBatchStatus.PUBLISHING,
])

/**
 * Whether this lane's data target is known.
 *
 * A null status means the accepted data state has not been read: neither a reset
 * nor a new import may claim what it would replace. A reupload-required state is
 * known and wanted, so it stays actionable.
 */
export function isKnownDataStatus(status: PackageDataStatus | null): status is PackageDataStatus {
  return status === PackageDataStatus.EMPTY ||
    status === PackageDataStatus.COMPATIBLE ||
    status === PackageDataStatus.REUPLOAD_REQUIRED
}

/**
 * Whether a settled lane whose authority moved may be reopened read-only.
 *
 * The lane does not know its authority revision moved until the authority says
 * so (`revoked`); this flags the settled lane that still holds a known batch, so
 * the dialog can be offered as the place where the sign-in recovery is stated.
 */
export function isAwaitingAuthority(snapshot: ManagedBatchSnapshot): boolean {
  return snapshot.batchId !== null && !snapshot.disposed && !snapshot.revoked &&
    snapshot.view !== null && snapshot.view.ok === true &&
    snapshot.view.terminal &&
    snapshot.observation.stop === 'revoked'
}

/** The plain sentences the surface shows beside an unavailable action. */
export const DATA_ACTION_REASONS: Readonly<Record<DataActionReason, string>> = Object.freeze({
  authority_expired: 'Your session has expired. Sign in again to change this dashboard\u2019s data.',
  owner_unavailable: 'This dashboard\u2019s import lane is no longer available. Reload the page to continue.',
  data_state_unknown: 'The current data state is unavailable, so this action cannot be offered yet.',
  import_in_progress: 'An import is in progress. Use Upload data to follow its progress.',
  previous_import_unresolved: 'A previous import has no confirmed outcome. Use Upload data to check its status.',
  preparing_for_confirmation: 'This import is waiting for your confirmation. Use Upload data to continue it.',
})

/**
 * The lane phase and batch status, reduced to the reason it refuses an action for.
 *
 * The awaiting-confirmation route is derived from the authoritative batch status,
 * never from retryability: `retryable` is also false while the producer is
 * preparing and publishing. Without a trustworthy view, a lane that already
 * holds admitted work keeps the conservative in-progress reason.
 */
function laneReason(snapshot: ManagedBatchSnapshot): DataActionReason | null {
  if (snapshot.uncertain) return 'previous_import_unresolved'
  const view = snapshot.view
  if (view !== null && view.ok === true) {
    if (view.status === IngestionBatchStatus.AWAITING_CONFIRMATION) return 'preparing_for_confirmation'
    if (IN_PROGRESS_BATCH_STATUSES.has(view.status)) return 'import_in_progress'
    return null
  }
  if (snapshot.batchId !== null || ACTIVE_LANE_PHASES.has(snapshot.phase)) return 'import_in_progress'
  return null
}

/** The reason a new import cannot start, or `null` when it can. */
export function startBlockedReason(
  snapshot: ManagedBatchSnapshot, status: PackageDataStatus | null,
): DataActionReason | null {
  if (snapshot.revoked || isAwaitingAuthority(snapshot)) return 'authority_expired'
  if (snapshot.disposed) return 'owner_unavailable'
  const lane = laneReason(snapshot)
  if (lane !== null) return lane
  if (!isKnownDataStatus(status)) return 'data_state_unknown'
  return null
}

/** Why the dialog may not open at all; only losing the lane closes this route. */
export function openBlockedReason(snapshot: ManagedBatchSnapshot): DataActionReason | null {
  if (snapshot.revoked || isAwaitingAuthority(snapshot)) return 'authority_expired'
  if (snapshot.disposed) return 'owner_unavailable'
  return null
}

/**
 * The reason a reset cannot be offered, or `null` when it can.
 *
 * Reset also needs a settled, known data state and a running confirmation may
 * not already hold the dialog.
 */
export function resetBlockedReason(
  snapshot: ManagedBatchSnapshot,
  status: PackageDataStatus | null,
  options: { clearInFlight: boolean; reconciling: boolean; ambiguous: boolean },
): DataActionReason | null {
  if (snapshot.revoked || isAwaitingAuthority(snapshot)) return 'authority_expired'
  if (snapshot.disposed) return 'owner_unavailable'
  if (options.clearInFlight || options.ambiguous) return 'previous_import_unresolved'
  if (options.reconciling) return 'previous_import_unresolved'
  const lane = laneReason(snapshot)
  if (lane !== null) return lane
  if (!isKnownDataStatus(status)) return 'data_state_unknown'
  return null
}

// ---------------------------------------------------------------------------
// The outcome transcript
// ---------------------------------------------------------------------------

/**
 * How one data action ended, as the user last saw it.
 *
 * `published` carries the post-publication fence result as `refreshed`: a
 * settled re-read and an unsettled one are different facts, and the line must
 * never claim a dashboard it could not prove was re-read. The field mirrors
 * `reset_accepted`'s `readOnlyRetry`.
 */
export type DataActionOutcome =
  | { kind: 'published'; revision: number | null; refreshed: boolean }
  | { kind: 'reset_accepted'; readOnlyRetry: boolean }
  | { kind: 'reset_refused'; message: string }
  | { kind: 'reset_unknown'; message: string }

/**
 * A stored outcome.
 *
 * A `published` record written before `refreshed` existed omits it; every other
 * kind has kept its shape. `parseRecord` normalises the legacy record so no
 * `undefined` reaches {@link dataActionView}.
 */
type StoredOutcome =
  | { kind: 'published'; revision: number | null; refreshed?: boolean }
  | Exclude<DataActionOutcome, { kind: 'published' }>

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

function isOutcome(value: unknown): value is StoredOutcome {
  if (typeof value !== 'object' || value === null) return false
  const candidate = value as Record<string, unknown>
  switch (candidate.kind) {
    case 'published':
      // The absent `refreshed` is the legacy record; `parseRecord` supplies it.
      return (candidate.revision === null || typeof candidate.revision === 'number') &&
        (candidate.refreshed === undefined || typeof candidate.refreshed === 'boolean')
    case 'reset_accepted':
      return typeof candidate.readOnlyRetry === 'boolean'
    case 'reset_refused':
    case 'reset_unknown':
      return typeof candidate.message === 'string'
    default:
      return false
  }
}

/** Complete a stored outcome with the field its record predates. */
function normalizeOutcome(outcome: StoredOutcome): DataActionOutcome {
  if (outcome.kind !== 'published') return outcome
  // A record written before the field existed cannot vouch for a settled read.
  return { kind: 'published', revision: outcome.revision, refreshed: outcome.refreshed === true }
}

function parseRecord(raw: string | null): DataActionRecord | null {
  if (raw === null) return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null) return null
    const { outcome, at } = parsed as { outcome?: unknown; at?: unknown }
    if (typeof at !== 'number' || !isOutcome(outcome)) return null
    return { outcome: normalizeOutcome(outcome), at }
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

/**
 * Remove the last outcome for this actor and dashboard. Failures are silent.
 *
 * Symmetric with {@link writeDataActionRecord}: dismissing the line deletes the
 * same transcript key rather than writing an acknowledged marker, so a
 * dismissal can never break the dashboard either.
 */
export function clearDataActionRecord(
  storage: ManagedSavedControlStorage, actorId: string, dashboardId: string,
): void {
  try {
    storage.removeItem(transcriptKey(actorId, dashboardId))
  } catch {
    // Losing a dismissal must never break the dashboard.
  }
}

// ---------------------------------------------------------------------------
// Messages and presentation
// ---------------------------------------------------------------------------

export const RESET_ACCEPTED_MESSAGE =
  'The imported data was reset. The charts stay empty until new files are uploaded.'

export const RESET_ACCEPTED_READ_ONLY_MESSAGE =
  'The imported data was reset. The dashboard could not be re-read yet; refresh the page to load it.'

/** Appended to a publication whose post-publication re-read did not settle. */
export const UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE =
  'The dashboard could not be re-read yet; refresh the page to load it.'

export const RESET_REFUSED_MESSAGE = 'The reset was not accepted.'

export const RESET_UNKNOWN_MESSAGE =
  'The reset could not confirm whether it was applied. Nothing was sent again; check the dashboard ' +
  'to read the current state.'

export const UPLOAD_PUBLISHED_MESSAGE = 'The upload published new data.'

export const RECONCILE_FAILED_MESSAGE = 'The dashboard could not be re-read. Try again later.'

/**
 * The one follow-up an outcome offers.
 *
 * Every outcome offers exactly one control: a refused reset can be retried, an
 * unknown outcome can be reconciled read-only, and both success outcomes can be
 * dismissed. There is no outcome without a follow-up, so there is no `null`
 * branch left to render.
 */
export type DataActionControl = 'retry' | 'reconcile' | 'dismiss'

/** One human line plus the exactly allowed follow-up for an outcome. */
export interface DataActionView {
  severity: 'success' | 'warning' | 'error' | 'info'
  message: string
  action: DataActionControl
}

export function dataActionView(record: DataActionRecord): DataActionView {
  const outcome = record.outcome
  switch (outcome.kind) {
    case 'published': {
      const revision = outcome.revision === null ? '' : ` Publication revision ${outcome.revision}.`
      // An unsettled re-read is stated, never silently presented as a settled one.
      const unsettled = outcome.refreshed ? '' : ` ${UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE}`
      return {
        severity: 'success',
        message: `${UPLOAD_PUBLISHED_MESSAGE}${revision}${unsettled}`,
        action: 'dismiss',
      }
    }
    case 'reset_accepted':
      return {
        severity: 'success',
        message: outcome.readOnlyRetry ? RESET_ACCEPTED_READ_ONLY_MESSAGE : RESET_ACCEPTED_MESSAGE,
        action: 'dismiss',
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
