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
import type { PackageDataStatus } from '../../../../shared/types/enums'
import type { ManagedDashboardQueryState } from '../../api/managedDashboardApi'
import type { DashboardDetailAuthority } from '../../api/dashboardApi'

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

/** Shown when a successful managed response carries no charts. */
export const MANAGED_EMPTY_DATA_MESSAGE =
  'This dashboard has no charts to display for the current selection.'

/** Shown while the required audience choice has not been made. */
export const MANAGED_AUDIENCE_REQUIRED_MESSAGE =
  'Choose an audience to display this dashboard.'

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
}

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

export interface ManagedDashboardViewProps {
  dashboardId: string
  dashboard: DashboardDetail
  headerActions?: ManagedHeaderActions
  authority?: DashboardDetailAuthority | null
  metadataError?: Error | null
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
