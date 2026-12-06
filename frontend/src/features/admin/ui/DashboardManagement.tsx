import { useState, useMemo, useCallback } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useNavigate } from 'react-router-dom'
import { DataGrid, GridActionsCellItem, type GridRenderCellParams } from '@mui/x-data-grid'
import type { GridColDef } from '@mui/x-data-grid'
import {
  Box,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
} from '@mui/material'
// Deep imports, not the `@mui/icons-material` barrel: the barrel resolves every
// icon module and costs ~100 s of test-module graph in this environment.
import AddIcon from '@mui/icons-material/Add'
import EditIcon from '@mui/icons-material/Edit'
import DeleteIcon from '@mui/icons-material/Delete'
import AccessIcon from '@mui/icons-material/ManageAccounts'
import { getDashboardsAdmin, createDashboard, updateDashboard, deleteDashboard } from '../api/adminApi'
import { myDashboardsQueryKey, useInvalidateDashboard } from '../../dashboards/api/dashboardApi'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useConfirmDialog } from '../../../shared/hooks/useConfirmDialog'
import { ConfirmDialog } from '../../../shared/components/ConfirmDialog'
import { shortUuid } from '../../../shared/utils/shortUuid'
import { formatDate } from '../../../shared/utils/formatDate'
import { toast } from 'react-hot-toast'
import type { DashboardAdmin } from '../../../shared/types/api.types'
import { extractApiError } from '../../../shared/api/errorHandler'
import { ErrorCode } from '../../../shared/types/enums'
import { getErrorMessage } from '../../../shared/api/errorMessages'
import { AuthSessionSupersededError } from '../../../shared/auth/tokenStore'
import { adminErrorMessages } from '../model/errorMessages'
import { updateDashboardFormSchema, updateDashboardSchema, type UpdateDashboardFormData } from '../../../shared/types/formSchemas'
import type {
  CapturedSessionAuthority,
  DashboardPackageCreateRequest,
} from '../model/dashboardPackage.types'
import {
  createDashboardFromPackage,
  DashboardPackageCreationError,
  isSessionAuthorityCurrent,
} from '../api/dashboardPackageApi'
import { CreateDashboardDialog, type CreateDashboardFailure, type CreatedDashboard } from './CreateDashboardDialog'
import { DASHBOARD_CREATION_MODES } from '../model/dashboardCreation'

/** The admin dashboard list; a creation must be visible here immediately. */
const ADMIN_DASHBOARDS_QUERY_KEY = ['admin', 'dashboards'] as const

/** The wording for a creation whose dispatching session is gone. */
const SESSION_ENDED_MESSAGE = 'Your session ended before the dashboard could be created.'

/** The generic create reports its own reason; this keeps the dialog open. */
const GENERIC_CREATE_FAILED_MESSAGE = 'The dashboard was not created. Correct the fields and select Create again.'

/**
 * Classify a rejected apply. Only a server reply that names its refusal is
 * definite; anything else — a transport failure, a lost response, a 5xx — has
 * an unknown outcome, because the creation may have committed.
 */
function packageFailure(error: unknown): CreateDashboardFailure {
  if (error instanceof AuthSessionSupersededError) {
    return { kind: 'superseded', message: SESSION_ENDED_MESSAGE }
  }
  if (error instanceof DashboardPackageCreationError) {
    const { code, message } = error.apiError
    const text = getErrorMessage(code, adminErrorMessages, message)
    if (DEFINITE_REFUSALS.has(code)) return { kind: 'refused', message: text }
    return { kind: 'uncertain', message: text }
  }
  return { kind: 'uncertain', message: 'The creation request did not complete.' }
}

/** Refusals that mean the server certainly did not create the dashboard. */
const DEFINITE_REFUSALS: ReadonlySet<ErrorCode> = new Set([
  ErrorCode.VALIDATION_ERROR,
  ErrorCode.DUPLICATE_RESOURCE,
  ErrorCode.PERMISSION_DENIED,
  ErrorCode.INSUFFICIENT_PERMISSIONS,
  ErrorCode.ACCESS_DENIED,
])

export function DashboardManagement() {
  const [createDialogOpen, setCreateDialogOpen] = useState(false)
  // Each open is a fresh form: a new key remounts the dialog with no prior state.
  const [createFormKey, setCreateFormKey] = useState(0)
  const [editDialogOpen, setEditDialogOpen] = useState(false)
  const [selectedDashboard, setSelectedDashboard] = useState<DashboardAdmin | null>(null)
  // The stored name of the row being edited, remembered so an unchanged value
  // is never resubmitted (see `handleEdit`).
  const [editOriginalName, setEditOriginalName] = useState('')

  const queryClient = useQueryClient()
  const { invalidateDashboard } = useInvalidateDashboard()
  const confirmDialog = useConfirmDialog()
  const navigate = useNavigate()

  const {
    register: editRegister,
    handleSubmit: handleEditSubmit,
    reset: resetEditForm,
    formState: { errors: editErrors },
  } = useForm<UpdateDashboardFormData>({
    // The edit form is validated with the lenient schema. A legacy stored name
    // may predate the current 3..100 rule, and form-level validation cannot
    // express "unchanged is not submitted"; the strict request rule is applied
    // to the payload in `handleEdit` after the unchanged name has been dropped.
    resolver: zodResolver(updateDashboardFormSchema),
    defaultValues: { name: '', description: '' },
  })

  const { data: dashboards = [], isLoading, refetch: refetchDashboards } = useQuery({
    queryKey: ADMIN_DASHBOARDS_QUERY_KEY,
    queryFn: getDashboardsAdmin,
  })

  const createMutation = useMutation({
    mutationFn: createDashboard,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
      // A created dashboard is immediately mine: the regular list must show it.
      void queryClient.invalidateQueries({ queryKey: myDashboardsQueryKey })
      setCreateDialogOpen(false)
    },
    onError: (error: unknown) => {
      const extracted = extractApiError(error)
      const userMessage = getErrorMessage(
        extracted.code === ErrorCode.VALIDATION_ERROR ? ErrorCode.VALIDATION_ERROR : ErrorCode.INTERNAL_ERROR,
        adminErrorMessages,
        extracted.message,
      )
      toast.error(userMessage)
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { name?: string; description?: string } }) =>
      updateDashboard(id, data),
    onSuccess: (_updated, variables) => {
      // An edit is visible on both lists and on the edited dashboard's detail
      // family alone; the id comes from the mutation's own variables, and the
      // family prefix is the one `dashboardDetailQueryKey` already uses.
      void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
      void queryClient.invalidateQueries({ queryKey: myDashboardsQueryKey })
      void invalidateDashboard(variables.id)
      setEditDialogOpen(false)
      resetEditForm()
      toast.success('Dashboard updated successfully')
    },
    onError: (error: unknown) => {
      const extracted = extractApiError(error)
      const userMessage = getErrorMessage(
        extracted.code === ErrorCode.VALIDATION_ERROR ? ErrorCode.VALIDATION_ERROR : ErrorCode.INTERNAL_ERROR,
        adminErrorMessages,
        extracted.message,
      )
      toast.error(userMessage)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: deleteDashboard,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
      void queryClient.invalidateQueries({ queryKey: myDashboardsQueryKey })
      toast.success('Dashboard deleted successfully')
    },
    onError: (error: unknown) => {
      const extracted = extractApiError(error)
      const userMessage = getErrorMessage(extracted.code, adminErrorMessages, extracted.message)
      toast.error(userMessage)
    },
  })

  /**
   * Confirm a package creation happened under the session that dispatched it.
   *
   * A reply that lands after the authority moved is a stale-session side effect:
   * it must not touch the next session's cache and must not navigate.
   */
  const staleSessionFailure = useCallback(
    (authority: CapturedSessionAuthority): CreateDashboardFailure | null =>
      isSessionAuthorityCurrent(authority) ? null : { kind: 'superseded', message: SESSION_ENDED_MESSAGE },
    [],
  )

  /**
   * The callable the dialog submits in package mode: exactly one apply POST,
   * fenced to the authority captured before dispatch.
   *
   * A failure is returned, not thrown: the dialog already renders the typed
   * failure surface, so a raw error value never crosses this boundary.
   */
  const createFromPackage = useCallback(
    async (
      packageKey: string,
      request: DashboardPackageCreateRequest,
      authority: CapturedSessionAuthority,
    ): Promise<{ dashboardId: string } | CreateDashboardFailure> => {
      try {
        const created = await createDashboardFromPackage(packageKey, request, authority)
        const stale = staleSessionFailure(authority)
        return stale ?? created
      } catch (error) {
        return packageFailure(error)
      }
    },
    [staleSessionFailure],
  )
  const createBlank = useCallback(
    async (request: { name: string; description?: string; layout?: string }): Promise<{ dashboardId: string } | CreateDashboardFailure> => {
      try {
        // The mutation path is the caller's existing client; its `onSuccess`
        // invalidates both lists, `onError` reports through the shared toast.
        const created = await createMutation.mutateAsync({
          name: request.name,
          description: request.description,
          layout: request.layout,
        })
        return { dashboardId: created.id }
      } catch {
        // The mutation already reported the reason; keep the form and its input.
        return { kind: 'superseded', message: GENERIC_CREATE_FAILED_MESSAGE }
      }
    },
    [createMutation],
  )

  const handleCreated = useCallback(
    (created: CreatedDashboard) => {
      // A confirmed create: refresh the admin list and the regular list so both
      // show the new dashboard on the next render.
      void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
      void queryClient.invalidateQueries({ queryKey: myDashboardsQueryKey })
      setCreateDialogOpen(false)
      if (created.mode === DASHBOARD_CREATION_MODES.FROM_PACKAGE) {
        // A packaged dashboard is immediately usable: open it exactly once.
        void Promise.resolve(navigate(`/dashboard/${created.dashboardId}`))
        return
      }
      // Blank creation stays in Admin: refresh the table in place and reset the
      // keyed form so the next open carries no leftover mode, input or error.
      setCreateFormKey((key) => key + 1)
    },
    [navigate, queryClient],
  )

  const openCreateDialog = useCallback(() => {
    setCreateFormKey((key) => key + 1)
    setCreateDialogOpen(true)
  }, [])

  const closeCreateDialog = useCallback(() => {
    setCreateDialogOpen(false)
  }, [])

  const refreshDashboards = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ADMIN_DASHBOARDS_QUERY_KEY })
    void queryClient.invalidateQueries({ queryKey: myDashboardsQueryKey })
    void refetchDashboards()
  }, [queryClient, refetchDashboards])

  const handleEdit = (data: UpdateDashboardFormData) => {
    if (!selectedDashboard) return
    // Omit `name` when it is unchanged: the server contract applies to the
    // request body, so only a *changed* name must satisfy 3..100. A legacy
    // stored name therefore never blocks an unrelated edit. The lenient form
    // resolver validated the form; the strict schema validates the payload.
    const payload: { name?: string; description?: string } = {
      description: data.description,
    }
    if (data.name !== undefined && data.name !== editOriginalName) {
      payload.name = data.name
    }
    const parsed = updateDashboardSchema.safeParse(payload)
    if (!parsed.success) {
      toast.error(parsed.error.issues[0]?.message ?? 'The dashboard was not updated.')
      return
    }
    updateMutation.mutate({ id: selectedDashboard.id, data: parsed.data })
  }

  const handleDelete = useCallback(
    (dashboard: DashboardAdmin) => {
      confirmDialog.confirm({
        title: 'Delete Dashboard',
        message: `Are you sure you want to delete "${dashboard.name}"?`,
        confirmLabel: 'Delete',
        onConfirm: () => {
          // Fire-and-forget: `onError` owns the single local toast, and `mutate`
          // keeps a refusal from becoming an unobserved rejected promise.
          deleteMutation.mutate(dashboard.id)
        },
      })
    },
    [confirmDialog, deleteMutation],
  )

  const openEditDialog = useCallback(
    (dashboard: DashboardAdmin) => {
      setSelectedDashboard(dashboard)
      setEditOriginalName(dashboard.name)
      resetEditForm({ name: dashboard.name, description: dashboard.description || '' })
      setEditDialogOpen(true)
    },
    [resetEditForm],
  )

  const columns: GridColDef[] = useMemo(
    () => [
      {
        field: 'id',
        headerName: 'ID',
        width: 100,
        renderCell: ({ value }: GridRenderCellParams) => shortUuid(String(value ?? '')),
      },
      { field: 'name', headerName: 'Name', width: 250 },
      { field: 'description', headerName: 'Description', width: 300 },
      { field: 'created_at', headerName: 'Created', width: 180 },
      { field: 'updated_at', headerName: 'Updated', width: 180 },
      {
        field: 'actions',
        headerName: 'Actions',
        width: 200,
        sortable: false,
        filterable: false,
        renderCell: ({ row }: GridRenderCellParams<DashboardAdmin>) => (
          <>
            <GridActionsCellItem
              icon={<EditIcon />}
              label="Edit"
              onClick={() => openEditDialog(row)}
            />
            <GridActionsCellItem
              icon={<AccessIcon />}
              label="Access (coming soon)"
              disabled
              title="Access management is not yet implemented"
            />
            <GridActionsCellItem
              icon={<DeleteIcon />}
              label="Delete"
              onClick={() => handleDelete(row)}
            />
          </>
        ),
      },
    ],
    [handleDelete, openEditDialog],
  )

  const rows = dashboards.map((dashboard) => ({
    id: dashboard.id,
    name: dashboard.name,
    description: dashboard.description || '',
    created_at: formatDate(dashboard.created_at),
    updated_at: formatDate(dashboard.updated_at),
  }))

  return (
    <Box>
      <Box sx={{ mb: 2 }}>
        <Button
          variant="contained"
          startIcon={<AddIcon />}
          onClick={openCreateDialog}
        >
          Create Dashboard
        </Button>
      </Box>

      <DataGrid
        rows={rows}
        columns={columns}
        loading={isLoading}
        autoHeight
        pageSizeOptions={[10, 25, 50]}
        initialState={{
          pagination: { paginationModel: { pageSize: 25 } },
        }}
      />

      {/* Create Dialog: Blank (generic, unchanged client) or From package (one apply POST). */}
      <CreateDashboardDialog
        key={createFormKey}
        open={createDialogOpen}
        createBlank={createBlank}
        createFromPackage={createFromPackage}
        onCreated={handleCreated}
        onClose={closeCreateDialog}
        isCreatingBlank={createMutation.isPending}
        onRefreshDashboards={refreshDashboards}
      />

      {/* Edit Dialog */}
      <Dialog open={editDialogOpen} onClose={() => setEditDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Edit Dashboard</DialogTitle>
        <DialogContent>
          <TextField
            fullWidth
            label="Name"
            {...editRegister('name')}
            error={!!editErrors.name}
            helperText={editErrors.name?.message}
            sx={{ mt: 2, mb: 2 }}
          />
          <TextField
            fullWidth
            label="Description"
            multiline
            rows={3}
            {...editRegister('description')}
            error={!!editErrors.description}
            helperText={editErrors.description?.message}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditDialogOpen(false)}>Cancel</Button>
          <Button onClick={(e) => void handleEditSubmit(handleEdit)(e)} disabled={updateMutation.isPending}>
            Save
          </Button>
        </DialogActions>
      </Dialog>

      <ConfirmDialog
        open={confirmDialog.isOpen}
        title={confirmDialog.title}
        message={confirmDialog.message}
        confirmLabel={confirmDialog.confirmLabel}
        loading={deleteMutation.isPending}
        onConfirm={confirmDialog.handleConfirm}
        onCancel={confirmDialog.handleCancel}
      />
    </Box>
  )
}
