import { useParams } from 'react-router-dom'
import { CircularProgress, Alert, Stack } from '@mui/material'
import { useDashboard } from '../api/dashboardApi'
import { UnmanagedDashboardView } from './UnmanagedDashboardView'
import { ManagedDashboardView } from './managed/ManagedDashboardView'
import { DASHBOARD_LOAD_FAILED_MESSAGE } from '../../../shared/api/errorSurfaces'
import { isManagedV2 } from '../model/managedDashboardState'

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
    authority,
  } = useDashboard(id || '')

  if (isLoading) {
    return (
      <Stack sx={{ alignItems: 'center', p: 4 }}>
        <CircularProgress />
      </Stack>
    )
  }

  const binding = dashboard?.config.package_binding
  if (dashboard && binding && (!error || isManagedV2(binding))) {
    return <ManagedDashboardView dashboardId={id || ''} dashboard={dashboard} authority={authority} metadataError={error} />
  }

  if (error || !dashboard) {
    return (
      <Alert severity="error" sx={{ m: 2 }}>
        {DASHBOARD_LOAD_FAILED_MESSAGE}
      </Alert>
    )
  }

  // Keyed by the route id: a route-id change on this same mounted host remounts
  // the unmanaged view, so its mount-time restore snapshot, its user-edited
  // values and its derived seed are discarded together and cannot cross a
  // dashboard boundary. The old subtree also tears down its aggregate observer,
  // so a late response belonging to the previous dashboard cannot reach the new
  // one.
  return <UnmanagedDashboardView key={id || ''} />
}
