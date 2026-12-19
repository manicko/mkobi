import { useCallback, useEffect, useId, useMemo, useReducer, useRef, useState, type ReactNode } from 'react'
import { Alert, Box, Button, CircularProgress, FormControl, InputLabel, MenuItem, Paper, Select, Stack, Typography } from '@mui/material'
import { useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query'
import type { DashboardDetail } from '../../../../shared/types/api.types'
import type { PackageChartDefinition } from '../../../../shared/types/api.types'
import { ErrorCode, OptionContextSlot, PackageControlKind } from '../../../../shared/types/enums'
import { AuthSessionSupersededError, subscribeToken } from '../../../../shared/auth/tokenStore'
import {
  DEFAULT_OPTION_PAGE_LIMIT,
  MAX_SELECTION_VALUES,
  MAX_VALUE_LENGTH,
  type ChartResult,
  type DashboardPackageQueryResponse,
  type OptionControl,
  type OptionPage,
  type QueryOptionControl,
} from '../../../../shared/types/managedDashboard.types'
import {
  useManagedDashboardQuery,
  enumerateAllOptionValues,
  useManagedOptionPage,
  managedDashboardContextSignature,
  managedGenerationSignature,
  buildManagedV2ChartRequest,
  buildManagedV2OptionsRequest,
  classifyManagedQueryError,
  managedV2DashboardQueryKey,
  managedV2OptionPageQueryKey,
  MANAGED_V2_QUERY_POLICY,
  ManagedV2ResponseMismatchError,
  admitManagedGeneration,
  acceptClearResult,
  reconcileCurrentData,
  refreshAfterBatch,
  requestManagedV2Query,
  type ManagedQueryContextInput,
  type ManagedGenerationRefresh,
  type ManagedQueryFailure,
  type ManagedV2QueryRequest,
} from '../../api/managedDashboardApi'
import {
  dashboardApi, dashboardDetailCacheWrite, dashboardDetailQueryKey, ownsDashboardAuthority,
  readDashboardDetail, reserveDashboardDetailRecovery,
  type DashboardDetailAuthority,
} from '../../api/dashboardApi'
import {
  declaredControls,
  isSupportedControl,
  isManagedV2,
  audienceSelectionValidity,
  invalidSelectionValues,
  invalidValuesByControl,
  normalizeManagedContext,
  normalizeManagedV2Context,
  normalizeManagedV2Ids,
  ManagedRequestSlot,
  observedRangeFrom,
  resolveRequestSlot,
  useManagedDashboardControls,
  useManagedV2DashboardControls,
  type ManagedControlSelections,
  type ManagedControlValue,
  type ManagedDashboardControls,
  type ManagedV2ControlEvidence,
  type ManagedV2QueryContext,
} from '../../model/managedDashboardState'
import {
  MANAGED_SELECT_ALL_FAILED_MESSAGE,
  ManagedDashboardFilters,
  type ManagedApplyAction,
  type ManagedOptionActions,
} from './ManagedDashboardFilters'
import {
  ManagedDashboardLayout,
  type ManagedDashboardLayoutProps,
} from './ManagedDashboardLayout'
import { ManagedChartCard } from './ManagedChartCard'
import { ManagedDashboardPdfAction } from './ManagedDashboardPdfAction'
import { useManagedDashboardPdfAction } from './useManagedDashboardPdfAction'
import { usePostPaintYearReveal } from './usePostPaintYearReveal'
import {
  availableStructureYears,
  resolveActiveStructureYear,
  structureResponseForYear,
} from '../../model/managedDashboardStructureYear'
import { resolveFigureCaptions, resolveV2DashboardPresentation, v2SelectionSummary, acceptedSelectionLabels, captureSelectedLabels } from './managedDashboardLayoutState'
import { pairFramesFor, pairMemberRailText } from './managedDashboardPairFrames'
import { drawsDurationRail } from '../charts/managedChartV2Figure'
import type { PairFrame } from '../charts/managedChartPairFrame'
import { MANAGED_SCREEN_FIGURE_TYPE } from '../charts/managedChartFigureType'
import { ManagedDashboardActions } from './ManagedDashboardActions'
import { useManagedBatchLane } from './useManagedBatchLane'
import type { ManagedExportCaptureInput } from '../../model/managedDashboardExport'
import {
  CHART_PALETTE_IDS, CHART_PALETTES, readManagedChartPalette, saveManagedChartPalette,
} from '../charts/managedChartPalette'
import type { ManagedV2FigureInput } from '../charts/managedChartPalette'
import theissV2Presentation from './theissV2Presentation.json'
import {
  MANAGED_ACCESS_DENIED_MESSAGE,
  MANAGED_APPLY_FAILED_MESSAGE,
  MANAGED_AUDIENCE_REQUIRED_MESSAGE,
  MANAGED_DATA_INCOMPATIBLE_MESSAGE,
  MANAGED_EMPTY_DATA_MESSAGE,
  MANAGED_GENERATION_CONFLICT_MESSAGE,
  MANAGED_INVALID_AUDIENCE_MESSAGE,
  MANAGED_LOADING_MESSAGE,
  MANAGED_NO_PUBLISHED_DATA_MESSAGE,
  MANAGED_OPTIONS_FAILED_MESSAGE,
  MANAGED_QUERY_FAILED_MESSAGE,
  MANAGED_SESSION_RECOVERY_MESSAGE,
  MANAGED_VALIDITY_PENDING_MESSAGE,
  UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE,
  ManagedDashboardQueryLifecycle,
  buildExpectedGeneration,
  buildManagedGeneration,
  isBlankFingerprint,
  managedApplyOutcomeNotice,
  managedChartsUpdatingMessage,
  type ManagedDashboardQueryResult,
  type ManagedDashboardViewProps,
  type ManagedDataWriteFence,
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
  showTitle = true,
}: {
  dashboard: DashboardDetail
  actions: ReactNode
  showTitle?: boolean
}) {
  return (
    <Stack
      direction="row"
      sx={{
        display: !showTitle && !actions ? 'none' : undefined,
        justifyContent: showTitle ? 'space-between' : 'flex-end', alignItems: 'center', mb: showTitle ? 3 : 0,
      }}
    >
      {showTitle && <Stack>
        <Typography variant="h4">{dashboard.name}</Typography>
        {dashboard.description && (
          <Typography variant="body1" color="text.secondary" component="p" sx={{ mt: 1 }}>
            {dashboard.description}
          </Typography>
        )}
      </Stack>}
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
 * Whether two accepted scope requests describe one applied selection.
 *
 * `profile_year` is deliberately excluded: the market scope never carries it and
 * the structure scope does, so the shared selection is everything else. Used to
 * gate export on a coherent pair rather than a half-updated retained one.
 */
function sameChartSelection(market: ManagedV2QueryRequest, structure: ManagedV2QueryRequest): boolean {
  const shared = (request: ManagedV2QueryRequest) => JSON.stringify({
    measure: request.measure,
    audience: request.audience,
    date_interval: request.date_interval
      ? { start: request.date_interval.start, end: request.date_interval.end } : null,
    dimension_mode: request.entity_scope.dimension_mode,
    category_ids: [...request.entity_scope.category_ids].sort(),
    entity_ids: [...request.entity_scope.entity_ids].sort(),
  })
  return shared(market) === shared(structure)
}

/**
 * The managed body below the stable header seam.
 *
 * Keeps accepted controls mounted while the current chart region changes state.
 * Access and compatibility failures withhold both controls and charts.
 */
interface ManagedDraftOptionGate {
  readonly pending: boolean
  readonly invalidAudience: boolean
  readonly invalidValues: boolean
}

function ManagedBody({
  query,
  controlMetadata,
  metadataLoading,
  filters,
  charts,
  layout,
  controls,
  invalidByControl,
  optionPages,
  optionActions,
  optionGate,
  audienceRejected,
  apply,
  onChange,
}: {
  query: Pick<ReturnType<typeof useManagedDashboardQuery>, 'data' | 'failure' | 'isLoading' | 'isFetching'>
  controlMetadata: DashboardPackageQueryResponse | undefined
  metadataLoading: boolean
  filters: ReturnType<typeof declaredControls>
  charts: PackageChartDefinition[]
  layout: ManagedDashboardLayoutProps['layout'] | null
  controls: ManagedDashboardControls
  invalidByControl: Record<string, string[]>
  optionPages: Record<string, OptionPage>
  optionActions: ManagedOptionActions
  optionGate: ManagedDraftOptionGate
  audienceRejected: boolean
  apply: ManagedApplyAction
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
  const loading = query.isLoading || query.isFetching
  const showCharts = !failure && !loading && !!response?.charts.length
  const chartResults = new Map(
    (showCharts ? response?.charts ?? [] : []).map((result) => [result.chart_id, result]),
  )
  const audienceControl = filters.find(
    (filter) => resolveRequestSlot(filter) === ManagedRequestSlot.AUDIENCE,
  )
  const draftAudience = audienceControl ? controls.draft[audienceControl.id] : null
  const audienceSelected = !audienceControl ||
    (typeof draftAudience === 'string' && draftAudience.length > 0)

  let chartState: ReactNode = null
  if (failure) {
    chartState = <Alert severity="error">{MANAGED_QUERY_FAILED_MESSAGE}</Alert>
  } else if (loading || (metadataLoading && !controlMetadata)) {
    chartState = (
      <Stack sx={{ alignItems: 'center', p: 4 }}>
        <CircularProgress />
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          {MANAGED_LOADING_MESSAGE}
        </Typography>
      </Stack>
    )
  } else if (audienceRejected) {
    chartState = <Alert severity="warning">{MANAGED_INVALID_AUDIENCE_MESSAGE}</Alert>
  } else if (!audienceSelected) {
    chartState = <Alert severity="info">{MANAGED_AUDIENCE_REQUIRED_MESSAGE}</Alert>
  } else if (controls.restorePending || optionGate.pending) {
    chartState = <Alert severity="info">{MANAGED_VALIDITY_PENDING_MESSAGE}</Alert>
  } else if (!showCharts && response) {
    chartState = <Alert severity="info">{MANAGED_EMPTY_DATA_MESSAGE}</Alert>
  }

  return (
    <Stack spacing={3}>
      {controlMetadata && (
        <ManagedDashboardFilters
          filters={filters}
          topFilterIds={layout?.top_filter_ids ?? []}
          selections={controls.draft}
          onChange={onChange}
          optionPages={optionPages}
          invalidByControl={invalidByControl}
          measureCatalog={measureCatalog}
          observedRange={observedRange}
          apply={apply}
          {...optionActions}
        />
      )}
      {chartState}
      {controlMetadata && layout && (
        <ManagedDashboardLayout
          layout={layout}
          charts={charts}
          filters={filters}
          selections={controls.draft}
          onChange={onChange}
          optionPages={optionPages}
          invalidByControl={invalidByControl}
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
function ManagedV1DashboardView({
  dashboardId,
  dashboard,
  headerActions,
  authority,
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
  const fallbackMeasure = binding?.snapshot?.metrics?.default ?? null
  const resetEpoch = dashboard.config.package_data_state?.reset_epoch ?? 0

  const controls = useManagedDashboardControls({
    dashboardId,
    filters,
    fingerprint: generationFingerprint,
    resetEpoch,
  })
  const {
    draft,
    applied,
    restorePending,
    apply: applyControls,
    settleRestore,
    discard,
    applyValidity,
  } = controls
  const draftRef = useRef(draft)
  // eslint-disable-next-line react-hooks/refs -- async completion must see the latest rendered draft
  draftRef.current = draft

  const draftContext = useMemo(
    () => normalizeManagedContext(filters, draft, fallbackMeasure),
    [filters, draft, fallbackMeasure],
  )
  const appliedContext = useMemo(
    () => normalizeManagedContext(filters, applied, fallbackMeasure),
    [filters, applied, fallbackMeasure],
  )
  const draftContextRef = useRef(draftContext)
  // eslint-disable-next-line react-hooks/refs -- evidence acceptance must see the latest rendered context
  draftContextRef.current = draftContext

  // C3: refresh the dashboard detail and re-derive the binding/state identity.
  // Returning null means the binding is gone or the refetch failed, which the
  // host surfaces as an explicit generation-conflict state.
  const refreshGeneration = useCallback(async (): Promise<ManagedGenerationRefresh | null> => {
    if (!authority || !ownsDashboardAuthority(queryClient, authority)) return null
    try {
      const refreshed = await queryClient.fetchQuery({
        queryKey: dashboardDetailQueryKey(dashboardId, authority),
        structuralSharing: dashboardDetailCacheWrite(queryClient, dashboardId, authority),
        staleTime: 0,
        queryFn: ({ signal }) => readDashboardDetail(queryClient, dashboardId, authority, signal),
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
  }, [queryClient, dashboardId, authority])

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
  const metadataIdentityRef = useRef(metadataIdentity)
  // eslint-disable-next-line react-hooks/refs -- evidence acceptance must see the latest generation identity
  metadataIdentityRef.current = metadataIdentity

  const optionScope = useMemo<ManagedOptionEvidenceScope>(() => ({
    dashboardId,
    actorId: authority?.actorId ?? '',
    sessionRevision: authority?.sessionRevision ?? 0,
    generationId: metadataIdentity,
    authorityTag: 'managed-v1-option-context',
  }), [dashboardId, authority?.actorId, authority?.sessionRevision, metadataIdentity])

  const audienceControl = useMemo(
    () => filters.find((control) => resolveRequestSlot(control) === ManagedRequestSlot.AUDIENCE) ?? null,
    [filters],
  )
  const optionControlIds = useMemo(
    () => filters
      .filter((filter) => isSupportedControl(filter) && filter.kind !== PackageControlKind.NUMBER)
      .map((filter) => filter.id),
    [filters],
  )

  const [optionDeclarations, setOptionDeclarations] = useState<{
    identity: string
    byControl: Readonly<Record<string, ManagedOptionDeclaration>>
  } | null>(null)
  const currentDeclarations = optionDeclarations?.identity === metadataIdentity
    ? optionDeclarations.byControl
    : null
  const [optionEvidence, setOptionEvidence] = useState<Record<string, ManagedOptionEvidence>>({})
  const currentEvidence = useMemo(() => {
    const visible: Record<string, ManagedOptionEvidence> = {}
    for (const [controlId, record] of Object.entries(optionEvidence)) {
      if (record.generationId === metadataIdentity) visible[controlId] = record
    }
    return visible
  }, [metadataIdentity, optionEvidence])
  const [acceptedEvidenceMetadata, setAcceptedEvidenceMetadata] = useState<{
    identity: string
    requestId: string
    data: DashboardPackageQueryResponse
  } | null>(null)
  const evidenceMetadata = acceptedEvidenceMetadata?.identity === metadataIdentity
    ? acceptedEvidenceMetadata.data
    : undefined
  const [hostProblem, setHostProblem] = useState<{
    identity: string
    failure: ManagedQueryFailure
  } | null>(null)
  const currentHostProblem = hostProblem?.identity === metadataIdentity ? hostProblem.failure : null
  const [applyNotice, setApplyNotice] = useState<string | null>(null)
  const [audienceRejected, setAudienceRejected] = useState(false)

  const optionAuthorities = useMemo(() => {
    const byControl = new Map<string, ManagedOptionAuthority>()
    for (const controlId of optionControlIds) {
      byControl.set(controlId, optionAuthority(
        optionScope,
        controlProjectionFor(draftContext, currentDeclarations, controlId),
        draft,
        controlId,
        controlId === audienceControl?.id,
      ))
    }
    return byControl
  }, [audienceControl, draft, draftContext, currentDeclarations, optionControlIds, optionScope])

  const staleOptionControls = useMemo(
    () => optionControlIds.filter(
      (controlId) => currentEvidence[controlId]?.authority !== optionAuthorities.get(controlId)?.authority,
    ),
    [currentEvidence, optionAuthorities, optionControlIds],
  )
  const contextStaleOptionControls = useMemo(
    () => optionControlIds.filter(
      (controlId) => currentEvidence[controlId]?.contextAuthority !==
        optionAuthorities.get(controlId)?.contextAuthority,
    ),
    [currentEvidence, optionAuthorities, optionControlIds],
  )

  const draftContextSignature = managedDashboardContextSignature(draftContext)
  const optionIdentity = `${metadataIdentity}:${draftContextSignature}`
  const evidenceRequestId = JSON.stringify([metadataIdentity, draftContextSignature, staleOptionControls])
  const evidenceRequestIdRef = useRef(evidenceRequestId)
  // eslint-disable-next-line react-hooks/refs -- async answer admission compares the latest request id
  evidenceRequestIdRef.current = evidenceRequestId
  const evidenceConflict = currentHostProblem?.kind === 'generation_conflict'

  const optionEvidenceQuery = useManagedOptionPage({
    dashboardId,
    generationFingerprint,
    expectedGeneration,
    context: draftContext,
    controlIds: staleOptionControls,
    offset: 0,
    limit: DEFAULT_OPTION_PAGE_LIMIT,
    enabled: !blankFingerprint && staleOptionControls.length > 0 && !evidenceConflict,
    refreshGeneration,
  })
  const evidenceQueryFailure = optionEvidenceQuery.failure
  const metadataLoading = optionEvidenceQuery.isLoading || optionEvidenceQuery.isFetching

  const acceptOptionEvidence = useCallback((
    identity: string,
    requested: readonly string[],
    context: ManagedQueryContextInput,
    selections: ManagedControlSelections,
    pages: readonly OptionPage[],
    declarations: Readonly<Record<string, ManagedOptionDeclaration>>,
  ) => {
    setOptionDeclarations((previous) => {
      if (previous?.identity === identity) {
        const previousIds = Object.keys(previous.byControl)
        const declarationIds = Object.keys(declarations)
        if (previousIds.length === declarationIds.length && declarationIds.every((controlId) => {
          const known = previous.byControl[controlId]
          const next = declarations[controlId]
          if (known === next) return true
          return Array.isArray(known) && Array.isArray(next) &&
            known.length === next.length &&
            known.every((slot, index) => slot === next[index])
        })) {
          return previous
        }
      }
      return { identity, byControl: declarations }
    })
    const requestedIds = new Set(requested)
    setOptionEvidence((previous) => {
      const next: Record<string, ManagedOptionEvidence> = { ...previous }
      let changed = false
      for (const page of pages) {
        if (!requestedIds.has(page.control_id)) continue
        const declaration = declarations[page.control_id] ?? null
        const projection = controlContextProjection(context, declaration)
        const authority = optionAuthority(
          optionScope,
          projection,
          selections,
          page.control_id,
          page.control_id === audienceControl?.id,
        )
        const existing = next[page.control_id]
        if (existing !== undefined && existing.authority === authority.authority && existing.page === page) {
          continue
        }
        next[page.control_id] = {
          controlId: page.control_id,
          projection,
          contextAuthority: authority.contextAuthority,
          authority: authority.authority,
          generationId: identity,
          window: { offset: 0, limit: DEFAULT_OPTION_PAGE_LIMIT, search: '' },
          page,
        }
        changed = true
      }
      return changed ? next : previous
    })
  }, [audienceControl, optionScope])

  // One scoped options-only answer establishes the records for the draft it
  // was requested for. A stale request id, a superseded generation or a reset
  // never writes evidence or replaces a displayed page.
  useEffect(() => {
    const data = optionEvidenceQuery.data
    if (!data || staleOptionControls.length === 0) return
    if (evidenceRequestIdRef.current !== evidenceRequestId) return
    const identity = metadataIdentityRef.current
    if (!identity) return
    if (managedGenerationSignature(data.generation) !== identity) {
      setHostProblem({
        identity,
        failure: {
          kind: 'generation_conflict',
          status: 409,
          code: ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT,
          message: MANAGED_GENERATION_CONFLICT_MESSAGE,
        },
      })
      return
    }
    setHostProblem((previous) => previous?.identity === identity ? null : previous)
    acceptOptionEvidence(
      identity,
      staleOptionControls,
      draftContextRef.current,
      draftRef.current,
      data.options,
      optionDeclarationsFrom(data.context.controls),
    )
    setAcceptedEvidenceMetadata((previous) => (
      previous?.identity === identity &&
      previous.requestId === evidenceRequestId &&
      previous.data === data
        ? previous
        : { identity, requestId: evidenceRequestId, data }
    ))
  }, [acceptOptionEvidence, evidenceRequestId, optionEvidenceQuery.data, staleOptionControls])

  const freshOptionEvidence = useMemo(
    () => optionControlIds
      .map((controlId) => currentEvidence[controlId])
      .filter((record): record is ManagedOptionEvidence => record !== undefined)
      .filter((record) => record.authority === optionAuthorities.get(record.controlId)?.authority),
    [currentEvidence, optionAuthorities, optionControlIds],
  )

  useEffect(() => {
    if (freshOptionEvidence.length === 0) return
    applyValidity(
      freshOptionEvidence.map((record) => record.page),
      (current) => freshOptionEvidence.every((record) => optionAuthority(
        optionScope,
        record.projection,
        current,
        record.controlId,
        record.controlId === audienceControl?.id,
      ).authority === record.authority),
      freshOptionEvidence.map(({ controlId, authority: recordAuthority, generationId: recordGeneration }) => ({
        controlId, authority: recordAuthority, generationId: recordGeneration,
      })),
    )
  }, [applyValidity, audienceControl, freshOptionEvidence, optionScope])

  const optionGate = useMemo(() => {
    const freshPages = freshOptionEvidence.map((record) => record.page)
    const audienceValidity = audienceSelectionValidity(filters, draft, freshPages)
    const affectedSelected = contextStaleOptionControls.some(
      (controlId) => controlHasSelection(draft[controlId]),
    )
    return {
      pending: audienceValidity === null || affectedSelected,
      invalidAudience: audienceValidity === false,
      invalidValues: invalidSelectionValues(filters, draft, freshPages).length > 0,
    }
  }, [contextStaleOptionControls, draft, filters, freshOptionEvidence])

  // Options-first restore: the saved audience reaches `applied` only after its
  // own fresh record reports it valid.
  /* eslint-disable react-hooks/set-state-in-effect -- restore settlement updates the visible rejection state */
  useEffect(() => {
    if (!restorePending || optionGate.pending) return
    const freshPages = freshOptionEvidence.map((record) => record.page)
    const validity = audienceSelectionValidity(filters, draft, freshPages)
    if (validity === null) return
    if (!validity) {
      setAudienceRejected(true)
      settleRestore(false)
      return
    }
    if (optionGate.invalidValues) return
    setAudienceRejected(false)
    settleRestore(true)
  }, [draft, filters, freshOptionEvidence, optionGate, restorePending, settleRestore])
  /* eslint-enable react-hooks/set-state-in-effect */

  const appliedAudience = appliedContext.audience
  const chartReadEnabled = !audienceControl ||
    (typeof appliedAudience === 'string' && appliedAudience.length > 0)
  const chartQuery = useManagedDashboardQuery({
    dashboardId,
    generationFingerprint,
    expectedGeneration,
    context: appliedContext,
    request: {
      chart_ids: chartReadEnabled ? null : [],
      options: [],
    },
    enabled: !blankFingerprint && chartReadEnabled,
    refreshGeneration,
  })
  const returnedGeneration = chartQuery.data?.generation
  const responseIdentity = returnedGeneration && managedGenerationSignature(returnedGeneration)
  const currentChartResponse = responseIdentity === metadataIdentity ? chartQuery.data : undefined
  const chartFailure: ManagedQueryFailure | null = chartQuery.failure ?? (
    chartQuery.data && !currentChartResponse
      ? {
        kind: 'generation_conflict',
        status: 409,
        code: ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT,
        message: MANAGED_GENERATION_CONFLICT_MESSAGE,
      }
      : null
  )
  const failure = chartFailure ?? currentHostProblem ?? evidenceQueryFailure
  const terminalFailure = failure?.kind === 'forbidden' ||
    failure?.kind === 'data_incompatible' ||
    failure?.kind === 'generation_conflict'
  const currentQuery = {
    ...chartQuery,
    data: currentChartResponse,
    failure,
  }
  const controlMetadata = currentChartResponse ?? evidenceMetadata
  const invalidByControl = useMemo(
    () => invalidValuesByControl(freshOptionEvidence.map((record) => record.page)),
    [freshOptionEvidence],
  )

  const operationRef = useRef<ManagedOptionOperation | null>(null)
  const operationCounter = useRef(0)
  const latestOptionIdentity = useRef(optionIdentity)
  // eslint-disable-next-line react-hooks/refs -- async completion must see the latest rendered identity before effect cleanup
  latestOptionIdentity.current = terminalFailure ? '' : optionIdentity
  const [activeOperation, setActiveOperation] = useState<ManagedOptionOperation | null>(null)
  const [candidatePages, setCandidatePages] = useState<{
    identity: string
    pages: Record<string, OptionPage>
  }>({ identity: '', pages: {} })
  const [optionFailures, setOptionFailures] = useState<{
    identity: string
    errors: Record<string, { kind: ManagedOptionOperation['kind']; offset: number; message: string }>
  }>({ identity: '', errors: {} })

  const cancelOptionOperation = useCallback(() => {
    operationRef.current?.controller.abort()
    operationRef.current = null
    setActiveOperation(null)
  }, [])
  /* eslint-disable react-hooks/set-state-in-effect -- option work and failures belong to one dashboard/context/generation */
  useEffect(() => {
    cancelOptionOperation()
    setOptionFailures({ identity: optionIdentity, errors: {} })
    return () => {
      operationRef.current?.controller.abort()
      operationRef.current = null
    }
  }, [cancelOptionOperation, optionIdentity, terminalFailure])
  /* eslint-enable react-hooks/set-state-in-effect */

  const evidencePages = useMemo<Record<string, OptionPage>>(
    () => Object.fromEntries(
      Object.entries(currentEvidence).map(([controlId, record]) => [controlId, record.page]),
    ),
    [currentEvidence],
  )
  const overlayPages = useMemo<Record<string, OptionPage>>(
    () => (candidatePages.identity === optionIdentity ? candidatePages.pages : {}),
    [candidatePages, optionIdentity],
  )
  const optionPages = useMemo<Record<string, OptionPage>>(() => {
    const pages: Record<string, OptionPage> = {}
    const ids = new Set([...Object.keys(evidencePages), ...Object.keys(overlayPages)])
    for (const controlId of ids) {
      const page = overlayPages[controlId] ?? evidencePages[controlId]
      if (!page) continue
      const values = new Map(page.values.map((value) => [value.value, value]))
      const selection = draft[controlId]
      const selected = Array.isArray(selection)
        ? selection
        : typeof selection === 'string' || typeof selection === 'number' ? [String(selection)] : []
      for (const valid of page.validity?.valid ?? []) {
        if (selected.includes(valid) && !values.has(valid)) {
          values.set(valid, { value: valid, label: valid })
        }
      }
      pages[controlId] = { ...page, values: [...values.values()] }
    }
    return pages
  }, [draft, evidencePages, overlayPages])
  const optionPagesRef = useRef<Record<string, OptionPage>>({})
  // eslint-disable-next-line react-hooks/refs -- load-more completion merges the latest rendered page
  optionPagesRef.current = optionPages
  const hasMoreOptions = useMemo(() => {
    const more: Record<string, boolean> = {}
    for (const page of Object.values(optionPages)) {
      more[page.control_id] = page.offset + page.limit < page.total_count
    }
    return more
  }, [optionPages])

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

  const pageOperation = activeOperation?.kind === 'load_more' &&
    activeOperation.identity === optionIdentity ? activeOperation : null
  const optionPageQuery = useManagedOptionPage({
    dashboardId,
    generationFingerprint,
    expectedGeneration,
    context: pageOperation?.context ?? draftContext,
    controlIds: pageOperation ? [pageOperation.controlId] : [],
    offset: pageOperation?.offset ?? 0,
    limit: DEFAULT_OPTION_PAGE_LIMIT,
    enabled: !!pageOperation && !terminalFailure,
    signal: pageOperation?.controller.signal,
    operationId: pageOperation?.id,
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
      const prior = pages[page.control_id] ?? optionPagesRef.current[page.control_id]
      const values = new Map((prior?.values ?? []).map((value) => [value.value, value]))
      for (const value of page.values) values.set(value.value, value)
      return {
        identity: pageOperation.identity,
        pages: { ...pages, [page.control_id]: { ...page, values: [...values.values()] } },
      }
    })
    finishOptionOperation(pageOperation)
  }, [finishOptionOperation, isCurrentOperation, optionPageQuery.data, optionPageQuery.error,
    optionPageQuery.isFetching, pageOperation])
  /* eslint-enable react-hooks/set-state-in-effect */

  const startOptionOperation = (controlId: string, kind: ManagedOptionOperation['kind'], offset = 0) => {
    if (operationRef.current || !controlMetadata || terminalFailure || optionEvidenceQuery.isFetching) return
    const operation: ManagedOptionOperation = {
      id: ++operationCounter.current,
      controlId,
      kind,
      offset,
      identity: optionIdentity,
      metadataIdentity,
      context: {
        ...draftContext,
        advertisers: [...(draftContext.advertisers ?? [])],
        display_brands: [...(draftContext.display_brands ?? [])],
        date_interval: draftContext.date_interval ? { ...draftContext.date_interval } : null,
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
    const selection = draft[controlId]
    const selected = Array.isArray(selection) ? [...selection] : []
    void (async () => {
      try {
        const result = await enumerateAllOptionValues(dashboardId, operation.context, controlId, {
          generationFingerprint,
          expectedGeneration,
          signal: operation.controller.signal,
          hooks: { refreshGeneration },
        })
        if (!isCurrentOperation(operation)) return
        const union = [...new Set([
          ...result.values,
          ...result.validSelectedValues.filter((value) => selected.includes(value)),
        ])].sort()
        if (!result.complete || !result.generation ||
          managedGenerationSignature(result.generation) !== operation.metadataIdentity) {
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
    setApplyNotice(null)
    if (audienceControl && controlId === audienceControl.id) setAudienceRejected(false)
    controls.setSelection(controlId, value)
  }

  const errors = optionFailures.identity === optionIdentity ? optionFailures.errors : {}
  const optionActions: ManagedOptionActions = {
    onSelectAll: (controlId) => startOptionOperation(controlId, 'select_all'),
    onLoadMore: (controlId) => {
      const page = optionPages[controlId]
      if (page) startOptionOperation(controlId, 'load_more', page.offset + page.limit)
    },
    onRetryOptions: (controlId) => {
      const error = errors[controlId]
      if (error) startOptionOperation(controlId, error.kind, error.offset)
    },
    hasMoreOptions,
    optionErrors: Object.fromEntries(Object.entries(errors).map(([id, error]) => [id, error.message])),
    busyControlId: activeOperation?.identity === optionIdentity ? activeOperation.controlId : null,
    optionActionsDisabled: !controlMetadata || optionEvidenceQuery.isFetching ||
      chartQuery.isFetching || !!failure,
  }

  const onApply = useCallback(() => {
    cancelOptionOperation()
    setApplyNotice(managedApplyOutcomeNotice(applyControls()))
  }, [applyControls, cancelOptionOperation])
  const onDiscard = useCallback(() => {
    cancelOptionOperation()
    setApplyNotice(null)
    discard()
  }, [cancelOptionOperation, discard])
  const draftAudience = audienceControl ? draft[audienceControl.id] : null
  const audienceSelected = !audienceControl ||
    (typeof draftAudience === 'string' && draftAudience.length > 0)
  const applyAction: ManagedApplyAction = useMemo(() => ({
    dirty: controls.dirty,
    disabled: !audienceSelected || optionGate.pending ||
      optionGate.invalidAudience || optionGate.invalidValues,
    pending: optionGate.pending,
    notice: applyNotice,
    onApply,
    onDiscard,
  }), [applyNotice, audienceSelected, controls.dirty, onApply, onDiscard, optionGate])

  const dataStatus = dashboard.config.package_data_state?.status ?? null

  const result: ManagedDashboardQueryResult = {
    generation: currentChartResponse?.generation ?? null,
    coverage: currentChartResponse?.coverage ?? null,
    status: failure
      ? ManagedDashboardQueryLifecycle.ERROR
      : chartQuery.isLoading || chartQuery.isFetching
        ? ManagedDashboardQueryLifecycle.LOADING
        : currentChartResponse
          ? currentChartResponse.charts.length === 0
            ? ManagedDashboardQueryLifecycle.EMPTY
            : ManagedDashboardQueryLifecycle.READY
          : controlMetadata
            ? ManagedDashboardQueryLifecycle.EMPTY
            : ManagedDashboardQueryLifecycle.IDLE,
    failureKind: failure,
  }

  // A V1 binding shares the seam, but a data write only exists for V2 hosts:
  // the fence refuses rather than touching a V1 or another host's cache.
  const dataWriteFence: ManagedDataWriteFence = {
    refreshAfterBatch: () => Promise.reject(new Error('Data-write fence requires the V2 host')),
    acceptClearResult: () => Promise.reject(new Error('Data-write fence requires the V2 host')),
    reconcileCurrentData: () => Promise.reject(new Error('Data-write fence requires the V2 host')),
  }
  const seamContext: ManagedHeaderSeamContext = {
    dashboard, query: result, dataStatus, fence: dataWriteFence, dataActions: null,
  }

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
          metadataLoading={metadataLoading}
          filters={filters}
          charts={charts}
          layout={layout}
          controls={controls}
          invalidByControl={invalidByControl}
          optionPages={optionPages}
          optionActions={optionActions}
          optionGate={optionGate}
          audienceRejected={audienceRejected}
          apply={applyAction}
          onChange={handleSelectionChange}
        />
      )}
    </Stack>
  )
}

interface V2OptionOperation {
  controlId: string
  /** The row-predicate context the page belongs to. */
  context: string
  /** The per-control authority (context + own values + generation) it answers. */
  authority: string
  search: string
  offset: number
  controller: AbortController
  key: QueryKey
}

interface V2OptionResult {
  context: string
  /** The per-control authority the page was read under. */
  authority: string
  search: string
  page?: OptionPage
  failedOffset?: number
}

/**
 * Constants the host hands down when a value is absent.
 *
 * A fresh `{}` or `[]` on every render is a new identity, and the filter panel
 * compares its props by identity, so an absent value must be the same constant
 * every time (task 369 criterion 2).
 */
const NO_INVALID_VALUES: Record<string, string[]> = Object.freeze({})
const NO_SELECTED_LABELS: Record<string, Record<string, string>> = Object.freeze({})

/**
 * The one control window a per-control authority page is read at.
 *
 * The first page of the control's own option relation, never a search window: the
 * answer carries complete-relation validity, so a page read here, by the first
 * mount's read or by an edit's scoped read is authority for the same control
 * identity. A search or page turn narrows what is displayed, never what the
 * context establishes.
 */
function firstOptionWindow(controlId: string): QueryOptionControl {
  return { control_id: controlId, offset: 0, limit: DEFAULT_OPTION_PAGE_LIMIT }
}

/**
 * One control's published dependency declaration (task 374).
 *
 * `null` means the declaration is absent or unknown — before the first response
 * and for any control the response does not declare — and the projection falls
 * back to every slot. The client never infers which slots feed a control.
 */
type ManagedOptionDeclaration = readonly OptionContextSlot[] | null

/** A request context value that cannot be expressed for the current shape. */
const OPTION_SLOT_UNKNOWN = Symbol('unknown-option-slot')

/**
 * The every-slot projections the fail-safe uses, per request shape.
 *
 * The entity-scope V2 slots keep their shipped order. The non-entity V1 shape
 * carries the legacy request fields (`category`, `advertisers`, `display_brands`)
 * and has no entity scope. When a declaration is absent or names a slot the
 * request shape cannot express, every slot of that shape is treated as read:
 * slow but correct, never stale authority.
 */
const FAIL_SAFE_OPTION_SLOTS_V2: readonly OptionContextSlot[] = [
  OptionContextSlot.AUDIENCE,
  OptionContextSlot.CATEGORY_IDS,
  OptionContextSlot.DATE_INTERVAL,
  OptionContextSlot.DIMENSION_MODE,
  OptionContextSlot.ENTITY_IDS,
  OptionContextSlot.MEASURE,
  OptionContextSlot.PROFILE_YEAR,
]

const FAIL_SAFE_OPTION_SLOTS_V1: readonly OptionContextSlot[] = [
  OptionContextSlot.AUDIENCE,
  OptionContextSlot.CATEGORY,
  OptionContextSlot.ADVERTISERS,
  OptionContextSlot.DISPLAY_BRANDS,
  OptionContextSlot.DATE_INTERVAL,
  OptionContextSlot.MEASURE,
  OptionContextSlot.PROFILE_YEAR,
]

/** The request-context fields either managed request shape can project. */
interface ManagedOptionSlotContext {
  readonly measure?: string | null
  readonly audience?: string | null
  readonly category?: string | null
  readonly advertisers?: readonly string[] | null
  readonly display_brands?: readonly string[] | null
  readonly date_interval?: { readonly start: string; readonly end: string } | null
  readonly profile_year?: number | null
  readonly active_week_threshold?: number | null
  readonly entity_scope?: {
    readonly dimension_mode?: string
    readonly category_ids?: readonly string[]
    readonly entity_ids?: readonly string[]
  } | null
}

/** The fail-safe slot order for one request context shape. */
function failSafeOptionSlots(context: ManagedOptionSlotContext): readonly OptionContextSlot[] {
  return 'entity_scope' in context ? FAIL_SAFE_OPTION_SLOTS_V2 : FAIL_SAFE_OPTION_SLOTS_V1
}

/** One slot's value in the request context, or {@link OPTION_SLOT_UNKNOWN}. */
function optionSlotValue(
  context: ManagedOptionSlotContext,
  slot: OptionContextSlot,
): string | null | typeof OPTION_SLOT_UNKNOWN {
  switch (slot) {
    case OptionContextSlot.AUDIENCE:
      return context.audience ?? null
    case OptionContextSlot.CATEGORY:
      return 'category' in context ? context.category ?? null : OPTION_SLOT_UNKNOWN
    case OptionContextSlot.CATEGORY_IDS:
      return context.entity_scope
        ? JSON.stringify(normalizeManagedV2Ids(context.entity_scope.category_ids ?? []))
        : OPTION_SLOT_UNKNOWN
    case OptionContextSlot.ADVERTISERS:
      return 'advertisers' in context
        ? JSON.stringify(normalizeManagedV2Ids(context.advertisers ?? []))
        : OPTION_SLOT_UNKNOWN
    case OptionContextSlot.DISPLAY_BRANDS:
      return 'display_brands' in context
        ? JSON.stringify(normalizeManagedV2Ids(context.display_brands ?? []))
        : OPTION_SLOT_UNKNOWN
    case OptionContextSlot.DATE_INTERVAL:
      return context.date_interval
        ? JSON.stringify([context.date_interval.start, context.date_interval.end])
        : null
    case OptionContextSlot.DIMENSION_MODE:
      return context.entity_scope ? context.entity_scope.dimension_mode ?? null : OPTION_SLOT_UNKNOWN
    case OptionContextSlot.ENTITY_IDS:
      return context.entity_scope
        ? JSON.stringify(normalizeManagedV2Ids(context.entity_scope.entity_ids ?? []))
        : OPTION_SLOT_UNKNOWN
    case OptionContextSlot.MEASURE:
      return context.measure ?? null
    case OptionContextSlot.PROFILE_YEAR:
      return context.profile_year == null ? null : String(context.profile_year)
    default:
      // A declared slot this request shape cannot express: the declaration is
      // unknown here, never an optimistic "no dependency".
      return OPTION_SLOT_UNKNOWN
  }
}

/**
 * One control's declared context projection.
 *
 * Exactly the published slots, so two drafts that differ only outside them
 * produce the same projection and reuse the established evidence (task 374).
 * An absent declaration, or one naming a slot this request shape cannot
 * express, projects every slot of that shape.
 */
function controlContextProjection(
  context: ManagedOptionSlotContext,
  declaration: ManagedOptionDeclaration,
): string {
  if (declaration === null) {
    return JSON.stringify(
      failSafeOptionSlots(context).map((slot) => [slot, optionSlotValue(context, slot)]),
    )
  }
  const slots = [...declaration].sort()
  const values = slots.map((slot) => optionSlotValue(context, slot))
  if (values.some((value) => value === OPTION_SLOT_UNKNOWN)) {
    return controlContextProjection(context, null)
  }
  return JSON.stringify(slots.map((slot, index) => [slot, values[index]]))
}

/** One control's own selected values, in canonical order, for its authority. */
function controlSelectionIdentity(
  selections: ManagedControlSelections,
  controlId: string,
): string {
  const value = selections[controlId]
  if (Array.isArray(value)) return JSON.stringify(normalizeManagedV2Ids(value))
  if (value !== null && typeof value === 'object') {
    return JSON.stringify({ start: value.start, end: value.end })
  }
  return JSON.stringify(value ?? null)
}

/** The authority scope every per-control option evidence identity binds. */
interface ManagedOptionEvidenceScope {
  readonly dashboardId: string
  readonly actorId: string
  readonly sessionRevision: number
  readonly generationId: string
  readonly authorityTag: 'managed-v2-option-context' | 'managed-v1-option-context'
}

/**
 * The declared-slot context authority of one control (task 374).
 *
 * It names the data generation and dashboard authority plus exactly the published
 * slot projection. A record whose context authority equals this value was read
 * under the current declared context and is reusable evidence.
 */
function optionContextAuthority(
  scope: ManagedOptionEvidenceScope,
  projection: string,
  controlId: string,
): string {
  return JSON.stringify([
    scope.authorityTag,
    scope.dashboardId,
    scope.actorId,
    scope.sessionRevision,
    scope.generationId,
    controlId,
    projection,
  ])
}

/** One control's authority triple the current draft produces. */
interface ManagedOptionAuthority {
  /** The published-slot context identity (declared dependencies only). */
  readonly contextAuthority: string
  /** The evidence authority: context plus the required audience's own value. */
  readonly authority: string
  /** The display identity: context plus the control's own selected values. */
  readonly displayAuthority: string
}

/**
 * One control's authority triple.
 *
 * The required audience also names its own selected value in the evidence
 * authority: the options-first rule validates that exact value, so a new audience
 * selection is not established until its page answers again. Every other
 * control's own selection is display-only - its own option context excludes it by
 * construction - so it does not stale the evidence and does not block Apply. The
 * display identity always carries the own selection, because a data-derived
 * control's candidate list excludes it.
 */
function optionAuthority(
  scope: ManagedOptionEvidenceScope,
  projection: string,
  selections: ManagedControlSelections,
  controlId: string,
  requiresOwnValue: boolean,
): ManagedOptionAuthority {
  const contextAuthority = optionContextAuthority(scope, projection, controlId)
  const ownValue = JSON.stringify([contextAuthority, controlSelectionIdentity(selections, controlId)])
  return {
    contextAuthority,
    authority: requiresOwnValue ? ownValue : contextAuthority,
    displayAuthority: ownValue,
  }
}

/** The declared context projection of one control from one draft context. */
function controlProjectionFor(
  context: ManagedOptionSlotContext,
  declarations: Readonly<Record<string, ManagedOptionDeclaration>> | null,
  controlId: string,
): string {
  return controlContextProjection(context, declarations?.[controlId] ?? null)
}

/**
 * One control's authority page, with the exact window it answers.
 *
 * The page is always the control's first window with no search term: validity is
 * complete-relation on the server, so the candidate list a search narrows down is
 * evidence for a display overlay, never for this record.
 */
interface ManagedOptionEvidence extends ManagedV2ControlEvidence {
  /** The declared context projection this page was read for. */
  readonly projection: string
  /** The declared-slot context authority (own values excluded). */
  readonly contextAuthority: string
  /** The page window (offset, limit, search) the authority page was read at. */
  readonly window: { readonly offset: number; readonly limit: number; readonly search: string }
  /** The authority page for that window. */
  readonly page: OptionPage
}

/** The per-control declarations one response published, or `null` when absent. */
function optionDeclarationsFrom(
  controls: readonly OptionControl[],
): Record<string, ManagedOptionDeclaration> {
  const declarations: Record<string, ManagedOptionDeclaration> = {}
  for (const control of controls) {
    declarations[control.control_id] = Array.isArray(control.context_slots)
      ? [...control.context_slots]
      : null
  }
  return declarations
}

/** Whether a control's current selection has any value to validate. */
function controlHasSelection(value: ManagedControlValue | undefined): boolean {
  if (Array.isArray(value)) return value.length > 0
  if (value === null || value === undefined) return false
  if (typeof value === 'string') return value.length > 0
  return true
}

function v2Terminal(error: unknown, failure: ManagedQueryFailure): boolean {
  return error instanceof ManagedV2ResponseMismatchError ||
    failure.kind === 'forbidden' || failure.kind === 'not_found' || failure.kind === 'data_incompatible'
}

/**
 * The option results a draft-context change keeps on screen.
 *
 * A check or uncheck changes the draft option context, which drops the cached
 * pages. A searched page whose term the reader still sees is not cleared by that
 * alone: the same-term reissue replaces it when it answers, so the open list is
 * neither blanked nor rebuilt in the meantime. Only the accepted snapshot for the
 * current context governs eligibility; this page is display-only and never a
 * validity authority. A failed result keeps no page to hold.
 */
function retainedSearchResults(
  results: Readonly<Record<string, V2OptionResult>>,
  searchText: Readonly<Record<string, string>>,
): Record<string, V2OptionResult> {
  const retained: Record<string, V2OptionResult> = {}
  for (const [controlId, result] of Object.entries(results)) {
    const term = searchText[controlId] ?? ''
    if (term && result.page && result.failedOffset === undefined && result.search === term) {
      retained[controlId] = result
    }
  }
  return retained
}

/** The cached per-control option pages, with the draft option context they belong to. */
interface OptionCacheState {
  /** The option-store context every cached page was served in. */
  context: string
  results: Record<string, V2OptionResult>
}

/** One result written into the cache for the context it was requested in. */
interface OptionCacheResultAction {
  type: 'result'
  context: string
  /** The reader's search text, used to keep a still-relevant page across a context change. */
  searchText: Record<string, string>
  controlId: string
  result: V2OptionResult
}

/**
 * Write an option result, re-keying the cache to the context it belongs to.
 *
 * The reconciliation a draft-context change used to perform during render — a
 * `setState` from render control flow, which scheduled an extra chart-bearing
 * commit — is folded into this reducer instead. Every write carries its context,
 * so a result for a new context first drops the pages of the old one; the read
 * side derives the same pruning until the first write arrives.
 */
function optionCacheReducer(state: OptionCacheState, action: OptionCacheResultAction): OptionCacheState {
  const base = state.context === action.context
    ? state.results
    : retainedSearchResults(state.results, action.searchText)
  return { context: action.context, results: { ...base, [action.controlId]: action.result } }
}

/**
 * One accepted scope result with the exact request, response and generation it
 * belongs to (plan 81 M10).
 *
 * The tuple is written only from a query response that already passed the
 * existing read fence, generation admission and authority checks, so a retained
 * chart can never resurrect a superseded generation or an unauthorized result.
 */
interface RetainedScopeResult {
  /** Identity of the scoped query key the response was accepted for. */
  keyId: string
  /** The exact scoped request the response answers. */
  request: ManagedV2QueryRequest
  response: DashboardPackageQueryResponse
}

/** The last accepted chart results, tied to the data generation they belong to. */
interface RetainedCharts {
  generationId: string
  market: RetainedScopeResult | null
  structure: RetainedScopeResult | null
}

/**
 * The accepted page labels the view retains for a control's selected values.
 *
 * A search replaces a control's page, so a selected value's real label can leave
 * the accepted set while the selection stays valid. This keeps the last label the
 * accepted pages supplied for a still-selected value, so the controls can show it
 * instead of a raw id. It is scoped to one rendered authority: `scope` names the
 * actor, dashboard and data generation, and a scope change discards the retained
 * labels rather than carrying them across an authority change. It holds no global
 * state and only presentation labels, never ids, validity or requests.
 */
interface ManagedRetainedSelectionLabels {
  scope: string
  labels: Record<string, Record<string, string>>
}

/** The authority scope retained selection labels belong to. */
function selectionLabelScope(authority: DashboardDetailAuthority, dashboardId: string, generationId: string): string {
  return [authority.actorId, authority.sessionRevision, dashboardId, generationId].join('\u0000')
}

/** Merge newly accepted page labels with the labels retained for the same scope. */
function retainSelectionLabels(
  previous: ManagedRetainedSelectionLabels,
  scope: string,
  current: Record<string, Record<string, string>>,
): ManagedRetainedSelectionLabels {
  const base = previous.scope === scope ? previous.labels : {}
  const merged: Record<string, Record<string, string>> = { ...base }
  for (const [controlId, labels] of Object.entries(current)) {
    const known = merged[controlId] ?? {}
    const next = { ...known, ...labels }
    const unchanged = Object.keys(next).length === Object.keys(known).length &&
      Object.entries(next).every(([value, label]) => known[value] === label)
    merged[controlId] = unchanged ? known : next
  }
  return { scope, labels: merged }
}

/** Whether two retained-label maps name exactly the same values with the same labels. */
function sameSelectionLabels(
  left: Record<string, Record<string, string>>,
  right: Record<string, Record<string, string>>,
): boolean {
  const leftControls = Object.keys(left)
  if (leftControls.length !== Object.keys(right).length) return false
  return leftControls.every((controlId) => {
    const leftLabels = left[controlId]
    const rightLabels = right[controlId]
    if (rightLabels === undefined) return false
    const values = Object.keys(leftLabels)
    return values.length === Object.keys(rightLabels).length &&
      values.every((value) => leftLabels[value] === rightLabels[value])
  })
}

/** Keep only the retained labels of values that are still selected, reusing an unchanged map. */
function pruneSelectionLabels(
  retained: Record<string, Record<string, string>>,
  selections: ManagedControlSelections,
): Record<string, Record<string, string>> {
  const pruned: Record<string, Record<string, string>> = {}
  let changed = false
  for (const [controlId, labels] of Object.entries(retained)) {
    const selected = selections[controlId]
    const values = Array.isArray(selected) ? selected
      : typeof selected === 'string' || typeof selected === 'number' ? [String(selected)] : []
    const kept = Object.fromEntries(values.flatMap((value) => (labels[value] === undefined ? [] : [[value, labels[value]]])))
    if (Object.keys(kept).length === 0) {
      changed = true
      continue
    }
    if (Object.keys(kept).length !== Object.keys(labels).length) changed = true
    pruned[controlId] = kept
  }
  return changed ? pruned : retained
}

/**
 * One chart's figure input, including the paired frame it draws with.
 *
 * The result is a value, not a per-render literal: the host builds it once per
 * figure and hands the same object to the same card until the frame, the base
 * input or the member's own rail decision changes (task 369). `drawsRail` is the
 * member's own `show_duration_average` flag and its rail annotations together
 * (`pairMemberRailText`), while the pair resolved its paper from the flag alone
 * (task 160 R4).
 */
function pairedFigureInput(
  base: ManagedV2FigureInput,
  frame: PairFrame | null,
  drawsRail: boolean,
): ManagedV2FigureInput {
  if (frame === null) return base
  return {
    ...base,
    pairFrame: {
      wrapLength: frame.wrapLength, labelGutter: frame.labelGutter, topBand: frame.topBand,
      rowPitch: frame.rowPitch,
      legendInset: { labelGutter: frame.labelGutter, railText: pairMemberRailText(frame, drawsRail) },
    },
  }
}

/** One chart's cached figure, with the exact inputs it was built from. */
interface CachedFigureInput {
  readonly base: ManagedV2FigureInput
  readonly frame: PairFrame | null
  readonly drawsRail: boolean
  readonly figure: ManagedV2FigureInput
}

function ManagedV2DashboardView({
  dashboardId, dashboard: detail, authority, metadataError, headerActions,
}: ManagedDashboardViewProps & { authority: DashboardDetailAuthority }) {
  const queryClient = useQueryClient()
  const paletteLabelId = useId()
  const [paletteId, setPaletteId] = useState(readManagedChartPalette)
  const [rebound, setRebound] = useState<{ source: string; dashboard: DashboardDetail } | null>(null)
  const [problem, setProblem] = useState<{ generation: string; failure: ManagedQueryFailure; recovering: boolean } | null>(null)
  // The measured content-host width of every rendered V2 chart, keyed by its
  // declared chart id (task 160g). The renderer is the only producer: it reports
  // the very width its own figure is compiled at, so this map is the single width
  // witness the paired geometry is derived from. Only presentation state - it
  // never reaches a query, a scope or an export snapshot.
  const [contentWidths, setContentWidths] = useState<Readonly<Record<string, number>>>({})
  const acceptContentWidth = useCallback((chartId: string, width: number) => {
    setContentWidths((current) => (
      !Number.isFinite(width) || width <= 0 || current[chartId] === width ? current : { ...current, [chartId]: width }
    ))
  }, [])

  const detailBinding = detail.config.package_binding!
  const detailGeneration = managedGenerationSignature(buildManagedGeneration(dashboardId, detailBinding, detail.config.package_data_state))
  const dashboard = rebound?.source === detailGeneration ? rebound.dashboard : detail
  const binding = dashboard.config.package_binding!
  // The generation and the scoped authority are values (task 369 criterion 2):
  // they key every query and every request object, so a fresh literal per render
  // would re-key the presentation copy, the option arrays and therefore every
  // filter control on a draft edit that changed nothing.
  const dataState = dashboard.config.package_data_state
  const generation = useMemo(() => buildManagedGeneration(dashboardId, binding, dataState), [dashboardId, binding, dataState])
  const generationId = managedGenerationSignature(generation)
  const scopedAuthority = useMemo(() => ({ ...authority, generation }), [authority, generation])
  const optionScope = useMemo<ManagedOptionEvidenceScope>(() => ({
    dashboardId,
    actorId: authority.actorId,
    sessionRevision: authority.sessionRevision,
    generationId,
    authorityTag: 'managed-v2-option-context',
  }), [dashboardId, authority.actorId, authority.sessionRevision, generationId])
  const expectedGeneration = useMemo(() => buildExpectedGeneration(binding, dataState), [binding, dataState])
  const savedScope = { actorId: authority.actorId, sessionRevision: authority.sessionRevision, dashboardId }
  const controls = useManagedV2DashboardControls(
    binding, savedScope, dashboard.config.package_data_state, sessionStorage,
  )
  const { draft, applied, restorePending, applyValidity } = controls
  /**
   * The last accepted chart results, keyed to the generation they belong to.
   *
   * They stay visible while their replacements for the current applied selection
   * are pending, so an Apply never empties the dashboard. A generation change
   * reads as absent instead of resurrecting a stale result, and the retained
   * slot is written only from an accepted query response (see the effect below).
   *
   * A ref is the storage, not state: a newly accepted response is already the
   * render's data, so recording it must not schedule a second render. The only
   * render that reads the ref is one where the current query has no accepted
   * data, which is itself a state change.
   */
  const retainedRef = useRef<RetainedCharts>({ generationId, market: null, structure: null })
  /** The surfaced outcome of an Apply the model refused, cleared on the next edit. */
  const [applyNotice, setApplyNotice] = useState<string | null>(null)
  const filters = binding.snapshot.filters
  const audienceControl = filters.find((control) => resolveRequestSlot(control, true) === ManagedRequestSlot.AUDIENCE) ?? null
  const yearControl = filters.find((control) => resolveRequestSlot(control, true) === ManagedRequestSlot.PROFILE_YEAR)
  const option = (control_id: string): QueryOptionControl => ({ control_id, offset: 0, limit: DEFAULT_OPTION_PAGE_LIMIT })
  /**
   * Every declared, supported option control: the evidence universe.
   *
   * The host keeps one authority record per control and reads only the controls
   * whose record no longer answers the current draft, so this list names the
   * universe a complete draft must cover — not a request body. Chart reads never
   * carry an option block, so the panel keeps offering values while no chart read
   * is possible at all.
   */
  const optionControls = filters
    .filter((control) => isSupportedControl(control, true) && control.kind !== 'number')
    .map((control) => option(control.id))
  const appliedContext = normalizeManagedV2Context(binding, applied)
  /**
   * The main-filter request identity: every chart-request input except the
   * profile year. A year commit changes only the year, so the market and
   * structure request objects (and therefore their query keys) keep their
   * identities and no read is dispatched.
   */
  const mainFilterIdentity = JSON.stringify({
    measure: appliedContext.measure,
    audience: appliedContext.audience,
    date_interval: appliedContext.date_interval
      ? { start: appliedContext.date_interval.start, end: appliedContext.date_interval.end }
      : null,
    entity_scope: {
      dimension_mode: appliedContext.entity_scope.dimension_mode,
      category_ids: appliedContext.entity_scope.category_ids,
      entity_ids: appliedContext.entity_scope.entity_ids,
    },
  })
  /** Chart bodies derive from the main-filter projection, never the local year. */
  const chartRequests = useMemo(() => {
    const main = JSON.parse(mainFilterIdentity) as Pick<
      ManagedV2QueryContext, 'measure' | 'audience' | 'date_interval' | 'entity_scope'
    >
    const context: ManagedV2QueryContext = { ...main, profile_year: null }
    return {
      market: buildManagedV2ChartRequest({
        binding, selections: {}, context, scope: 'market', expectedGeneration, options: [],
      }),
      structure: buildManagedV2ChartRequest({
        binding, selections: {}, context, scope: 'structure', expectedGeneration, options: [],
      }),
    }
  }, [binding, expectedGeneration, mainFilterIdentity])
  /** Option bodies derive from `draft`, so values narrow while the user edits. */
  const optionRequest = useCallback((values: ManagedControlSelections, optionControls: readonly QueryOptionControl[]) =>
    buildManagedV2OptionsRequest({ binding, selections: values, scope: 'structure', expectedGeneration, options: optionControls }),
  [binding, expectedGeneration])
  // The accepted pair's requests are values: they key the query and, through the
  // caption request, the presentation copy every control reads. A fresh literal
  // per render would re-derive that copy and re-render the panel on a draft edit
  // (task 369 criterion 2).
  const marketRequest = chartRequests.market
  const structureRequest = chartRequests.structure
  /** The request context the current draft produces: every declared slot's source. */
  const draftContext = useMemo(
    () => normalizeManagedV2Context(binding, draft),
    [binding, draft],
  )
  /**
   * The coarse row-predicate display context (task 374).
   *
   * It only decides when cached overlay pages are dropped in bulk; whether a
   * control is re-read or stays authority is decided per control by its published
   * declaration, never by this key.
   */
  const optionContextId = useMemo(
    () => JSON.stringify([
      draftContext.audience ?? null,
      normalizeManagedV2Ids(draftContext.entity_scope.category_ids ?? []),
      draftContext.date_interval
        ? [draftContext.date_interval.start, draftContext.date_interval.end]
        : null,
    ]),
    [draftContext],
  )
  /** The current draft, readable from stable callbacks written after a commit. */
  const draftRef = useRef(draft)
  draftRef.current = draft
  const dimensionMode = marketRequest.entity_scope.dimension_mode
  const marketKey = managedV2DashboardQueryKey(dashboardId, scopedAuthority, marketRequest)
  const structureKey = managedV2DashboardQueryKey(dashboardId, scopedAuthority, structureRequest)
  const marketId = JSON.stringify(marketKey)
  const structureId = JSON.stringify(structureKey)
  const owned = ownsDashboardAuthority(queryClient, authority)
  const blank = isBlankFingerprint(binding.fingerprint)
  const dataIncompatible = dashboard.config.package_data_state?.status === 'reupload_required'
  const currentProblem = problem?.generation === generationId ? problem : null
  const detailFailure = metadataError ? classifyManagedQueryError(metadataError) : null
  const terminalMetadata = !!detailFailure && v2Terminal(metadataError, detailFailure)
  if (terminalMetadata && !currentProblem) setProblem({ generation: generationId, failure: detailFailure, recovering: false })
  const blocked = !owned || blank || dataIncompatible || !!metadataError || !!currentProblem
  const frame = { generationId, marketId, structureId, optionContextId, optionReadId: '', marketKey, structureKey, blocked }
  const frameRef = useRef(frame)
  frameRef.current = frame
  const fenced = useRef(new Set<string>())
  const attempted = useRef(new Set<string>())
  const recovery = useRef<AbortController | null>(null)
  const operation = useRef<V2OptionOperation | null>(null)
  const inFlight = useRef(new Map<string, { generation: string; key: QueryKey; controller: AbortController }>())
  const [activeOperation, setActiveOperation] = useState<V2OptionOperation | null>(null)
  /**
   * The per-control option evidence (tasks 373, 374).
   *
   * One record per control, naming the declared context projection and data
   * generation its authority page answers. A record is validity authority for its
   * own control only: a scoped read writes one record per page it returns, and a
   * record whose context authority no longer equals the one the current draft
   * produces stays on screen for values and labels but stops being authority.
   */
  const [optionEvidence, setOptionEvidence] = useState<Record<string, ManagedOptionEvidence>>({})
  /**
   * The published dependency declaration per control, scoped to the generation
   * that published it. `null` before the first response: the fail-safe treats
   * every control as depending on every slot until the contract answers.
   */
  const [optionDeclarations, setOptionDeclarations] = useState<{
    generationId: string
    byControl: Readonly<Record<string, ManagedOptionDeclaration>>
  } | null>(null)
  const currentDeclarations = optionDeclarations?.generationId === generationId
    ? optionDeclarations.byControl
    : null
  /** Whether the last settled restore rejected the saved audience value. */
  const [audienceRejected, setAudienceRejected] = useState(false)
  /** The multiselect whose own selection changed: its candidate page must refresh. */
  const [pageRefreshFor, setPageRefreshFor] = useState<string | null>(null)
  /**
   * The reader's active search text per control.
   *
   * A draft edit can move the option context and clear the cached page results,
   * but a check or uncheck must not discard what the reader typed. The text is
   * kept in its own store, survives the context change, and is re-issued into the
   * new context only for the controls whose context actually moved (below).
   * Presentation-only: no request field changes.
   */
  const [optionSearchText, setOptionSearchText] = useState<Record<string, string>>({})
  const optionSearchTextRef = useRef(optionSearchText)
  optionSearchTextRef.current = optionSearchText
  const [optionCache, dispatchOptionCache] = useReducer(
    optionCacheReducer,
    optionContextId,
    (context): OptionCacheState => ({ context, results: {} }),
  )
  /**
   * The cached option pages, read through the option context they must belong to.
   *
   * A context change drops the pages that belonged to the previous one at read
   * time — the same pruning the reducer performs on the next write — so a draft
   * edit never needs a state write during render to re-key the cache. Both
   * answers are memoised on the CACHE, not on the context: the current context is
   * a boolean choice between two stable values, so an edit that only changed the
   * context does not re-key the merged pages, the presentation copy and every
   * control's option array (task 369 criterion 2).
   */
  const prunedOptionResults = useMemo(
    () => retainedSearchResults(optionCache.results, optionSearchText),
    [optionCache.results, optionSearchText],
  )
  const optionResults = optionCache.context === optionContextId
    ? optionCache.results
    : prunedOptionResults
  const stopOption = useCallback((cancelQuery = true) => {
    const pending = operation.current
    pending?.controller.abort()
    if (pending && cancelQuery) void queryClient.cancelQueries({ queryKey: pending.key, exact: true })
    operation.current = null
    setActiveOperation(null)
  }, [queryClient])

  useEffect(() => {
    const stop = () => {
      operation.current?.controller.abort()
      recovery.current?.abort()
    }
    const unsubscribe = subscribeToken(() => {
      if (!ownsDashboardAuthority(queryClient, authority)) {
        stop()
        for (const pending of inFlight.current.values()) pending.controller.abort()
      }
    })
    return () => { unsubscribe(); stop() }
  }, [queryClient, authority.actorId, authority.sessionRevision]) // eslint-disable-line react-hooks/exhaustive-deps -- authority values define the subscription

  function fence(failure: ManagedQueryFailure, wantsRecovery: boolean) {
    if (fenced.current.has(generationId) || frameRef.current.generationId !== generationId || !ownsDashboardAuthority(queryClient, authority)) return
    fenced.current.add(generationId)
    const detailRecovery = wantsRecovery && !attempted.current.has(generationId)
      ? reserveDashboardDetailRecovery(queryClient, dashboardId, authority) : null
    const canRecover = detailRecovery !== null
    if (canRecover) attempted.current.add(generationId)
    const current = frameRef.current
    const keys = new Map<string, QueryKey>([[current.marketId, current.marketKey], [current.structureId, current.structureKey]])
    for (const [id, pending] of inFlight.current) {
      if (pending.generation !== generationId) continue
      keys.set(id, pending.key)
      pending.controller.abort()
    }
    if (operation.current) keys.set(JSON.stringify(operation.current.key), operation.current.key)
    stopOption(false)
    setProblem({ generation: generationId, failure, recovering: canRecover })
    const detailKey = dashboardDetailQueryKey(dashboardId, authority)
    if (canRecover) keys.set(JSON.stringify(detailKey), detailKey)
    const controller = new AbortController()
    if (detailRecovery) {
      recovery.current = controller
      controller.signal.addEventListener('abort', detailRecovery.release, { once: true })
    }
    const ownsRecovery = () => recovery.current === controller && !controller.signal.aborted && ownsDashboardAuthority(queryClient, authority)
    void (async () => {
      try {
        await Promise.all([...keys.values()].map((queryKey) => queryClient.cancelQueries({ queryKey, exact: true })))
        if (!detailRecovery || !ownsRecovery() || frameRef.current.generationId !== generationId) return
        // Cancel any exact-key retryer created while the first cancellation barrier was settling.
        // TanStack cancels synchronously. Start the validated fetch in this turn before awaiting both operations.
        const cancelledDetail = queryClient.cancelQueries({ queryKey: detailKey, exact: true })
        const refreshedDetail = queryClient.fetchQuery({
          queryKey: detailKey, staleTime: 0, retry: false,
          structuralSharing: dashboardDetailCacheWrite(queryClient, dashboardId, authority),
          queryFn: async ({ signal }) => {
            const combined = AbortSignal.any([signal, controller.signal])
            if (!ownsRecovery()) throw new AuthSessionSupersededError()
            const next = await dashboardApi.getDashboard(dashboardId, { authority, signal: combined, singleSend: true })
            if (!ownsRecovery() || frameRef.current.generationId !== generationId) throw new AuthSessionSupersededError()
            const nextBinding = next.config.package_binding
            const state = next.config.package_data_state
            if (!nextBinding || !isManagedV2(nextBinding) || isBlankFingerprint(nextBinding.fingerprint) ||
                state?.status === 'reupload_required' ||
                (state?.published_contract_fingerprint && state.published_contract_fingerprint !== nextBinding.data_contract_fingerprint)) {
              throw new ManagedV2ResponseMismatchError()
            }
            const nextGeneration = managedGenerationSignature(buildManagedGeneration(dashboardId, nextBinding, state))
            if (nextGeneration === generationId) throw new ManagedV2ResponseMismatchError()
            if (!detailRecovery.validate(next)) throw new AuthSessionSupersededError()
            attempted.current.add(nextGeneration)
            return next
          },
        })
        const [refreshed] = await Promise.all([refreshedDetail, cancelledDetail])
        if (!ownsRecovery()) return
        setRebound({ source: generationId, dashboard: refreshed })
        setProblem((previous) => previous?.generation === generationId ? null : previous)
      } catch (error) {
        if (canRecover && ownsRecovery()) {
          const refreshedFailure = classifyManagedQueryError(error)
          setProblem((previous) => previous?.generation === generationId ? { generation: generationId,
            failure: v2Terminal(error, refreshedFailure) && !(error instanceof ManagedV2ResponseMismatchError) ? refreshedFailure : failure,
            recovering: false } : previous)
        }
      } finally {
        detailRecovery?.release()
        if (recovery.current === controller) recovery.current = null
      }
    })()
  }

  async function execute(
    request: ManagedV2QueryRequest, key: QueryKey, signal: AbortSignal, paging?: V2OptionOperation,
  ): Promise<DashboardPackageQueryResponse> {
    const id = JSON.stringify(key)
    const current = () => {
      const live = frameRef.current
      return !live.blocked && live.generationId === generationId && !fenced.current.has(generationId) &&
        ownsDashboardAuthority(queryClient, authority) && (paging
          ? operation.current === paging && paging.context === live.optionContextId
          : id === live.marketId || id === live.structureId || id === live.optionReadId)
    }
    const controller = new AbortController()
    const combined = AbortSignal.any([signal, controller.signal, ...(paging ? [paging.controller.signal] : [])])
    combined.throwIfAborted()
    if (!current()) throw new AuthSessionSupersededError()
    const pending = { generation: generationId, key, controller }
    inFlight.current.set(id, pending)
    try {
      const response = await requestManagedV2Query(dashboardId, request, scopedAuthority, combined)
      if (!current()) throw new AuthSessionSupersededError()
      // A data write may have fenced this generation while the request was in
      // flight: refuse the late completion at the cache boundary.
      admitManagedGeneration(response.generation)
      return response
    } catch (error) {
      if (current() && !combined.aborted) {
        const failure = classifyManagedQueryError(error)
        if (failure.kind === 'generation_conflict') fence(failure, true)
        else if (v2Terminal(error, failure)) fence(failure, false)
      }
      throw error
    } finally {
      if (inFlight.current.get(id) === pending) inFlight.current.delete(id)
    }
  }

  // The per-control evidence read is defined with the evidence it feeds, below:
  // it asks for exactly the controls whose declared context no longer answers the
  // current draft, so an edit is one scoped request over its dependents.
  /** The declared option controls, in declared order: the evidence universe. */
  const optionControlIds = useMemo(
    () => optionControls.map((control) => control.control_id),
    [optionControls],
  )
  /**
   * The authority the current draft produces for every control (task 374).
   *
   * A record is admissibly fresh exactly when its evidence authority equals this
   * value: the declared-slot context, the required audience's own value, the data
   * generation and the dashboard authority. Display identity additionally names
   * the control's own selection for the overlay pages.
   */
  const optionAuthorities = useMemo(() => {
    const byControl = new Map<string, ManagedOptionAuthority>()
    for (const controlId of optionControlIds) {
      byControl.set(controlId, optionAuthority(
        optionScope,
        controlProjectionFor(draftContext, currentDeclarations, controlId),
        draft,
        controlId,
        controlId === audienceControl?.id,
      ))
    }
    return byControl
  }, [optionControlIds, optionScope, draftContext, currentDeclarations, draft, audienceControl])
  const optionAuthoritiesRef = useRef(optionAuthorities)
  optionAuthoritiesRef.current = optionAuthorities
  /** The controls whose record does not answer the current draft, in declared order. */
  const staleOptionControls = useMemo(
    () => optionControlIds.filter(
      (controlId) => optionEvidence[controlId]?.authority !== optionAuthorities.get(controlId)?.authority,
    ),
    [optionControlIds, optionEvidence, optionAuthorities],
  )
  /**
   * The controls whose declared context moved, in declared order.
   *
   * These are the dependents an edit revalidates. A control absent from this set
   * may still have a stale *display* page (its own selection changed), but its
   * established validity is reusable and it never blocks Apply.
   */
  const contextStaleOptionControls = useMemo(
    () => optionControlIds.filter(
      (controlId) => optionEvidence[controlId]?.contextAuthority !== optionAuthorities.get(controlId)?.contextAuthority,
    ),
    [optionControlIds, optionEvidence, optionAuthorities],
  )
  /**
   * The one scoped request that establishes the stale controls' records.
   *
   * It asks exactly for the controls whose record no longer answers the current
   * draft, at each control's first window and with no search term: the answer's
   * complete-relation validity is the control's authority, and the candidate list
   * a search narrows down belongs to the display overlay, never to this record. A
   * control whose context did not move is not in the set: its accepted record
   * stays displayed and stays authority, and it is never re-issued on another
   * control's edit.
   */
  const optionEvidenceRequest = useMemo(() => {
    if (staleOptionControls.length === 0) return null
    return optionRequest(draft, staleOptionControls.map(firstOptionWindow))
  }, [staleOptionControls, draft, optionRequest])
  const optionEvidenceKey = optionEvidenceRequest === null
    ? null : managedV2OptionPageQueryKey(dashboardId, scopedAuthority, optionEvidenceRequest)
  const optionEvidenceId = optionEvidenceKey === null ? '' : JSON.stringify(optionEvidenceKey)
  // The admission fence reads the read the host is currently waiting for.
  frameRef.current = { ...frameRef.current, optionReadId: optionEvidenceId }
  const optionEvidenceQuery = useQuery({
    ...MANAGED_V2_QUERY_POLICY,
    queryKey: optionEvidenceKey ?? ['managed-option-evidence', 'idle', dashboardId],
    enabled: optionEvidenceRequest !== null && !blocked,
    queryFn: ({ signal }) => execute(optionEvidenceRequest!, optionEvidenceKey!, signal),
  })
  const appliedAudience = normalizeManagedV2Context(binding, applied).audience
  // The structural guard for the options-first restore: `applied.audience` is
  // written only on acceptance, so the chart queries stay disabled until one
  // has happened.
  const chartReadable = !blocked &&
    (!audienceControl || (typeof appliedAudience === 'string' && appliedAudience.length > 0))
  const marketQuery = useQuery({ ...MANAGED_V2_QUERY_POLICY, queryKey: marketKey, enabled: chartReadable,
    queryFn: ({ signal }) => execute(marketRequest, marketKey, signal) })
  const structureQuery = useQuery({ ...MANAGED_V2_QUERY_POLICY, queryKey: structureKey,
    enabled: chartReadable && !!marketRequest.audience,
    queryFn: ({ signal }) => execute(structureRequest, structureKey, signal) })
  /** A current-key response admitted for this very data generation, or nothing. */
  const acceptedForGeneration = (data: DashboardPackageQueryResponse | undefined) =>
    data && managedGenerationSignature(data.generation) === generationId ? data : null
  const acceptedMarket = !fenced.current.has(generationId) ? acceptedForGeneration(marketQuery.data) : null
  const acceptedStructure = !fenced.current.has(generationId) && marketRequest.audience
    ? acceptedForGeneration(structureQuery.data) : null
  // The retained slot keeps the very request a response was accepted for. The
  // refs let the write effect depend on the stable key ids rather than the
  // per-render request objects.
  const marketRequestRef = useRef(marketRequest)
  marketRequestRef.current = marketRequest
  const structureRequestRef = useRef(structureRequest)
  structureRequestRef.current = structureRequest
  useEffect(() => {
    // The only write path into the retained slot: an accepted current-key
    // response under the live generation, with an intact authority and no
    // fence/problem. A superseded response never reaches `data`, and a fenced
    // or blocked render refuses to record one.
    if (blocked || metadataError || currentProblem || fenced.current.has(generationId) ||
        !ownsDashboardAuthority(queryClient, authority)) return
    if (!acceptedMarket && !acceptedStructure) return
    const previous = retainedRef.current
    const base: RetainedCharts = previous.generationId === generationId
      ? previous : { generationId, market: null, structure: null }
    const market = acceptedMarket && (base.market?.keyId !== marketId || base.market.response !== acceptedMarket)
      ? { keyId: marketId, request: marketRequestRef.current, response: acceptedMarket } : base.market
    const structure = acceptedStructure && (base.structure?.keyId !== structureId || base.structure.response !== acceptedStructure)
      ? { keyId: structureId, request: structureRequestRef.current, response: acceptedStructure } : base.structure
    // Never store a half-updated pair as a coherent selection: while only one
    // scope has accepted the new selection, the previous pair stays whole. A
    // single scope with no counterpart (the first load) is still retained.
    if (market && structure && !sameChartSelection(market.request, structure.request)) return
    if (base === previous && market === previous.market && structure === previous.structure) return
    retainedRef.current = { generationId, market, structure }
  }, [acceptedMarket, acceptedStructure, blocked, metadataError, currentProblem, generationId, marketId, structureId,
    queryClient, authority])
  /** The retained charts, only while they belong to the live generation. */
  const retained = retainedRef.current
  const retainedCharts = retained.generationId === generationId && !fenced.current.has(generationId) ? retained : null
  /**
   * The charts the reader sees. A complete accepted pair for the current applied
   * selection wins; otherwise the last complete accepted pair stays on screen as
   * one coherent selection until its replacement pair is accepted. Only when no
   * complete pair has ever been accepted (the first load, where the structure
   * scope is allowed to fail independently) is a single accepted scope shown.
   */
  const currentMarketView: RetainedScopeResult | null = acceptedMarket
    ? { keyId: marketId, request: marketRequest, response: acceptedMarket } : null
  const currentStructureView: RetainedScopeResult | null = acceptedStructure
    ? { keyId: structureId, request: structureRequest, response: acceptedStructure } : null
  const currentPair = currentMarketView && currentStructureView
    ? { market: currentMarketView, structure: currentStructureView } : null
  const retainedPair = retainedCharts?.market && retainedCharts.structure ? retainedCharts : null
  const marketView: RetainedScopeResult | null =
    currentPair?.market ?? retainedPair?.market ?? currentMarketView
  const structureView: RetainedScopeResult | null =
    currentPair?.structure ?? retainedPair?.structure ?? currentStructureView
  // The selected measure's display label names the plotted unit (G11's Y
  // caption); it is presentation-only and never part of the query identity.
  const measureLabel = marketView?.response.context.measures.selected_label ?? null
  // The product caption copy comes from the presentation resource, never a literal.
  const captions = resolveFigureCaptions(binding.package_key)
  const figureInput = useMemo(() => ({ paletteId, dimensionMode, measureLabel, captions }), [paletteId, dimensionMode, measureLabel, captions])
  // The raw accepted structure response stays the retention/generation/query
  // identity. Every chart-facing consumer reads the presented-year projection.
  const rawStructureResponse = structureView?.response ?? null
  const marketRequestForView = marketView?.request ?? null
  const marketResponseForView = marketView?.response ?? null
  const structureRequestForView = structureView?.request ?? null
  const availableYears = availableStructureYears(rawStructureResponse)
  const resolvedActiveYear = resolveActiveStructureYear(appliedContext.profile_year, availableYears)
  const revealSyncKey = JSON.stringify([
    authority.actorId, authority.sessionRevision, generationId, mainFilterIdentity,
  ])
  const presentedYear = usePostPaintYearReveal({
    targetYear: resolvedActiveYear,
    syncKey: revealSyncKey,
    syncToken: rawStructureResponse,
  })
  const presentedStructureResponse = useMemo(
    () => (rawStructureResponse ? structureResponseForYear(rawStructureResponse, presentedYear) : null),
    [rawStructureResponse, presentedYear],
  )

  useEffect(() => {
    const current = operation.current
    if (current && (blocked || current.context !== optionContextId)) stopOption()
  }, [blocked, optionContextId, stopOption])

  useEffect(() => {
    if (!metadataError) return
    if (terminalMetadata) fenced.current.add(generationId)
    for (const pending of inFlight.current.values()) {
      if (pending.generation !== generationId) continue
      pending.controller.abort()
      void queryClient.cancelQueries({ queryKey: pending.key, exact: true })
    }
  }, [metadataError, terminalMetadata, generationId, queryClient])

  /**
   * The records the current draft may use as authority.
   *
   * Only a record whose evidence authority equals the one the draft produces now
   * is fresh; a control whose affected check is still in flight has none, and the
   * model helpers read that as `null` — pending, never a rejection.
   */
  const freshOptionEvidence = useMemo(
    () => optionControlIds
      .map((controlId) => optionEvidence[controlId])
      .filter((record): record is ManagedOptionEvidence => record !== undefined)
      .filter((record) => record.authority === optionAuthorities.get(record.controlId)?.authority),
    [optionControlIds, optionEvidence, optionAuthorities],
  )
  /**
   * The evidence gate (task 374, Tier A).
   *
   * Apply is blocked only when a required audience is missing or its validity is
   * not established under the current context, when a known-invalid value would
   * be dispatched, or when a control with a non-empty selection whose declared
   * context moved has no fresh page. A pending read for an unaffected control
   * never disables Apply; it refreshes labels and counts in the background.
   */
  const optionGate = useMemo(() => {
    const freshPages = freshOptionEvidence.map((record) => record.page)
    const audienceValidity = audienceSelectionValidity(filters, draft, freshPages)
    const affectedSelected = contextStaleOptionControls.some(
      (controlId) => controlHasSelection(draft[controlId]),
    )
    return {
      pending: audienceValidity === null || affectedSelected,
      invalidAudience: audienceValidity === false,
      invalidValues: invalidSelectionValues(filters, draft, freshPages).length > 0,
    }
  }, [contextStaleOptionControls, freshOptionEvidence, filters, draft])
  const optionEvidenceComplete = staleOptionControls.length === 0
  const optionEvidenceFailed = !!optionEvidenceQuery.error
  const overlays = optionResults
  // The accepted pages, one per control, exactly as accepted: a record for a
  // superseded context still supplies values and labels, never authority.
  const basePages = useMemo<Record<string, OptionPage>>(
    () => Object.fromEntries(Object.entries(optionEvidence).map(([id, record]) => [id, record.page])),
    [optionEvidence],
  )
  // The merged pages are a value: the filter panel's option arrays, the
  // presentation copy and every control's `options` prop are read from it, so a
  // new object per render would re-render every control on an unrelated change
  // (task 369 criterion 2).
  const pages = useMemo<Record<string, OptionPage>>(() => {
    const merged: Record<string, OptionPage> = { ...basePages }
    for (const [id, overlay] of Object.entries(overlays)) {
      if (overlay.page) merged[id] = overlay.page
      else if (overlay.search) delete merged[id]
    }
    return merged
  }, [basePages, overlays])

  /**
   * Accept one answer as evidence for exactly the controls it was asked for.
   *
   * Fencing is the one the snapshot path used: the caller has already refused a
   * superseded context, a superseded data generation and a dashboard authority
   * that is not current. The published declaration of the same response types
   * every record, so the declaration that decides invalidation is the one the
   * executed read answered.
   */
  const acceptOptionEvidence = useCallback((
    request: ManagedV2QueryRequest,
    pages: readonly OptionPage[],
    declarations: Readonly<Record<string, ManagedOptionDeclaration>>,
  ) => {
    const windows = new Map((request.options ?? []).map((window) => [window.control_id, {
      offset: window.offset, limit: window.limit, search: window.search ?? '',
    }] as const))
    const selections = draftRef.current
    setOptionDeclarations((previous) => {
      if (previous?.generationId === generationId &&
          Object.keys(previous.byControl).length === Object.keys(declarations).length &&
          Object.entries(declarations).every(([controlId, declaration]) => {
            const known = previous.byControl[controlId]
            return known === declaration || (
              Array.isArray(known) && Array.isArray(declaration) &&
              known.length === declaration.length &&
              known.every((slot, index) => slot === declaration[index])
            )
          })) {
        return previous
      }
      return { generationId, byControl: declarations }
    })
    setOptionEvidence((previous) => {
      const next: Record<string, ManagedOptionEvidence> = { ...previous }
      let changed = false
      for (const page of pages) {
        const declaration = declarations[page.control_id] ?? null
        const projection = controlContextProjection(request, declaration)
        const authority = optionAuthority(
          optionScope,
          projection,
          selections,
          page.control_id,
          page.control_id === audienceControl?.id,
        )
        const existing = next[page.control_id]
        if (existing !== undefined && existing.authority === authority.authority && existing.page === page) continue
        next[page.control_id] = {
          controlId: page.control_id,
          projection,
          contextAuthority: authority.contextAuthority,
          authority: authority.authority,
          generationId,
          window: windows.get(page.control_id) ?? { offset: 0, limit: DEFAULT_OPTION_PAGE_LIMIT, search: '' },
          page,
        }
        changed = true
      }
      return changed ? next : previous
    })
  }, [generationId, optionScope, audienceControl])

  // One scoped answer becomes authority for its own controls: the first mount's
  // read writes every record, an edit's scoped read writes the controls it asked
  // for and leaves every other record untouched.
  useEffect(() => {
    const data = optionEvidenceQuery.data
    if (!data || optionEvidenceRequest === null) return
    if (frameRef.current.optionReadId !== optionEvidenceId) return
    if (!ownsDashboardAuthority(queryClient, authority)) return
    if (managedGenerationSignature(data.generation) !== generationId) return
    acceptOptionEvidence(
      optionEvidenceRequest,
      data.options,
      optionDeclarationsFrom(data.context.controls),
    )
  // The read id, the request and the response are the transitions.
  }, [optionEvidenceQuery.data, optionEvidenceRequest, optionEvidenceId, generationId,
    queryClient, authority, acceptOptionEvidence])

  // Feed the model the fresh per-control records. The record the model stores
  // names this exact draft; a control whose declared context moved and has a
  // selected value is not fresh, so the view keeps Apply blocked until its read
  // answers, while an unaffected background refresh never blocks it.
  useEffect(() => {
    if (!ownsDashboardAuthority(queryClient, authority)) return
    if (freshOptionEvidence.length === 0) return
    applyValidity(
      freshOptionEvidence.map((record) => record.page),
      (current) => freshOptionEvidence.every((record) => optionAuthority(
        optionScope,
        record.projection,
        current,
        record.controlId,
        record.controlId === audienceControl?.id,
      ).authority === record.authority),
      freshOptionEvidence.map(({ controlId, authority: recordAuthority, generationId: recordGeneration }) => ({
        controlId, authority: recordAuthority, generationId: recordGeneration,
      })),
    )
  }, [freshOptionEvidence, applyValidity, optionScope, queryClient, authority, audienceControl])

  // Options-first restore: the saved audience reaches `applied` only after its own
  // fresh record reports it valid. A missing or invalid one clears the selector
  // and waits for an explicit choice and Apply.
  useEffect(() => {
    if (!restorePending || optionGate.pending) return
    const freshPages = freshOptionEvidence.map((record) => record.page)
    const validity = audienceSelectionValidity(filters, draft, freshPages)
    if (validity === null) return
    if (!validity) {
      setAudienceRejected(true)
      controls.settleRestore(false)
      return
    }
    // A value the evidence still reports invalid is never admitted: the pruned
    // context is revalidated first, and the restore settles on its evidence.
    if (optionGate.invalidValues) return
    setAudienceRejected(false)
    controls.settleRestore(true)
  // `settleRestore` is stable; the gate and the fresh evidence are the transitions.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restorePending, optionGate, freshOptionEvidence, filters, draft])

  function fetchOptions(controlId: string, offset: number, search: string): Promise<void> {
    // Option paging and search are their own reads: they do not depend on any
    // chart response, so the panel stays usable before, during and after a
    // chart read or an Apply.
    if (blocked || fenced.current.has(generationId) || !ownsDashboardAuthority(queryClient, authority)) {
      return Promise.resolve()
    }
    stopOption()
    const context = optionContextId
    const authorityKey = optionAuthoritiesRef.current.get(controlId)?.displayAuthority ?? ''
    const request = optionRequest(draft, [{ ...option(controlId), offset, ...(search ? { search } : {}) }])
    const key = managedV2OptionPageQueryKey(dashboardId, scopedAuthority, request)
    const pending: V2OptionOperation = { controlId, context, authority: authorityKey, search, offset, key,
      controller: new AbortController() }
    operation.current = pending
    setActiveOperation(pending)
    // A next page continues the page already displayed. A refresh of the very
    // term on screen — the reissue a context change issues — also keeps that page
    // until its response arrives, so the panel is not blanked while it is in
    // flight. A genuinely new term has no displayed page of its own and replaces
    // the list exactly as before.
    const displayed = overlays[controlId]
    const prior = offset > 0 ? pages[controlId]
      : displayed?.search === search ? displayed.page : undefined
    const updateResult = (result: V2OptionResult) => dispatchOptionCache({
      type: 'result', context, searchText: optionSearchTextRef.current, controlId, result,
    })
    updateResult({ context, authority: authorityKey, search, page: prior })
    const admitted = () => {
      const live = frameRef.current
      return operation.current === pending && !pending.controller.signal.aborted && !live.blocked &&
        pending.context === live.optionContextId &&
        pending.authority === (optionAuthoritiesRef.current.get(controlId)?.displayAuthority ?? '') &&
        ownsDashboardAuthority(queryClient, authority)
    }
    // The returned promise settles with this operation, so the retained-term pass
    // below can re-issue several controls one after another instead of fanning
    // out concurrent option operations that `stopOption()` would abort.
    return queryClient.fetchQuery({ queryKey: key, staleTime: 0, retry: false,
      queryFn: ({ signal }) => execute(request, key, signal, pending),
    }).then((data) => {
      if (!admitted()) return
      const [page] = data.options
      const values = new Map((prior?.values ?? []).map((value) => [value.value, value]))
      for (const value of page.values) values.set(value.value, value)
      const merged = { ...page, values: [...values.values()] }
      updateResult({ context, authority: authorityKey, search, page: merged })
    }).catch(() => {
      if (admitted()) updateResult({ context, authority: authorityKey, search, page: prior, failedOffset: offset })
    }).finally(() => {
      if (operation.current === pending) {
        operation.current = null
        setActiveOperation(null)
      }
    })
  }
  const fetchOptionsRef = useRef(fetchOptions)
  fetchOptionsRef.current = fetchOptions

  /**
   * Refresh the display pages an edit moved, one at a time.
   *
   * Two page reads are display-only and never block Apply (task 374): the edited
   * multiselect's own page (its candidate list excludes its own selection), and a
   * retained search term whose control's page context moved. The pass is bounded
   * and sequential because `fetchOptions` owns the one option operation, and it
   * is triggered by the authority map or the edit signal — never by its own
   * overlay writes, which would abort the pass it is running.
   */
  const lastRefreshAuthorities = useRef<Map<string, ManagedOptionAuthority> | null>(null)
  const refreshRun = useRef(0)
  const optionResultsRef = useRef(optionResults)
  optionResultsRef.current = optionResults
  useEffect(() => {
    const scheduled = pageRefreshFor !== null
    if (!scheduled && lastRefreshAuthorities.current === optionAuthorities) return
    lastRefreshAuthorities.current = optionAuthorities
    if (scheduled) setPageRefreshFor(null)
    if (blocked || fenced.current.has(generationId)) return
    const current = optionAuthoritiesRef.current
    const results = optionResultsRef.current
    const revalidating = contextStaleOptionControls.length > 0
    const targets = optionControlIds.filter((controlId) => {
      // The edited control's own page is one scoped read when the edit moves no
      // declared context; when it does, the revalidation read is the edit's one
      // request and its selected values are re-merged into the list meanwhile.
      if (controlId === pageRefreshFor) return !revalidating
      const term = optionSearchTextRef.current[controlId] ?? ''
      return term.length > 0 &&
        (results[controlId] === undefined ||
          results[controlId].authority !== current.get(controlId)?.displayAuthority)
    })
    if (targets.length === 0) return
    const run = ++refreshRun.current
    void (async () => {
      for (const controlId of targets) {
        if (run !== refreshRun.current) return
        await fetchOptionsRef.current(controlId, 0, optionSearchTextRef.current[controlId] ?? '')
      }
    })()
  }, [optionAuthorities, pageRefreshFor, optionControlIds, contextStaleOptionControls, blocked, generationId])

  // The draft edit handler is stable: every control holds it, so a new identity
  // per render would re-render the whole panel on any draft change (task 369
  // criterion 2). It reads the current draft, accepted pages and option context
  // through refs written every render, exactly as the option callbacks do.
  const labelScope = selectionLabelScope(authority, dashboardId, generationId)
  const acceptedPagesRef = useRef<readonly OptionPage[]>([])
  const setSelection = controls.setSelection
  const commitProfileYear = controls.commitProfileYear
  const handleChange = useCallback((id: string, value: ManagedControlValue) => {
    const draft = draftRef.current
    // Capture the newly selected value's accepted label before the selection
    // replace the option context. In the same commit the new context has no
    // accepted snapshot, so `basePages` can only carry the retained pages and
    // the retention effect below could never offer this value a label — exactly
    // the blank control when the replacement read fails or is still in flight.
    // The capture reads the same accepted pages and selection shape the effect
    // uses and writes presentation labels only, into the same scope-keyed
    // container the effect prunes.
    const captured = captureSelectedLabels(acceptedPagesRef.current, filters, { ...draft, [id]: value })
    if (Object.keys(captured).length > 0) {
      setRetainedLabels((previous) => retainSelectionLabels(previous, labelScope, captured))
    }
    // An explicit audience choice replaces any rejected saved value.
    if (audienceControl && id === audienceControl.id) setAudienceRejected(false)
    // A main-filter edit only mutates the draft; it never dispatches a chart
    // read. Its revalidation request is derived from the published declarations
    // (the controls whose context the edit moved). A multiselect additionally
    // needs its own page re-read for display, because its candidate list excludes
    // its own selection; that read never blocks Apply (task 374). The profile year
    // is the one exception: it commits its own applied slot immediately and
    // selects from the loaded all-years structure payload (no chart read, no
    // market read, no Apply click) while the other draft edits stay pending.
    const edited = filters.find((control) => control.id === id)
    if (operation.current) stopOption()
    setApplyNotice(null)
    setPageRefreshFor(
      edited?.kind === 'multiselect' && edited.options_from_data !== false ? id : null,
    )
    if (yearControl && id === yearControl.id) {
      commitProfileYear(value)
    } else {
      setSelection(id, value)
    }
  }, [filters, labelScope, audienceControl, yearControl, stopOption, commitProfileYear, setSelection])
  const hasMoreOptions = useMemo<Record<string, boolean>>(() => {
    const more: Record<string, boolean> = {}
    for (const page of Object.values(pages)) {
      more[page.control_id] = page.offset + page.limit < page.total_count
    }
    return more
  }, [pages])
  const acceptedPages = useMemo(() => Object.values(pages), [pages])
  acceptedPagesRef.current = acceptedPages
  const acceptedValidValues = useMemo<Record<string, string[]>>(
    () => Object.fromEntries(
      acceptedPages
        .filter((page) => (page.validity?.valid.length ?? 0) > 0)
        .map((page) => [page.control_id, [...(page.validity?.valid ?? [])]] as const),
    ),
    [acceptedPages],
  )
  /**
   * The accepted page labels currently on offer, computed only for selected
   * values that left their page. `acceptedSelectionLabels` reports real,
   * page-supplied labels; the controls add a row value's own text themselves.
   */
  const currentSelectionLabels = useMemo<Record<string, Record<string, string>>>(
    () => Object.fromEntries(
      Object.entries(draft).flatMap(([controlId, value]) => {
        const values = Array.isArray(value) ? value
          : typeof value === 'string' || typeof value === 'number' ? [String(value)] : []
        const labels = acceptedSelectionLabels(filters, controlId, acceptedPages, values)
        return Object.keys(labels).length > 0 ? [[controlId, labels] as const] : []
      }),
    ),
    [filters, acceptedPages, draft],
  )
  const [retainedLabels, setRetainedLabels] = useState<ManagedRetainedSelectionLabels>(
    () => ({ scope: labelScope, labels: {} }),
  )
  // The functional update returns the previous object when nothing changed, so
  // this settles after one pass instead of re-rendering on every commit.
  useEffect(() => {
    setRetainedLabels((previous) => {
      const merged = retainSelectionLabels(previous, labelScope, currentSelectionLabels)
      const labels = pruneSelectionLabels(merged.labels, draft)
      if (merged.scope === previous.scope && sameSelectionLabels(labels, previous.labels)) return previous
      return { scope: merged.scope, labels }
    })
  }, [labelScope, currentSelectionLabels, draft])
  // Retained labels are read only under the scope that produced them, so an actor,
  // dashboard or data-generation change never carries a presentation label.
  const selectedLabels = retainedLabels.scope === labelScope ? retainedLabels.labels : NO_SELECTED_LABELS
  // The option callbacks are stable: they read the current pages, overlays and
  // terms through refs (written every render), so a control that did not change
  // keeps the same handler identity and can bail out of the parent's re-render
  // (task 369 criterion 2).
  const pagesRef = useRef(pages)
  pagesRef.current = pages
  const overlaysRef = useRef(overlays)
  overlaysRef.current = overlays
  const onSearchOptions = useCallback((id: string, search: string) => {
    if (Array.from(search).length > MAX_VALUE_LENGTH) return
    setOptionSearchText((previous) => previous[id] === search ? previous : { ...previous, [id]: search })
    if (search !== (overlaysRef.current[id]?.search ?? '')) void fetchOptionsRef.current(id, 0, search)
  }, [])
  const onLoadMoreOptions = useCallback((id: string) => {
    const page = pagesRef.current[id]
    // The next page continues the control's retained term, which the context
    // change cannot clear: the overlay that carried it is gone by then.
    if (page) void fetchOptionsRef.current(id, page.offset + page.limit, optionSearchTextRef.current[id] ?? '')
  }, [])
  const onRetryOptions = useCallback((id: string) => {
    const overlay = overlaysRef.current[id]
    if (overlay?.failedOffset !== undefined) void fetchOptionsRef.current(id, overlay.failedOffset, overlay.search)
  }, [])
  const busyControlId = activeOperation && activeOperation.context === optionContextId
    ? activeOperation.controlId
    : null
  const optionErrors = useMemo(
    () => Object.fromEntries(Object.entries(overlays).filter(([, result]) => result.failedOffset !== undefined)
      .map(([id]) => [id, 'Could not load options. Try again.'])),
    [overlays],
  )
  const optionActions = useMemo<ManagedOptionActions>(() => ({
    entityScopeV2: true,
    // The typed search text survives a draft-context change that clears the
    // cached page results, so a check never discards the reader's input.
    optionSearch: optionSearchText,
    onSearchOptions,
    onLoadMore: onLoadMoreOptions,
    onRetryOptions,
    busyControlId,
    optionErrors,
    hasMoreOptions,
    optionActionsDisabled: blocked,
  }), [optionSearchText, onSearchOptions, onLoadMoreOptions, onRetryOptions, busyControlId, optionErrors,
    hasMoreOptions, blocked])

  /**
   * The callable data-write fence, bound to this dashboard's authority.
   *
   * The seam's caller (023/024) supplies the scoped bodies it needs re-read;
   * the fence never guesses a selection. Binding the dashboard and authority
   * here keeps the caller from restating them and from fencing another scope.
   */
  const dataWriteFence: ManagedDataWriteFence = useMemo(() => ({
    refreshAfterBatch: (call) => refreshAfterBatch(queryClient, { ...call, dashboardId, authority: scopedAuthority }),
    acceptClearResult: (call) => acceptClearResult(queryClient, { ...call, dashboardId, authority: scopedAuthority }),
    reconcileCurrentData: (call) => reconcileCurrentData(queryClient, { ...call, dashboardId, authority: scopedAuthority }),
  }), [queryClient, dashboardId, scopedAuthority])

  // One batch lane per mounted actor and dashboard (024). The lane lives beside
  // the dialog, so hiding the dialog pauses observation instead of disposing it.
  const { controller: batchController, readWriteIntent, reloadCapabilities } = useManagedBatchLane({
    scope: { actorId: authority.actorId, sessionRevision: authority.sessionRevision, dashboardId },
  })

  const failed = currentProblem?.failure ?? detailFailure ?? (marketQuery.error || (marketRequest.audience && structureQuery.error)
    ? classifyManagedQueryError(marketQuery.error ?? structureQuery.error) : null)
  const loading = currentProblem?.recovering || marketQuery.isLoading || (!!marketRequest.audience && structureQuery.isLoading)
  const result: ManagedDashboardQueryResult = {
    generation: marketView?.response.generation ?? structureView?.response.generation ?? null,
    coverage: marketView?.response.coverage ?? structureView?.response.coverage ?? null,
    status: currentProblem?.recovering ? ManagedDashboardQueryLifecycle.LOADING : blocked || failed
      ? ManagedDashboardQueryLifecycle.ERROR : loading ? ManagedDashboardQueryLifecycle.LOADING
        : marketView && structureView ? ManagedDashboardQueryLifecycle.READY : ManagedDashboardQueryLifecycle.EMPTY,
    failureKind: failed,
  }
  const dataStatus = dashboard.config.package_data_state?.status ?? null
  // The 024 controls are mounted by the shell, beside whatever node the host
  // already contributes (the 008/011 export actions stay untouched).
  const dataActions = batchController === null ? null : (
    <ManagedDashboardActions
      permission={dashboard.permission}
      dashboardId={dashboardId}
      dashboardName={dashboard.name}
      actorId={authority.actorId}
      sessionRevision={authority.sessionRevision}
      controller={batchController}
      fence={dataWriteFence}
      dataStatus={dataStatus}
      storage={sessionStorage}
      readWriteIntent={readWriteIntent}
      onReloadCapabilities={reloadCapabilities}
    />
  )
  const actions = typeof headerActions === 'function' ? headerActions({
    dashboard, query: result, dataStatus, fence: dataWriteFence, dataActions,
  }) : headerActions
  const displayYear = structureView ? resolvedActiveYear : null
  // The display selections are a value: every control reads its own entry from
  // this object, so a new wrapper per render would re-render the whole panel on
  // an unrelated change (task 369 criterion 2).
  const displaySelections = useMemo(
    () => (yearControl && draft[yearControl.id] == null && displayYear != null
      ? { ...draft, [yearControl.id]: displayYear } : draft),
    [yearControl, draft, displayYear],
  )
  const dataPublished = dashboard.config.package_data_state != null &&
    dashboard.config.package_data_state.published_revision != null
  const draftAudience = normalizeManagedV2Context(binding, draft).audience
  const audienceSelected = !audienceControl ||
    (typeof draftAudience === 'string' && draftAudience.length > 0)
  /** The retained charts are what the reader still sees while a replacement loads. */
  const retainedVisible = !!marketView || !!structureView
  /** An accepted replacement for the current applied selection is still loading. */
  const chartsUpdating = chartReadable && !failed &&
    (marketQuery.isFetching || (!!marketRequest.audience && structureQuery.isFetching))
  /**
   * Retry exactly the scopes whose current-key read failed.
   *
   * The scope set is read from the failed queries themselves, so a structure-only
   * failure retries the structure scope only and a two-scope failure retries the
   * pair, without guessing from the draft.
   */
  const retryFailedApply = () => {
    const failedKeys: QueryKey[] = []
    if (marketQuery.error) failedKeys.push(marketKey)
    if (marketRequest.audience && structureQuery.error) failedKeys.push(structureKey)
    for (const queryKey of failedKeys) void queryClient.refetchQueries({ queryKey, exact: true })
  }
  /**
   * The single Apply affordance for the whole filter panel.
   *
   * It is disabled until the option snapshot for the very draft context is
   * accepted (pending validity) and a required audience is present. `pending`
   * names the validity check only; a chart update never claims to be checking
   * filters. A refusal is surfaced instead of silently doing nothing.
   *
   * The object and its handlers are stable across a draft edit (task 369
   * criterion 2): the panel re-renders for its own state, and only the values
   * that really changed may reach a control.
   */
  const applySelections = controls.apply
  const discardSelections = controls.discard
  const onApply = useCallback(() => {
    // An Apply owns the scope: an option search, page turn or re-issue in flight
    // is display-only for a draft the Apply is about to commit, so it is aborted
    // and its settlement admits the chart pair. A draft edit aborts it the same
    // way; the panel is re-issued by the reader's next interaction.
    stopOption()
    setApplyNotice(managedApplyOutcomeNotice(applySelections()))
  }, [applySelections, stopOption])
  const onDiscard = useCallback(() => {
    setApplyNotice(null)
    discardSelections()
  }, [discardSelections])
  const applyAction = useMemo<ManagedApplyAction>(() => ({
    dirty: controls.dirty,
    disabled: !audienceSelected || optionGate.pending || optionGate.invalidAudience || optionGate.invalidValues,
    pending: optionGate.pending,
    notice: applyNotice,
    onApply,
    onDiscard,
  }), [controls.dirty, audienceSelected, optionGate, applyNotice, onApply, onDiscard])
  const visibleGeneration = marketView && structureView &&
    managedGenerationSignature(marketView.response.generation) === generationId &&
    managedGenerationSignature(structureView.response.generation) === generationId
    ? marketView.response.generation : null
  /**
   * The accepted capture source for the chart PNG/PDF actions.
   *
   * It is derived from the exact `{request, response, generation}` tuples the
   * visible charts belong to, so a retained pair exports the retained selection
   * and a generation change leaves nothing to capture. Both accepted responses
   * must belong to the live generation.
   *
   * The object is memoised (task 369): it used to be a fresh literal on every
   * render, which defeated the card-level `memo` for every chart. It is keyed on
   * the live authority primitives, the dashboard, the binding, the data
   * generation, the palette, the accepted market request/response, the accepted
   * structure request and the memoised presented-year structure response —
   * everything the exported selection is made of — so a draft edit, a palette-
   * independent notice or any other unrelated parent state change keeps the same
   * capture, and an Apply, an accepted response or a revealed year produces
   * exactly one new one.
   */
  const authorityActorId = authority.actorId
  const authoritySessionRevision = authority.sessionRevision
  const exportCapture = useMemo<ManagedExportCaptureInput | null>(() => {
    if (blocked || currentProblem || metadataError || !visibleGeneration || !marketRequestForView ||
        !marketResponseForView || !structureRequestForView || !presentedStructureResponse ||
        !marketRequestForView.audience ||
        !sameChartSelection(marketRequestForView, structureRequestForView) ||
        !ownsDashboardAuthority(queryClient, {
          actorId: authorityActorId, sessionRevision: authoritySessionRevision,
        })) {
      return null
    }
    return {
      actorId: authorityActorId,
      sessionRevision: authoritySessionRevision,
      dashboardId,
      binding,
      generation: visibleGeneration,
      market: marketRequestForView,
      structure: structureRequestForView,
      marketResponse: marketResponseForView,
      structureResponse: presentedStructureResponse,
      paletteId,
    }
  }, [blocked, currentProblem, metadataError, visibleGeneration, marketRequestForView, marketResponseForView,
    structureRequestForView, presentedStructureResponse, binding, dashboardId,
    authorityActorId, authoritySessionRevision, queryClient, paletteId])
  const exportCaptureRef = useRef<ManagedExportCaptureInput | null>(null)
  exportCaptureRef.current = exportCapture
  const readExportCapture = useCallback(() => exportCaptureRef.current, [])
  const exportCaptureReady = exportCapture !== null
  const measureCatalog = marketView?.response.context.measures.catalog ?? binding.snapshot.metrics.measures
  const pdf = useManagedDashboardPdfAction({ binding, capture: exportCapture })
  // The caption names the applied selection the visible charts were accepted
  // for, never the draft. Once the replacement is accepted it names the new one.
  const captionRequest = marketView?.request ?? marketRequest
  const presentation = resolveV2DashboardPresentation({
    packageKey: binding.package_key,
    filters,
    optionPages: pages,
    request: captionRequest,
    measureCatalog,
    selectedMeasureLabel: marketView?.response.context.measures.selected_label,
  })
  /** The applied selection a pending chart update is producing, for the indicator. */
  const appliedSummary = v2SelectionSummary({
    packageKey: binding.package_key,
    filters,
    optionPages: pages,
    request: marketRequest,
    measureCatalog: binding.snapshot.metrics.measures,
  })
  // The observed range is a value: it is a prop of the period control, so a new
  // object per render would re-render that control on every parent change.
  const observedRange = useMemo(() => observedRangeFrom(marketView?.response), [marketView?.response])
  const filterProps = {
    filters: presentation.filters, selections: displaySelections, onChange: handleChange, optionPages: presentation.optionPages,
    invalidByControl: NO_INVALID_VALUES, measureCatalog,
    observedRange, selectedLabels, acceptedValidValues, apply: applyAction, ...optionActions,
  }
  const paletteLabel = binding.package_key === 'theiss' ? theissV2Presentation.chartPalette : 'Chart palette'
  const paletteControl = (
    <FormControl size="small" sx={{ width: { xs: '100%', sm: 235 } }}>
      <InputLabel id={paletteLabelId}>{paletteLabel}</InputLabel>
      <Select labelId={paletteLabelId} label={paletteLabel} value={paletteId}
        onChange={(event) => setPaletteId(saveManagedChartPalette(event.target.value))}>
        {CHART_PALETTE_IDS.map((id) => (
          <MenuItem key={id} value={id}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <span>{`${id} — ${CHART_PALETTES[id].name}`}</span>
              <Stack direction="row" spacing={0.25} aria-hidden="true">
                {CHART_PALETTES[id].brand.slice(0, 3).map((color) => (
                  <Box key={color} sx={{ width: 8, height: 8, bgcolor: color, borderRadius: '50%' }} />
                ))}
              </Stack>
            </Stack>
          </MenuItem>
        ))}
      </Select>
    </FormControl>
  )
  // The visible chart rows and the geometry derived from them are memoised on
  // the accepted responses (task 369): their identities are what every chart
  // card's figure input is keyed on, so recomputing them on an unrelated parent
  // render would re-plot every chart even though nothing analytical changed.
  // Structure charts read the presented-year projection; the raw all-years
  // response remains the accepted retention/query identity.
  const results = useMemo(() => {
    const rows = new Map<string, { chart: ChartResult; response: DashboardPackageQueryResponse }>()
    for (const chart of marketResponseForView?.charts ?? []) rows.set(chart.chart_id, { chart, response: marketResponseForView! })
    for (const chart of presentedStructureResponse?.charts ?? []) rows.set(chart.chart_id, { chart, response: presentedStructureResponse! })
    return rows
  }, [marketResponseForView, presentedStructureResponse])
  // Task 160 repair: one shared frame per paired section so the group gutters,
  // reserved top band and row pitch align across the two figures.
  const chartDefinitions = useMemo(
    () => new Map(binding.snapshot.charts.map((definition) => [definition.id, definition] as const)),
    [binding],
  )
  const segments = useMemo(() => new Map([...(marketResponseForView?.charts ?? []), ...(presentedStructureResponse?.charts ?? [])]
    .map((chart) => [chart.chart_id, chart.segment_order ?? []] as const)), [marketResponseForView, presentedStructureResponse])
  const pairSources = useMemo(() => new Map([...results].map(([id, row]) => [id, {
    result: {
      chart_id: id, groups: row.chart.groups, segment_order: segments.get(id) ?? [], annotations: row.chart.annotations,
    },
    definition: chartDefinitions.get(id),
  }] as const)), [results, segments, chartDefinitions])
  // The paired geometry is derived from the REAL measured card width, so a narrow
  // card wraps its labels more instead of spending a constant column of its slot.
  // The renderer's own measured content-host width is the single width witness
  // (task 160g): the very `contentRect` the figure is compiled at, keyed by the
  // declared chart id. A pair is then resolved from ITS OWN members, never from a
  // card box or from another section's grid.
  const pairFrames = useMemo(
    () => pairFramesFor(binding.snapshot.layout, pairSources, MANAGED_SCREEN_FIGURE_TYPE,
      (chartId) => contentWidths[chartId]),
    [binding, pairSources, contentWidths],
  )
  // One figure input per chart, built once per figure (task 369). A paired
  // figure's legend packs across its PLOT, not the card: it hands the frame's
  // shared gutter and the section's shared Av rail text over so the figure packs
  // at that real paper width and the pair band covers both members (task 160
  // 4d8ce734). Without a frame nothing is added. A member that draws no rail keeps
  // the `20` px band and therefore packs the slightly wider paper.
  //
  // Each chart keeps its previous figure while its OWN inputs are identical: an
  // accepted response for one scope must not hand the other scope's cards a new
  // figure and re-plot them, because nothing about them changed.
  const figureCache = useRef<Map<string, CachedFigureInput>>(new Map())
  const chartFigures = useMemo(() => {
    const previous = figureCache.current
    const cache = new Map<string, CachedFigureInput>()
    const figures = new Map<string, ManagedV2FigureInput>()
    for (const [id, row] of results) {
      const definition = chartDefinitions.get(id)
      if (definition === undefined) {
        figures.set(id, figureInput)
        continue
      }
      const frame = pairFrames.get(id) ?? null
      const drawsRail = drawsDurationRail(definition, row.chart)
      const cached = previous.get(id)
      const figure = cached !== undefined && cached.base === figureInput &&
        cached.frame === frame && cached.drawsRail === drawsRail
        ? cached.figure
        : pairedFigureInput(figureInput, frame, drawsRail)
      cache.set(id, { base: figureInput, frame, drawsRail, figure })
      figures.set(id, figure)
    }
    figureCache.current = cache
    return figures
  }, [results, chartDefinitions, pairFrames, figureInput])
  /**
   * The stable card factory the layout calls per declared chart.
   *
   * The layout maps its sections to cards and always re-renders when its own
   * inputs change; with this callback hoisted out of the render body and every
   * card memoised, that re-render bails out at the cards whose props are
   * unchanged instead of re-plotting them (task 369). Its own identity changes
   * only when one of the values it hands a card changes.
   */
  const renderChart = useCallback((definition: PackageChartDefinition): ReactNode => {
    const row = results.get(definition.id)
    if (!row) return null
    return <ManagedChartCard chart={definition} result={row.chart}
      measureLabel={row.response.context.measures.selected_label} audience={row.chart.scope.audience}
      effectivePeriod={effectivePeriodFromScope(row.chart.scope)} referenceDate={row.response.context.reference_date}
      businessTimezone={row.response.context.business_timezone} coverage={row.response.coverage}
      v2={chartFigures.get(definition.id) ?? figureInput}
      readExportCapture={readExportCapture} exportCaptureReady={exportCaptureReady}
      onContentWidth={acceptContentWidth} />
  }, [results, chartFigures, figureInput, exportCaptureReady, readExportCapture, acceptContentWidth])
  let state: ReactNode = null
  if (blank) state = <Alert severity="warning">{UNSUPPORTED_MANAGED_CAPABILITY_MESSAGE}</Alert>
  else if (currentProblem?.recovering && !metadataError) state = <Alert severity="info">{MANAGED_LOADING_MESSAGE}</Alert>
  else if (dataIncompatible || failed?.kind === 'data_incompatible') state = <Alert severity="error">{MANAGED_DATA_INCOMPATIBLE_MESSAGE}</Alert>
  else if (failed?.kind === 'forbidden') state = <Alert severity="error">{MANAGED_ACCESS_DENIED_MESSAGE}</Alert>
  else if (failed?.kind === 'unauthenticated') state = (
    <Alert
      severity="error"
      action={!metadataError && (marketQuery.error || (!!marketRequest.audience && structureQuery.error))
        ? <Button color="inherit" size="small" onClick={retryFailedApply}>Retry</Button>
        : undefined}
    >
      {MANAGED_SESSION_RECOVERY_MESSAGE}
    </Alert>
  )
  else if (currentProblem?.failure.kind === 'generation_conflict') state = <Alert severity="warning">{MANAGED_GENERATION_CONFLICT_MESSAGE}</Alert>
  else if (failed) state = (
    <Alert
      severity="error"
      data-testid="managed-apply-error"
      action={!currentProblem && !metadataError &&
        (marketQuery.error || (!!marketRequest.audience && structureQuery.error))
        ? <Button color="inherit" size="small" onClick={retryFailedApply}>Retry</Button>
        : undefined}
    >
      {retainedVisible && (
        <Typography variant="body2" component="span" sx={{ display: 'block' }}>{MANAGED_APPLY_FAILED_MESSAGE}</Typography>
      )}
      <Typography variant="body2" component="span">{MANAGED_QUERY_FAILED_MESSAGE}</Typography>
    </Alert>
  )
  // The four distinct pre-chart states, in the order a user meets them: no
  // published data, no option authority because the option read failed, no
  // choice, then an affected validity check still in flight.
  else if (!dataPublished) state = <Alert severity="info">{MANAGED_NO_PUBLISHED_DATA_MESSAGE}</Alert>
  else if (optionEvidenceFailed && !optionEvidenceComplete) state = (
    <Alert
      severity="error"
      data-testid="managed-options-error"
      action={<Button color="inherit" size="small" onClick={() => { void optionEvidenceQuery.refetch() }}>Retry</Button>}
    >
      {MANAGED_OPTIONS_FAILED_MESSAGE}
    </Alert>
  )
  else if (audienceRejected) state = <Alert severity="warning">{MANAGED_INVALID_AUDIENCE_MESSAGE}</Alert>
  else if (!audienceSelected) state = <Alert severity="info">{MANAGED_AUDIENCE_REQUIRED_MESSAGE}</Alert>
  else if (loading) state = <Alert severity="info">{MANAGED_LOADING_MESSAGE}</Alert>
  else if (optionGate.pending) state = <Alert severity="info">{MANAGED_VALIDITY_PENDING_MESSAGE}</Alert>

  if (!owned) return <Alert severity="error">{MANAGED_ACCESS_DENIED_MESSAGE}</Alert>
  // The action panel is its own region between the dashboard header and the
  // filters: the gray filter section owns the fields, Apply and Discard alone,
  // and the page spacing tokens leave a visible gap above and below this row.
  const actionPanel = (
    <Stack data-testid="managed-actions-panel"
      direction={{ xs: 'column', sm: 'row' }} sx={{ justifyContent: 'space-between', alignItems: 'center', gap: 1 }}>
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', alignItems: 'center' }}>
        {actions}
        {dataActions}
        <ManagedDashboardPdfAction action={pdf} />
      </Stack>
      {paletteControl}
    </Stack>
  )
  // Original criterion: 12-16 px at 1366, 20-24 px at 1920. MUI 1 unit = 8 px,
  // so xs 1.5 = 12 px (< 1200), lg 2 = 16 px (1200-1535, i.e. 1366) and
  // xl 3 = 24 px (>= 1536, i.e. 1920); narrow stays inside the viewport.
  return <Stack sx={{ p: { xs: 1.5, lg: 2, xl: 3 }, overflowX: 'hidden' }} spacing={2}>
    {!blocked && actionPanel}
    {!blocked && <ManagedDashboardFilters {...filterProps} topFilterIds={binding.snapshot.layout.top_filter_ids} />}
    {blocked && <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ justifyContent: 'flex-end', gap: 1, flexWrap: 'wrap' }}>
      {actions}
      {dataActions}
      <ManagedDashboardPdfAction action={pdf} />
    </Stack>}
    {!blocked && <Typography component="p" title={presentation.summary} sx={{ fontSize: { xs: 20, xl: 24 }, fontWeight: 700, overflowWrap: 'anywhere' }}>
      {presentation.summary}
    </Typography>}
    {!blocked && retainedVisible && chartsUpdating && (
      <Alert severity="info" data-testid="managed-charts-updating">
        {managedChartsUpdatingMessage(appliedSummary)}
      </Alert>
    )}
    {state}
    {!blocked && <ManagedDashboardLayout {...filterProps} layout={binding.snapshot.layout} charts={binding.snapshot.charts}
      renderChart={renderChart} />}
  </Stack>
}

export function ManagedDashboardView(props: ManagedDashboardViewProps) {
  const binding = props.dashboard.config.package_binding
  if (!binding || !isManagedV2(binding)) {
    return <ManagedV1DashboardView key={`${props.dashboardId}:${binding?.fingerprint ?? ''}`} {...props} />
  }
  if (!props.authority) return <Alert severity="error">{MANAGED_ACCESS_DENIED_MESSAGE}</Alert>
  const key = JSON.stringify([props.dashboardId, props.authority.actorId, props.authority.sessionRevision])
  return <ManagedV2DashboardView key={key} {...props} authority={props.authority} />
}