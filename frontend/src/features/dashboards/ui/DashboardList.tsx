import { Link as RouterLink, useNavigate } from 'react-router-dom'
import { DataGrid, GridToolbar } from '@mui/x-data-grid'
import type { GridColDef, GridRenderCellParams } from '@mui/x-data-grid'
import { Alert, Button, CircularProgress, Link, Stack, Typography } from '@mui/material'
import { useMyDashboards } from '../api/dashboardApi'
import { useAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import { useRetainedQueryState } from '../../../shared/hooks/useRetainedQueryState'
import { shortUuid } from '../../../shared/utils/shortUuid'
import { formatDateForGrid } from '../../../shared/utils/formatDate'
import type { DashboardSummary } from '../../../shared/types/api.types'

/** Shown when a dashboard list could not be loaded at all. */
const DASHBOARDS_LOAD_FAILED_MESSAGE = 'Failed to load dashboards. Please try again.'

export function DashboardList() {
  const navigate = useNavigate()
  // The list is cached per authenticated session (actor and revision), so a
  // result can never be served across a session boundary; retention still binds
  // the mount to the revision so a transition inside one mount hides it too.
  const { revision } = useAuthenticatedSessionAuthority()
  const { data, isLoading, error, dataUpdatedAt, refetch } = useMyDashboards()
  const { data: dashboards, isInitialError, isStale, staleMessage } = useRetainedQueryState(
    { data, error, dataUpdatedAt },
    { boundary: revision },
  )

  if (isLoading) {
    return (
      <Stack sx={{ alignItems: 'center', p: 4 }}>
        <CircularProgress />
      </Stack>
    )
  }

  if (isInitialError) {
    return (
      <Alert
        severity="error"
        sx={{ m: 2 }}
        action={
          <Button color="inherit" size="small" onClick={() => { void refetch() }}>
            Retry
          </Button>
        }
      >
        {DASHBOARDS_LOAD_FAILED_MESSAGE}
      </Alert>
    )
  }

  const columns: GridColDef<DashboardSummary>[] = [
    {
      field: 'id',
      headerName: 'ID',
      width: 120,
      sortable: true,
      renderCell: (params: GridRenderCellParams<DashboardSummary>) =>
        shortUuid(params.row.id),
    },
    {
      field: 'name',
      headerName: 'Name',
      flex: 1,
      minWidth: 200,
      sortable: true,
      // A real link, not a clickable cell: the grid's roving tab index hands the
      // focusable result its own `tabIndex`, so Tab follows the grid convention
      // and Enter follows the browser's link activation. Stopping the click here
      // keeps pointer activation to one navigation instead of also firing
      // `onRowClick`.
      renderCell: (params: GridRenderCellParams<DashboardSummary>) => (
        <Link
          component={RouterLink}
          to={`/dashboard/${params.row.id}`}
          tabIndex={params.tabIndex}
          underline="hover"
          onClick={(event) => event.stopPropagation()}
        >
          {params.row.name}
        </Link>
      ),
    },
    {
      field: 'created_at',
      headerName: 'Created',
      width: 180,
      sortable: true,
      renderCell: (params: GridRenderCellParams<DashboardSummary>) =>
        formatDateForGrid(params.row.created_at),
    },
  ]

  if (!dashboards || dashboards.length === 0) {
    return (
      <Stack sx={{ p: 3 }}>
        <Typography variant="h4" gutterBottom>
          My Dashboards
        </Typography>
        {isStale && (
          <Alert severity="warning" sx={{ mb: 2 }}>
            {staleMessage}
          </Alert>
        )}
        <DataGrid
          rows={[]}
          columns={columns}
          pageSizeOptions={[10, 25, 50]}
          initialState={{
            pagination: { paginationModel: { pageSize: 25 } },
          }}
          slots={{ toolbar: GridToolbar }}
          slotProps={{
            toolbar: { showQuickFilter: true },
          }}
          sx={{ mt: 2 }}
        />
        <Alert severity="info" sx={{ mt: 2 }}>
          No dashboards available. Contact an administrator to get access.
        </Alert>
      </Stack>
    )
  }

  return (
    <Stack sx={{ p: 3 }}>
      <Typography variant="h4" gutterBottom>
        My Dashboards
      </Typography>
      {isStale && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {staleMessage}
        </Alert>
      )}
      <DataGrid
        rows={dashboards}
        columns={columns}
        pageSizeOptions={[10, 25, 50]}
        initialState={{
          pagination: { paginationModel: { pageSize: 25 } },
        }}
        onRowClick={(params: { row: DashboardSummary }) =>
          void navigate(`/dashboard/${params.row.id}`)
        }
        slots={{ toolbar: GridToolbar }}
        slotProps={{
          toolbar: { showQuickFilter: true },
        }}
        sx={{ mt: 2, cursor: 'pointer' }}
      />
    </Stack>
  )
}
