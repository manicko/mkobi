/**
 * Typed control state for a managed dashboard.
 *
 * The managed controls are declared by the activated package snapshot
 * (``binding.snapshot.filters`` → {@link PackageFilterDefinition}) and never by
 * the retired legacy ``dashboard.config.filters`` shape. This module owns the
 * pure presentation-free parts of that state:
 *
 * - the typed value each control kind carries (select/multiselect/date_interval/
 *   segmented/number) and the deterministic request normalization derived from
 *   the declared binding/field/parameter — so no host component dispatches on a
 *   package key, chart code or control id;
 * - defaults from the frozen resource metadata (``default``/``default_policy``);
 * - persistence keyed by dashboard + definition compatibility, with
 *   generation-aware restoration and COMPLETE-relation revalidation (never
 *   page-one-only);
 * - a small debounced React hook so a drag or keystroke commits one value and a
 *   reset cancels a pending commit instead of restoring it.
 *
 * Nothing here issues a request; the request boundary in
 * ``managedDashboardApi.ts`` consumes {@link normalizeManagedContext}.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type {
  PackageBindingKind,
  PackageFilterDefinition,
} from '../../../shared/types/api.types'
import {
  PackageControlKind,
} from '../../../shared/types/enums'
import type {
  DashboardPackageQueryResponse,
  OptionPage,
  QueryDateInterval,
} from '../../../shared/types/managedDashboard.types'
import type { ManagedQueryContextInput } from '../api/managedDashboardApi'

/**
 * The request slot a declared control feeds.
 *
 * A fixed vocabulary because the accepted request model has exactly these
 * fields. A control whose binding/field/parameter resolves to none of them is an
 * unsupported reference and is surfaced as such rather than silently dropped.
 */
export const ManagedRequestSlot = {
  MEASURE: 'measure',
  AUDIENCE: 'audience',
  CATEGORY: 'category',
  ADVERTISERS: 'advertisers',
  DISPLAY_BRANDS: 'display_brands',
  DATE_INTERVAL: 'date_interval',
  PROFILE_YEAR: 'profile_year',
  ACTIVE_WEEK_THRESHOLD: 'active_week_threshold',
} as const

export type ManagedRequestSlot =
  (typeof ManagedRequestSlot)[keyof typeof ManagedRequestSlot]

/** The typed value a control selection holds; always typed, never a raw string. */
export type ManagedControlValue =
  | string
  | number
  | string[]
  | QueryDateInterval
  | null

/** All control selections addressed by declared control id. */
export type ManagedControlSelections = Record<string, ManagedControlValue>

/** The debounce delay (ms) shared by the continuous controls (dates/slider/number). */
export const MANAGED_CONTROL_DEBOUNCE_MS = 300

/** Session-storage namespace for one dashboard's typed control values. */
export function managedSelectionsStorageKey(dashboardId: string): string {
  return `mkobi-managed-filters-${dashboardId}`
}

/**
 * The declared control from the activated snapshot, or null when the filter is
 * an unsupported reference. Kept as a thin guard so the view can render the
 * unsupported state explicitly.
 */
export function declaredControls(
  filters: readonly PackageFilterDefinition[] | null | undefined,
): PackageFilterDefinition[] {
  return filters ? [...filters] : []
}

/** Whether a control shape is understood by this renderer. */
export function isSupportedControl(filter: PackageFilterDefinition): boolean {
  if (resolveRequestSlot(filter) === null) {
    return false
  }
  switch (filter.kind) {
    case PackageControlKind.SELECT:
    case PackageControlKind.MULTISELECT:
    case PackageControlKind.DATE_INTERVAL:
    case PackageControlKind.SEGMENTED:
    case PackageControlKind.NUMBER:
      return true
    default:
      return false
  }
}

/**
 * Resolve the request slot from the frozen capability fields (binding, field,
 * parameter) — never from a package key or a hardcoded control id.
 */
export function resolveRequestSlot(
  filter: PackageFilterDefinition,
): ManagedRequestSlot | null {
  const binding: PackageBindingKind = filter.binding
  const field = filter.field ?? null
  const parameter = filter.parameter ?? null

  if (binding === 'measure' || parameter === 'measure') {
    return ManagedRequestSlot.MEASURE
  }
  if (binding === 'parameter' && parameter === 'active_week_threshold') {
    return ManagedRequestSlot.ACTIVE_WEEK_THRESHOLD
  }
  if (binding === 'display_group') {
    return ManagedRequestSlot.DISPLAY_BRANDS
  }
  if (binding === 'row') {
    switch (field) {
      case 'audience':
        return ManagedRequestSlot.AUDIENCE
      case 'category':
        return ManagedRequestSlot.CATEGORY
      case 'advertiser':
        return ManagedRequestSlot.ADVERTISERS
      case 'date':
        return ManagedRequestSlot.DATE_INTERVAL
      case 'year':
        return ManagedRequestSlot.PROFILE_YEAR
      case 'brand':
        return ManagedRequestSlot.DISPLAY_BRANDS
      default:
        return null
    }
  }
  return null
}

/**
 * The default typed value for one control.
 *
 * ``default_policy`` decides the shape: ``all`` yields the empty-selection value
 * (null for a single select, ``[]`` for a multiselect); ``require_choice``
 * yields an unset single select; ``loaded_range`` yields no interval until the
 * server observed bounds arrive (never an invented period). An explicit
 * ``default`` always wins when the resource declares one.
 */
export function defaultControlValue(
  filter: PackageFilterDefinition,
): ManagedControlValue {
  switch (filter.kind) {
    case PackageControlKind.MULTISELECT: {
      if (Array.isArray(filter.default)) {
        return [...filter.default]
      }
      return []
    }
    case PackageControlKind.SEGMENTED: {
      if (typeof filter.default === 'number') {
        return filter.default
      }
      return null
    }
    case PackageControlKind.NUMBER: {
      if (typeof filter.default === 'number' && Number.isFinite(filter.default)) {
        return filter.default
      }
      return null
    }
    case PackageControlKind.DATE_INTERVAL:
      return null
    case PackageControlKind.SELECT:
    default: {
      if (typeof filter.default === 'string') {
        return filter.default
      }
      if (filter.default_policy === 'all') {
        return null
      }
      return null
    }
  }
}

/** Build the initial selection for every declared, supported control. */
export function buildInitialSelections(
  filters: readonly PackageFilterDefinition[],
): ManagedControlSelections {
  const selections: ManagedControlSelections = {}
  for (const filter of declaredControls(filters)) {
    if (!isSupportedControl(filter)) {
      continue
    }
    selections[filter.id] = defaultControlValue(filter)
  }
  return selections
}

/** True when the declared control is a date interval with a synchronized slider. */
export function isSynchronizedInterval(filter: PackageFilterDefinition): boolean {
  return (
    filter.kind === PackageControlKind.DATE_INTERVAL &&
    filter.synchronized_slider === true
  )
}

/** The declared date-interval control, if the snapshot declares one. */
export function findDateIntervalControl(
  filters: readonly PackageFilterDefinition[],
): PackageFilterDefinition | null {
  return filters.find((f) => f.kind === PackageControlKind.DATE_INTERVAL) ?? null
}

/** The declared audience control, if the snapshot declares one. */
export function findAudienceControl(
  filters: readonly PackageFilterDefinition[],
): PackageFilterDefinition | null {
  return (
    filters.find((f) => resolveRequestSlot(f) === ManagedRequestSlot.AUDIENCE) ?? null
  )
}

/** True once the required audience choice carries a non-null value. */
export function audienceChosen(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
): boolean {
  const audience = findAudienceControl(filters)
  if (!audience) {
    return true
  }
  const value = selections[audience.id]
  return typeof value === 'string' && value.length > 0
}

/**
 * Whether chart results may be requested.
 *
 * Charts require the required audience choice to be valid; option discovery does
 * not (see the options-only request on the API boundary). The two are separate
 * so the host can discover options before any chart request.
 */
export function chartQueryEnabled(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
): boolean {
  return audienceChosen(filters, selections)
}

/** Coerce a value to a string array without mutating the caller's state. */
function asStringArray(value: ManagedControlValue): string[] {
  return Array.isArray(value) ? [...value] : []
}

/**
 * Normalize the typed selections into the accepted request context.
 *
 * Every slot is driven by the declared binding: a category of ``All``
 * serializes to ``null``; empty advertisers means ``All`` (empty array); a brand
 * ``Clear`` leaves an empty display selection (which pools every eligible row
 * into OTHERS); the measure falls back to the supplied ``fallbackMeasure`` when
 * no measure control is declared; the profile year and threshold stay ``null``
 * (never silently ``0``) when unset.
 */
export function normalizeManagedContext(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
  fallbackMeasure?: string | null,
): ManagedQueryContextInput {
  const context: ManagedQueryContextInput = {
    measure: fallbackMeasure ?? null,
    audience: null,
    category: null,
    advertisers: [],
    display_brands: [],
    date_interval: null,
    profile_year: null,
    active_week_threshold: null,
  }

  for (const filter of declaredControls(filters)) {
    if (!isSupportedControl(filter)) {
      continue
    }
    const slot = resolveRequestSlot(filter)
    const value = selections[filter.id] ?? defaultControlValue(filter)
    switch (slot) {
      case ManagedRequestSlot.MEASURE:
        context.measure = typeof value === 'string' ? value : context.measure ?? null
        break
      case ManagedRequestSlot.AUDIENCE:
        context.audience = typeof value === 'string' && value.length > 0 ? value : null
        break
      case ManagedRequestSlot.CATEGORY:
        // "All" clears the category (null), not an empty string.
        context.category = typeof value === 'string' && value.length > 0 ? value : null
        break
      case ManagedRequestSlot.ADVERTISERS:
        // Empty advertiser selection means All, so it stays an empty array.
        context.advertisers = asStringArray(value)
        break
      case ManagedRequestSlot.DISPLAY_BRANDS:
        // A cleared brand selection means "all OTHERS", so it stays empty.
        context.display_brands = asStringArray(value)
        break
      case ManagedRequestSlot.DATE_INTERVAL:
        context.date_interval = isCompleteInterval(value) ? value : null
        break
      case ManagedRequestSlot.PROFILE_YEAR:
        context.profile_year = typeof value === 'number' && Number.isFinite(value) ? value : null
        break
      case ManagedRequestSlot.ACTIVE_WEEK_THRESHOLD:
        context.active_week_threshold =
          typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null
        break
      default:
        break
    }
  }

  return context
}

/** A complete, ordered civil-date interval. */
export function isCompleteInterval(value: ManagedControlValue): value is QueryDateInterval {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return false
  }
  const interval: QueryDateInterval = value
  return (
    typeof interval.start === 'string' &&
    typeof interval.end === 'string' &&
    interval.start.length > 0 &&
    interval.end.length > 0 &&
    interval.start <= interval.end
  )
}

/**
 * Parse a civil ``YYYY-MM-DD`` string into a local ``Date`` without a UTC shift.
 *
 * The three-component ``Date`` constructor builds the date in local time, and
 * {@link formatCivilDate} reads it back with the same local components, so the
 * value never round-trips through UTC.
 */
export function parseCivilDate(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (!match) {
    return null
  }
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const date = new Date(year, month - 1, day)
  if (
    date.getFullYear() !== year ||
    date.getMonth() !== month - 1 ||
    date.getDate() !== day
  ) {
    return null
  }
  return date
}

/** Format a local ``Date`` back to a civil ``YYYY-MM-DD`` string. */
export function formatCivilDate(date: Date | null): string | null {
  if (!date || Number.isNaN(date.getTime())) {
    return null
  }
  const year = String(date.getFullYear()).padStart(4, '0')
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

/** Whole days between two civil dates, or null when either is absent. */
export function civilDaySpan(
  start: string | null,
  end: string | null,
): number | null {
  const startDate = start ? parseCivilDate(start) : null
  const endDate = end ? parseCivilDate(end) : null
  if (!startDate || !endDate) {
    return null
  }
  return Math.round((endDate.getTime() - startDate.getTime()) / 86_400_000)
}

/**
 * The server-observed eligible bounds, used only as the slider domain.
 *
 * Absent bounds disable the range rather than inventing a period.
 */
export interface ManagedObservedRange {
  start: string | null
  end: string | null
}

/** Extract the observed bounds from a managed response's coverage metadata. */
export function observedRangeFrom(
  response: Pick<DashboardPackageQueryResponse, 'coverage'> | null | undefined,
): ManagedObservedRange {
  return {
    start: response?.coverage.observed_start ?? null,
    end: response?.coverage.observed_end ?? null,
  }
}

/**
 * The COMPLETE-relation validity per control, extracted from option pages.
 *
 * Only ``valid``/``invalid`` over the complete eligible relation are trusted;
 * the page's ``values`` are a bounded window and are never used to drop a
 * selection that is merely absent from page one.
 */
export function invalidValuesByControl(
  pages: readonly OptionPage[],
): Record<string, string[]> {
  const invalid: Record<string, string[]> = {}
  for (const page of pages) {
    if (page.validity && page.validity.invalid.length > 0) {
      invalid[page.control_id] = [...page.validity.invalid]
    }
  }
  return invalid
}

/**
 * Revalidate restored multiselect values against complete-relation validity.
 *
 * Returns the selections with only the offending values removed; the offending
 * values themselves are returned so the view can show them and require a
 * corrective choice. Single-valued controls are left untouched here: an invalid
 * audience/category choice is surfaced as an explicit invalid selection.
 */
export function revalidateSelections(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
  pages: readonly OptionPage[],
): { selections: ManagedControlSelections; removed: Record<string, string[]> } {
  const validityByControl = new Map(
    pages
      .filter((page) => page.validity !== null)
      .map((page) => [page.control_id, page.validity!] as const),
  )
  const next: ManagedControlSelections = { ...selections }
  const removed: Record<string, string[]> = {}

  for (const filter of declaredControls(filters)) {
    const validity = validityByControl.get(filter.id)
    if (!validity) {
      continue
    }
    const slot = resolveRequestSlot(filter)
    if (slot === ManagedRequestSlot.ADVERTISERS || slot === ManagedRequestSlot.DISPLAY_BRANDS) {
      const current = asStringArray(next[filter.id])
      const validSet = new Set(validity.valid)
      const kept = current.filter((value) => validSet.has(value))
      const dropped = current.filter((value) => !validSet.has(value))
      if (dropped.length > 0) {
        next[filter.id] = kept
        removed[filter.id] = dropped
      }
    }
  }

  return { selections: next, removed }
}

/** Persist the typed selections under the definition fingerprint. */
export function persistSelections(
  dashboardId: string,
  fingerprint: string,
  selections: ManagedControlSelections,
): void {
  if (!dashboardId || !fingerprint) {
    return
  }
  try {
    sessionStorage.setItem(
      managedSelectionsStorageKey(dashboardId),
      JSON.stringify({ fingerprint, selections }),
    )
  } catch {
    // Storage may be unavailable (private mode / quota); state still works.
  }
}

/**
 * Restore persisted selections only when the stored definition fingerprint
 * matches the current one; a mismatch (a changed dashboard package definition)
 * yields no restoration at all rather than a stale, incompatible value.
 */
export function loadStoredSelections(
  dashboardId: string,
  fingerprint: string,
): ManagedControlSelections | null {
  if (!dashboardId || !fingerprint) {
    return null
  }
  try {
    const raw = sessionStorage.getItem(managedSelectionsStorageKey(dashboardId))
    if (!raw) {
      return null
    }
    const parsed = JSON.parse(raw) as {
      fingerprint?: unknown
      selections?: unknown
    }
    if (parsed.fingerprint !== fingerprint || typeof parsed.selections !== 'object') {
      return null
    }
    return parsed.selections as ManagedControlSelections
  } catch {
    return null
  }
}

/** Remove one dashboard's stored selections (clear/reset owns this). */
export function clearStoredSelections(dashboardId: string): void {
  if (!dashboardId) {
    return
  }
  try {
    sessionStorage.removeItem(managedSelectionsStorageKey(dashboardId))
  } catch {
    // Ignore unavailable storage.
  }
}

/** Input consumed by {@link useManagedDashboardControls}. */
export interface UseManagedDashboardControlsParams {
  dashboardId: string
  filters: readonly PackageFilterDefinition[]
  /** The definition fingerprint; a change invalidates restored selections. */
  fingerprint: string
  /** Pre-resolved defaults, if the caller already read them from a response. */
  fallbackMeasure?: string | null
}

/** The controlled surface the managed filters and view consume. */
export interface ManagedDashboardControls {
  selections: ManagedControlSelections
  setSelection: (controlId: string, value: ManagedControlValue) => void
  resetAll: () => void
  invalidByControl: Record<string, string[]>
  applyValidity: (pages: readonly OptionPage[]) => void
  audienceReady: boolean
  requestEnabled: boolean
  context: ManagedQueryContextInput
}

/**
 * Own the typed control state for one managed dashboard.
 *
 * State is isolated by dashboard id: a changed id discards the previous
 * selections and restores only values stored for the new id and its current
 * definition fingerprint. Continuous controls debounce their commit so a drag
 * or keystroke emits one request; {@link ManagedDashboardControls.resetAll}
 * cancels any pending commit and clears stored values, so a late timer can never
 * restore a stale selection.
 */
export function useManagedDashboardControls(
  params: UseManagedDashboardControlsParams,
): ManagedDashboardControls {
  const { dashboardId, filters, fingerprint, fallbackMeasure } = params

  const initial = useMemo<ManagedControlSelections>(() => {
    const defaults = buildInitialSelections(filters)
    const restored = loadStoredSelections(dashboardId, fingerprint)
    if (!restored) {
      return defaults
    }
    // Only restore keys the current definition still declares.
    const merged: ManagedControlSelections = { ...defaults }
    for (const filter of declaredControls(filters)) {
      if (filter.id in restored && isSupportedControl(filter)) {
        merged[filter.id] = restored[filter.id]
      }
    }
    return merged
    // The signature of the declared controls is what must reset the state.
  }, [dashboardId, fingerprint, filters])

  const [selections, setSelections] = useState<ManagedControlSelections>(initial)
  const [invalidByControl, setInvalidByControl] = useState<Record<string, string[]>>({})

  // The last committed selections, so debounced handlers can compose without
  // reading a stale closure identically to the direct handlers.
  const selectionsRef = useRef(selections)
  // eslint-disable-next-line react-hooks/refs -- latest-value ref mirrors the rendered state
  selectionsRef.current = selections

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const cancelPending = useCallback(() => {
    if (debounceRef.current !== null) {
      clearTimeout(debounceRef.current)
      debounceRef.current = null
    }
  }, [])

  // A dashboard or definition change discards the previous state entirely.
  /* eslint-disable react-hooks/set-state-in-effect -- resetting derived state on a new definition is the intended behavior */
  useEffect(() => {
    setSelections(initial)
    // Bail out to the existing empty map so an unchanged definition does not
    // trigger a needless re-render (and therefore a duplicate query call).
    setInvalidByControl((prev) => (Object.keys(prev).length === 0 ? prev : {}))
    cancelPending()
  }, [initial, cancelPending])
  /* eslint-enable react-hooks/set-state-in-effect */

  const commit = useCallback(
    (controlId: string, value: ManagedControlValue) => {
      setSelections((prev) => {
        const next = { ...prev, [controlId]: value }
        selectionsRef.current = next
        persistSelections(dashboardId, fingerprint, next)
        return next
      })
    },
    [dashboardId, fingerprint],
  )

  const setSelection = useCallback(
    (controlId: string, value: ManagedControlValue) => {
      const filter = declaredControls(filters).find((item) => item.id === controlId)
      if (filter && (filter.kind === PackageControlKind.DATE_INTERVAL || filter.kind === PackageControlKind.NUMBER)) {
        // Continuous controls debounce; the pending value is exactly the one
        // committed, never an intermediate draft.
        cancelPending()
        debounceRef.current = setTimeout(() => {
          debounceRef.current = null
          commit(controlId, value)
        }, MANAGED_CONTROL_DEBOUNCE_MS)
        return
      }
      cancelPending()
      commit(controlId, value)
    },
    [commit, cancelPending, filters],
  )

  const resetAll = useCallback(() => {
    cancelPending()
    clearStoredSelections(dashboardId)
    const defaults = buildInitialSelections(filters)
    selectionsRef.current = defaults
    setSelections(defaults)
    setInvalidByControl({})
  }, [cancelPending, dashboardId, filters])

  const applyValidity = useCallback(
    (pages: readonly OptionPage[]) => {
      setInvalidByControl(invalidValuesByControl(pages))
    },
    [],
  )

  const context = useMemo(
    () => normalizeManagedContext(filters, selections, fallbackMeasure),
    [filters, selections, fallbackMeasure],
  )

  const audienceReady = audienceChosen(filters, selections)
  const requestEnabled = chartQueryEnabled(filters, selections)

  useEffect(() => () => cancelPending(), [cancelPending])

  return {
    selections,
    setSelection,
    resetAll,
    invalidByControl,
    applyValidity,
    audienceReady,
    requestEnabled,
    context,
  }
}
