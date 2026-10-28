import { useParams } from 'react-router-dom'
import { CircularProgress, Alert, Stack } from '@mui/material'
import { useDashboard } from '../api/dashboardApi'
import { UnmanagedDashboardView } from './UnmanagedDashboardView'
import { ManagedDashboardView } from './managed/ManagedDashboardView'
import { DASHBOARD_LOAD_FAILED_MESSAGE } from '../../../shared/api/errorSurfaces'

/**
 * Dashboard host.
 *
 * Loads the dashboard detail exactly once and selects a child view from the
 * activated package binding. This host issues no managed or legacy data
 * request of its own: the discriminated child owns every data hook, so the
 * managed and unmanaged hook orders never mix.
 *
 * The discriminator is the presence of `config.package_binding`: an absent
 * (or null) binding routes to the preserved legacy {@link UnmanagedDashboardView};
 * a present binding routes to {@link ManagedDashboardView}. The legacy
 * aggregate/static-filter pipeline is therefore never mounted for a managed
 * dashboard.
 */
export function DashboardView() {
  const { id } = useParams()

  const {
    data: dashboard,
    isLoading,
    error,
  } = useDashboard(id || '')

  if (isLoading) {
    return (
      <Stack sx={{ alignItems: 'center', p: 4 }}>
        <CircularProgress />
      </Stack>
    )
  }

  if (error || !dashboard) {
    return (
      <Alert severity="error" sx={{ m: 2 }}>
        {DASHBOARD_LOAD_FAILED_MESSAGE}
      </Alert>
    )
  }

  if (dashboard.config.package_binding) {
    return <ManagedDashboardView dashboardId={id || ''} dashboard={dashboard} />
  }

  return <UnmanagedDashboardView />
}
