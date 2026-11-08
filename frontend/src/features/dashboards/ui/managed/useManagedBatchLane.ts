/**
 * One managed batch lane per mounted dashboard (024).
 *
 * The host — not the dialog and not the action controls — creates the lane, so
 * the same lane survives dialog openings and closings, and the host is the one
 * place that ties the lane's identity to the authenticated actor, the authority
 * revision and the dashboard.
 *
 * The hook is composition over accepted modules only:
 *
 * - the lane itself is `createManagedBatchController` (015-019), with the
 *   production API port and the browser's session storage as its write-intent
 *   port;
 * - the stored write-intent read is 014's `resolveBatchWriteIntent`, exposed so
 *   the 021 progress region can name an unacknowledged create;
 * - `dispose` on unmount releases the lane without sending anything.
 *
 * A result that arrives after the lane is disposed is dropped by the lane
 * itself, and the action surface additionally fences its own late results, so
 * neither a stale publication nor a stale reset can fence a dashboard the user
 * has already left.
 */

import { useEffect, useMemo } from 'react'
import {
  createManagedBatchController,
  type ManagedBatchClearEvent,
  type ManagedBatchController,
  type ManagedBatchControllerIdentity,
} from '../../../upload/model/useManagedBatchController'
import {
  resolveBatchWriteIntent,
  type BatchWriteIntentResolution,
} from '../../../upload/model/managedBatchPersistence'

/** The scope the mounted lane belongs to. */
export interface ManagedBatchLaneScope {
  actorId: string
  sessionRevision: number
  dashboardId: string
}

/** The host's lane, or `null` while the lane could not be owned. */
export interface ManagedBatchLane {
  controller: ManagedBatchController | null
  /** The stored write-intent resolution under this lane's identity (014). */
  readWriteIntent: () => BatchWriteIntentResolution
}

export interface UseManagedBatchLaneParams {
  scope: ManagedBatchLaneScope
  /** The lane's clear notifications, forwarded to the action surface. */
  onCleared?: (event: ManagedBatchClearEvent) => void
  onClearFailed?: (event: ManagedBatchClearEvent) => void
  /** The injected clock; defaults to `Date.now`. */
  clock?: () => number
}

/**
 * Own, expose and release the lane for one actor and dashboard.
 *
 * The lane is created once per mount and identity. If the identity changes the
 * previous lane is disposed and a new one is acquired; that cannot happen for a
 * live dashboard because the view is keyed by the same identity, but the hook
 * stays correct if a host remounts without a key change.
 */
export function useManagedBatchLane({
  scope, onCleared, onClearFailed, clock,
}: UseManagedBatchLaneParams): ManagedBatchLane {
  const { actorId, sessionRevision, dashboardId } = scope
  const identity = useMemo<ManagedBatchControllerIdentity>(
    () => ({ actorId, sessionRevision, dashboardId }),
    [actorId, sessionRevision, dashboardId],
  )

  const controller = useMemo<ManagedBatchController | null>(() => {
    const created = createManagedBatchController({
      storage: sessionStorage,
      identity: () => identity,
      clock: clock ?? Date.now,
      ...(onCleared === undefined ? {} : { onCleared }),
      ...(onClearFailed === undefined ? {} : { onClearFailed }),
    })
    return created.ok ? created : null
    // The lane is re-created only when its identity changes; callbacks are read
    // at creation because the lane forwards whatever the host wired then.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [identity, clock])

  useEffect(() => (
    () => {
      controller?.dispose()
    }
  ), [controller])

  const readWriteIntent = useMemo(
    () => (): BatchWriteIntentResolution => resolveBatchWriteIntent(sessionStorage, {
      actorId, sessionRevision, dashboardId,
    }),
    [actorId, sessionRevision, dashboardId],
  )

  // The read is bound to this mount's identity, so the progress region can
  // never read another actor's or another dashboard's intent record.
  return { controller, readWriteIntent }
}
