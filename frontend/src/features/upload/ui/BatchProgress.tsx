/**
 * The managed Import Monitor and recovery region (021/474).
 *
 * PURE presentation over one controller snapshot and the 473 typed projection
 * (`resolveImportMonitor`). It replaces the old duplicate draft/member lists
 * and dual progress bars with one shared surface:
 *
 * - summary (state, elapsed/settled duration, selected vs stored bytes, attempts);
 * - responsive server-stage timeline with terminal closed spans, separate
 *   action-required user wait, one measured local transfer indicator and
 *   indeterminate publication activity (no server ratio or ETA);
 * - ONE semantic files table from local draft selection through outcome, with
 *   per-row transfer/preparation states, in-row file errors, stored/observed
 *   bytes and a callable Errors filter;
 * - measured performance comparison and committed data-quality counts;
 * - expandable diagnostics whose payload comes only from the fixed allowlist
 *   serializer (`resolveImportMonitorDiagnostics`).
 *
 * Every existing recovery path is preserved: capability limits/retry live in
 * the dialog, while this region keeps TransportUnknown, unknown-write
 * recovery, overlap Load/Cancel/Refresh, cleanup warnings, blank-cell
 * diagnostics and every existing notice and alert. It issues no request of its
 * own and sends exactly the controller commands its state permits.
 */

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { Alert, Box, Button, List, ListItem, ListItemText, Stack, Typography } from '@mui/material'
import { IngestionBatchStatus, IngestionCleanupStatus } from '../../../shared/types/enums'
import {
  isBatchTerminal,
  resolveFinalizationPresentation,
  resolveImportMonitor,
  type BatchNotice,
  type BatchNoticeKind,
  type BatchViewSuccess,
  type ImportMonitorProjection,
} from '../model/managedBatchState'
import type { BatchWriteIntentResolution } from '../model/managedBatchPersistence'
import type {
  ManagedBatchController,
  ManagedBatchObservationSnapshot,
  ManagedBatchSnapshot,
} from '../model/useManagedBatchController'
import { ImportFilesTable } from './ImportFilesTable'
import { ImportMonitorDiagnostics } from './ImportMonitorDiagnostics'
import { ImportMonitorMetrics } from './ImportMonitorMetrics'
import { ImportMonitorOverview } from './ImportMonitorOverview'
import { importMonitorStatusTitle, isManagedDraftFrozen } from './importMonitorFormat'

export interface BatchProgressProps {
  /** The host-owned lane. Injected, never created here. */
  controller: ManagedBatchController
  /**
   * The persisted write-intent resolution under the lane's identity (014).
   *
   * `batchId`, `view` and `observation` cannot say whether an UNACKNOWLEDGED
   * create write exists, so the lane exposes this single 014 read to its
   * surface. It is read only when the lane reports an unresolved write.
   */
  readWriteIntent?: () => BatchWriteIntentResolution
  /**
   * The clock the local elapsed ticker reads. Injectable so a test can advance
   * it without wall time; production passes `Date.now`. It never triggers a
   * network read or a server timer.
   */
  now?: () => number
}

/** The messages no longer running may need, by the reason observation stopped. */
const PAUSED_LABELS: Readonly<Partial<Record<NonNullable<ManagedBatchObservationSnapshot['stop']>, string>>> = Object.freeze({
  transient_exhausted: 'Status updates paused after repeated network problems.',
  budget: 'Automatic status updates paused. Refresh to read the server again.',
  not_found: 'The server no longer reports this batch.',
  forbidden: 'You can no longer read this batch in this session.',
})

/** One notice row, keyed by its own evidence. */
const NOTICE_LABELS: Readonly<Partial<Record<BatchNoticeKind, string>>> = Object.freeze({
  blank_cells: 'Blank numeric cells',
})

function NoticeList({ notices }: { notices: readonly BatchNotice[] }) {
  if (notices.length === 0) return null
  return (
    <Stack spacing={1}>
      {notices.map((entry) => (
        <Alert
          key={entry.memberId == null ? entry.kind : `${entry.kind}:${entry.memberId}`}
          severity={entry.severity}
          aria-label={NOTICE_LABELS[entry.kind]}
        >
          {entry.message}
        </Alert>
      ))}
    </Stack>
  )
}

/**
 * The bounded blank-cell evidence the producer counted while preparing a
 * member. A member that already carries its `blank_cells` notice is described
 * there; this block is the surface for served diagnostics that carry no notice.
 */
function BlankCellDetails({ view }: { view: BatchViewSuccess }) {
  const memberIdsWithNotice = new Set(
    view.notices
      .filter((entry) => entry.kind === 'blank_cells' && entry.memberId != null)
      .map((entry) => entry.memberId as string),
  )
  const diagnosed = view.members.filter((member) =>
    member.blankNumericCells !== null && !memberIdsWithNotice.has(member.memberId))
  if (diagnosed.length === 0) return null
  return (
    <>
      {diagnosed.map((member) => {
        const details = member.blankNumericCells
        if (details === null) return null
        return (
          <Box
            key={member.memberId}
            component="section"
            aria-label={`Blank numeric cells in ${member.filename}`}
          >
            <Typography variant="body2" component="p">
              {`In ${member.filename}: ${String(details.affected_rows)} of the source records have ` +
                `${String(details.blank_cells)} blank numeric cells.`}
            </Typography>
            {details.columns.length > 0 && (
              <List aria-label={`Blank numeric columns in ${member.filename}`} dense>
                {details.columns.map((column) => (
                  <ListItem key={column.header} sx={{ px: 0, py: 0 }}>
                    <ListItemText primary={column.header} secondary={String(column.count)} />
                  </ListItem>
                ))}
              </List>
            )}
            {details.samples.length > 0 && (
              <Typography variant="body2" color="textSecondary" component="p">
                {`Records: ${details.samples.map((sample) => `record ${String(sample.record_ordinal)}`).join(', ')}`}
              </Typography>
            )}
            {details.details_truncated && (
              <Typography variant="body2" color="textSecondary" component="p">
                Further details (more columns or records are not shown) were omitted; the totals are exact.
              </Typography>
            )}
          </Box>
        )
      })}
    </>
  )
}

function CleanupWarning({ view }: { view: BatchViewSuccess }) {
  if (view.cleanup.status !== IngestionCleanupStatus.FAILED) return null
  return (
    <Alert severity="warning">
      {view.cleanup.notice?.message ?? 'Temporary batch files could not be removed.'}
      {view.cleanup.failure !== null && ` ${view.cleanup.failure.detail}`}
    </Alert>
  )
}

/** The server refused the batch: a definite, authoritative failure. */
function ServerFailed({ view }: { view: BatchViewSuccess }) {
  if (view.status !== IngestionBatchStatus.FAILED) return null
  // A batch-level failure carries its reviewed detail here once; a member
  // failure keeps its detail in that file's row instead of duplicating it.
  return (
    <Alert severity="error">
      The server reported this batch as failed.
      {view.failureSource === 'batch' && view.failure.detail !== null && ` ${view.failure.detail}`}
    </Alert>
  )
}

/** The batch ended without publishing on the user's or server's initiative. */
function Cancelled({ view }: { view: BatchViewSuccess }) {
  if (view.status !== IngestionBatchStatus.CANCELLED) return null
  return (
    <Alert severity="warning">
      The batch was cancelled before it was published, so no data was published.
    </Alert>
  )
}

/** The batch ran out of time before it could be published. */
function Expired({ view }: { view: BatchViewSuccess }) {
  if (view.status !== IngestionBatchStatus.EXPIRED) return null
  return (
    <Alert severity="warning">
      {view.result === null
        ? 'The batch expired before it was published, so no data was published.'
        : 'The batch expired after its publication was committed.'}
    </Alert>
  )
}

/** The read channel could not be reconciled with the server. */
function TransportUnknown({ observation }: { observation: ManagedBatchObservationSnapshot }) {
  if (observation.signal !== 'transport_unknown') return null
  return (
    <Alert severity="info">
      The last status is unknown: the server did not answer the latest status read, so
      the state shown above may be out of date.
    </Alert>
  )
}

/** A dispatched write whose outcome was never observed. */
function UnknownWrite({
  snapshot,
  intent,
}: {
  snapshot: ManagedBatchSnapshot
  intent: BatchWriteIntentResolution | null
}) {
  if (!snapshot.uncertain) return null
  const unknownCreate = intent?.kind === 'current' && intent.uncertain.create !== null
  if (snapshot.batchId === null || unknownCreate) {
    return (
      <Alert severity="warning">
        {'The upload could not confirm whether this batch was created. No batch was observed, ' +
          'so nothing was sent again; no status read can reconcile it because no batch id was received.'}
      </Alert>
    )
  }
  if (!snapshot.readReconciliationAvailable) {
    return (
      <Alert severity="warning">
        {'The last request was sent without a confirmed answer, so its outcome is unknown. ' +
          'Nothing was sent again; no status read can reconcile it right now, so check back later or start a new upload.'}
      </Alert>
    )
  }
  return (
    <Alert severity="warning">
      {'The last request was sent without a confirmed answer, so its outcome is unknown. ' +
        'Nothing was sent again; refresh to read the server.'}
    </Alert>
  )
}

/** The exact warning tuple a Load would confirm, as the server reported it. */
function WarningTuple({ view }: { view: BatchViewSuccess }) {
  if (!view.loadEnabled || view.load === null) return null
  return (
    <Typography variant="body2" color="textSecondary" component="p">
      {`Saved warning revision ${String(view.load.warning_revision)} (generation ${String(view.load.generation)})`}
    </Typography>
  )
}

/** Why the surface cannot act any more, when it is a pause rather than a state. */
function Paused({ snapshot }: { snapshot: ManagedBatchSnapshot }) {
  if (snapshot.revoked) {
    return (
      <Alert severity="warning">
        The session changed, so this batch is paused: sign in again to continue reading it.
      </Alert>
    )
  }
  const label = snapshot.observation.stop === null ? null : PAUSED_LABELS[snapshot.observation.stop]
  if (label === null || label === undefined) return null
  return <Alert severity="info">{label}</Alert>
}

/**
 * The current reading of the injected clock, refreshed locally once per second
 * while an accepted observation is healthy and non-terminal.
 *
 * A stale observation freezes active elapsed at `view.at`, so the timer is not
 * armed then: the rendered value changes only when a new accepted snapshot
 * arrives. The interval reads no server, dispatches no request and issues no
 * announcement; it only re-renders this region.
 */
function useElapsedNow(active: boolean, now: () => number): number {
  const [, setTick] = useState(0)
  useEffect(() => {
    if (!active) return undefined
    const timer = window.setInterval(() => setTick((tick) => tick + 1), 1_000)
    return () => { window.clearInterval(timer) }
  }, [active])
  return now()
}

/** The one live status sentence: state only, never an every-tick elapsed value. */
function monitorStateAnnouncement(
  snapshot: ManagedBatchSnapshot,
  projection: ImportMonitorProjection,
  view: BatchViewSuccess | null,
): string {
  if (snapshot.phase === 'starting') return 'Starting the batch\u2026'
  if (view === null) return ''
  if (projection.actionRequired.active) {
    return 'Action required: awaiting your confirmation.'
  }
  switch (projection.status) {
    case IngestionBatchStatus.COMPLETED:
      return 'Import finished successfully.'
    case IngestionBatchStatus.FAILED:
      return 'Import failed.'
    case IngestionBatchStatus.CANCELLED:
      return 'Import cancelled.'
    case IngestionBatchStatus.EXPIRED:
      return 'Import expired.'
    default:
      return importMonitorStatusTitle(projection)
  }
}

export function BatchProgress({ controller, readWriteIntent, now = Date.now }: BatchProgressProps) {
  const subscribe = useCallback(
    (listener: () => void) => controller.subscribe(listener),
    [controller],
  )
  const getSnapshot = useCallback(() => controller.getSnapshot(), [controller])
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, getSnapshot)

  const view = snapshot.view !== null && snapshot.view.ok === true ? snapshot.view : null
  const monitorActive = view !== null &&
    !view.terminal &&
    snapshot.observation.signal === 'healthy'
  const currentNow = useElapsedNow(monitorActive, now)
  const projection = resolveImportMonitor(snapshot, currentNow)
  const finalization = view === null ? null : resolveFinalizationPresentation(view)
  const intent = snapshot.uncertain && readWriteIntent !== undefined ? readWriteIntent() : null
  const frozen = isManagedDraftFrozen(snapshot)

  // Diagnostics copy feedback shares the region's single live status node, so
  // there is never a second competing live region. The message is tagged with
  // the state phrase it belongs to, so a later state transition replaces it
  // without a setState-in-effect cascade.
  const [announcement, setAnnouncement] = useState<{ text: string; state: string } | null>(null)
  const stateAnnouncement = monitorStateAnnouncement(snapshot, projection, view)
  const statusText = announcement !== null && announcement.state === stateAnnouncement
    ? announcement.text
    : stateAnnouncement
  const announce = (message: string): void => {
    setAnnouncement({ text: message, state: stateAnnouncement })
  }

  const removeFile = useCallback((draftId: string) => {
    controller.removeDraftMember(draftId)
  }, [controller])
  const moveFile = useCallback((from: number, to: number) => {
    controller.reorderDraftMembers(from, to)
  }, [controller])

  const canRefresh = snapshot.readReconciliationAvailable &&
    (snapshot.uncertain || (
      view !== null &&
      !isBatchTerminal(view.status) &&
      snapshot.phase === 'observing'
    ))
  const canCancel = view !== null &&
    view.stopEnabled &&
    !snapshot.disposed &&
    !snapshot.revoked &&
    !snapshot.uncertain
  const canLoad = view !== null && view.loadEnabled && !snapshot.uncertain && !snapshot.revoked
  const overlapWarning = snapshot.overlap !== null &&
    snapshot.overlap.confirmationRequired

  const rev = snapshot.sessionRevision
  const refresh = useCallback(() => { void controller.refreshStatus(rev) }, [controller, rev])
  const cancel = useCallback(() => { void controller.cancel(rev) }, [controller, rev])
  const load = useCallback(() => { void controller.loadObservedWarning(rev) }, [controller, rev])

  return (
    <Box
      component="section"
      aria-label="Import monitor batch progress"
      sx={{ mt: 2, maxWidth: '100%', minWidth: 0 }}
    >
      <Stack spacing={1.5}>
        <TransportUnknown observation={snapshot.observation} />
        <UnknownWrite snapshot={snapshot} intent={intent} />
        <Paused snapshot={snapshot} />

        <ImportMonitorOverview
          projection={projection}
          view={view}
          finalization={finalization}
        />

        <ImportFilesTable
          rows={projection.rows}
          frozen={frozen}
          onRemove={removeFile}
          onMove={moveFile}
        />

        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' },
            gap: 2,
          }}
        >
          <ImportMonitorMetrics projection={projection} />
        </Box>

        <ImportMonitorDiagnostics view={snapshot.view} onAnnounce={announce} />

        {view !== null && <WarningTuple view={view} />}
        {view !== null && <ServerFailed view={view} />}
        {view !== null && <Cancelled view={view} />}
        {view !== null && <Expired view={view} />}
        {view !== null && <NoticeList notices={view.notices} />}
        {view !== null && <BlankCellDetails view={view} />}
        {view !== null && <CleanupWarning view={view} />}

        {(canRefresh || canCancel || canLoad) && (
          <Box sx={{ display: 'flex', flexDirection: 'row', gap: 1, flexWrap: 'wrap' }}>
            {canRefresh && <Button variant="outlined" onClick={refresh}>Refresh status</Button>}
            {canLoad && (
              <Button variant="contained" color="warning" onClick={load}>
                {overlapWarning ? 'Append anyway' : 'Load'}
              </Button>
            )}
            {canCancel && (
              <Button variant="contained" color="error" onClick={cancel}>
                {overlapWarning ? 'Cancel upload' : 'Cancel'}
              </Button>
            )}
          </Box>
        )}

        {/* Polite status: state transitions and copy feedback only, never the
            every-tick elapsed timer. */}
        <Typography
          component="span"
          role="status"
          aria-live="polite"
          sx={{
            position: 'absolute',
            left: 0,
            top: 0,
            width: '1px',
            height: '1px',
            overflow: 'hidden',
            clip: 'rect(0 0 0 0)',
            clipPath: 'inset(50%)',
            whiteSpace: 'nowrap',
            border: 0,
            padding: 0,
            margin: '-1px',
          }}
        >
          {statusText}
        </Typography>
      </Stack>
    </Box>
  )
}
