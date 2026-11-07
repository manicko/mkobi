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
 * - shows the overlap warning only while the controller's own observed view is
 *   `AWAITING_CONFIRMATION`, and offers Load only while that view says so;
 * - hides rather than cancels: dismissing pauses observation with
 *   `setVisible(false)` and sends no server command, and reopening shows the
 *   same snapshot with no implicit write.
 *
 * The controller stays outside the dialog: a host (024) owns it, mounts this
 * dialog and injects it, so the same commands back the UI and any headless
 * caller (Agent-First parity).
 */

import { useCallback, useEffect, useId, useSyncExternalStore } from 'react'
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  LinearProgress,
  List,
  ListItem,
  ListItemText,
  Typography,
} from '@mui/material'
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward'
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward'
import DeleteIcon from '@mui/icons-material/Delete'
import { IngestionBatchStatus } from '../../../shared/types/enums'
import type { BatchDraftMember } from '../model/managedBatchState'
import { isDraftReadyToStart, MAX_BATCH_MEMBERS } from '../model/managedBatchState'
import type {
  ManagedBatchController,
  ManagedBatchPhase,
  ManagedBatchSnapshot,
} from '../model/useManagedBatchController'
import { BatchFileDropzone } from './BatchFileDropzone'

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
    snapshot.uncertain
}

/** The progress value the dialog may show without inventing a number. */
function reportedProgress(snapshot: ManagedBatchSnapshot): number | null {
  const view = snapshot.view
  if (view === null || view.ok !== true) return null
  return view.server.percent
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

export function ManagedBatchUploadModal({ open, controller, onClose }: ManagedBatchUploadModalProps) {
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
  const view = snapshot.view
  const observed = view !== null && view.ok === true ? view : null
  const awaitingConfirmation = observed?.status === IngestionBatchStatus.AWAITING_CONFIRMATION
  const canStart = !frozen &&
    snapshot.phase === 'draft' &&
    isDraftReadyToStart(snapshot.draft) &&
    snapshot.disposed === false &&
    snapshot.revoked === false
  const canLoad = awaitingConfirmation && observed?.loadEnabled === true && !frozen
  const canCancel = snapshot.batchId !== null &&
    !frozen &&
    observed?.stopEnabled === true &&
    !snapshot.disposed &&
    !snapshot.revoked

  const percent = reportedProgress(snapshot)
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
    void controller.start(rev)
  }, [controller, rev])

  const loadWarning = useCallback(() => {
    void controller.loadObservedWarning(rev)
  }, [controller, rev])

  const cancelBatch = useCallback(() => {
    void controller.cancel(rev)
  }, [controller, rev])

  return (
    <Dialog
      open={open}
      onClose={onClose}
      maxWidth="md"
      fullWidth
      aria-labelledby={titleId}
      // Enter activates the primary action from anywhere in the dialog, which is
      // what a keyboard user expects of the default submit.
      onKeyDown={(event) => {
        if (event.key !== 'Enter' || event.defaultPrevented) return
        if (canStart) {
          event.preventDefault()
          startBatch()
        }
      }}
    >
      <DialogTitle id={titleId}>Upload data</DialogTitle>
      <DialogContent dividers>
        <Box sx={{ mb: 2 }}>
          <BatchFileDropzone
            enabled={!frozen}
            onFilesSelected={selectFiles}
            describedBy={instructionsId}
          />
        </Box>

        <Box aria-live="polite" sx={{ mb: 2 }}>
          <Typography variant="body2" color="textSecondary" component="p">
            {total === 0
              ? `No files selected yet. Choose 1-${MAX_BATCH_MEMBERS} files.`
              : `${total} file${total === 1 ? '' : 's'} selected, in upload order.`}
          </Typography>
        </Box>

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

        {percent !== null && (
          <Box sx={{ mt: 2 }}>
            <Typography variant="body2" color="textSecondary" gutterBottom>
              Batch progress
            </Typography>
            <LinearProgress
              variant="determinate"
              value={percent}
              aria-label="Batch progress"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent}
            />
          </Box>
        )}

        {awaitingConfirmation && (
          <Alert severity="warning" sx={{ mt: 2 }}>
            The incoming dates overlap data that is already published. Choose Load to confirm this batch.
          </Alert>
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
        {canLoad && (
          <Button variant="contained" color="warning" onClick={loadWarning}>
            Load
          </Button>
        )}
        {canCancel && (
          <Button variant="contained" color="error" onClick={cancelBatch}>
            Cancel
          </Button>
        )}
        <Button
          variant="contained"
          color="primary"
          size="large"
          aria-label="Start the batch"
          disabled={!canStart}
          onClick={startBatch}
        >
          Start
        </Button>
      </DialogActions>
      {/* Polite status so a keyboard or screen-reader user hears the pending
          state instead of seeing the button repurposed. */}
      <Typography
        component="span"
        role="status"
        sx={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}
      >
        {snapshot.phase === 'starting' ? 'Starting the batch\u2026' : ''}
      </Typography>
    </Dialog>
  )
}
