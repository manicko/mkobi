/**
 * The managed dashboard's upload and reset controls (024).
 *
 * COMPOSITION ONLY. Nothing here re-implements a batch command, the data-write
 * fence or the saved-control scope:
 *
 * - uploading mounts the accepted 020/021 dialog over ONE lane the host created
 *   (015-019) for the current actor and dashboard;
 * - a committed publication is handed to the seam's 022 fence
 *   (`refreshAfterBatch`) exactly once per published revision;
 * - resetting opens the explicit confirmation, and only its destructive button
 *   calls 019 `clearData` with a freshly minted single-use confirmation token;
 * - the lane's outcome is adopted through the same fence: `acceptClearResult`
 *   for a verified reset, `reconcileCurrentData` for an ambiguous one, and a
 *   definite refusal adopts nothing. A reset advances the data generation, so
 *   023's `clearManagedV2Selections` discards the saved controls of the old
 *   epoch instead of restoring them onto the new data;
 * - a typed permission gate keeps both mutation controls away from a viewer.
 *
 * The surface keeps a per-actor, per-dashboard transcript in session storage so
 * failed, refused, unknown and accepted outcomes stay visible after the dialog
 * closes and across a reload, and never leak to another actor. A result that
 * settles after the user left, navigated away or the session changed is
 * suppressed: it touches neither the fence nor the transcript.
 */

import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { Alert, Button, Typography } from '@mui/material'
import { DashboardPermission, PackageDataStatus } from '../../../../shared/types/enums'
import type { DashboardPackageDataState } from '../../../../shared/types/ingestionBatch.types'
import { isAuthenticatedSessionCurrent } from '../../../../shared/auth/tokenStore'
import type {
  ManagedBatchCommandResult,
  ManagedBatchController,
} from '../../../upload/model/useManagedBatchController'
import type { BatchWriteIntentResolution } from '../../../upload/model/managedBatchPersistence'
import { ManagedBatchUploadModal } from '../../../upload/ui/ManagedBatchUploadModal'
import { clearManagedV2Selections, type ManagedSavedControlStorage } from '../../model/managedDashboardState'
import type { ManagedHeaderSeamContext } from './managedDashboardViewState'
import { ClearDashboardDataDialog } from './ClearDashboardDataDialog'
import {
  DATA_ACTION_REASONS,
  RECONCILE_FAILED_MESSAGE,
  canMutateDashboardData,
  dataActionView,
  isKnownDataStatus,
  newConfirmationToken,
  openBlockedReason,
  readDataActionRecord,
  resetBlockedReason,
  startBlockedReason,
  writeDataActionRecord,
  type DataActionOutcome,
  type DataActionRecord,
} from './managedDataActionsState'

export interface ManagedDashboardActionsProps {
  /** The current actor's permission on this dashboard. */
  permission: DashboardPermission
  dashboardId: string
  dashboardName: string
  /** The authenticated actor the transcript and the lane belong to. */
  actorId: string
  /** The authority revision the host is mounted under. */
  sessionRevision: number
  /** The one lane created for this actor and dashboard (015-019). */
  controller: ManagedBatchController
  /** The 022 data-write fence bound by the host to this dashboard and authority. */
  fence: ManagedHeaderSeamContext['fence']
  /**
   * The accepted data status. A viewer never sees a mutation control; an editor
   * keeps upload reachable in the reupload-required state.
   */
  dataStatus?: PackageDataStatus | null
  /**
   * The storage the transcript and the saved-control scope live in. The host
   * injects the browser's session storage; this surface never reaches for a
   * global, so it renders and is testable without a browser.
   */
  storage: ManagedSavedControlStorage
  /**
   * The persisted write-intent read of this lane (014), forwarded untouched to
   * the 021 progress region so an unacknowledged create can be named without
   * claiming a batch exists.
   */
  readWriteIntent?: () => BatchWriteIntentResolution
  /**
   * Read the effective upload policy (224) for this lane. Called when the upload
   * dialog opens and when the user retries a failed read; the host owns the
   * read, so the surface never talks to the capability route itself.
   */
  onReloadCapabilities?: () => void | Promise<void>
}

/** The confirmation one dialog opening obtains. Single-use; minted per opening. */
interface ClearRequest {
  token: string
  dashboardId: string
  actorId: string
  sessionRevision: number
}

/** The failure line a refused command carries, never invented. */
function failureMessage(result: ManagedBatchCommandResult, fallback: string): string {
  if (result.ok || result.failure === undefined) return fallback
  return result.failure.message
}

/**
 * The upload and reset controls for one mounted managed dashboard.
 *
 * The caller renders this inside the header seam (008/011 export actions are
 * siblings, not replacements) and keeps the lane alive across dialog openings,
 * so hiding the dialog never cancels a running batch.
 */
export function ManagedDashboardActions({
  permission,
  dashboardId,
  dashboardName,
  actorId,
  sessionRevision,
  controller,
  fence,
  dataStatus = null,
  storage,
  readWriteIntent,
  onReloadCapabilities,
}: ManagedDashboardActionsProps): ReactNode {
  const [uploadOpen, setUploadOpen] = useState(false)
  const [clearOpen, setClearOpen] = useState(false)
  const [clearRequest, setClearRequest] = useState<ClearRequest | null>(null)
  const [clearSent, setClearSent] = useState(false)
  const [record, setRecord] = useState<DataActionRecord | null>(() =>
    readDataActionRecord(storage, actorId, dashboardId))
  const [reconciling, setReconciling] = useState(false)
  const [reconcileError, setReconcileError] = useState<string | null>(null)
  // The id of the one line that explains a refused control. Declared before the
  // permission gate so the hook order never depends on the permission.
  const reasonId = useId()

  /**
   * The identity every late result is checked against.
   *
   * A result may only touch the fence or the transcript while the host is still
   * mounted for the SAME actor, revision and dashboard, and the session that
   * dispatched it is still current.
   */
  const live = useRef(true)
  const identity = useRef({ actorId, sessionRevision, dashboardId })
  // eslint-disable-next-line react-hooks/refs -- the async completion must see the identity of the current render
  identity.current = { actorId, sessionRevision, dashboardId }
  useEffect(() => {
    live.current = true
    return () => { live.current = false }
  }, [actorId, sessionRevision, dashboardId])

  const stillCurrent = useCallback((dispatchedUnder: ClearRequest): boolean => {
    const current = identity.current
    return live.current && current.actorId === dispatchedUnder.actorId &&
      current.sessionRevision === dispatchedUnder.sessionRevision &&
      current.dashboardId === dispatchedUnder.dashboardId &&
      isAuthenticatedSessionCurrent(dispatchedUnder.sessionRevision)
  }, [])

  const remember = useCallback((outcome: DataActionOutcome) => {
    const next: DataActionRecord = { outcome, at: Date.now() }
    setRecord(next)
    writeDataActionRecord(storage, actorId, dashboardId, next)
  }, [storage, actorId, dashboardId])

  // The lane is an external store: observe it exactly like the dialog and the
  // progress region do, never with a second copy of its state.
  const subscribe = useCallback((listener: () => void) => controller.subscribe(listener), [controller])
  const getSnapshot = useCallback(() => controller.getSnapshot(), [controller])
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, getSnapshot)

  /**
   * Hand one committed publication to the seam once.
   *
   * The fence refreshes each scoped query once; a repeated render, a reopened
   * dialog or the same revision observed again must not refresh the dashboard a
   * second time. Only a NEW published revision is a new write.
   */
  const publishedRevision = useRef<number | null>(null)
  const fencePublication = useCallback((revision: number | null) => {
    if (revision === null || publishedRevision.current === revision) return
    publishedRevision.current = revision
    // Recorded at the write, before the refresh settles, so a reload cannot lose it.
    remember({ kind: 'published', revision })
    void fence.refreshAfterBatch({}).catch(() => undefined)
  }, [fence, remember])

  const observed = snapshot.view
  const committedRevision = observed !== null && observed.ok && observed.completed && observed.result !== null
    ? observed.result.published_revision
    : null
  useEffect(() => {
    fencePublication(committedRevision)
  }, [committedRevision, fencePublication])

  const canMutate = canMutateDashboardData(permission)
  const status = dataStatus

  // Opening the dialog is navigation over the lane's own snapshot; starting a
  // batch and resetting published data are writes. They are decided separately,
  // so an active or unresolved import can still be inspected and recovered.
  const clearInFlight = clearSent
  const ambiguous = record?.outcome.kind === 'reset_unknown' && reconcileError === null
  const uploadReason = openBlockedReason(snapshot)
  const uploadDisabled = uploadReason !== null
  const resetReason = resetBlockedReason(snapshot, status, {
    clearInFlight, reconciling, ambiguous,
  })
  const resetBlocked = resetReason !== null
  // One line per surface-level refusal. Reasons that belong to the lane's own
  // state (an import in progress) are stated inside the dialog beside Start.
  const uploadReasonMessage = uploadReason === null ? null : DATA_ACTION_REASONS[uploadReason]
  const settledReason = resetReason ?? startBlockedReason(snapshot, status)
  const settledReasonMessage = uploadReason !== null || settledReason === null
    ? null
    : DATA_ACTION_REASONS[settledReason]

  if (!canMutate) {
    return null
  }

  const openUpload = () => {
    setUploadOpen(true)
    // The dialog validates against the producer's effective policy, so opening
    // it asks the host to (re)read it. A cached policy answers without a
    // request; a failed read leaves Start withheld and the draft intact.
    void onReloadCapabilities?.()
  }

  const closeUpload = () => {
    setUploadOpen(false)
  }

  const openClear = () => {
    setReconcileError(null)
    setClearRequest({
      token: newConfirmationToken(dashboardId), dashboardId, actorId, sessionRevision,
    })
    setClearOpen(true)
  }

  const dismissClear = () => {
    if (clearSent) return
    setClearOpen(false)
  }

  /**
   * Adopt a verified reset through the 022 fence, then report it.
   */
  const adoptCleared = async (request: ClearRequest, dataState: DashboardPackageDataState): Promise<void> => {
    // A reset advances the generation: the saved controls of the old epoch do
    // not describe the new data, so the scoped saved record is discarded.
    clearManagedV2Selections(storage, request.actorId, request.dashboardId)
    let readOnlyRetry: boolean
    try {
      const result = await fence.acceptClearResult({ dataState })
      readOnlyRetry = result.retry !== undefined && !result.refreshed
    } catch {
      readOnlyRetry = true
    }
    if (!stillCurrent(request)) return
    setClearSent(false)
    setClearRequest(null)
    remember({ kind: 'reset_accepted', readOnlyRetry })
  }

  /**
   * Send the one reset the user explicitly confirmed.
   *
   * The dialog closes on the click and the confirmation stays single-use: the
   * request is sent exactly once, whatever happens to the surface afterwards.
   */
  const confirmClear = async () => {
    const request = clearRequest
    if (request === null || clearSent) return
    setClearOpen(false)
    setClearSent(true)
    let result: ManagedBatchCommandResult
    try {
      result = await controller.clearData({
        sessionRevision: request.sessionRevision,
        confirmation: {
          dashboardId: request.dashboardId,
          actorId: request.actorId,
          sessionRevision: request.sessionRevision,
          token: request.token,
        },
      })
    } catch (error) {
      if (!stillCurrent(request)) return
      setClearSent(false)
      setClearRequest(null)
      remember({ kind: 'reset_refused', message: error instanceof Error ? error.message : 'The reset failed.' })
      return
    }
    if (!stillCurrent(request)) return
    if (result.ok && 'clear' in result) {
      await adoptCleared(request, result.clear.dataState)
      return
    }
    setClearSent(false)
    setClearRequest(null)
    if (result.ok) {
      remember({ kind: 'reset_refused', message: 'The reset returned an unexpected answer.' })
      return
    }
    const message = failureMessage(result, 'The reset was not accepted.')
    // A 4xx answer is a definite refusal; anything else may or may not have been
    // applied and is reconciled read-only, never re-sent.
    const definite = result.failure !== undefined && result.failure.status !== null && result.failure.status < 500
    remember(definite
      ? { kind: 'reset_refused', message }
      : { kind: 'reset_unknown', message })
  }

  /** Reconcile an ambiguous reset by reading, never by re-sending. */
  const reconcile = async () => {
    if (reconciling || record?.outcome.kind !== 'reset_unknown') return
    const request: ClearRequest = { token: '', dashboardId, actorId, sessionRevision }
    setReconciling(true)
    setReconcileError(null)
    let failure: string | null = null
    try {
      const result = await fence.reconcileCurrentData({})
      if (!result.refreshed) failure = RECONCILE_FAILED_MESSAGE
    } catch {
      failure = RECONCILE_FAILED_MESSAGE
    }
    if (!stillCurrent(request)) return
    setReconciling(false)
    if (failure !== null) {
      setReconcileError(failure)
      return
    }
    remember({ kind: 'reset_accepted', readOnlyRetry: false })
  }

  const view = record === null ? null : dataActionView(record)

  return (
    <>
      <Button
        variant="outlined"
        onClick={openUpload}
        disabled={uploadDisabled}
        aria-describedby={uploadReasonMessage === null ? undefined : reasonId}
      >
        Upload data
      </Button>
      <Button
        variant="outlined"
        color="error"
        onClick={openClear}
        disabled={resetBlocked}
        aria-describedby={settledReasonMessage === null ? undefined : reasonId}
      >
        Reset data
      </Button>
      {uploadReasonMessage !== null && (
        <Typography id={reasonId} variant="caption" color="textSecondary" component="span">
          {uploadReasonMessage}
        </Typography>
      )}
      {settledReasonMessage !== null && (
        <Typography id={reasonId} variant="caption" color="textSecondary" component="span">
          {settledReasonMessage}
        </Typography>
      )}

      <ManagedBatchUploadModal
        open={uploadOpen}
        controller={controller}
        onClose={closeUpload}
        readWriteIntent={readWriteIntent}
        startAvailability={() => startBlockedReason(controller.getSnapshot(), status)}
        dataKnown={isKnownDataStatus(status)}
        onReloadCapabilities={onReloadCapabilities === undefined
          ? undefined
          : () => { void onReloadCapabilities() }}
      />
      <ClearDashboardDataDialog
        open={clearOpen}
        dashboardName={dashboardName}
        busy={clearInFlight}
        onDismiss={dismissClear}
        onConfirm={() => { void confirmClear() }}
      />

      {view !== null && (
        <Alert
          component="section"
          role="status"
          aria-label="Last data action"
          data-testid="managed-data-action-transcript"
          severity={view.severity}
          action={view.action === null ? undefined : (
            <Button
              color="inherit"
              size="small"
              onClick={view.action === 'retry' ? openClear : () => { void reconcile() }}
              disabled={view.action === 'retry' ? resetBlocked : reconciling}
            >
              {view.action === 'retry' ? 'Try again' : 'Check again'}
            </Button>
          )}
        >
          {view.message}
        </Alert>
      )}
      {reconcileError !== null && <Alert severity="error">{reconcileError}</Alert>}
    </>
  )
}
