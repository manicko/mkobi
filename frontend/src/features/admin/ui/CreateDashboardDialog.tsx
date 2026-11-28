/**
 * The create-dashboard form: one dialog with two explicit modes.
 *
 * - Blank (default) is the unchanged generic form: name, description and the
 *   layout selector. Its request is validated by the shared generic schema and
 *   sent by the existing `createDashboard` client, owned by the management view.
 * - From package selects one trusted catalog package and asks the caller to
 *   create a new instance of it. The package owns charts, filters and layout, so
 *   the generic Layout selector is absent and the request carries only a name and
 *   an optional description.
 *
 * The component owns presentation, the raw draft and the synchronous
 * in-flight guard. Validation, title suggestion and request projection come from
 * `model/dashboardCreation`; catalog reads and apply dispatch come from the
 * caller. Nothing here retries, replays or navigates.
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
  FormControl,
  FormHelperText,
  InputLabel,
  Link,
  MenuItem,
  Select,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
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
  DASHBOARD_CREATION_MODES,
  type BlankDashboardDraft,
  type DashboardCreationDraftState,
  type DashboardCreationIssue,
  type DashboardCreationMode,
  type DashboardCreationRequest,
  createBlankDraft,
  suggestPackageName,
  switchCreationMode,
  validateDashboardCreation,
} from '../model/dashboardCreation'
import { captureSessionAuthority } from '../api/dashboardPackageApi'
import { DashboardPackagePicker } from './DashboardPackagePicker'

/** One mode, as both the switch's rendered option and the MUI value. */
interface ModeOption {
  readonly mode: DashboardCreationMode
  readonly label: string
}

const MODE_OPTIONS: readonly ModeOption[] = [
  { mode: DASHBOARD_CREATION_MODES.BLANK, label: 'Blank dashboard' },
  { mode: DASHBOARD_CREATION_MODES.FROM_PACKAGE, label: 'From package' },
]

const LAYOUT_OPTIONS = [
  { value: 'single-column', label: 'Single column' },
  { value: 'two-columns', label: 'Two columns' },
  { value: 'grid', label: 'Grid' },
] as const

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

/**
 * A settled success: the created id and the mode that dispatched it.
 *
 * The caller owns completion, and the two modes complete differently: Blank
 * stays in Admin, From package navigates to the created dashboard.
 */
export interface CreatedDashboard {
  readonly dashboardId: string
  readonly mode: DashboardCreationMode
}

export interface CreateDashboardDialogProps {
  readonly open: boolean
  /** Generic mode: the caller's client creates a blank dashboard. */
  readonly createBlank: (request: DashboardCreationRequest) => Promise<CreateDashboardOutcome>
  /** Package mode: the caller's callable applies the selected package once. */
  readonly createFromPackage: (
    packageKey: string,
    request: DashboardPackageCreateRequest,
    authority: CapturedSessionAuthority,
  ) => Promise<CreateDashboardOutcome>
  /** Settled success, with the mode that produced it. The caller completes. */
  readonly onCreated: (created: CreatedDashboard) => void
  /** Settled close that does not create anything (Cancel, Escape, dismissal). */
  readonly onClose: () => void
  /** Generic-mode creation is in flight (the caller's mutation is pending). */
  readonly isCreatingBlank?: boolean
  /** Request a fresh read of the dashboard list after an unknown outcome. */
  readonly onRefreshDashboards: () => void
  readonly packageCatalogActive?: boolean
}

function isPackageIssue(issue: DashboardCreationIssue): boolean {
  return issue.field === 'package'
}

function issueMessage(issues: readonly DashboardCreationIssue[], field: DashboardCreationIssue['field']): string | undefined {
  return issues.find((issue) => issue.field === field)?.message
}

/** The identity of the dashboard one already-settled unknown outcome covers. */
function attemptKey(state: DashboardCreationDraftState, request: DashboardCreationRequest): string {
  const packageKey = state.mode === DASHBOARD_CREATION_MODES.FROM_PACKAGE ? state.package?.key ?? null : null
  return JSON.stringify([state.mode, packageKey, request.name, request.description ?? null])
}

export function CreateDashboardDialog({
  open,
  createBlank,
  createFromPackage,
  onCreated,
  onClose,
  isCreatingBlank = false,
  onRefreshDashboards,
  packageCatalogActive = true,
}: CreateDashboardDialogProps) {
  const theme = useTheme()
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'))

  const [draft, setDraft] = useState<DashboardCreationDraftState>(() => createBlankDraft())
  const [issues, setIssues] = useState<readonly DashboardCreationIssue[]>([])
  const [error, setError] = useState<string | null>(null)
  const [uncertain, setUncertain] = useState<string | null>(null)
  const [superseded, setSuperseded] = useState<string | null>(null)
  // The name a package title last supplied, so a typed name is never overwritten.
  const [lastSuggestion, setLastSuggestion] = useState<string | undefined>(undefined)

  // A synchronous guard, not the pending flag: two clicks in one task, or a
  // click racing `isPending`, must not dispatch a second create.
  const inFlightRef = useRef(false)
  const [isDispatching, setIsDispatching] = useState(false)
  // The last attempt whose outcome was unknown, so a repeat of the same form
  // is blocked while a different, explicit attempt stays available.
  const [uncertainAttempt, setUncertainAttempt] = useState<string | null>(null)

  const locked = isDispatching || isCreatingBlank

  const clearFeedback = () => {
    setIssues([])
    setError(null)
    setSuperseded(null)
  }

  const setMode = (mode: DashboardCreationMode) => {
    if (locked || mode === draft.mode) return
    setDraft(switchCreationMode(draft, mode))
    setLastSuggestion(undefined)
    clearFeedback()
  }

  const selectPackage = (descriptor: DashboardPackageDescriptor) => {
    if (locked) return
    const nextName = suggestPackageName(draft.name, descriptor, lastSuggestion)
    setLastSuggestion(nextName === descriptor.title ? descriptor.title : undefined)
    setDraft({
      mode: DASHBOARD_CREATION_MODES.FROM_PACKAGE,
      package: descriptor,
      name: nextName,
      description: draft.description,
    })
    clearFeedback()
    setUncertain(null)
    setUncertainAttempt(null)
  }

  const clearPackage = () => {
    if (locked) return
    setDraft({
      mode: DASHBOARD_CREATION_MODES.FROM_PACKAGE,
      package: null,
      name: draft.name,
      description: draft.description,
    })
    clearFeedback()
  }

  const changeField = (field: 'name' | 'description' | 'layout', value: string) => {
    if (locked) return
    if (field === 'layout') {
      setDraft({ ...(draft as BlankDashboardDraft), layout: value })
      return
    }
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
   * Dispatch the validated request through the branch's own callable.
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
      if (state.mode === DASHBOARD_CREATION_MODES.BLANK) return await createBlank(request)
      const packageRequest = describePackageRequest(request)
      if (state.package === null || packageRequest === null) {
        return { kind: 'uncertain', message: 'The package selection is no longer available.' }
      }
      return await createFromPackage(state.package.key, packageRequest, captureSessionAuthority())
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
      // The dispatched draft is frozen (`locked`), so `draft.mode` is the mode
      // that produced this outcome, not a later selection.
      if ('dashboardId' in outcome) onCreated({ dashboardId: outcome.dashboardId, mode: draft.mode })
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

  const isPackageMode = draft.mode === DASHBOARD_CREATION_MODES.FROM_PACKAGE
  const packageIssue = issues.find(isPackageIssue)?.message
  const pendingAttempt = validation.ok ? attemptKey(draft, validation.request) : null
  const blockedByUncertain = pendingAttempt !== null && pendingAttempt === uncertainAttempt
  const submitDisabled = locked || blockedByUncertain

  return (
    <Dialog open={open} onClose={onCancel} maxWidth="sm" fullWidth fullScreen={fullScreen}>
      <form onSubmit={onSubmit} noValidate>
        <DialogTitle>Create Dashboard</DialogTitle>
        <DialogContent>
          <ToggleButtonGroup
            exclusive
            fullWidth
            size="small"
            color="primary"
            aria-label="Dashboard source"
            value={draft.mode}
            onChange={(_, mode: DashboardCreationMode | null) => {
              if (mode !== null) setMode(mode)
            }}
            disabled={locked}
            sx={{ mt: 1, mb: 2 }}
          >
            {MODE_OPTIONS.map((option) => (
              <ToggleButton key={option.mode} value={option.mode} aria-pressed={draft.mode === option.mode}>
                {option.label}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>

          {isPackageMode ? (
            <Stack spacing={2}>
              <DashboardPackagePicker
                value={draft.package}
                onChange={selectPackage}
                onClear={clearPackage}
                disabled={locked}
                active={open && packageCatalogActive}
              />
              <Typography variant="body2" color="text.secondary">
                The package supplies the charts, filters and layout of the new dashboard. Its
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
          ) : (
            <Stack spacing={2}>
              <TextField
                fullWidth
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
                rows={3}
                value={draft.description}
                onChange={(event) => changeField('description', event.target.value)}
                error={issueMessage(issues, 'description') !== undefined}
                helperText={issueMessage(issues, 'description')}
                disabled={locked}
              />
              <FormControl fullWidth error={issueMessage(issues, 'layout') !== undefined}>
                <InputLabel id="create-dashboard-layout-label">Layout</InputLabel>
                <Select
                  labelId="create-dashboard-layout-label"
                  label="Layout"
                  value={draft.layout ?? ''}
                  onChange={(event) => changeField('layout', event.target.value)}
                  disabled={locked}
                >
                  {LAYOUT_OPTIONS.map((option) => (
                    <MenuItem key={option.value} value={option.value}>
                      {option.label}
                    </MenuItem>
                  ))}
                </Select>
                {issueMessage(issues, 'layout') !== undefined ? (
                  <FormHelperText>{issueMessage(issues, 'layout')}</FormHelperText>
                ) : null}
              </FormControl>
            </Stack>
          )}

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
            {isDispatching || isCreatingBlank ? 'Creating…' : 'Create'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}


/**
 * The closed package payload: name and a non-empty description, nothing else.
 * Validation guarantees the shape; this only drops an absent description.
 */
function describePackageRequest(request: DashboardCreationRequest): DashboardPackageCreateRequest | null {
  if (typeof request.name !== 'string') return null
  return request.description ? { name: request.name, description: request.description } : { name: request.name }
}
