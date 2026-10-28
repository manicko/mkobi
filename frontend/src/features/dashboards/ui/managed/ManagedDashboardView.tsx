import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Alert, CircularProgress, Stack, Typography, Paper } from '@mui/material'
import { useQueryClient } from '@tanstack/react-query'
import type { DashboardDetail } from '../../../../shared/types/api.types'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import {
  DEFAULT_OPTION_PAGE_LIMIT,
  type ChartResult,
  type DashboardPackageQueryResponse,
  type OptionPage,
  type QueryOptionControl,
} from '../../../../shared/types/managedDashboard.types'
import {
  useManagedDashboardQuery,
  enumerateAllOptionValues,
  type ManagedGenerationRefresh,
  type UseManagedDashboardQueryParams,
} from '../../api/managedDashboardApi'
import { dashboardApi } from '../../api/dashboardApi'
import {
  declaredControls,
  isSupportedControl,
  observedRangeFrom,
  useManagedDashboardControls,
} from '../../model/managedDashboardState'
import {
  MANAGED_SELECT_ALL_FAILED_MESSAGE,
  ManagedDashboardFilters,
} from './ManagedDashboardFilters'
import {
  ManagedDashboardLayout,
  type ManagedDashboardLayoutProps,
} from './ManagedDashboardLayout'
import { ManagedChartCard } from './ManagedChartCard'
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
 * Fallback card for a declared chart the current generation returned no result
 * for (for example an options-only read). A chart that *is* returned renders
 * through {@link ManagedChartCard}, keyed by its joined chart id.
 */
function ChartPlaceholder({ chart }: { chart: PackageChartDefinition }) {
  return (
    <Paper variant="outlined" sx={{ p: 2 }} data-testid={`managed-chart-${chart.id}`}>
      <Typography variant="subtitle1">{chart.title}</Typography>
      <Typography variant="caption" color="text.secondary">
        {chart.id}
      </Typography>
    </Paper>
  )
}

/**
 * The effective period a chart was calculated under, from its returned scope.
 *
 * A chart with a shared profile year states that year; otherwise the inclusive
 * date window is stated; a chart with neither leaves the period unspecified
 * rather than inventing one.
 */
function effectivePeriodFromScope(scope: ChartResult['scope']): string | null {
  if (scope.profile_year !== null) {
    return `Profile year ${scope.profile_year}`
  }
  if (scope.date_start || scope.date_end) {
    return `${scope.date_start ?? '—'} to ${scope.date_end ?? '—'}`
  }
  return null
}

/**
 * The managed body below the stable header seam.
 *
 * Renders the explicit pre-chart states in priority order, then the wired
 * top-control region and the ordered layout. Extracted so the blank-fingerprint
 * guard (C1) can short-circuit to the unsupported state instead of any
 * empty/loading pane.
 */
function ManagedBody({
  query,
  filters,
  charts,
  layout,
  controls,
  optionPages,
  busyControlId,
  selectAllError,
  onSelectAll,
}: {
  query: ReturnType<typeof useManagedDashboardQuery>
  filters: ReturnType<typeof declaredControls>
  charts: PackageChartDefinition[]
  layout: ManagedDashboardLayoutProps['layout'] | null
  controls: ReturnType<typeof useManagedDashboardControls>
  optionPages: Record<string, OptionPage>
  busyControlId: string | null
  selectAllError: string | null
  onSelectAll: (controlId: string) => void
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
      // An empty chart set is only "no data" once the audience gate is open; a
      // closed gate (options-only discovery) is the audience-required state.
      return (
        <Alert severity="info">
          {controls.requestEnabled
            ? MANAGED_EMPTY_DATA_MESSAGE
            : MANAGED_AUDIENCE_REQUIRED_MESSAGE}
        </Alert>
      )
    }

    const observedRange = observedRangeFrom(response)
    const measureCatalog = response.context.measures.catalog
    const measureLabel = response.context.measures.selected_label
    const referenceDate = response.context.reference_date
    const businessTimezone = response.context.business_timezone
    // Join each chart result to its declared definition by the stable chart id
    // (the accepted layout-join rule: ChartResult.chart_id === definition.id).
    const chartResults = new Map(response.charts.map((result) => [result.chart_id, result]))

    return (
      <Stack spacing={3}>
        <ManagedDashboardFilters
          filters={filters}
          topFilterIds={layout?.top_filter_ids ?? []}
          selections={controls.selections}
          onChange={controls.setSelection}
          optionPages={optionPages}
          invalidByControl={controls.invalidByControl}
          measureCatalog={measureCatalog}
          observedRange={observedRange}
          onSelectAll={onSelectAll}
          busyControlId={busyControlId}
          selectAllError={selectAllError}
        />
        {layout && (
          <ManagedDashboardLayout
            layout={layout}
            charts={charts}
            filters={filters}
            selections={controls.selections}
            onChange={controls.setSelection}
            optionPages={optionPages}
            invalidByControl={controls.invalidByControl}
            measureCatalog={measureCatalog}
            observedRange={observedRange}
            renderChart={(chart) => {
              const result: ChartResult | undefined = chartResults.get(chart.id)
              return result ? (
                <ManagedChartCard
                  chart={chart}
                  result={result}
                  measureLabel={measureLabel}
                  audience={result.scope.audience}
                  effectivePeriod={effectivePeriodFromScope(result.scope)}
                  referenceDate={referenceDate}
                  businessTimezone={businessTimezone}
                  coverage={response.coverage}
                />
              ) : (
                <ChartPlaceholder chart={chart} />
              )
            }}
            onSelectAll={onSelectAll}
            busyControlId={busyControlId}
            selectAllError={selectAllError}
          />
        )}
      </Stack>
    )
  }

  // No response yet and not loading: the required audience choice is the
  // gating precondition owned by B05-B.
  return <Alert severity="info">{MANAGED_AUDIENCE_REQUIRED_MESSAGE}</Alert>
}

/**
 * Managed dashboard shell.
 *
 * Owns the managed query hook, the typed control state, the stable
 * header/action seam and every explicit pre-chart state. The host passes the
 * resolved dashboard detail and the activated binding; this component derives
 * the generation identity, supplies the bounded 409 rebind refresher and never
 * mounts the legacy aggregate or static-filter pipeline.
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

  const [busyControlId, setBusyControlId] = useState<string | null>(null)
  const [selectAllError, setSelectAllError] = useState<string | null>(null)

  const filters = useMemo(
    () => declaredControls(binding?.snapshot?.filters ?? null),
    [binding],
  )
  const charts = useMemo(() => binding?.snapshot?.charts ?? [], [binding])
  const layout = binding?.snapshot?.layout ?? null

  const controls = useManagedDashboardControls({
    dashboardId,
    filters,
    fingerprint: generationFingerprint,
    fallbackMeasure: binding?.snapshot?.metrics?.default ?? null,
  })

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

  // One option-page read per supported non-number control, so a control can
  // offer its alternatives before any chart is requested.
  const optionPageRequests = useMemo<QueryOptionControl[]>(
    () =>
      filters
        .filter((filter) => isSupportedControl(filter) && filter.kind !== 'number')
        .map((filter) => ({
          control_id: filter.id,
          offset: 0,
          limit: DEFAULT_OPTION_PAGE_LIMIT,
        })),
    [filters],
  )

  const requestOptions: UseManagedDashboardQueryParams = {
    dashboardId,
    generationFingerprint,
    expectedGeneration,
    context: controls.context,
    request: {
      chart_ids: controls.requestEnabled ? null : [],
      options: optionPageRequests,
    },
    enabled: !blankFingerprint,
    refreshGeneration,
  }

  const query = useManagedDashboardQuery(requestOptions)

  // Revalidate restored selections against the complete option relation once a
  // response arrives; a superseded page never drops a valid saved value.
  const { applyValidity } = controls
  useEffect(() => {
    if (query.data) {
      applyValidity(query.data.options)
    }
  }, [query.data, applyValidity])

  const handleSelectAll = useCallback(
    async (controlId: string) => {
      setBusyControlId(controlId)
      setSelectAllError(null)
      try {
        const result = await enumerateAllOptionValues(
          dashboardId,
          controls.context,
          controlId,
          {
            generationFingerprint,
            expectedGeneration,
            hooks: { refreshGeneration },
          },
        )
        if (result.complete) {
          controls.setSelection(controlId, result.values)
        } else {
          setSelectAllError(MANAGED_SELECT_ALL_FAILED_MESSAGE)
        }
      } catch {
        setSelectAllError(MANAGED_SELECT_ALL_FAILED_MESSAGE)
      } finally {
        setBusyControlId(null)
      }
    },
    [dashboardId, controls, generationFingerprint, expectedGeneration, refreshGeneration],
  )

  // The controls expect a void handler; the async work owns its own error path.
  const handleSelectAllClick = useCallback(
    (controlId: string) => {
      void handleSelectAll(controlId)
    },
    [handleSelectAll],
  )

  const optionPages = useMemo<Record<string, OptionPage>>(() => {
    const pages: Record<string, OptionPage> = {}
    for (const page of query.data?.options ?? []) {
      pages[page.control_id] = page
    }
    return pages
  }, [query.data])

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
        <ManagedBody
          query={query}
          filters={filters}
          charts={charts}
          layout={layout}
          controls={controls}
          optionPages={optionPages}
          busyControlId={busyControlId}
          selectAllError={selectAllError}
          onSelectAll={handleSelectAllClick}
        />
      )}
    </Stack>
  )
}
