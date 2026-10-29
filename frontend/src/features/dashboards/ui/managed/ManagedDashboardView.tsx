import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Alert, CircularProgress, Stack, Typography, Paper } from '@mui/material'
import { useQueryClient } from '@tanstack/react-query'
import type { DashboardDetail } from '../../../../shared/types/api.types'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import { ErrorCode } from '../../../../shared/types/enums'
import {
  DEFAULT_OPTION_PAGE_LIMIT,
  MAX_SELECTION_VALUES,
  type ChartResult,
  type DashboardPackageQueryResponse,
  type OptionPage,
  type QueryOptionControl,
} from '../../../../shared/types/managedDashboard.types'
import {
  useManagedDashboardQuery,
  enumerateAllOptionValues,
  useManagedOptionPage,
  managedDashboardContextSignature,
  managedGenerationSignature,
  type ManagedQueryContextInput,
  type ManagedGenerationRefresh,
  type UseManagedDashboardQueryParams,
} from '../../api/managedDashboardApi'
import { dashboardApi } from '../../api/dashboardApi'
import {
  declaredControls,
  isSupportedControl,
  observedRangeFrom,
  useManagedDashboardControls,
  type ManagedControlValue,
} from '../../model/managedDashboardState'
import {
  MANAGED_SELECT_ALL_FAILED_MESSAGE,
  ManagedDashboardFilters,
  type ManagedOptionActions,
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

interface ManagedOptionOperation {
  id: number
  kind: 'select_all' | 'load_more'
  controlId: string
  offset: number
  identity: string
  metadataIdentity: string
  context: ManagedQueryContextInput
  controller: AbortController
}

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
  if (scope.iso_year !== null) {
    return scope.date_start || scope.date_end ? `${scope.date_start ?? '—'} to ${scope.date_end ?? '—'}` : null
  }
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
 * Keeps accepted controls mounted while the current chart region changes state.
 * Access and compatibility failures withhold both controls and charts.
 */
function ManagedBody({
  query,
  controlMetadata,
  filters,
  charts,
  layout,
  controls,
  optionPages,
  optionActions,
  onChange,
}: {
  query: Pick<ReturnType<typeof useManagedDashboardQuery>, 'data' | 'failure' | 'isLoading' | 'isFetching'>
  controlMetadata: DashboardPackageQueryResponse | undefined
  filters: ReturnType<typeof declaredControls>
  charts: PackageChartDefinition[]
  layout: ManagedDashboardLayoutProps['layout'] | null
  controls: ReturnType<typeof useManagedDashboardControls>
  optionPages: Record<string, OptionPage>
  optionActions: ManagedOptionActions
  onChange: (controlId: string, value: ManagedControlValue) => void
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
  const response = query.data
  const observedRange = controlMetadata
    ? observedRangeFrom(controlMetadata)
    : { start: null, end: null }
  const measureCatalog = controlMetadata?.context.measures.catalog ?? []
  const showCharts = !failure && !query.isFetching && controls.requestEnabled && !!response?.charts.length
  const chartResults = new Map(
    (showCharts ? response?.charts ?? [] : []).map((result) => [result.chart_id, result]),
  )

  let chartState: ReactNode = null
  if (failure) {
    chartState = <Alert severity="error">{MANAGED_QUERY_FAILED_MESSAGE}</Alert>
  } else if (query.isLoading || query.isFetching) {
    chartState = (
      <Stack sx={{ alignItems: 'center', p: 4 }}>
        <CircularProgress />
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          {MANAGED_LOADING_MESSAGE}
        </Typography>
      </Stack>
    )
  } else if (!showCharts) {
    chartState = (
      <Alert severity="info">
        {controls.requestEnabled && response
          ? MANAGED_EMPTY_DATA_MESSAGE
          : MANAGED_AUDIENCE_REQUIRED_MESSAGE}
      </Alert>
    )
  }

  return (
    <Stack spacing={3}>
      {controlMetadata && (
        <ManagedDashboardFilters
          filters={filters}
          topFilterIds={layout?.top_filter_ids ?? []}
          selections={controls.selections}
          onChange={onChange}
          optionPages={optionPages}
          invalidByControl={controls.invalidByControl}
          measureCatalog={measureCatalog}
          observedRange={observedRange}
          {...optionActions}
        />
      )}
      {chartState}
      {controlMetadata && layout && (
        <ManagedDashboardLayout
          layout={layout}
          charts={charts}
          filters={filters}
          selections={controls.selections}
          onChange={onChange}
          optionPages={optionPages}
          invalidByControl={controls.invalidByControl}
          measureCatalog={measureCatalog}
          observedRange={observedRange}
          renderChart={(chart) => {
            if (!showCharts || !response) return null
            const result: ChartResult | undefined = chartResults.get(chart.id)
            return result ? (
              <ManagedChartCard
                chart={chart}
                result={result}
                measureLabel={response.context.measures.selected_label}
                audience={result.scope.audience}
                effectivePeriod={effectivePeriodFromScope(result.scope)}
                referenceDate={response.context.reference_date}
                businessTimezone={response.context.business_timezone}
                coverage={response.coverage}
              />
            ) : (
              <ChartPlaceholder chart={chart} />
            )
          }}
          {...optionActions}
        />
      )}
    </Stack>
  )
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

  // The query cache excludes publication/reset identity. Never reuse its data
  // after that identity changes, even if the definition fingerprint is stable.
  const metadataIdentity = binding && expectedGeneration ? managedGenerationSignature({
    dashboard_id: dashboardId,
    package_key: binding.package_key,
    schema_version: binding.schema_version,
    version: binding.version,
    data_contract_fingerprint: binding.data_contract_fingerprint,
    ...expectedGeneration,
  }) : ''
  const returnedGeneration = query.data?.generation
  const responseIdentity = returnedGeneration && managedGenerationSignature(returnedGeneration)
  const currentResponse = responseIdentity === metadataIdentity ? query.data : undefined
  const [acceptedControls, setAcceptedControls] = useState<{
    identity: string
    data: DashboardPackageQueryResponse
  } | null>(null)
  /* eslint-disable react-hooks/set-state-in-effect -- retain accepted control metadata across request states */
  useEffect(() => {
    if (currentResponse && !query.failure) {
      setAcceptedControls({ identity: metadataIdentity, data: currentResponse })
    }
  }, [currentResponse, query.failure, metadataIdentity])
  /* eslint-enable react-hooks/set-state-in-effect */
  const controlMetadata = currentResponse && !query.failure
    ? currentResponse
    : acceptedControls?.identity === metadataIdentity ? acceptedControls.data : undefined
  const currentQuery = {
    ...query,
    data: currentResponse,
    failure: query.failure ?? (query.data && !currentResponse ? {
      kind: 'generation_conflict' as const,
      status: 409,
      code: ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT,
      message: MANAGED_GENERATION_CONFLICT_MESSAGE,
    } : null),
  }

  // Revalidate restored selections against the complete option relation once a
  // response arrives; a superseded page never drops a valid saved value.
  const { applyValidity } = controls
  useEffect(() => {
    if (currentResponse && !query.failure) {
      applyValidity(currentResponse.options)
    }
  }, [currentResponse, query.failure, applyValidity])

  const contextSignature = managedDashboardContextSignature(controls.context)
  const optionIdentity = `${metadataIdentity}:${contextSignature}`
  const terminalFailure = currentQuery.failure?.kind === 'forbidden' ||
    currentQuery.failure?.kind === 'data_incompatible' || currentQuery.failure?.kind === 'generation_conflict'
  const operationRef = useRef<ManagedOptionOperation | null>(null)
  const operationCounter = useRef(0)
  const latestOptionIdentity = useRef(optionIdentity)
  // eslint-disable-next-line react-hooks/refs -- async completion must see the latest rendered identity before effect cleanup
  latestOptionIdentity.current = terminalFailure ? '' : optionIdentity
  const [activeOperation, setActiveOperation] = useState<ManagedOptionOperation | null>(null)
  const [candidatePages, setCandidatePages] = useState<{ identity: string; pages: Record<string, OptionPage> }>({ identity: '', pages: {} })
  const [optionFailures, setOptionFailures] = useState<{
    identity: string
    errors: Record<string, { kind: ManagedOptionOperation['kind']; offset: number; message: string }>
  }>({ identity: '', errors: {} })

  const cancelOptionOperation = useCallback(() => {
    operationRef.current?.controller.abort()
    operationRef.current = null
    setActiveOperation(null)
  }, [])
  /* eslint-disable react-hooks/set-state-in-effect -- option work and pages belong to one dashboard/context/generation */
  useEffect(() => {
    cancelOptionOperation()
    setOptionFailures({ identity: optionIdentity, errors: {} })
    return () => {
      operationRef.current?.controller.abort()
      operationRef.current = null
    }
  }, [optionIdentity, terminalFailure, cancelOptionOperation])
  useEffect(() => {
    if (!currentResponse || query.failure) return
    setCandidatePages({
      identity: optionIdentity,
      pages: Object.fromEntries(currentResponse.options.map((page) => [page.control_id, page])),
    })
  }, [currentResponse, query.failure, optionIdentity])
  /* eslint-enable react-hooks/set-state-in-effect */

  const isCurrentOperation = useCallback((operation: ManagedOptionOperation) =>
    operationRef.current === operation && !operation.controller.signal.aborted &&
    latestOptionIdentity.current === operation.identity, [])
  const finishOptionOperation = useCallback((operation: ManagedOptionOperation, message?: string) => {
    if (!isCurrentOperation(operation)) return
    if (message) {
      setOptionFailures((previous) => ({ identity: operation.identity, errors: {
        ...(previous.identity === operation.identity ? previous.errors : {}),
        [operation.controlId]: { kind: operation.kind, offset: operation.offset, message },
      } }))
    }
    operationRef.current = null
    setActiveOperation(null)
  }, [isCurrentOperation])

  const pagesForContext = candidatePages.identity === optionIdentity ? candidatePages.pages :
    Object.fromEntries((controlMetadata?.options ?? []).map((page) => [page.control_id, page]))
  const optionPages: Record<string, OptionPage> = {}
  const hasMoreOptions: Record<string, boolean> = {}
  for (const page of Object.values(pagesForContext)) {
    const values = new Map(page.values.map((value) => [value.value, value]))
    const selection = controls.selections[page.control_id]
    const selected = Array.isArray(selection) ? selection : typeof selection === 'string' || typeof selection === 'number' ? [String(selection)] : []
    for (const valid of page.validity?.valid ?? []) {
      if (selected.includes(valid) && !values.has(valid)) values.set(valid, { value: valid, label: valid })
    }
    optionPages[page.control_id] = { ...page, values: [...values.values()] }
    hasMoreOptions[page.control_id] = page.offset + page.limit < page.total_count
  }

  const pageOperation = activeOperation?.kind === 'load_more' && activeOperation.identity === optionIdentity ? activeOperation : null
  const optionPageQuery = useManagedOptionPage({
    dashboardId, generationFingerprint, expectedGeneration,
    context: pageOperation?.context ?? controls.context,
    controlIds: pageOperation ? [pageOperation.controlId] : [],
    offset: pageOperation?.offset ?? 0, limit: DEFAULT_OPTION_PAGE_LIMIT,
    enabled: !!pageOperation && !terminalFailure,
    signal: pageOperation?.controller.signal, operationId: pageOperation?.id,
    refreshGeneration,
  })
  /* eslint-disable react-hooks/set-state-in-effect -- commit a completed options-only page without requerying charts */
  useEffect(() => {
    if (!pageOperation || !isCurrentOperation(pageOperation) || optionPageQuery.isFetching) return
    if (optionPageQuery.error) {
      finishOptionOperation(pageOperation, 'Could not load more options. Try again.')
      return
    }
    if (!optionPageQuery.data) return
    const response = optionPageQuery.data
    const page = response.options.find((candidate) => candidate.control_id === pageOperation.controlId)
    if (managedGenerationSignature(response.generation) !== pageOperation.metadataIdentity ||
      !page || page.offset !== pageOperation.offset || page.limit <= 0) {
      finishOptionOperation(pageOperation, 'Options changed while loading. Try again.')
      return
    }
    setCandidatePages((previous) => {
      const pages = previous.identity === pageOperation.identity ? previous.pages : {}
      const prior = pages[page.control_id]
      const values = new Map((prior?.values ?? []).map((value) => [value.value, value]))
      for (const value of page.values) values.set(value.value, value)
      return { identity: pageOperation.identity, pages: { ...pages, [page.control_id]: { ...page, values: [...values.values()] } } }
    })
    finishOptionOperation(pageOperation)
  }, [pageOperation, optionPageQuery.data, optionPageQuery.error, optionPageQuery.isFetching, isCurrentOperation, finishOptionOperation])
  /* eslint-enable react-hooks/set-state-in-effect */

  const startOptionOperation = (controlId: string, kind: ManagedOptionOperation['kind'], offset = 0) => {
    if (operationRef.current || !currentResponse || query.isFetching || currentQuery.failure) return
    const operation: ManagedOptionOperation = {
      id: ++operationCounter.current, controlId, kind, offset,
      identity: optionIdentity, metadataIdentity,
      context: {
        ...controls.context,
        advertisers: [...(controls.context.advertisers ?? [])],
        display_brands: [...(controls.context.display_brands ?? [])],
        date_interval: controls.context.date_interval ? { ...controls.context.date_interval } : null,
      },
      controller: new AbortController(),
    }
    operationRef.current = operation
    setActiveOperation(operation)
    setOptionFailures((previous) => {
      const errors = { ...(previous.identity === optionIdentity ? previous.errors : {}) }
      delete errors[controlId]
      return { identity: optionIdentity, errors }
    })
    if (kind === 'load_more') return
    const selection = controls.selections[controlId]
    const selected = Array.isArray(selection) ? [...selection] : []
    void (async () => {
      try {
        const result = await enumerateAllOptionValues(dashboardId, operation.context, controlId, {
          generationFingerprint, expectedGeneration, signal: operation.controller.signal,
          hooks: { refreshGeneration },
        })
        if (!isCurrentOperation(operation)) return
        const union = [...new Set([
          ...result.values,
          ...result.validSelectedValues.filter((value) => selected.includes(value)),
        ])].sort()
        if (!result.complete || !result.generation || managedGenerationSignature(result.generation) !== operation.metadataIdentity) {
          finishOptionOperation(operation, MANAGED_SELECT_ALL_FAILED_MESSAGE)
        } else if (union.length > MAX_SELECTION_VALUES) {
          finishOptionOperation(operation, `Selection exceeds ${MAX_SELECTION_VALUES} values. Choose fewer values.`)
        } else {
          finishOptionOperation(operation)
          controls.setSelection(controlId, union)
        }
      } catch {
        finishOptionOperation(operation, MANAGED_SELECT_ALL_FAILED_MESSAGE)
      }
    })()
  }
  const handleSelectionChange = (controlId: string, value: ManagedControlValue) => {
    cancelOptionOperation()
    controls.setSelection(controlId, value)
  }
  const errors = optionFailures.identity === optionIdentity ? optionFailures.errors : {}
  const optionActions: ManagedOptionActions = {
    onSelectAll: (controlId) => startOptionOperation(controlId, 'select_all'),
    onLoadMore: (controlId) => {
      const page = pagesForContext[controlId]
      if (page) startOptionOperation(controlId, 'load_more', page.offset + page.limit)
    },
    onRetryOptions: (controlId) => {
      const error = errors[controlId]
      if (error) startOptionOperation(controlId, error.kind, error.offset)
    },
    hasMoreOptions,
    optionErrors: Object.fromEntries(Object.entries(errors).map(([id, error]) => [id, error.message])),
    busyControlId: activeOperation?.identity === optionIdentity ? activeOperation.controlId : null,
    optionActionsDisabled: !currentResponse || query.isFetching || !!currentQuery.failure,
  }

  const dataStatus = dashboard.config.package_data_state?.status ?? null

  const result: ManagedDashboardQueryResult = {
    generation: currentResponse?.generation ?? null,
    coverage: currentResponse?.coverage ?? null,
    status: currentQuery.failure
      ? ManagedDashboardQueryLifecycle.ERROR
      : query.isLoading || query.isFetching
        ? ManagedDashboardQueryLifecycle.LOADING
        : currentResponse
          ? currentResponse.charts.length === 0
            ? ManagedDashboardQueryLifecycle.EMPTY
            : ManagedDashboardQueryLifecycle.READY
          : ManagedDashboardQueryLifecycle.IDLE,
    failureKind: currentQuery.failure,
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
          query={currentQuery}
          controlMetadata={controlMetadata}
          filters={filters}
          charts={charts}
          layout={layout}
          controls={controls}
          optionPages={optionPages}
          optionActions={optionActions}
          onChange={handleSelectionChange}
        />
      )}
    </Stack>
  )
}
