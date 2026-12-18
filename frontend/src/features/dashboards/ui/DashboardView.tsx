import { useParams } from 'react-router-dom'
import { CircularProgress, Alert, Stack } from '@mui/material'
import { useDashboard } from '../api/dashboardApi'
import { ManagedDashboardView } from './managed/ManagedDashboardView'
import { DASHBOARD_LOAD_FAILED_MESSAGE } from '../../../shared/api/errorSurfaces'
import { isManagedV2 } from '../model/managedDashboardState'

/** Shown when a stored dashboard has no trusted template binding to render. */
export const DASHBOARD_UNBOUND_MESSAGE =
  'This dashboard is not configured with a trusted template.'

/**
 * Dashboard host.
 *
 * Loads the dashboard detail exactly once and renders the managed view from the
 * activated package binding. This host issues no data request of its own: the
 * managed child owns every query, filter and export hook.
 *
 * The discriminator is the presence of `config.package_binding`: a present
 * binding routes to {@link ManagedDashboardView} (preserving the V2 metadata
 * recovery arm). A row without a trusted binding is unusable through the
 * product routes and fails closed with an explicit error instead of a legacy
 * generic view.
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

  return (
    <Alert severity="error" sx={{ m: 2 }}>
      {DASHBOARD_UNBOUND_MESSAGE}
    </Alert>
  )
}
