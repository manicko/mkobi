/**
 * Presentation formatting for the shared managed Import Monitor (474).
 *
 * Formatting only: no state, no projection, no request. Missing values render
 * as the unavailable mark (`—`), never as an invented zero.
 */

import { IngestionBatchStatus } from '../../../shared/types/enums'
import {
  formatDuration,
  type ImportMonitorByteTotal,
  type ImportMonitorProjection,
  type ImportMonitorRow,
} from '../model/managedBatchState'
import type { ManagedBatchSnapshot } from '../model/useManagedBatchController'

/** The one unavailable-value mark this surface renders. */
export const UNAVAILABLE_VALUE = '\u2014'

const PLAIN_NUMBER = new Intl.NumberFormat('en-US')
const DECIMAL_NUMBER = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 })

/** A count, or the unavailable mark when no producer value exists. */
export function formatOptionalCount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return UNAVAILABLE_VALUE
  return PLAIN_NUMBER.format(value)
}

/**
 * One byte quantity, or the unavailable mark when it was not observed.
 * A genuinely observed zero stays `0 bytes`; only null/absent is unavailable.
 */
export function formatOptionalBytes(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value) || value < 0) {
    return UNAVAILABLE_VALUE
  }
  if (value >= 1024 * 1024) {
    return `${DECIMAL_NUMBER.format(value / (1024 * 1024))} MiB`
  }
  if (value >= 1024) {
    return `${DECIMAL_NUMBER.format(value / 1024)} KiB`
  }
  return `${PLAIN_NUMBER.format(value)} bytes`
}

/** One measured duration in the shared short form, or the unavailable mark. */
export function formatOptionalDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms) || ms < 0) return UNAVAILABLE_VALUE
  return formatDuration(ms)
}

/** A percentage that only comes from an actual measured or confirmed value. */
export function formatOptionalPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return UNAVAILABLE_VALUE
  return `${DECIMAL_NUMBER.format(value)}%`
}

/** A complete-only total; a partial sum is never presented as a total. */
export function formatByteTotal(total: ImportMonitorByteTotal): string {
  if (!total.complete || total.bytes === null) return UNAVAILABLE_VALUE
  return formatOptionalBytes(total.bytes)
}

/** The evidence note beside a complete-only total. */
export function byteTotalNote(total: ImportMonitorByteTotal, completeLabel: string): string {
  if (total.total === 0) return 'No files selected'
  if (total.complete) return completeLabel
  return `${String(total.observed)} of ${String(total.total)} files observed`
}

/** A human label for one timeline step's state. */
export function stageStateLabel(state: string): string {
  switch (state) {
    case 'active':
      return 'Active'
    case 'completed':
      return 'Completed'
    case 'failed':
      return 'Failed'
    case 'pending':
      return 'Pending'
    case 'skipped':
      return 'Skipped'
    case 'action_required':
      return 'Action required'
    default:
      return state
  }
}

/**
 * The phases in which the local draft is frozen for the user.
 *
 * Mirrors the controller's own `frozen` refusal: a running admission or an
 * unresolved dispatched write may not be reshaped. Shared by the dialog
 * (dropzone/Start) and the files table (remove/reorder controls).
 */
export function isManagedDraftFrozen(
  snapshot: Pick<ManagedBatchSnapshot, 'phase' | 'uncertain'>,
): boolean {
  const phase = snapshot.phase
  return phase === 'starting' ||
    phase === 'uploading' ||
    phase === 'finalizing' ||
    // A batch being observed is admitted: a reopened dialog must not make its
    // inventory editable under the retained draft.
    phase === 'observing' ||
    snapshot.uncertain
}

/** The visible monitor state title, derived only from settled projection fields. */
export function importMonitorStatusTitle(projection: ImportMonitorProjection): string {
  if (projection.status === null) {
    return projection.rows.length > 0 ? 'Ready to import' : 'Select files'
  }
  if (projection.actionRequired.active) return 'Review potential overlap'
  switch (projection.status) {
    case IngestionBatchStatus.COMPLETED:
      return 'Batch completed'
    case IngestionBatchStatus.FAILED:
      return 'Import failed'
    case IngestionBatchStatus.CANCELLED:
      return 'Import cancelled'
    case IngestionBatchStatus.EXPIRED:
      return projection.publication.state === 'committed'
        ? 'Import expired after publication'
        : 'Import expired'
    case IngestionBatchStatus.ADMITTING:
      return 'Importing files'
    case IngestionBatchStatus.QUEUED:
      return 'Import queued'
    case IngestionBatchStatus.PREPARING:
      return 'Preparing files'
    case IngestionBatchStatus.PUBLISHING:
      return 'Publishing data'
    case IngestionBatchStatus.AWAITING_CONFIRMATION:
      return 'Review potential overlap'
    default:
      return 'Import in progress'
  }
}

/** A row belongs to the Errors view when transfer or preparation failed. */
export function importMonitorRowHasError(row: ImportMonitorRow): boolean {
  return row.failure !== null ||
    row.transfer.state === 'failed' ||
    row.transfer.state === 'uncertain' ||
    row.preparation.state === 'failed'
}

/** Pure Errors filter so the same predicate is callable without the DOM. */
export function filterImportMonitorRows(
  rows: readonly ImportMonitorRow[],
  filter: 'all' | 'errors',
): readonly ImportMonitorRow[] {
  if (filter === 'all') return rows
  return rows.filter(importMonitorRowHasError)
}
