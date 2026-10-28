import { useCallback, type ReactNode } from 'react'
import { Alert, CircularProgress, Stack, Typography, Paper } from '@mui/material'
import { useQueryClient } from '@tanstack/react-query'
import type { DashboardDetail } from '../../../../shared/types/api.types'
import type { DashboardPackageQueryResponse } from '../../../../shared/types/managedDashboard.types'
import {
  useManagedDashboardQuery,
  type ManagedGenerationRefresh,
  type UseManagedDashboardQueryParams,
} from '../../api/managedDashboardApi'
import { dashboardApi } from '../../api/dashboardApi'
import {
  MANAGED_ACCESS_DENIED_MESSAGE,
  MANAGED_AUDIENCE_REQUIRED_MESSAGE,
  MANAGED_DATA_INCOMPATIBLE_MESSAGE,
  MANAGED_EMPTY_DATA_MESSAGE,
  MANAGED_GENERATION_CONFLICT_MESSAGE,
  MANAGED_LOADING_MESSAGE,
  MANAGED_QUERY_FAILED_MESSAGE,
  UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE,
  ManagedDashboardQueryLifecycle,
  buildExpectedGeneration,
  isBlankFingerprint,
  type ManagedDashboardQueryResult,
  type ManagedDashboardViewProps,
  type ManagedHeaderSeamContext,
} from './managedDashboardViewState'

/** One stable region for the dashboard title, description and action seam. */
function HeaderRegion({
  dashboard,
  actions,
}: {
  dashboard: DashboardDetail
  actions: ReactNode
}) {
  return (
    <Stack
      direction="row"
      sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 3 }}
    >
      <Stack>
        <Typography variant="h4">{dashboard.name}</Typography>
        {dashboard.description && (
          <Typography variant="body1" color="text.secondary" component="p" sx={{ mt: 1 }}>
            {dashboard.description}
          </Typography>
        )}
      </Stack>
      <Stack direction="row" spacing={1}>
        {actions}
      </Stack>
    </Stack>
  )
}

/**
 * The managed body below the stable header seam.
 *
 * Renders the explicit pre-chart states in priority order. Extracted so the
 * blank-fingerprint guard (C1) can short-circuit to the unsupported state
 * instead of any empty/loading pane.
 */
function ManagedBody({
  query,
}: {
  query: ReturnType<typeof useManagedDashboardQuery>
}) {
  const failure = query.failure

  if (failure?.kind === 'data_incompatible') {
    return <Alert severity="error">{MANAGED_DATA_INCOMPATIBLE_MESSAGE}</Alert>
  }
  if (failure?.kind === 'generation_conflict') {
    return <Alert severity="warning">{MANAGED_GENERATION_CONFLICT_MESSAGE}</Alert>
  }
  if (failure?.kind === 'forbidden') {
    return <Alert severity="error">{MANAGED_ACCESS_DENIED_MESSAGE}</Alert>
  }
  if (failure) {
    return <Alert severity="error">{MANAGED_QUERY_FAILED_MESSAGE}</Alert>
  }

  if (query.isLoading) {
    return (
      <Stack sx={{ alignItems: 'center', p: 4 }}>
        <CircularProgress />
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          {MANAGED_LOADING_MESSAGE}
        </Typography>
      </Stack>
    )
  }

  const response: DashboardPackageQueryResponse | undefined = query.data
  if (response) {
    if (response.charts.length === 0) {
      return <Alert severity="info">{MANAGED_EMPTY_DATA_MESSAGE}</Alert>
    }
    return (
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Typography variant="body2" color="text.secondary">
          {response.charts.length} charts loaded for generation {response.generation.fingerprint}
        </Typography>
      </Paper>
    )
  }

  // No response yet and not loading: the required audience choice is the
  // gating precondition owned by B05-B.
  return <Alert severity="info">{MANAGED_AUDIENCE_REQUIRED_MESSAGE}</Alert>
}

/**
 * Managed dashboard shell.
 *
 * Owns the managed query hook, the stable header/action seam and every explicit
 * pre-chart state. The host passes the resolved dashboard detail and the
 * activated binding; this component derives the generation identity, supplies
 * the bounded 409 rebind refresher and never mounts the legacy aggregate or
 * static-filter pipeline.
 *
 * The blank-fingerprint guard (C1) is evaluated before the body renders: a
 * present binding with an empty fingerprint shows the unsupported-capability
 * state rather than a silent empty pane (the A1 hook stays disabled for a falsy
 * fingerprint, but the hook call itself is unconditional, as hooks must be).
 */
export function ManagedDashboardView({
  dashboardId,
  dashboard,
  headerActions,
}: ManagedDashboardViewProps) {
  const queryClient = useQueryClient()

  const binding = dashboard.config.package_binding ?? null
  const generationFingerprint = binding?.fingerprint ?? ''
  const expectedGeneration = binding
    ? buildExpectedGeneration(binding, dashboard.config.package_data_state)
    : null
  const blankFingerprint = !!binding && isBlankFingerprint(generationFingerprint)

  // C3: refresh the dashboard detail and re-derive the binding/state identity.
  // Returning null means the binding is gone or the refetch failed, which the
  // hook surfaces as an explicit generation-conflict state.
  const refreshGeneration = useCallback(async (): Promise<ManagedGenerationRefresh | null> => {
    try {
      const refreshed = await queryClient.fetchQuery({
        queryKey: ['dashboards', dashboardId],
        queryFn: () => dashboardApi.getDashboard(dashboardId),
      })
      const refreshedBinding = refreshed.config.package_binding ?? null
      const nextFingerprint = refreshedBinding?.fingerprint ?? ''
      if (!refreshedBinding || isBlankFingerprint(nextFingerprint)) {
        return null
      }
      return {
        generationFingerprint: nextFingerprint,
        expectedGeneration: buildExpectedGeneration(
          refreshedBinding,
          refreshed.config.package_data_state,
        ),
      }
    } catch {
      return null
    }
  }, [queryClient, dashboardId])

  const requestOptions: UseManagedDashboardQueryParams = {
    dashboardId,
    generationFingerprint,
    expectedGeneration,
    // B05-B owns the typed control state and therefore the query context. Until
    // it is wired, no audience choice exists, so the query stays disabled and
    // the shell renders the explicit audience-required state.
    context: {},
    enabled: false,
    refreshGeneration,
  }

  const query = useManagedDashboardQuery(requestOptions)

  const dataStatus = dashboard.config.package_data_state?.status ?? null

  const result: ManagedDashboardQueryResult = {
    generation: query.data?.generation ?? null,
    coverage: query.data?.coverage ?? null,
    status: query.data
      ? query.data.charts.length === 0
        ? ManagedDashboardQueryLifecycle.EMPTY
        : ManagedDashboardQueryLifecycle.READY
      : query.isLoading
        ? ManagedDashboardQueryLifecycle.LOADING
        : query.failure
          ? ManagedDashboardQueryLifecycle.ERROR
          : ManagedDashboardQueryLifecycle.IDLE,
    failureKind: query.failure,
  }

  const seamContext: ManagedHeaderSeamContext = { dashboard, query: result, dataStatus }

  const resolveActions = (): ReactNode => {
    if (typeof headerActions === 'function') {
      return headerActions(seamContext)
    }
    return headerActions ?? null
  }

  return (
    <Stack sx={{ p: 3 }} spacing={2}>
      <HeaderRegion dashboard={dashboard} actions={resolveActions()} />

      {blankFingerprint ? (
        <Alert severity="warning">{UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE}</Alert>
      ) : (
        <ManagedBody query={query} />
      )}
    </Stack>
  )
}
