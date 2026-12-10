/**
 * Non-component surface of the managed dashboard view.
 *
 * Kept out of the component module so the component file exports only the
 * React component (the `react-refresh/only-export-components` invariant) while
 * the header/action seam (B06), the pre-chart state messages and the
 * generation derivation stay importable and independently testable — the same
 * split the charts feature uses for `chartStates.ts`.
 */

import type { ReactNode } from 'react'
import type {
  DashboardDetail,
  DashboardPackageBinding,
  DashboardPackageDataState,
} from '../../../../shared/types/api.types'
import type {
  CoverageMetadata,
  DashboardQueryGeneration,
  ExpectedGeneration,
} from '../../../../shared/types/managedDashboard.types'
import type { PackageDataStatus, DashboardPermission } from '../../../../shared/types/enums'
import type {
  ManagedFenceInput,
  ManagedFenceResult,
  ManagedDashboardQueryState,
} from '../../api/managedDashboardApi'
import type { DashboardDetailAuthority } from '../../api/dashboardApi'
import type { ManagedV2ApplyOutcome } from '../../model/managedDashboardState'
import type { BatchWriteIntentResolution, ManagedBatchController } from '../../../upload'

/** Shown when a binding is present but its fingerprint is blank/absent. */
export const UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE =
  'This dashboard uses a managed package this application version cannot render.'

/** Shown when the activated package data cannot be interpreted. */
export const MANAGED_DATA_INCOMPATIBLE_MESSAGE =
  'The published data is not compatible with this dashboard package. Re-upload the source data to continue.'

/** Shown while the managed generation is being read. */
export const MANAGED_LOADING_MESSAGE = 'Loading managed dashboard…'

/** Shown when the managed query fails for a non-generation reason. */
export const MANAGED_QUERY_FAILED_MESSAGE = 'Failed to load the managed dashboard data.'

/** Shown when a generation conflict cannot be reconciled. */
export const MANAGED_GENERATION_CONFLICT_MESSAGE =
  'The dashboard package changed while loading. Refresh to continue.'

/** Shown when access to the managed dashboard is denied. */
export const MANAGED_ACCESS_DENIED_MESSAGE = 'You do not have access to this dashboard.'

/**
 * Shown when a scoped read failed because the session credential was not accepted.
 *
 * A 401 is a recoverable credential/session fault, not an authorization decision,
 * so it never reuses the access-denied copy: the reader gets a retry that
 * re-issues exactly the scopes that failed.
 */
export const MANAGED_SESSION_RECOVERY_MESSAGE =
  'Your session needs to be refreshed. Retry to restore this report.'

/** Shown when a successful managed response carries no charts. */
export const MANAGED_EMPTY_DATA_MESSAGE =
  'This dashboard has no charts to display for the current selection.'

/** Shown while the required audience choice has not been made. */
export const MANAGED_AUDIENCE_REQUIRED_MESSAGE =
  'Choose an audience to display this dashboard.'

/** Shown when a restored audience is no longer valid for the published data. */
export const MANAGED_INVALID_AUDIENCE_MESSAGE =
  'The saved audience is no longer available. Choose an audience and apply to continue.'

/** Shown when the saved selection is being checked against the published data. */
export const MANAGED_VALIDITY_PENDING_MESSAGE =
  'Checking the saved selection against the published data…'

/** Shown when an Apply is refused because its validity check is still running. */
export const MANAGED_APPLY_CHECKING_MESSAGE =
  'The selection is still being checked. Try applying again in a moment.'

/** Shown when a chart update fails while the previous accepted charts stay visible. */
export const MANAGED_APPLY_FAILED_MESSAGE =
  'Could not apply the selection. The previous charts remain shown.'

/** Shown next to the Apply control when it refuses the draft for a known reason. */
export function managedApplyOutcomeNotice(outcome: ManagedV2ApplyOutcome): string | null {
  switch (outcome) {
    case 'applied':
    case 'unchanged':
      return null
    case 'pending_validity':
      return MANAGED_APPLY_CHECKING_MESSAGE
    case 'missing_selection':
      return MANAGED_AUDIENCE_REQUIRED_MESSAGE
    case 'invalid_selection':
      return MANAGED_INVALID_AUDIENCE_MESSAGE
  }
}

/** The caption of the "charts are updating" indicator, naming the applied selection. */
export function managedChartsUpdatingMessage(selection: string): string {
  return `Updating charts for ${selection}…`
}

/** Shown when the filter options could not be loaded. */
export const MANAGED_OPTIONS_FAILED_MESSAGE =
  'Could not load the filter options. Try again.'

/** Shown when the dashboard has no published data at all. */
export const MANAGED_NO_PUBLISHED_DATA_MESSAGE =
  'No data has been published for this dashboard yet.'

/** The coarse lifecycle the seam can branch on. */
export const ManagedDashboardQueryLifecycle = {
  IDLE: 'idle',
  LOADING: 'loading',
  READY: 'ready',
  EMPTY: 'empty',
  ERROR: 'error',
} as const

export type ManagedDashboardQueryLifecycle =
  (typeof ManagedDashboardQueryLifecycle)[keyof typeof ManagedDashboardQueryLifecycle]

/**
 * The managed query result advertised to the header seam.
 *
 * A narrow surface — the full response is deliberately not handed out — so the
 * seam depends on generation identity, coverage and the query lifecycle only.
 */
export interface ManagedDashboardQueryResult {
  generation: DashboardQueryGeneration | null
  coverage: CoverageMetadata | null
  status: ManagedDashboardQueryLifecycle
  failureKind: ManagedDashboardQueryState['failure']
}

/**
 * The managed query view-model exposed to the header/action seam (B06).
 *
 * The seam receives the current dashboard, the managed query result and the
 * activation's data status so a publication/reset/status control can be
 * composed without re-authoring the shell.
 */
export interface ManagedHeaderSeamContext {
  dashboard: DashboardDetail
  query: ManagedDashboardQueryResult
  dataStatus: PackageDataStatus | null
  /** The callable data-write fence the seam's upload/reset controls invoke. */
  fence: ManagedDataWriteFence
  /**
   * The managed data actions (024) the shell mounts beside any host-supplied
   * header node.
   *
   * `null` while the host could not own a batch lane; the mutation controls are
   * then absent rather than silently doing nothing.
   */
  dataActions: ReactNode
}

/**
 * The callable data-write fence exposed to the header/action seam (B06-C).
 *
 * Every callable is shared by the UI and headless tests (Agent-First parity):
 * the host's upload/reset actions call exactly what a programmatic caller does.
 * The fence owns cache correctness, never rendering; the caller decides what to
 * show from the returned result. The dashboard and authority are bound by the
 * host, so a caller cannot fence another dashboard's cache by mistake.
 */
export interface ManagedDataWriteFence {
  /** Fence and refresh after a committed batch publication. */
  refreshAfterBatch(input: ManagedFenceCall): Promise<ManagedFenceResult>
  /** Adopt a verified reset and fence the dashboard. */
  acceptClearResult(input: ManagedFenceCall & { dataState: DashboardPackageDataState }): Promise<ManagedFenceResult>
  /** Reconcile after an ambiguous clear without patching or re-sending anything. */
  reconcileCurrentData(input: ManagedFenceCall): Promise<ManagedFenceResult>
}

/**
 * One fence call as the seam makes it.
 *
 * `scopedRequests` are the exact bodies the caller needs re-read; the fence
 * re-reads each once and never guesses a selection. `eligible: false` means the
 * caller owes no scoped read yet (for example no audience has been chosen), so
 * stale entries are removed without a metadata read.
 */
export type ManagedFenceCall = Omit<ManagedFenceInput, 'dashboardId' | 'authority'>

/**
 * The header/action seam.
 *
 * Either a static node or a render function receiving the managed context. A
 * bare node cannot receive the exposed generation/coverage/status, so the union
 * lets B06 inject upload/status/reset controls that react to them while the
 * shell stays the single owner of the header region.
 */
export type ManagedHeaderActions =
  | ReactNode
  | ((context: ManagedHeaderSeamContext) => ReactNode)

/**
 * Extra props the host supplies to the seam when it mounts the managed data
 * actions (024).
 *
 * The seam context carries what the shell owns (dashboard, query lifecycle,
 * data status, fence). The permission and the one batch lane belong to the host,
 * because the lane's identity is the authenticated actor and the host decides
 * when to create and release it.
 */
export interface ManagedHeaderSeamHostProps {
  permission: DashboardPermission
  controller: ManagedBatchController | null
  readWriteIntent?: () => BatchWriteIntentResolution
}

export interface ManagedDashboardViewProps {
  dashboardId: string
  dashboard: DashboardDetail
  headerActions?: ManagedHeaderActions
  authority?: DashboardDetailAuthority | null
  metadataError?: Error | null
}

/**
 * Process-wide fence of managed generation identities.
 *
 * A data write (batch publication or confirmed reset) replaces the dashboard's
 * data, so every read issued under the superseded generation must be refused at
 * its cache write even when no React render has happened yet. The callable fence
 * in `managedDashboardApi` latches the superseded identities here; in-flight
 * chart and option work consults this registry before admitting a response.
 *
 * The registry is keyed by the full generation signature
 * (`managedGenerationSignature`), never by a second epoch scheme, and is never
 * cleared: generation identity is monotonic within one process, and remembering
 * one short string per superseded identity is bounded by the writes a session
 * performs.
 */
const fencedGenerations = new Set<string>()

/** Latch one superseded generation identity. Idempotent. */
export function fenceManagedGeneration(generationId: string): void {
  if (generationId) fencedGenerations.add(generationId)
}

/** Whether reads under this generation identity may no longer be admitted. */
export function isManagedGenerationFenced(generationId: string): boolean {
  return fencedGenerations.has(generationId)
}

/** A blank/whitespace-only fingerprint is treated as no fingerprint at all. */
export function isBlankFingerprint(fingerprint: string | null | undefined): boolean {
  return !fingerprint || fingerprint.trim().length === 0
}

/**
 * Build the complete expected generation from the activated binding and the
 * published data state.
 *
 * ``published_revision`` is nullable on purpose (``null`` means "never
 * published", distinct from revision ``1``). ``reset_epoch`` defaults to ``0``
 * when the data state omits it.
 */
export function buildExpectedGeneration(
  binding: DashboardPackageBinding,
  dataState: Pick<DashboardPackageDataState, 'published_revision' | 'reset_epoch'> | null | undefined,
): ExpectedGeneration {
  return {
    published_revision: dataState?.published_revision ?? null,
    reset_epoch: dataState?.reset_epoch ?? 0,
    definition_revision: binding.definition_revision,
    fingerprint: binding.fingerprint,
  }
}

/** Build the full cache and response identity from trusted dashboard metadata. */
export function buildManagedGeneration(
  dashboardId: string,
  binding: DashboardPackageBinding,
  dataState: Pick<DashboardPackageDataState, 'published_revision' | 'reset_epoch'> | null | undefined,
): DashboardQueryGeneration {
  return {
    dashboard_id: dashboardId,
    package_key: binding.package_key,
    schema_version: binding.schema_version,
    version: binding.version,
    data_contract_fingerprint: binding.data_contract_fingerprint,
    ...buildExpectedGeneration(binding, dataState),
  }
}
