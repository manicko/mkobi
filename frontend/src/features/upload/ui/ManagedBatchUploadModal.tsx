/**
 * The managed upload dialog (020).
 *
 * PURE presentation over the single-owner batch controller (015-019). Every
 * value on screen is read from `controller.getSnapshot()`; every action calls
 * exactly one public controller command. The dialog:
 *
 * - never creates a controller and never imports the batch API layer;
 * - renders the draft inventory in the controller's exact order and never
 *   dedupes by name, so two rows with the same basename stay two rows with
 *   their own ordinals and their own remove/reorder controls;
 * - disables every draft change as soon as the controller leaves the draft
 *   phase, so an admitted inventory cannot be reshaped under the transfer;
 * - shows the batch's truthful transfer, worker and publication state through
 *   the 021 `BatchProgress` region as soon as the controller holds one, and
 *   offers Load/Cancel/Refresh there exactly while the controller permits them;
 * - states a refused Start instead of discarding its outcome, and, when a spent
 *   admission window refused it, hands the accepted batch id to the controller's
 *   existing read-only observation so the region shows its real server state;
 * - hides rather than cancels: dismissing pauses observation with
 *   `setVisible(false)` and sends no server command, and reopening shows the
 *   same snapshot with no implicit write.
 *
 * The controller stays outside the dialog: a host (024) owns it, mounts this
 * dialog and injects it, so the same commands back the UI and any headless
 * caller (Agent-First parity).
 */

import { useCallback, useEffect, useId, useState, useSyncExternalStore } from 'react'
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  List,
  ListItem,
  ListItemText,
  Typography,
} from '@mui/material'
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward'
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward'
import DeleteIcon from '@mui/icons-material/Delete'
import type { BatchDraftMember, ManagedBatchUploadPolicy } from '../model/managedBatchState'
import { isDraftReadyToStart } from '../model/managedBatchState'
import type { BatchWriteIntentResolution } from '../model/managedBatchPersistence'
import type {
  ManagedBatchController,
  ManagedBatchPhase,
  ManagedBatchSnapshot,
} from '../model/useManagedBatchController'
import type { DataActionReason } from '../../../shared/types/managedDashboard.types'
import { BatchFileDropzone } from './BatchFileDropzone'
import { BatchProgress } from './BatchProgress'

export interface ManagedBatchUploadModalProps {
  /**
   * Whether the dialog is showing. Hiding it pauses observation; it never
   * cancels the batch and never disposes the controller.
   */
  open: boolean
  /**
   * The host-owned batch controller. Injected, never created here, so the same
   * lane backs the dialog, any programmatic caller and the dashboard host.
   */
  controller: ManagedBatchController
  /** Hidden: the host decides what dismissal means. The dialog sends no command. */
  onClose: () => void
  /**
   * The persisted write-intent resolution of this lane (014), forwarded to the
   * progress region so an unacknowledged create can be named without claiming a
   * batch exists. Omitted by hosts that do not own the storage read.
   */
  readWriteIntent?: () => BatchWriteIntentResolution
  /**
   * Why the host's own rules withhold a new admission right now, or `null` when
   * they do not. The controller stays authoritative: this only lets the dialog
   * say why Start is unavailable instead of leaving it silently disabled.
   */
  startAvailability?: () => ManagedBatchStartReason | null
  /**
   * Whether the host knows the accepted data state. An unknown state never
   * blocks inspection of an existing batch, but it is stated beside Start.
   */
  dataKnown?: boolean
  /**
   * Retry the capability read that supplies the effective upload policy. The
   * host owns the read; the dialog only offers the action, and does so exactly
   * while the policy is missing. Omitted by hosts that do not perform reads.
   */
  onReloadCapabilities?: () => void
  /**
   * Called once the dialog has completed its exit transition.
   *
   * The MUI `Dialog` closes after its transition (`closeAfterTransition: true`),
   * so the app-root container stays `aria-hidden` until this point. A host that
   * must announce something outside the modal uses this signal instead of a
   * timer or an `aria-hidden` probe: it is the only proof the announcement can
   * be heard. Optional; omitted by every caller that announces nothing.
   */
  onExitComplete?: () => void
}

/** One plain reason the dialog states beside an unavailable Start. */
export type ManagedBatchStartReason = DataActionReason

/** The sentences the dialog shows; none names an internal phase. */
const START_REASONS: Readonly<Record<ManagedBatchStartReason, string>> = Object.freeze({
  authority_expired: 'Your session has expired. Sign in again to start a new import.',
  owner_unavailable: 'This dashboard\u2019s import lane is no longer available. Reload the page to continue.',
  data_state_unknown: 'The current data state is unavailable, so a new import cannot start yet.',
  import_in_progress: 'An import is in progress. Its progress is shown above; wait for it to finish before starting another.',
  previous_import_unresolved: 'A previous import has no confirmed outcome. Check its status above before starting another.',
  preparing_for_confirmation: 'This import is waiting for your confirmation. Confirm or cancel it above before starting another.',
})

/**
 * What the dialog says when a Start was refused and the refusal carries no
 * message of its own. A refusal that does carry one states it verbatim.
 */
const START_FAILURE_FALLBACK = 'The import could not start.'

/** READ-ONLY reasons: the dialog already shows the batch, so it says nothing. */
const IMPORT_IN_PROGRESS: ReadonlySet<ManagedBatchStartReason> = new Set<ManagedBatchStartReason>([
  'import_in_progress',
  'previous_import_unresolved',
  'preparing_for_confirmation',
])

/** One compressed byte bound, as the server advertised it. */
function sizeLabel(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KiB`
  return `${String(bytes)} bytes`
}

/** The sentence that names the effective limits the producer advertised. */
function policySummary(policy: ManagedBatchUploadPolicy): string {
  const files = policy.maxMembers === 1 ? '1 file' : `${String(policy.maxMembers)} files`
  return `The server accepts up to ${files}: ${sizeLabel(policy.maxMemberCompressedBytes)} compressed per file, ` +
    `${sizeLabel(policy.maxTotalCompressedBytes)} compressed in total.`
}

/**
 * The phases in which the draft is frozen for the user.
 *
 * Mirrors the controller's own `frozen` refusal: a running admission or an
 * unresolved dispatched write may not be reshaped.
 */
function isDraftFrozen(snapshot: ManagedBatchSnapshot): boolean {
  const phase: ManagedBatchPhase = snapshot.phase
  return phase === 'starting' ||
    phase === 'uploading' ||
    phase === 'finalizing' ||
    // A batch being observed is admitted: a reopened dialog must not make its
    // inventory editable under the retained draft.
    phase === 'observing' ||
    snapshot.uncertain
}

function TransferRowActions({
  member,
  total,
  frozen,
  onRemove,
  onMove,
}: {
  member: BatchDraftMember
  total: number
  frozen: boolean
  onRemove: (draftId: string) => void
  onMove: (from: number, to: number) => void
}) {
  // Ordinals are one-based for people and zero-based for the controller.
  const position = member.ordinal + 1
  return (
    <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center' }}>
      <IconButton
        size="small"
        aria-label={`Move file ${position} up`}
        disabled={frozen || member.ordinal === 0}
        onClick={() => onMove(member.ordinal, member.ordinal - 1)}
      >
        <ArrowUpwardIcon fontSize="small" />
      </IconButton>
      <IconButton
        size="small"
        aria-label={`Move file ${position} down`}
        disabled={frozen || member.ordinal === total - 1}
        onClick={() => onMove(member.ordinal, member.ordinal + 1)}
      >
        <ArrowDownwardIcon fontSize="small" />
      </IconButton>
      <IconButton
        edge="end"
        size="small"
        aria-label={`Remove file ${position}: ${member.filename}`}
        disabled={frozen}
        onClick={() => onRemove(member.id)}
      >
        <DeleteIcon fontSize="small" />
      </IconButton>
    </Box>
  )
}

export function ManagedBatchUploadModal({
  open,
  controller,
  onClose,
  readWriteIntent,
  startAvailability,
  dataKnown = true,
  onReloadCapabilities,
  onExitComplete,
}: ManagedBatchUploadModalProps) {
  const titleId = useId()
  const instructionsId = useId()

  const subscribe = useCallback(
    (listener: () => void) => controller.subscribe(listener),
    [controller],
  )
  // The same reader serves the client render and any hydration render: a
  // second reader that built a fresh object would make every snapshot stale.
  const getSnapshot = useCallback(() => controller.getSnapshot(), [controller])
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, getSnapshot)

  // The one sentence a refused Start left behind; `null` until a Start is
  // refused. It is cleared by every new attempt, so it never outlives the one
  // refusal it describes.
  const [startFailure, setStartFailure] = useState<string | null>(null)

  // Observer only: neither announcement is a batch command, and hiding is
  // never a Cancel. One effect owns "this dialog is showing", re-announced when
  // `open` turns true (so a shell that stayed mounted while closed did not claim
  // visibility), and it always announces the hide on the way out so a dismissal
  // is observable the moment the host closes the dialog.
  useEffect(() => {
    if (!open) return
    controller.setVisible(true)
    return () => { controller.setVisible(false) }
  }, [open, controller])

  const frozen = isDraftFrozen(snapshot)
  const rev = snapshot.sessionRevision
  // The effective policy is the only inventory authority the dialog has: no
  // policy means Start is withheld outright, never defaulted.
  const capability = snapshot.capability
  const policy = capability.policy
  const canStart = !frozen &&
    snapshot.phase === 'draft' &&
    isDraftReadyToStart(snapshot.draft, policy) &&
    snapshot.disposed === false &&
    snapshot.revoked === false
  // A draft larger than a LOWERED policy is kept exactly as it is: the user is
  // told what to remove instead of losing the selection.
  const overLimitBy = policy === null ? 0 : snapshot.draft.length - policy.maxMembers
  // The host's own rule may withhold Start even where the controller would
  // admit it (unknown data state, expired authority); the controller still
  // re-admits and stays authoritative for every command.
  const startReason = startAvailability === undefined ? null : startAvailability()
  const startEnabled = canStart && startReason === null && dataKnown
  const startBlocked = !startEnabled
  // Surface-level reasons are stated whatever the draft holds; the lane's own
  // in-progress state is already shown by the progress region above.
  const laneReason = startReason !== null && IMPORT_IN_PROGRESS.has(startReason)
  const startNote = laneReason
    ? null
    : startReason !== null
      ? START_REASONS[startReason]
      : dataKnown
        ? null
        : START_REASONS.data_state_unknown
  // The batch's own commands (Load/Cancel/Refresh) belong to the progress
  // region (021), which offers each exactly while the controller permits it.
  const showProgress = snapshot.view !== null

  const total = snapshot.draft.length

  const selectFiles = useCallback((files: readonly File[]) => {
    controller.setFiles(files)
  }, [controller])

  const removeFile = useCallback((draftId: string) => {
    controller.removeDraftMember(draftId)
  }, [controller])

  const moveFile = useCallback((from: number, to: number) => {
    controller.reorderDraftMembers(from, to)
  }, [controller])

  const startBatch = useCallback(() => {
    setStartFailure(null)
    void (async () => {
      const result = await controller.start(rev)
      if (result.ok) {
        setStartFailure(null)
        return
      }
      setStartFailure(result.failure?.message ?? START_FAILURE_FALLBACK)
      // A spent admission window is the one refusal that leaves an accepted
      // batch behind: the id is known, so the read-only observation loop can
      // show its real server state. Every other refusal observed nothing.
      if (result.reason === 'budget' && controller.getSnapshot().batchId !== null) {
        void controller.observeKnownBatch(rev)
      }
    })()
  }, [controller, rev])

  return (
    <Dialog
      open={open}
      onClose={onClose}
      maxWidth="md"
      fullWidth
      aria-labelledby={titleId}
      // The exit-complete transition is the only moment the app root is no
      // longer `aria-hidden`; a host that announces after the dialog passes
      // `onExitComplete` relies on exactly this signal.
      slotProps={onExitComplete === undefined
        ? undefined
        : { transition: { onExited: onExitComplete } }}
      // Enter activates the primary action from anywhere in the dialog, which is
      // what a keyboard user expects of the default submit. A withheld Start is
      // withheld for Enter too.
      onKeyDown={(event) => {
        if (event.key !== 'Enter' || event.defaultPrevented) return
        if (startEnabled) {
          event.preventDefault()
          startBatch()
        }
      }}
    >
      <DialogTitle id={titleId}>Upload data</DialogTitle>
      <DialogContent dividers>
        {capability.status === 'unavailable' && (
          <Alert
            severity="warning"
            sx={{ mb: 2 }}
            data-testid="managed-batch-capability-recovery"
            action={onReloadCapabilities === undefined ? undefined : (
              <Button
                color="inherit"
                size="small"
                onClick={onReloadCapabilities}
              >
                Retry
              </Button>
            )}
          >
            The server&rsquo;s upload limits could not be read, so a new import cannot start yet.
            {capability.failure.message.length > 0 ? ` ${capability.failure.message}` : ''}
            {' '}The files already selected are kept.
          </Alert>
        )}
        {(capability.status === 'loading' || capability.status === 'unset') && (
          <Typography
            variant="body2"
            color="textSecondary"
            component="p"
            sx={{ mb: 2 }}
            data-testid="managed-batch-capability-loading"
          >
            Reading the server&rsquo;s upload limits&hellip; No import can start until they answer.
          </Typography>
        )}
        {policy !== null && (
          <Typography
            variant="body2"
            color="textSecondary"
            component="p"
            sx={{ mb: 2 }}
            data-testid="managed-batch-capability-policy"
          >
            {policySummary(policy)}
          </Typography>
        )}

        <Box sx={{ mb: 2 }}>
          <BatchFileDropzone
            enabled={!frozen}
            maxMembers={policy === null ? null : policy.maxMembers}
            onFilesSelected={selectFiles}
            describedBy={instructionsId}
          />
        </Box>

        <Box aria-live="polite" sx={{ mb: 2 }}>
          <Typography variant="body2" color="textSecondary" component="p">
            {total === 0
              ? policy === null
                ? 'No files selected yet.'
                : `No files selected yet. Choose 1-${policy.maxMembers} files.`
              : `${total} file${total === 1 ? '' : 's'} selected, in upload order.`}
          </Typography>
        </Box>

        {overLimitBy > 0 && (
          <Typography
            variant="body2"
            color="error"
            component="p"
            sx={{ mb: 2 }}
            data-testid="managed-batch-draft-over-limit"
          >
            {`This draft has ${String(total)} files, but the server accepts at most ` +
              `${String(policy?.maxMembers ?? 0)}. Remove ${String(overLimitBy)} ` +
              `${overLimitBy === 1 ? 'file' : 'files'} before starting.`}
          </Typography>
        )}

        {total > 0 && (
          <List aria-label="Selected files" dense>
            {snapshot.draft.map((member) => (
              <ListItem
                key={member.id}
                secondaryAction={
                  <TransferRowActions
                    member={member}
                    total={total}
                    frozen={frozen}
                    onRemove={removeFile}
                    onMove={moveFile}
                  />
                }
                sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, mb: 1, pr: 18 }}
              >
                <ListItemText
                  primary={`${member.ordinal + 1}. ${member.filename}`}
                  secondary={`${member.extension} \u00b7 ${(member.file.size / 1024).toFixed(2)} KB`}
                />
              </ListItem>
            ))}
          </List>
        )}

        {startFailure !== null && (
          <Alert
            severity="warning"
            sx={{ mb: 2 }}
            data-testid="managed-batch-start-failure"
          >
            {startFailure}
          </Alert>
        )}

        {showProgress && (
          <BatchProgress controller={controller} readWriteIntent={readWriteIntent} />
        )}

        {frozen && (
          <Typography variant="body2" color="textSecondary" sx={{ mt: 2 }} component="p">
            The file list cannot change while this batch is being sent.
          </Typography>
        )}
      </DialogContent>
      <DialogActions>
        <Button variant="outlined" onClick={onClose}>
          Hide
        </Button>
        <Button
          variant="contained"
          color="primary"
          size="large"
          aria-label="Start the batch"
          disabled={startBlocked}
          onClick={startBatch}
        >
          Start
        </Button>
      </DialogActions>
      {startNote !== null && (
        <Typography
          variant="body2"
          color="textSecondary"
          component="p"
          sx={{ px: 3, pb: 2 }}
          data-testid="managed-batch-start-note"
        >
          {startNote}
        </Typography>
      )}
      {/* Polite status so a keyboard or screen-reader user hears the pending
          state instead of seeing the button repurposed. */}
      <Typography
        component="span"
        role="status"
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
        {snapshot.phase === 'starting' ? 'Starting the batch\u2026' : ''}
      </Typography>
    </Dialog>
  )
}
