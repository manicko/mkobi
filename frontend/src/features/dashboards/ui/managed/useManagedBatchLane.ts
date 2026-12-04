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
 * - the effective upload policy comes from the capability read (224): the host
 *   performs the typed, cached read and announces its outcome to the lane, so
 *   the UI and a programmatic caller validate against the SAME server value —
 *   there is no mirrored deployment default and no "unlimited" mode;
 * - the stored write-intent read is 014's `resolveBatchWriteIntent`, exposed so
 *   the 021 progress region can name an unacknowledged create;
 * - `dispose` on unmount releases the lane without sending anything.
 *
 * A result that arrives after the lane is disposed is dropped by the lane
 * itself, and the action surface additionally fences its own late results, so
 * neither a stale publication nor a stale reset can fence a dashboard the user
 * has already left. The capability read is fenced the same way: an announcement
 * for a previous acquisition is discarded.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { batchCapabilitiesApi } from '../../../upload/api/batchCapabilitiesApi'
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

/** The host's lane, or `null` until the current scope acquires ownership. */
export interface ManagedBatchLane {
  controller: ManagedBatchController | null
  /** The stored write-intent resolution under this lane's identity (014). */
  readWriteIntent: () => BatchWriteIntentResolution
  /**
   * Read the dashboard's effective upload policy and announce it on the lane.
   *
   * The host calls this when it needs a policy — opening the dialog, or the
   * user retrying a failed read. A cached policy for this
   * `(origin, actor, session, dashboard)` answers without a request; a failed or
   * invalid response leaves the lane without a policy (Start stays withheld) and
   * the draft untouched. Nothing here ever substitutes a default.
   */
  reloadCapabilities: () => Promise<void>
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
 * Each effect setup acquires a lane, and its cleanup disposes that exact lane.
 * Strict Mode's cleanup/setup replay therefore acquires a fresh owner rather
 * than retaining a disposed controller. A changed scope exposes no previous
 * controller while its replacement is being acquired.
 */
export function useManagedBatchLane({
  scope, onCleared, onClearFailed, clock,
}: UseManagedBatchLaneParams): ManagedBatchLane {
  const { actorId, sessionRevision, dashboardId } = scope
  const acquisition = useMemo(
    () => ({
      identity: { actorId, sessionRevision, dashboardId } satisfies ManagedBatchControllerIdentity,
      clock: clock ?? Date.now,
      onCleared,
      onClearFailed,
    }),
    // Capture callbacks when acquiring a scope; changing callback references
    // must not replace its lane or discard its draft on a host rerender.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [actorId, sessionRevision, dashboardId, clock],
  )
  const [owned, setOwned] = useState<{
    acquisition: typeof acquisition
    controller: ManagedBatchController | null
  } | null>(null)
  // The live lane of THIS acquisition, so a late capability answer is announced
  // to the lane that asked for it and never to a disposed or replaced one.
  const laneRef = useRef<{ acquisition: typeof acquisition; controller: ManagedBatchController } | null>(null)
  // One counter per acquisition: only the latest read may announce its outcome.
  const capabilityRunRef = useRef(0)

  useEffect(() => {
    const created = createManagedBatchController({
      storage: sessionStorage,
      identity: () => acquisition.identity,
      clock: acquisition.clock,
      ...(acquisition.onCleared === undefined ? {} : { onCleared: acquisition.onCleared }),
      ...(acquisition.onClearFailed === undefined ? {} : { onClearFailed: acquisition.onClearFailed }),
    })
    const controller = created.ok ? created : null
    laneRef.current = controller === null ? null : { acquisition, controller }
    capabilityRunRef.current = 0
    // eslint-disable-next-line react-hooks/set-state-in-effect -- publish the resource acquired by this effect, never during render
    setOwned({ acquisition, controller })
    return () => {
      laneRef.current = null
      controller?.dispose()
    }
  }, [acquisition])

  const readWriteIntent = useMemo(
    () => (): BatchWriteIntentResolution => resolveBatchWriteIntent(sessionStorage, {
      actorId, sessionRevision, dashboardId,
    }),
    [actorId, sessionRevision, dashboardId],
  )

  const reloadCapabilities = useCallback(async (): Promise<void> => {
    const lane = laneRef.current
    if (lane === null || lane.acquisition !== acquisition) return
    const run = capabilityRunRef.current + 1
    capabilityRunRef.current = run
    const { identity } = lane.acquisition
    lane.controller.applyCapability({ status: 'loading' })
    const read = await batchCapabilitiesApi.read(identity.dashboardId, {
      actorId: identity.actorId,
      sessionRevision: identity.sessionRevision,
    })
    // A newer read (or a replaced/disposed lane) owns the answer now.
    if (capabilityRunRef.current !== run || laneRef.current?.controller !== lane.controller) return
    lane.controller.applyCapability(read.ok
      ? { status: 'ready', policy: read.policy }
      : { status: 'unavailable', failure: read.failure })
  }, [acquisition])

  // The read is bound to this mount's identity, so the progress region can
  // never read another actor's or another dashboard's intent record.
  const controller = owned?.acquisition === acquisition ? owned.controller : null
  return { controller, readWriteIntent, reloadCapabilities }
}
