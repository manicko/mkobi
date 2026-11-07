/**
 * The dashboard PDF header control (task 011).
 *
 * A presentation-only button beside the existing B06 header actions. All
 * admission, command and URL handling lives in
 * {@link useManagedDashboardPdfAction}; this file exists so that module stays
 * free of a component export (`react-refresh/only-export-components`).
 */

import type { AlertColor } from '@mui/material'
import { Alert, Button } from '@mui/material'
// Deep import, not the `@mui/icons-material` barrel: the barrel resolves every
// icon module and costs ~100 s of test-module graph in this environment.
import FileDownloadIcon from '@mui/icons-material/FileDownload'
import type { ManagedExportJobRefusal } from '../../model/managedDashboardExport'
import {
  MANAGED_DASHBOARD_PDF_ACTION_LABEL,
  type UseManagedDashboardPdfActionResult,
} from './useManagedDashboardPdfAction'

/** A busy guard is a wait, not a failure; every other refusal is a warning. */
function refusalSeverity(refusal: ManagedExportJobRefusal | null): AlertColor {
  return refusal?.reason === 'busy' ? 'info' : 'warning'
}
export interface ManagedDashboardPdfActionProps {
  /** The result of {@link useManagedDashboardPdfAction}. */
  action: UseManagedDashboardPdfActionResult
}

/**
 * The header control: a labelled button beside the existing B06 actions.
 *
 * It renders nothing when the action is not available and there is nothing to
 * report, so a V1/unmanaged or incoherent dashboard header keeps exactly the
 * actions it already had. An explicit pre-flight block and a command refusal are
 * both shown as an alert, so the header stays reachable and explains itself on
 * every failure.
 */
export function ManagedDashboardPdfAction({ action }: ManagedDashboardPdfActionProps) {
  const { available, blocked, pending, refusal } = action
  const notice = blocked ?? refusal
  if (!available && !notice) return null
  return (
    <>
      {available && (
        <Button
          size="small"
          variant="outlined"
          startIcon={<FileDownloadIcon />}
          disabled={pending}
          onClick={() => { void action.exportPdf() }}
          data-testid="managed-dashboard-pdf-action"
        >
          {MANAGED_DASHBOARD_PDF_ACTION_LABEL}
        </Button>
      )}
      {notice && (
        <Alert
          severity={refusalSeverity(blocked ? null : refusal)}
          data-testid="managed-dashboard-pdf-message"
        >
          {notice.message}
        </Alert>
      )}
    </>
  )
}
