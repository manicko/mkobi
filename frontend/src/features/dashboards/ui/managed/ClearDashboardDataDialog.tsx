/**
 * The explicit data-reset confirmation (024).
 *
 * PURE presentation: the dialog names the dashboard, states exactly which
 * imported data is deleted and which configuration and access are retained, and
 * sends nothing on its own. Only the destructive button calls the host's
 * confirmation — once per click — and the host is the only code that talks to
 * the batch lane (019) and the dashboard fence (022).
 *
 * While the host reports one request in flight both buttons are disabled, so a
 * second click cannot become a second `DELETE`.
 */

import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Typography,
} from '@mui/material'

/** What the dialog promises the reset leaves untouched. */
export const CLEAR_DASHBOARD_CONFIGURATION_RETAINED_MESSAGE =
  'Kept: the dashboard, its charts and layout, saved filters, and every user’s access. ' +
  'Each person authorized now keeps the same access afterwards.'

/** What the dialog promises the reset deletes. */
export const CLEAR_DASHBOARD_IMPORTED_DELETED_MESSAGE =
  'Deleted: every imported row published for this dashboard, including all uploaded source ' +
  'files and their computed aggregates. The charts stay empty until new files are uploaded.'

export interface ClearDashboardDataDialogProps {
  /** Whether the confirmation is showing. */
  open: boolean
  /** The dashboard the confirmation is for, as the user will recognise it. */
  dashboardName: string
  /** Whether one reset request is already in flight. Disables both actions. */
  busy: boolean
  /** The user declined: close without sending anything. */
  onDismiss: () => void
  /** The user explicitly confirmed the reset. Called once per click. */
  onConfirm: () => void
}

export function ClearDashboardDataDialog({
  open,
  dashboardName,
  busy,
  onDismiss,
  onConfirm,
}: ClearDashboardDataDialogProps) {
  const titleId = 'clear-dashboard-data-title'
  return (
    <Dialog open={open} onClose={busy ? undefined : onDismiss} maxWidth="sm" fullWidth aria-labelledby={titleId}>
      <DialogTitle id={titleId}>{`Reset imported data for “${dashboardName}”?`}</DialogTitle>
      <DialogContent dividers>
        <Typography component="p" sx={{ mb: 2 }}>
          {CLEAR_DASHBOARD_IMPORTED_DELETED_MESSAGE}
        </Typography>
        <DialogContentText component="p">{CLEAR_DASHBOARD_CONFIGURATION_RETAINED_MESSAGE}</DialogContentText>
        <Typography component="p" sx={{ mt: 2, fontWeight: 600 }}>
          This cannot be undone. The data must be uploaded again to display charts.
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button variant="outlined" onClick={onDismiss} disabled={busy}>
          Cancel
        </Button>
        <Button variant="contained" color="error" onClick={onConfirm} disabled={busy} autoFocus>
          Reset data
        </Button>
      </DialogActions>
    </Dialog>
  )
}
