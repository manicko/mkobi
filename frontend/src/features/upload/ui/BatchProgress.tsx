/**
 * The managed batch progress and recovery region (021).
 *
 * PURE presentation over one controller snapshot, built into the 020 dialog's
 * component tree rather than a second dialog. Every value rendered here is read
 * from the snapshot verbatim:
 *
 * - the transfer channel and the server channel stay separate, and the single
 *   progress line is the model's own presentation (`view.progressLabel`, or the
 *   finalization projection once every member is prepared) — no percentage is
 *   computed locally, and byte 100 is never shown as completion;
 * - an all-prepared batch that is still preparing/publishing is presented as an
 *   indeterminate finalization: the transfer channel keeps its measured value,
 *   the notice states only the observed evidence, and the server bar carries no
 *   numeric claim;
 * - the server phase comes from the derived `BatchViewSuccess` the controller
 *   published (`resolveBatchView`), never from a status decoded here;
 * - the publication counts are the committed `result.counts`, so a zero-eligible
 *   publication shows zero instead of a locally summed total;
 * - recovery states are distinguishable: a lost read is transport-unknown, a
 *   server `FAILED` is that batch's reviewed failure, an unknown write is
 *   neither, and a cleanup failure is its own warning beside a completion;
 * - the offered commands are exactly the controller's own enabling state, and
 *   the region never replays a write.
 *
 * The controller is injected, never created here, so the same commands back
 * this surface and any programmatic caller (Agent-First parity).
 */

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { Alert, Box, Button, Chip, List, ListItem, ListItemText, LinearProgress, Stack, Typography } from '@mui/material'
import { IngestionBatchStatus, IngestionCleanupStatus } from '../../../shared/types/enums'
import {
  formatDuration,
  isBatchTerminal,
  resolveFinalizationPresentation,
  resolveStagePresentation,
  type BatchNotice,
  type BatchNoticeKind,
  type BatchStageDuration,
  type BatchStagePresentation,
  type BatchViewSuccess,
} from '../model/managedBatchState'
import type { BatchWriteIntentResolution } from '../model/managedBatchPersistence'
import type {
  ManagedBatchController,
  ManagedBatchObservationSnapshot,
  ManagedBatchSnapshot,
} from '../model/useManagedBatchController'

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

/** The server phases whose human label names what the producer is doing. */
const PHASE_LABELS: Readonly<Partial<Record<IngestionBatchStatus, string>>> = Object.freeze({
  [IngestionBatchStatus.ADMITTING]: 'Server: admitting the batch',
  [IngestionBatchStatus.QUEUED]: 'Server: queued',
  [IngestionBatchStatus.PREPARING]: 'Server: preparing',
  [IngestionBatchStatus.AWAITING_CONFIRMATION]: 'Server: awaiting your confirmation',
  [IngestionBatchStatus.PUBLISHING]: 'Server: publishing',
  [IngestionBatchStatus.COMPLETED]: 'Server: completed',
  [IngestionBatchStatus.FAILED]: 'Server: failed',
  [IngestionBatchStatus.CANCELLED]: 'Server: cancelled',
  [IngestionBatchStatus.EXPIRED]: 'Server: expired',
})

/** The messages no longer running may need, by the reason observation stopped. */
const PAUSED_LABELS: Readonly<Partial<Record<NonNullable<ManagedBatchObservationSnapshot['stop']>, string>>> = Object.freeze({
  transient_exhausted: 'Status updates paused after repeated network problems.',
  budget: 'Automatic status updates paused. Refresh to read the server again.',
  not_found: 'The server no longer reports this batch.',
  forbidden: 'You can no longer read this batch in this session.',
})

/**
 * The aggregate transfer count, exactly as the producer reported it.
 *
 * `uploaded_members` counts a member the server received even when that member
 * then failed, so this aggregate is read from the view counts rather than
 * re-derived from per-member `transferred` flags: a batch that stopped on an
 * invalid row still holds one file. The per-member held-by-server label below
 * stays member-derived, because it describes that one member's own state.
 */
function TransferredMilestone({ view }: { view: BatchViewSuccess }) {
  return (
    <>
      <Typography variant="body2" color="textSecondary" component="p">
        {`${view.counts.uploaded} of ${view.counts.total} files transferred to the server.`}
      </Typography>
      {/* The aggregate counts every member that left DECLARED, so it is never
          paired with an all-clear: a failed member is still counted here. */}
      <Typography variant="caption" color="textSecondary" component="p">
        This count includes files the server received even if they later failed.
      </Typography>
    </>
  )
}

/** A member's frozen preparation duration, or `null` when the server omitted it. */
function memberPreparedDuration(member: BatchViewSuccess['members'][number]): string | null {
  if (member.preparingStartedAt === null || member.preparedAt === null) return null
  const started = Date.parse(member.preparingStartedAt)
  const prepared = Date.parse(member.preparedAt)
  if (!Number.isFinite(started) || !Number.isFinite(prepared) || prepared < started) return null
  return formatDuration(prepared - started)
}

function MemberStatusList({ view }: { view: BatchViewSuccess }) {
  return (
    <List aria-label="Batch members" dense>
      {view.members.map((member) => {
        const duration = memberPreparedDuration(member)
        const state = member.transferred ? `${member.status} (held by the server)` : member.status
        return (
          <ListItem key={member.memberId} sx={{ px: 0 }}>
            <ListItemText
              primary={`${member.ordinal + 1}. ${member.filename}`}
              secondary={duration === null ? state : `${state} · prepared in ${duration}`}
            />
            {member.failure !== null && (
              <Typography variant="body2" color="error">
                {member.failure.detail}
              </Typography>
            )}
          </ListItem>
        )
      })}
    </List>
  )
}

function PublicationCounts({ view }: { view: BatchViewSuccess }) {
  const result = view.result
  if (result === null) return null
  // The committed counts exactly as the producer reported them. Nothing here
  // sums, subtracts or re-derives a total.
  const rows: ReadonlyArray<readonly [string, number]> = [
    ['Source rows', result.counts.source_rows],
    ['Eligible rows', result.counts.eligible_rows],
    ['Excluded rows', result.counts.excluded_rows],
    ['Aggregate rows', result.counts.aggregate_rows],
  ]
  const zeroEligible = result.counts.eligible_rows === 0
  return (
    <>
      <List aria-label="Publication counts" dense>
        {rows.map(([label, value]) => (
          <ListItem key={label} sx={{ px: 0, py: 0 }}>
            <ListItemText primary={label} secondary={String(value)} />
          </ListItem>
        ))}
      </List>
      {zeroEligible
        ? (
          <Typography variant="body2" component="p">
            No data was published: the batch produced no eligible rows.
          </Typography>
        )
        : (
          <Typography variant="body2" component="p">
            {`Publication revision ${String(result.published_revision)}`}
          </Typography>
        )}
    </>
  )
}

/**
 * One notice row, keyed by its own evidence.
 *
 * A member-scoped notice is keyed by its member: two members can carry the
 * same kind, so the kind alone would collapse them into one React key. The one
 * labelled kind exposes which evidence the row is, without a reader parsing
 * the sentence; every other kind keeps its wording only.
 */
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
 * member.
 *
 * A member that already carries its `blank_cells` notice is described there:
 * the notice owns the sentence, the exact totals and the omission line, so
 * rendering this block again would say the same thing twice. The block is the
 * surface for the served diagnostics themselves — each header with its own
 * count, and the affected records by position — which the notice sentence
 * deliberately abbreviates. Nothing here is a cell value or a file location,
 * and nothing here blocks the batch: the controls and progress above keep
 * their own state.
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
            {/* The exact totals above stay exact; only the details were bounded. */}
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

function CompletedResult({ view }: { view: BatchViewSuccess }) {
  // A publication that was committed is shown whatever terminal state the batch
  // settled in: an expired-after-publication batch still committed this result.
  if (view.result === null) return null
  return (
    <Box>
      <Typography variant="subtitle2" component="p">
        {view.completed === true ? 'Batch completed' : 'Publication result'}
      </Typography>
      <PublicationCounts view={view} />
    </Box>
  )
}

/** One completed stage with its frozen measured duration. */
function CompletedStage({ span }: { span: BatchStageDuration }) {
  const duration = span.durationMs === null ? 'duration unavailable' : formatDuration(span.durationMs)
  return (
    <ListItem sx={{ px: 0, py: 0 }}>
      <ListItemText primary={span.label} secondary={`completed in ${duration}`} />
    </ListItem>
  )
}

/**
 * The measured stage timeline: what the server is doing now, how long it has
 * run, and the frozen durations of the stages it already completed.
 *
 * Only rendered when the server published a stage. The elapsed values come from
 * `resolveStagePresentation` (server instants plus the local tick), so nothing
 * here is a percentage, an estimate or a remaining time.
 */
function StageTimeline({ presentation }: { presentation: BatchStagePresentation }) {
  if (!presentation.hasStage) return null
  return (
    <Box component="section" aria-label="Server stage timing">
      {presentation.currentElapsedMs !== null && (
        <Typography variant="body2" component="p">
          {`Current stage elapsed ${formatDuration(presentation.currentElapsedMs)}`}
        </Typography>
      )}
      {presentation.overallElapsedMs !== null && (
        <Typography variant="body2" color="textSecondary" component="p">
          {`Total elapsed ${formatDuration(presentation.overallElapsedMs)}`}
        </Typography>
      )}
      {presentation.completed.length > 0 && (
        <List aria-label="Completed stages" dense>
          {presentation.completed.map((span) => (
            <CompletedStage key={`${span.stage}:${span.startedAt}`} span={span} />
          ))}
        </List>
      )}
    </Box>
  )
}

/**
 * What a present but non-terminal server view says about the phase.
 *
 * When the server published a stage, the chip names that stage, so publication
 * and overlap-detection work is shown as finalization instead of being misreported
 * as preparation. Without a stage the pre-existing phase label is the 178
 * fallback, unchanged.
 */
function ActivePhase({
  view,
  presentation,
}: {
  view: BatchViewSuccess
  presentation: BatchStagePresentation
}) {
  if (view.terminal) return null
  const label = presentation.hasStage
    ? presentation.label
    : (PHASE_LABELS[view.status] ?? view.status)
  return (
    <Box>
      <Chip size="small" label={label} />
      {!presentation.hasStage && view.status === IngestionBatchStatus.PREPARING && (
        <Typography variant="body2" component="p">
          Waiting for the server to finish preparing.
        </Typography>
      )}
      {view.attempts !== null && view.attempts > 1 && (
        <Typography variant="caption" color="textSecondary" component="p">
          {`Attempt ${String(view.attempts)}`}
        </Typography>
      )}
    </Box>
  )
}

/** The server refused the batch: a definite, authoritative failure. */
function ServerFailed({ view }: { view: BatchViewSuccess }) {
  if (view.status !== IngestionBatchStatus.FAILED) return null
  return (
    <Alert severity="error">
      The server reported this batch as failed.
      {view.failure.detail !== null && ` ${view.failure.detail}`}
    </Alert>
  )
}

/**
 * The batch ended without publishing on the user's or the server's initiative.
 *
 * A cancelled batch is not a failure: nothing was published, the result is
 * `null`, and the recorded member transfer count above stays the truthful
 * evidence of what the server holds.
 */
function Cancelled({ view }: { view: BatchViewSuccess }) {
  if (view.status !== IngestionBatchStatus.CANCELLED) return null
  return (
    <Alert severity="warning">
      The batch was cancelled before it was published, so no data was published.
    </Alert>
  )
}

/**
 * The batch ran out of time before it could be published.
 *
 * An expired batch that had already committed a publication (the backend can
 * expire a completed row) says so instead of claiming nothing happened.
 */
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

/**
 * The read channel could not be reconciled with the server.
 *
 * A lost read keeps the last published view in place and says only that the
 * status is unknown: it is never rendered as a server failure.
 */
function TransportUnknown({ observation }: { observation: ManagedBatchObservationSnapshot }) {
  if (observation.signal !== 'transport_unknown') return null
  return (
    <Alert severity="info">
      The last status is unknown: the server did not answer the latest status read, so
      the state shown above may be out of date.
    </Alert>
  )
}

/**
 * A dispatched write whose outcome was never observed.
 *
 * An unacknowledged create has no batch id at all, so the region says exactly
 * that instead of naming a batch, and never offers a replay. An owned batch
 * whose id is known can still be read, so the message says whether one
 * read-only status read is available right now or why it is not.
 */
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
 * while a measured stage is running.
 *
 * The rendered value is read from `now` during render; the timer owns no value
 * of its own and only forces a re-render, so no state is written synchronously
 * from the effect body. The timer reads no server, dispatches no request and
 * starts no observation. When no stage is being measured the interval is not
 * created at all.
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

export function BatchProgress({ controller, readWriteIntent, now = Date.now }: BatchProgressProps) {
  const subscribe = useCallback(
    (listener: () => void) => controller.subscribe(listener),
    [controller],
  )
  const getSnapshot = useCallback(() => controller.getSnapshot(), [controller])
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, getSnapshot)

  const view = snapshot.view !== null && snapshot.view.ok === true ? snapshot.view : null
  const intent = snapshot.uncertain && readWriteIntent !== undefined ? readWriteIntent() : null
  // Only a genuine local byte ledger is a transfer measurement; the server's own
  // recorded ratio is never presented under a `Transfer` bar or label.
  const transferPercent = view === null || view.transfer.mode !== 'local'
    ? null
    : view.transfer.percent
  // The elapsed ticker runs only while the server published a measured stage.
  const stageActive = view !== null && view.stage !== null && !view.terminal
  const currentNow = useElapsedNow(stageActive, now)
  const stagePresentation = view === null ? null : resolveStagePresentation(view, currentNow)
  // Only the terminal outcomes that genuinely have no authoritative progress
  // (a cancelled batch, or an expired batch that never published) suppress the
  // server bar. A failed, completed or published-then-expired batch keeps the
  // producer's own percentage.
  const serverProgressKnown = view !== null &&
    !(view.transfer.mode === 'unestablished' && view.result === null)
  const serverPercent = serverProgressKnown ? view.server.percent : null
  // The presentation is a pure projection of the published view: an all-prepared
  // batch that is still preparing/publishing has no measured server percentage.
  const presentation = view === null ? null : resolveFinalizationPresentation(view)
  // A read-only Refresh is offered whenever the controller says one is
  // admissible. While a write is unresolved that is the recovery action; every
  // mutation (Load, Cancel, a start) stays frozen by the same state.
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
  // A Level 3 warning is a pending confirmation: its Cancel is a local dismissal
  // (no request), not the server transfer-stop Cancel.
  const overlapWarning = snapshot.overlap !== null &&
    snapshot.overlap.confirmationRequired &&
    !snapshot.overlap.dismissed

  const rev = snapshot.sessionRevision
  const refresh = useCallback(() => { void controller.refreshStatus(rev) }, [controller, rev])
  const cancel = useCallback(() => {
    if (overlapWarning) {
      controller.dismissOverlapWarning(rev)
      return
    }
    void controller.cancel(rev)
  }, [controller, rev, overlapWarning])
  const load = useCallback(() => { void controller.loadObservedWarning(rev) }, [controller, rev])

  return (
    <Box component="section" aria-label="Batch progress" sx={{ mt: 2 }}>
      <Stack spacing={1.5}>
        {view === null || presentation === null
          ? (
            <Typography variant="body2" color="textSecondary" component="p">
              Waiting for the first server status.
            </Typography>
          )
          : (
            <>
              <Typography variant="body2" component="p">
                {presentation.progressLine}
              </Typography>
              {presentation.finalizing && (
                <Typography variant="body2" color="textSecondary" component="p">
                  {presentation.notice}
                </Typography>
              )}
              {transferPercent !== null && (
                <LinearProgress
                  variant="determinate"
                  value={transferPercent}
                  aria-label="Transfer progress"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={transferPercent}
                />
              )}
              {presentation.finalizing
                ? (
                  <LinearProgress
                    variant="indeterminate"
                    aria-label="Server finalization progress"
                  />
                )
                : serverPercent !== null && (
                  <LinearProgress
                    variant="determinate"
                    value={view.server.percent}
                    aria-label="Server progress"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={view.server.percent}
                  />
                )}
              <TransferredMilestone view={view} />
              {stagePresentation !== null && (
                <ActivePhase view={view} presentation={stagePresentation} />
              )}
              {stagePresentation !== null && <StageTimeline presentation={stagePresentation} />}
              <WarningTuple view={view} />
              <CompletedResult view={view} />
              <ServerFailed view={view} />
              <Cancelled view={view} />
              <Expired view={view} />
              <MemberStatusList view={view} />
            </>
          )}

        <TransportUnknown observation={snapshot.observation} />
        <UnknownWrite snapshot={snapshot} intent={intent} />
        <Paused snapshot={snapshot} />
        {view !== null && <NoticeList notices={view.notices} />}
        {view !== null && <BlankCellDetails view={view} />}
        {view !== null && <CleanupWarning view={view} />}

        {(canRefresh || canCancel || canLoad) && (
          <Stack direction="row" spacing={1}>
            {canRefresh && <Button variant="outlined" onClick={refresh}>Refresh status</Button>}
            {canLoad && (
              <Button variant="contained" color="warning" onClick={load}>
                {overlapWarning ? 'Append anyway' : 'Load'}
              </Button>
            )}
            {canCancel && <Button variant="contained" color="error" onClick={cancel}>Cancel</Button>}
          </Stack>
        )}
      </Stack>
    </Box>
  )
}
