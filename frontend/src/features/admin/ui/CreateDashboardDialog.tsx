/**
 * The create-dashboard form: a required trusted-template selection.
 *
 * The available templates come from the authenticated catalog picker. A
 * template owns the dashboard's charts, filters and layout, so the request
 * carries only a name and an optional description. Validation, title suggestion
 * and request projection come from `model/dashboardCreation`; catalog reads and
 * apply dispatch come from the caller. Nothing here retries, replays or
 * navigates.
 */

import { useMemo, useRef, useState, type FormEvent } from 'react'
import {
  Alert,
  AlertTitle,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormHelperText,
  Link,
  Stack,
  TextField,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material'
import type {
  CapturedSessionAuthority,
  DashboardPackageCreateRequest,
  DashboardPackageDescriptor,
} from '../model/dashboardPackage.types'
import {
  type DashboardCreationDraftState,
  type DashboardCreationIssue,
  type DashboardCreationRequest,
  createPackageDraftWithNoSelection,
  suggestPackageName,
  validateDashboardCreation,
} from '../model/dashboardCreation'
import { captureSessionAuthority } from '../api/dashboardPackageApi'
import { DashboardPackagePicker } from './DashboardPackagePicker'

/** The failure surface a rejected create resolves to, decided by the caller. */
export type CreateDashboardFailure =
  /** A definite refusal: the input is kept and may be corrected and resent. */
  | { readonly kind: 'refused'; readonly message: string }
  /** The outcome is unknown: the dashboard may exist; no resubmission here. */
  | { readonly kind: 'uncertain'; readonly message: string }
  /** The session that dispatched is gone: nothing may be claimed or resent. */
  | { readonly kind: 'superseded'; readonly message: string }

/**
 * The result of one create attempt, resolved rather than thrown.
 *
 * The dialog renders the returned failure itself, so a raw error value (or a
 * value that is not an `Error`) never has to cross the caller boundary.
 */
export type CreateDashboardOutcome = { readonly dashboardId: string } | CreateDashboardFailure

/** A settled success: the created id. The caller invalidates lists and navigates once. */
export interface CreatedDashboard {
  readonly dashboardId: string
}

export interface CreateDashboardDialogProps {
  readonly open: boolean
  /** The caller's callable applies the selected template once. */
  readonly createFromPackage: (
    packageKey: string,
    request: DashboardPackageCreateRequest,
    authority: CapturedSessionAuthority,
  ) => Promise<CreateDashboardOutcome>
  /** Settled success. The caller completes (invalidation, close and navigation). */
  readonly onCreated: (created: CreatedDashboard) => void
  /** Settled close that does not create anything (Cancel, Escape, dismissal). */
  readonly onClose: () => void
  /** Request a fresh read of the dashboard list after an unknown outcome. */
  readonly onRefreshDashboards: () => void
  readonly packageCatalogActive?: boolean
}

function isPackageIssue(issue: DashboardCreationIssue): boolean {
  return issue.field === 'package'
}

function issueMessage(
  issues: readonly DashboardCreationIssue[],
  field: DashboardCreationIssue['field'],
): string | undefined {
  return issues.find((issue) => issue.field === field)?.message
}

/** The identity of the dashboard one already-settled unknown outcome covers. */
function attemptKey(state: DashboardCreationDraftState, request: DashboardCreationRequest): string {
  return JSON.stringify([state.package?.key ?? null, request.name, request.description ?? null])
}

export function CreateDashboardDialog({
  open,
  createFromPackage,
  onCreated,
  onClose,
  onRefreshDashboards,
  packageCatalogActive = true,
}: CreateDashboardDialogProps) {
  const theme = useTheme()
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'))

  const [draft, setDraft] = useState<DashboardCreationDraftState>(() =>
    createPackageDraftWithNoSelection(),
  )
  const [issues, setIssues] = useState<readonly DashboardCreationIssue[]>([])
  const [error, setError] = useState<string | null>(null)
  const [uncertain, setUncertain] = useState<string | null>(null)
  const [superseded, setSuperseded] = useState<string | null>(null)
  // The name a template title last supplied, so a typed name is never overwritten.
  const [lastSuggestion, setLastSuggestion] = useState<string | undefined>(undefined)

  // A synchronous guard, not the pending flag: two clicks in one task must not
  // dispatch a second create.
  const inFlightRef = useRef(false)
  const [isDispatching, setIsDispatching] = useState(false)
  // The last attempt whose outcome was unknown, so a repeat of the same form
  // is blocked while a different, explicit attempt stays available.
  const [uncertainAttempt, setUncertainAttempt] = useState<string | null>(null)

  const locked = isDispatching

  const clearFeedback = () => {
    setIssues([])
    setError(null)
    setSuperseded(null)
  }

  const selectPackage = (descriptor: DashboardPackageDescriptor) => {
    if (locked) return
    const nextName = suggestPackageName(draft.name, descriptor, lastSuggestion)
    setLastSuggestion(nextName === descriptor.title ? descriptor.title : undefined)
    setDraft({ ...draft, package: descriptor, name: nextName })
    clearFeedback()
    setUncertain(null)
    setUncertainAttempt(null)
  }

  const clearPackage = () => {
    if (locked) return
    setDraft({ ...draft, package: null })
    clearFeedback()
  }

  const changeField = (field: 'name' | 'description', value: string) => {
    if (locked) return
    setDraft({ ...draft, [field]: value })
    // Editing is the user's correction: the refusal it answers no longer applies.
    if (error !== null || uncertain !== null) {
      setError(null)
      setUncertain(null)
      setUncertainAttempt(null)
    }
    if (issues.length > 0) setIssues([])
  }

  const validation = useMemo(() => validateDashboardCreation(draft), [draft])

  /**
   * Dispatch the validated request through the apply callable.
   *
   * The callable resolves to a typed outcome; a thrown value (which a caller
   * should never produce) is still treated as an unknown outcome, never as
   * success, so a bad caller cannot fake a created dashboard.
   */
  const requestCreation = async (
    state: DashboardCreationDraftState,
    request: DashboardCreationRequest,
  ): Promise<CreateDashboardOutcome> => {
    try {
      if (state.package === null) {
        return { kind: 'uncertain', message: 'The template selection is no longer available.' }
      }
      return await createFromPackage(state.package.key, request, captureSessionAuthority())
    } catch {
      return { kind: 'uncertain', message: 'The request did not complete.' }
    }
  }

  /** Keep the failure as a state: a refusal stays correctable, uncertainty blocks a repeat. */
  const settleFailure = (outcome: CreateDashboardFailure, attempt: string) => {
    if (outcome.kind === 'superseded') {
      setSuperseded(outcome.message)
      setUncertain(null)
      setUncertainAttempt(null)
      setError(null)
      return
    }
    if (outcome.kind === 'uncertain') {
      setUncertain(outcome.message)
      setUncertainAttempt(attempt)
      setError(null)
      return
    }
    setError(outcome.message)
    setUncertain(null)
    setUncertainAttempt(null)
  }

  const submit = async () => {
    if (inFlightRef.current || locked) return
    if (!validation.ok) {
      setIssues(validation.issues)
      return
    }
    const request = validation.request
    const attempt = attemptKey(draft, request)
    if (uncertainAttempt === attempt) return

    inFlightRef.current = true
    setIsDispatching(true)
    setIssues([])
    setError(null)
    setSuperseded(null)
    try {
      const outcome = await requestCreation(draft, request)
      if ('dashboardId' in outcome) onCreated({ dashboardId: outcome.dashboardId })
      else settleFailure(outcome, attempt)
    } finally {
      inFlightRef.current = false
      setIsDispatching(false)
    }
  }

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void submit()
  }

  const onCancel = () => {
    if (locked) return
    onClose()
  }

  const packageIssue = issues.find(isPackageIssue)?.message
  const pendingAttempt = validation.ok ? attemptKey(draft, validation.request) : null
  const blockedByUncertain = pendingAttempt !== null && pendingAttempt === uncertainAttempt
  const submitDisabled = locked || blockedByUncertain

  return (
    <Dialog open={open} onClose={onCancel} maxWidth="sm" fullWidth fullScreen={fullScreen}>
      <form onSubmit={onSubmit} noValidate>
        <DialogTitle>Create Dashboard</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <DashboardPackagePicker
              value={draft.package}
              onChange={selectPackage}
              onClear={clearPackage}
              disabled={locked}
              active={open && packageCatalogActive}
              label="Dashboard template"
            />
            <Typography variant="body2" color="text.secondary">
              The template supplies the charts, filters and layout of the new dashboard. Its
              definition stays managed: you choose a name and description here, then upload the
              data the dashboard reads.
            </Typography>
            {packageIssue !== undefined ? <FormHelperText error>{packageIssue}</FormHelperText> : null}
            <TextField
              fullWidth
              required
              label="Name"
              value={draft.name}
              onChange={(event) => changeField('name', event.target.value)}
              error={issueMessage(issues, 'name') !== undefined}
              helperText={issueMessage(issues, 'name')}
              disabled={locked}
              autoComplete="off"
            />
            <TextField
              fullWidth
              label="Description"
              multiline
              rows={2}
              value={draft.description}
              onChange={(event) => changeField('description', event.target.value)}
              error={issueMessage(issues, 'description') !== undefined}
              helperText={issueMessage(issues, 'description')}
              disabled={locked}
            />
          </Stack>

          {error !== null ? (
            <Alert severity="error" sx={{ mt: 2 }}>
              {error}
            </Alert>
          ) : null}

          {uncertain !== null ? (
            <Alert severity="warning" sx={{ mt: 2 }}>
              <AlertTitle>The dashboard may have been created</AlertTitle>
              {uncertain} Check the dashboard list before trying again; the form will not resend
              this exact attempt.
              <Link component="button" type="button" onClick={onRefreshDashboards} sx={{ display: 'block', mt: 1 }}>
                Refresh the dashboard list
              </Link>
            </Alert>
          ) : null}

          {superseded !== null ? (
            <Alert severity="info" sx={{ mt: 2 }}>
              {superseded}
            </Alert>
          ) : null}
        </DialogContent>
        <DialogActions>
          <Button onClick={onCancel} disabled={locked}>
            Cancel
          </Button>
          <Button type="submit" variant="contained" disabled={submitDisabled}>
            {isDispatching ? 'Creating…' : 'Create'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}
