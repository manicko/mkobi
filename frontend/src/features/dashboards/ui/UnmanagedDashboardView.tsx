import { useCallback, useMemo, useState, lazy, Suspense } from 'react'
import { useParams, useLocation } from 'react-router-dom'
import {
  Typography,
  CircularProgress,
  Alert,
  Button,
  Grid,
  Paper,
  Stack,
} from '@mui/material'
import { useDashboard, useAggregatedData, useInvalidateDashboard } from '../api/dashboardApi'
import { DashboardFilters } from './DashboardFilters'
import { sameFilterState } from './filterStaging'
import { ChartRenderer } from './charts/ChartRenderer'
import { SkeletonChart } from './charts/SkeletonChart'
import {
  DASHBOARD_MEASURE_ABSENT_MESSAGE,
  MEASURE_ABSENT_MESSAGE,
  NO_CHARTS_MESSAGE,
  DashboardDataState,
  GraphRenderState,
  classifyDashboard,
  classifyGraph,
  hasAbsentMeasure,
  resolveMeasureColumns,
} from './charts/chartStates'
import { STALE_DATA_MESSAGE } from '../../../shared/hooks/useRetainedQueryState'
import type {
  DashboardEffectiveFilters,
  FilterDetail,
  FilterState,
  GraphDataWithConfig,
} from '../../../shared/types/api.types'
import {
  CHART_DATA_LOAD_FAILED_MESSAGE,
  DASHBOARD_LOAD_FAILED_MESSAGE,
} from '../../../shared/api/errorSurfaces'
import { formatDateTime } from '../../../shared/utils/formatDate'

const UploadModal = lazy(() =>
  import('../../upload/ui/UploadModal').then((module) => ({ default: module.UploadModal })),
)

const FILTER_STORAGE_KEY_PREFIX = 'dashboard-filters-'
const FILTER_STORAGE_VERSION = 2

/**
 * The persisted filter envelope, stored under one key per dashboard id.
 *
 * A bare value map cannot distinguish "nothing was ever saved" from "the user
 * pressed Reset", so the envelope records the distinction explicitly:
 *
 * - absent (no entry) means "no restore was requested" — a first visit or a
 *   deliberate no-restore navigation — and seeds the served defaults;
 * - ``cleared: true`` means the user reset the panel and no default may be
 *   resurrected on reload;
 * - ``cleared: false`` restores the recorded ``values`` (valid entries only),
 *   then fills any remaining eligible field from its declared default.
 *
 * The version guard means an entry written by an older shape is treated as
 * absent rather than misread as a selection map.
 */
interface PersistedFilters {
  v: typeof FILTER_STORAGE_VERSION
  cleared: boolean
  values: FilterState
}

// Helper to get filter storage key for a dashboard
function getFilterStorageKey(dashboardId: string | undefined): string | null {
  if (!dashboardId) return null
  return `${FILTER_STORAGE_KEY_PREFIX}${dashboardId}`
}

/**
 * Reads the `preserveFilters` flag from router location state.
 *
 * `useLocation().state` is `any` in react-router v6, so the value is narrowed
 * here rather than read as `any`. Absent or non-boolean values preserve filters.
 */
function shouldPreserveFilters(state: unknown): boolean {
  if (typeof state !== 'object' || state === null) return true
  return (state as { preserveFilters?: unknown }).preserveFilters !== false
}

/**
 * Narrows an unknown restored value to a usable `FilterState` entry.
 *
 * `loadPersistedFilters` runs as a `useState` initializer, before
 * `useDashboard` resolves, so it cannot consult the declared filter types. It
 * can still decide the one case that is unambiguous from the value alone: a
 * `number[]` is the retired slider's output, and a range is not evaluable, so
 * that entry is dropped. A `string[]` is ambiguous -- it is indistinguishable
 * on the wire from a legitimate two-value multiselect -- and is kept; the
 * server's by-name backstop is what resolves it. A list is admitted only when
 * **every element is a string**: a `boolean[]`, a nested array or an object
 * array serialises into the `filters` payload and is then refused by `list[str]`
 * with a 422, which renders as a dashboard-scope alert -- the defect class this
 * predicate exists to keep out. The scalar cases are unchanged.
 */
function isRestorableFilterValue(
  value: unknown
): value is FilterState[string] {
  if (Array.isArray(value)) {
    return value.every((element) => typeof element === 'string')
  }
  return (
    typeof value === 'string' ||
    typeof value === 'number' ||
    typeof value === 'boolean'
  )
}

/**
 * Maps the served effective-filter projection into the control set the filter
 * panel renders.
 *
 * The mapping is 1:1 with `definitions`: the server already normalized scalar
 * and labeled options into one model, deduped them, derived `multi` from the
 * declared type and ordered the result, so re-normalizing here would create a
 * second authority. `field` is the canonical selection key and `name` is
 * display text only; an absent name falls back to the field so a control always
 * has a label, and never changes which key the selection uses.
 *
 * A `null` projection means "no standalone control set" — a package-bound
 * dashboard, or a detail read that does not compute the projection. It is not a
 * signal to rebuild a control set from `config.filters`: that stored declaration
 * is unvalidated input, and rebuilding from it is how a second control set would
 * re-enter the client.
 */
function toFilterControls(
  projection: DashboardEffectiveFilters | null | undefined,
): FilterDetail[] {
  if (!projection) return []
  return projection.definitions.map((definition) => ({
    field: definition.field,
    name: definition.name ?? definition.field,
    type: definition.type,
    multi: definition.multi,
    source: definition.source,
    options: definition.options,
    default: definition.default,
    origins: definition.origins,
    filterId: definition.filter_id,
    // The readiness verdict is served per definition. A definition published
    // without one is ready by the wire default, never re-derived here.
    availability: definition.availability ?? 'ready',
    unavailableReason: definition.unavailable_reason ?? null,
  }))
}

/**
 * Reads the persisted envelope for a dashboard.
 *
 * When `preserveFilters` is false the entry is discarded and nothing is
 * restored; a deliberate no-restore navigation therefore seeds fresh defaults.
 * Anything that is not a valid v2 envelope — including an entry for another
 * dashboard id, a legacy raw value map, or malformed JSON — is treated as
 * "absent", so it can neither resurrect defaults nor leak another dashboard's
 * selection.
 */
function readPersistedFilters(
  dashboardId: string | undefined,
  preserve: boolean
): PersistedFilters | null {
  const storageKey = getFilterStorageKey(dashboardId)
  if (!storageKey) return null
  try {
    if (!preserve) {
      sessionStorage.removeItem(storageKey)
      return null
    }
    const saved = sessionStorage.getItem(storageKey)
    if (!saved) return null
    const parsed: unknown = JSON.parse(saved)
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return null
    const envelope = parsed as { v?: unknown; cleared?: unknown; values?: unknown }
    if (envelope.v !== FILTER_STORAGE_VERSION) return null
    if (typeof envelope.cleared !== 'boolean') return null
    if (typeof envelope.values !== 'object' || envelope.values === null || Array.isArray(envelope.values)) {
      return null
    }
    const values: FilterState = {}
    for (const [key, value] of Object.entries(envelope.values)) {
      if (isRestorableFilterValue(value)) {
        values[key] = value
      }
    }
    return { v: FILTER_STORAGE_VERSION, cleared: envelope.cleared, values }
  } catch {
    // Ignore JSON parse errors - continue with no restore requested.
    return null
  }
}

/** Writes the explicit envelope. Only a user interaction reaches this. */
function writePersistedFilters(
  dashboardId: string | undefined,
  cleared: boolean,
  values: FilterState
): void {
  const storageKey = getFilterStorageKey(dashboardId)
  if (!storageKey) return
  try {
    const envelope: PersistedFilters = { v: FILTER_STORAGE_VERSION, cleared, values }
    sessionStorage.setItem(storageKey, JSON.stringify(envelope))
  } catch {
    // Ignore storage errors
  }
}

/**
 * Derives the applied selection from the served projection and the restore
 * snapshot.
 *
 * Order: a valid restored entry for an available field wins; then each
 * remaining non-unavailable definition contributes its declared default. A
 * restored entry for an unavailable field is dropped so no key is sent, and an
 * unavailable definition never contributes a default. `default === []` is an
 * explicit clear (contributes nothing and is never replaced) and
 * `default === null` means no default is declared. A restored entry for a field
 * with no published definition is kept: the aggregate boundary stays permissive
 * for legacy keys, so dropping it would silently change a saved selection.
 *
 * The result is the *initial* request value; it is never written back until the
 * user changes something.
 */
function deriveFilterSeed(
  filters: FilterDetail[],
  restored: PersistedFilters | null
): FilterState {
  const seed: FilterState = {}
  if (restored?.cleared) return seed
  if (restored) {
    const definitions = new Map(filters.map((filter) => [filter.field, filter]))
    for (const [field, value] of Object.entries(restored.values)) {
      const definition = definitions.get(field)
      if (definition && isUnavailableFilter(definition)) continue
      seed[field] = value
    }
  }
  for (const filter of filters) {
    if (isUnavailableFilter(filter)) continue
    if (Object.prototype.hasOwnProperty.call(seed, filter.field)) continue
    const declared = filter.default
    if (declared === null || declared.length === 0) continue
    seed[filter.field] =
      filter.type === 'multiselect'
        ? declared.map((entry) => String(entry))
        : declared[0]
  }
  return seed
}

/** A definition the server published as unavailable: disabled, and never sent. */
function isUnavailableFilter(filter: FilterDetail): boolean {
  return filter.availability === 'unavailable'
}

export function UnmanagedDashboardView() {
  const { id } = useParams()
  const location = useLocation()

  // The restore snapshot is read once at mount. It is the record of what the
  // user chose; the applied selection is derived from it and is never written
  // back until the user changes something.
  const [restored] = useState<PersistedFilters | null>(() =>
    readPersistedFilters(id, shouldPreserveFilters(location.state)),
  )
  // `null` means the user has not touched the controls yet, so the derived seed
  // applies. An explicit `{}` after Reset must not fall back to the seed.
  const [userFilters, setUserFilters] = useState<FilterState | null>(null)
  const [uploadModalOpen, setUploadModalOpen] = useState(false)

  const {
    data: dashboard,
    isLoading: dashboardLoading,
    error: dashboardError,
  } = useDashboard(id || '')

  // Derive the standalone control set from the served effective-filter
  // projection.
  //
  // Built on every render this would hand the panel a fresh array of fresh
  // objects each time, defeating any memoisation downstream, so it is memoised
  // at its own boundary on the served projection — the only input it reads.
  // Conflicts travel beside the controls because a blocking conflict publishes
  // no definition at all, so it cannot ride on a control.
  const filterProjection: DashboardEffectiveFilters | null =
    dashboard?.effective_filters ?? null
  const { controls: filterDetails, conflicts: filterConflicts } = useMemo(
    () => ({
      controls: toFilterControls(filterProjection),
      conflicts: filterProjection === null ? [] : filterProjection.conflicts,
    }),
    [filterProjection],
  )
  const hasFilterPanel = filterDetails.length > 0 || filterConflicts.length > 0

  // The first request is gated on the detail projection and on the derived
  // seed. `detailReady` is true the moment a detail exists, which on warm
  // navigation is synchronous from the cache, so the gate costs no extra round
  // trip and no preliminary unfiltered request is ever issued.
  const detailReady = dashboard !== undefined
  const seed = useMemo(
    () => (detailReady ? deriveFilterSeed(filterDetails, restored) : null),
    [detailReady, filterDetails, restored],
  )
  const seeded = seed !== null

  // Applied selection: the user's choice once they have touched the controls,
  // otherwise the derived seed. Both branches are memoised so the query key is
  // stable across renders.
  const appliedFilters = useMemo<FilterState>(
    () => userFilters ?? seed ?? {},
    [userFilters, seed],
  )

  // An unavailable definition contributes no key. Stripping here, in addition to
  // disabling the control, keeps a restored or seeded value for that field out
  // of the payload while the chart keeps serving rows: the key is simply absent.
  const requestFilters = useMemo(() => {
    if (!filterDetails.some(isUnavailableFilter)) return appliedFilters
    const unavailable = new Set(
      filterDetails.filter(isUnavailableFilter).map((filter) => filter.field),
    )
    const filtered: FilterState = {}
    for (const [field, value] of Object.entries(appliedFilters)) {
      if (!unavailable.has(field)) filtered[field] = value
    }
    return filtered
  }, [appliedFilters, filterDetails])

  const {
    data: aggregatedData,
    isLoading: dataLoading,
    error: dataError,
    dataUpdatedAt,
  } = useAggregatedData(id || '', requestFilters, undefined, detailReady && seeded)
  const { invalidateDashboard, invalidateAggregatedData, invalidateFilterValues } =
    useInvalidateDashboard()

  // A user commit is the only thing that persists: the derived seed never is.
  // The panel stages edits locally, so this runs on Apply only — one commit for
  // the whole draft, never on a keystroke or a timer. A commit that changes
  // nothing writes nothing; committing an empty draft is the explicit cleared
  // state, so a reload cannot resurrect a default.
  const handleFilterChange = useCallback(
    (newFilters: FilterState) => {
      if (sameFilterState(newFilters, appliedFilters)) return
      setUserFilters(newFilters)
      writePersistedFilters(id, Object.keys(newFilters).length === 0, newFilters)
    },
    [appliedFilters, id]
  )

  if (dashboardLoading) {
    return (
      <Stack sx={{ alignItems: 'center', p: 4 }}>
        <CircularProgress />
      </Stack>
    )
  }

  if (dashboardError || !dashboard) {
    return (
      <Alert severity="error" sx={{ m: 2 }}>
        {DASHBOARD_LOAD_FAILED_MESSAGE}
      </Alert>
    )
  }

  const canEdit = ['edit', 'admin'].includes(dashboard.permission)

  const hasGraphs = aggregatedData !== undefined && aggregatedData.graphs.length > 0
  // P13: a failed *background* refetch of a query that already succeeded keeps
  // its last good `data` (the probe in `aggregated-stale-data.test.tsx` pins
  // this). That retained data is shown, marked out of date, instead of being
  // replaced by a bare failure — and the failure Alert is suppressed for it.
  const isStale =
    dataError !== null &&
    aggregatedData !== undefined &&
    aggregatedData.graphs.length > 0 &&
    dataUpdatedAt > 0
  // The empty branch is reached when no graph row stack renders: either the
  // response has no graphs, or there is no response. Both are the NO_CHARTS
  // state, so the served list -- absent or empty -- is classified the same way.
  const dashboardDataState =
    aggregatedData !== undefined
      ? classifyDashboard(aggregatedData)
      : DashboardDataState.NO_CHARTS

  return (
    <Stack sx={{ p: 3 }} spacing={2}>
      <Stack
        direction="row"
        sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 3 }}
      >
        <Typography variant="h4">{dashboard.name}</Typography>
        {canEdit && (
          <Button
            variant="contained"
            onClick={() => setUploadModalOpen(true)}
          >
            Upload Data
          </Button>
        )}
      </Stack>

      {dashboard.description && (
        <Typography variant="body1" color="text.secondary" component="p" sx={{ mb: 2 }}>
          {dashboard.description}
        </Typography>
      )}

      <Grid container spacing={2}>
        {hasFilterPanel && (
          <Grid size={{ xs: 12, md: 3 }}>
            <DashboardFilters
              filters={filterDetails}
              conflicts={filterConflicts}
              values={appliedFilters}
              onChange={handleFilterChange}
              dashboardId={id || ''}
            />
          </Grid>
        )}

        <Grid
          size={{
            xs: 12,
            md: hasFilterPanel ? 9 : 12,
          }}
        >
          {dataLoading && (
            <SkeletonChart count={dashboard.config.charts?.length ?? 1} />
          )}

          {dataError && !isStale && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {CHART_DATA_LOAD_FAILED_MESSAGE}
            </Alert>
          )}

          {isStale && (
            <Alert severity="warning" sx={{ mb: 2 }}>
              {STALE_DATA_MESSAGE.replace('{time}', formatDateTime(new Date(dataUpdatedAt)))}
            </Alert>
          )}

          {hasGraphs ? (
            <Stack spacing={2}>
              {aggregatedData.graphs.some(hasAbsentMeasure) && (
                <Alert severity="warning">{DASHBOARD_MEASURE_ABSENT_MESSAGE}</Alert>
              )}
              {aggregatedData.graphs.map((graph: GraphDataWithConfig) => (
                <Paper key={graph.graph_id} variant="outlined" sx={{ p: 2 }}>
                  <Typography variant="h6" gutterBottom>
                    {graph.name}
                  </Typography>
                  {graph.rows_truncated && (
                    <Typography
                      variant="caption"
                      color="text.secondary"
                      component="p"
                      sx={{ mb: 1 }}
                    >
                      Showing {graph.returned_rows} of {graph.total_rows}
                    </Typography>
                  )}
                  {classifyGraph(graph) === GraphRenderState.MEASURE_ABSENT && (
                    <Typography
                      variant="caption"
                      color="warning.main"
                      component="p"
                      sx={{ mb: 1 }}
                    >
                      {MEASURE_ABSENT_MESSAGE.replace(
                        '{column}',
                        // The graph is classified absent only when no resolved
                        // measure is on the rows, so the resolved columns are
                        // exactly the gap diagnostics to name.
                        resolveMeasureColumns(graph).join(', '),
                      )}
                    </Typography>
                  )}
                  <Stack sx={{ height: 400 }}>
                    <ChartRenderer graph={graph} />
                  </Stack>
                </Paper>
              ))}
            </Stack>
          ) : (
            !dataLoading &&
            !dataError && (
              <Alert severity="info">
                {dashboardDataState === DashboardDataState.NO_CHARTS
                  ? NO_CHARTS_MESSAGE
                  : null}
              </Alert>
            )
          )}
        </Grid>
      </Grid>

      <Suspense fallback={null}>
        <UploadModal
          open={uploadModalOpen}
          onClose={() => setUploadModalOpen(false)}
          dashboardId={id || ''}
          onUploadComplete={() => {
            setUploadModalOpen(false)
            if (id) {
              // One upload replaces the file all three caches describe.
              // Invalidate the aggregated data, the filter-option lists and the
              // dashboard detail through the single hook, so the three can
              // never diverge. The detail carries the per-definition filter
              // availability (readiness), which a rebuild changes: leaving it
              // cached would render the previous generation's availability.
              void invalidateDashboard(id)
              void invalidateAggregatedData(id)
              void invalidateFilterValues(id)
            }
          }}
        />
      </Suspense>
    </Stack>
  )
}
