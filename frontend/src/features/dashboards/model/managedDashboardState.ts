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
import { AUTHENTICATED_SESSION_STORAGE_PREFIX } from '../../../shared/auth/sessionStorage'
import { isAuthenticatedSessionCurrent } from '../../../shared/auth/tokenStore'
import type {
  DashboardPackageBinding,
  DashboardPackageDataState,
  PackageBindingKind,
  PackageFilterDefinition,
} from '../../../shared/types/api.types'
import {
  DashboardPackageCapability,
  DashboardQueryCoverage,
  DashboardQueryDimensionMode,
  PackageControlKind,
} from '../../../shared/types/enums'
import type {
  CoverageMetadata,
  DashboardPackageQueryResponse,
  OptionPage,
  QueryDateInterval,
  QueryEntityScope,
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
  DIMENSION_MODE: 'dimension_mode',
  ENTITY_IDS: 'entity_ids',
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

export type ManagedV2QueryContext = Pick<
  ManagedQueryContextInput, 'measure' | 'audience' | 'date_interval' | 'profile_year'
> & { entity_scope: QueryEntityScope }

export function isManagedV2(binding: DashboardPackageBinding): boolean {
  return binding.snapshot?.manifest?.required_capabilities?.includes(DashboardPackageCapability.ENTITY_SCOPE_V2) === true
}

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
export function isSupportedControl(filter: PackageFilterDefinition, entityScopeV2 = false): boolean {
  if (resolveRequestSlot(filter, entityScopeV2) === null) {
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
  entityScopeV2 = false,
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
  if (entityScopeV2 && binding === 'parameter' && parameter === 'dimension_mode') {
    return ManagedRequestSlot.DIMENSION_MODE
  }
  if (entityScopeV2 && binding === 'parameter' && parameter === 'entity_ids') {
    return ManagedRequestSlot.ENTITY_IDS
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
  entityScopeV2 = false,
): ManagedControlSelections {
  const selections: ManagedControlSelections = {}
  for (const filter of declaredControls(filters)) {
    if (!isSupportedControl(filter, entityScopeV2)) {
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

/** The declared value of one control, or its frozen default when it is absent. */
function selectionValue(
  selections: ManagedControlSelections,
  filter: PackageFilterDefinition,
): ManagedControlValue {
  // A present `null` is the control's own "unset" value and must never fall back
  // to a declared default: a cleared audience stays cleared.
  return Object.prototype.hasOwnProperty.call(selections, filter.id)
    ? selections[filter.id]
    : defaultControlValue(filter)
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
    const value = selectionValue(selections, filter)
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

/** Canonical set order for exact stored IDs. */
export function normalizeManagedV2Ids(values: readonly string[]): string[] {
  return [...new Set(values)].sort()
}

function isDimensionMode(value: ManagedControlValue): value is DashboardQueryDimensionMode {
  return value === DashboardQueryDimensionMode.BRAND || value === DashboardQueryDimensionMode.ADVERTISER
}

function isCivilYear(value: ManagedControlValue): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 9999
}

function v2Filters(binding: DashboardPackageBinding): readonly PackageFilterDefinition[] {
  if (!isManagedV2(binding)) {
    throw new Error('Managed V2 commands require an entity_scope_v2 binding')
  }
  return binding.snapshot.filters
}

/** Resolve only V2 scope fields from the trusted binding and committed controls. */
export function normalizeManagedV2Context(
  binding: DashboardPackageBinding,
  selections: ManagedControlSelections,
): ManagedV2QueryContext {
  const filters = v2Filters(binding)
  const mode = filters.find((filter) => resolveRequestSlot(filter, true) === ManagedRequestSlot.DIMENSION_MODE)
  const defaultMode = mode ? defaultControlValue(mode) : null
  if (!mode || !isDimensionMode(defaultMode)) {
    throw new Error('Managed V2 binding requires a default entity mode')
  }
  const selectedMode = selections[mode.id]
  const dimensionMode = isDimensionMode(selectedMode) ? selectedMode : defaultMode
  const selectedIds = (slot: ManagedRequestSlot) => {
    const control = filters.find((filter) => resolveRequestSlot(filter, true) === slot)
    const values = control ? selectionValue(selections, control) : null
    return normalizeManagedV2Ids(asStringArray(values))
  }
  const { measure, audience, date_interval, profile_year } = normalizeManagedContext(
    filters, selections, binding.snapshot.metrics.default,
  )
  return {
    measure, audience,
    date_interval: date_interval && isCivilDateInterval(date_interval) ? { ...date_interval } : null,
    profile_year: profile_year != null && isCivilYear(profile_year) ? profile_year : null,
    entity_scope: {
      dimension_mode: dimensionMode,
      category_ids: selectedIds(ManagedRequestSlot.CATEGORY),
      entity_ids: selectedIds(ManagedRequestSlot.ENTITY_IDS),
    },
  }
}

/** Apply one complete V2 selection change. Invalid or incomplete edits keep the committed state. */
export function transitionManagedV2Selection(
  binding: DashboardPackageBinding,
  selections: ManagedControlSelections,
  controlId: string,
  value: ManagedControlValue,
): ManagedControlSelections {
  const filters = v2Filters(binding)
  const control = filters.find((filter) => filter.id === controlId)
  if (!control) return selections
  const slot = resolveRequestSlot(control, true)
  switch (slot) {
    case ManagedRequestSlot.DIMENSION_MODE: {
      if (!isDimensionMode(value) || value === (selections[controlId] ?? defaultControlValue(control))) {
        return selections
      }
      const entities = filters.find((filter) => resolveRequestSlot(filter, true) === ManagedRequestSlot.ENTITY_IDS)
      if (!entities) throw new Error('Managed V2 binding requires an entity control')
      return { ...selections, [controlId]: value, [entities.id]: [] }
    }
    case ManagedRequestSlot.CATEGORY:
    case ManagedRequestSlot.ENTITY_IDS:
      return value === null || Array.isArray(value)
        ? { ...selections, [controlId]: normalizeManagedV2Ids(value ?? []) }
        : selections
    case ManagedRequestSlot.DATE_INTERVAL:
      return value === null || isCivilDateInterval(value)
        ? { ...selections, [controlId]: value === null ? null : { ...value } }
        : selections
    case ManagedRequestSlot.PROFILE_YEAR:
      return value === null || isCivilYear(value) ? { ...selections, [controlId]: value } : selections
    case ManagedRequestSlot.MEASURE:
    case ManagedRequestSlot.AUDIENCE:
      return value === null || typeof value === 'string' ? { ...selections, [controlId]: value } : selections
    default:
      return selections
  }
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

function civilDateParts(value: string): [year: number, month: number, day: number] | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (!match || value.length !== 10) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  if (year < 1 || month < 1 || month > 12 || day < 1) return null
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0)
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
  return day <= days[month - 1] ? [year, month, day] : null
}

export function isCivilDateInterval(value: ManagedControlValue): value is QueryDateInterval {
  return isCompleteInterval(value) && civilDateParts(value.start) !== null && civilDateParts(value.end) !== null
}

/** Adapt a Gregorian civil date to the picker's local date representation. */
export function parseCivilDate(value: string): Date | null {
  const parts = civilDateParts(value)
  if (!parts) return null
  const [year, month, day] = parts
  const date = new Date(0)
  date.setFullYear(year, month - 1, day)
  date.setHours(0, 0, 0, 0)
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
  const fullYear = date.getFullYear()
  if (!isCivilYear(fullYear)) return null
  const year = String(fullYear).padStart(4, '0')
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

/**
 * Whether a response's coverage counters were computed for it.
 *
 * ``observed_only`` is the computed state. ``uncomputed`` (an options-only read)
 * is not "zero dates observed": nothing was counted, so no counter may be read
 * and no range may be derived. The discriminator is the single test every
 * consumer of {@link CoverageMetadata} makes.
 */
export function coverageIsComputed(
  coverage: Pick<CoverageMetadata, 'coverage'> | null | undefined,
): coverage is Pick<CoverageMetadata, 'coverage'> {
  return coverage?.coverage === DashboardQueryCoverage.OBSERVED_ONLY
}

/** Extract the observed bounds from a managed response's coverage metadata. */
export function observedRangeFrom(
  response: Pick<DashboardPackageQueryResponse, 'coverage'> | null | undefined,
): ManagedObservedRange {
  // An uncomputed payload carries no bounds; read as a range it would become a
  // zero-width domain, so it yields none at all.
  const coverage = response?.coverage
  if (!coverageIsComputed(coverage)) return { start: null, end: null }
  return {
    start: coverage.observed_start ?? null,
    end: coverage.observed_end ?? null,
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
 * corrective choice. V1 leaves single-valued controls untouched. V2 revalidates
 * categories before applying entity or structure-year validity.
 */
export function revalidateSelections(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
  pages: readonly OptionPage[],
  entityScopeV2 = false,
): { selections: ManagedControlSelections; removed: Record<string, string[]> } {
  const validityByControl = new Map(
    pages
      .filter((page) => page.validity !== null)
      .map((page) => [page.control_id, page.validity!] as const),
  )
  const next: ManagedControlSelections = { ...selections }
  const removed: Record<string, string[]> = {}

  if (entityScopeV2) {
    // The caller admits pages against their request context before pruning.
    for (const slot of [ManagedRequestSlot.CATEGORY, ManagedRequestSlot.ENTITY_IDS, ManagedRequestSlot.PROFILE_YEAR]) {
      const filter = filters.find((control) => resolveRequestSlot(control, true) === slot)
      if (!filter) continue
      const validity = validityByControl.get(filter.id)
      if (!validity) continue
      const value = selections[filter.id]
      const current = slot === ManagedRequestSlot.PROFILE_YEAR
        ? (isCivilYear(value) ? [String(value)] : [])
        : normalizeManagedV2Ids(asStringArray(value))
      const reported = new Set([...validity.valid, ...validity.invalid])
      if (reported.size !== current.length || current.some((id) => !reported.has(id))) continue
      const invalid = new Set(validity.invalid)
      const dropped = current.filter((id) => invalid.has(id))
      if (dropped.length === 0) continue
      next[filter.id] = slot === ManagedRequestSlot.PROFILE_YEAR
        ? null
        : current.filter((id) => !invalid.has(id))
      removed[filter.id] = dropped
      // Entity and year validity must be refreshed after the category changes.
      if (slot === ManagedRequestSlot.CATEGORY) break
    }
    return { selections: next, removed }
  }

  for (const filter of declaredControls(filters)) {
    const validity = validityByControl.get(filter.id)
    if (!validity) {
      continue
    }
    const slot = resolveRequestSlot(filter)
    if (slot !== ManagedRequestSlot.ADVERTISERS && slot !== ManagedRequestSlot.DISPLAY_BRANDS) {
      continue
    }
    const current = asStringArray(next[filter.id])
    // Reuse evidence only for the selection it actually reported: an own edit
    // can move the draft beyond the accepted page's complete-relation report
    // before a scoped re-read answers, and that unknown value is never pruned.
    const reported = new Set([...validity.valid, ...validity.invalid])
    if (reported.size !== current.length ||
        current.some((value) => !reported.has(value))) {
      continue
    }
    const invalid = new Set(validity.invalid)
    const dropped = current.filter((value) => invalid.has(value))
    if (dropped.length > 0) {
      next[filter.id] = current.filter((value) => !invalid.has(value))
      removed[filter.id] = dropped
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

// ---------------------------------------------------------------------------
// Scoped V2 control restoration (B06-C)
//
// The V1 helpers above store `{fingerprint, selections}`: a record that cannot
// prove who committed it or against which data reset it was made. A V2 record
// must prove its scope, so it lives under its own versioned key instead. The
// legacy key is never read for V2, which leaves old records inert without
// deleting them.
//
// The record is keyed by `(actor, dashboard)` only — one saved snapshot per
// actor and dashboard — while the A0 session revision and the reset epoch are
// stored INSIDE the record and checked at read and write time:
//
// - another actor or dashboard never resolves to this record (different key);
// - a changed definition fingerprint or an advanced reset epoch makes the
//   saved selections inapplicable: they are ignored, never applied and never
//   deleted by the reader;
// - a write for a session that is no longer current (logged out, replaced) is
//   refused, so a late commit can never be restored by a later session.
// ---------------------------------------------------------------------------

/** The only saved-control record version this module reads or writes. */
export const MANAGED_V2_SAVED_CONTROL_VERSION = 1

/**
 * The key namespace of a V2 saved-control record.
 *
 * Kept under `AUTHENTICATED_SESSION_STORAGE_PREFIX`, so the existing logout
 * helper (`clearAuthenticatedSessionStorage`) clears every record at once.
 */
export const MANAGED_V2_SELECTIONS_STORAGE_NAMESPACE =
  `${AUTHENTICATED_SESSION_STORAGE_PREFIX}managed-selections-v2`

/**
 * The minimal key/value port the record is stored in.
 *
 * `Storage` (session storage) already satisfies it; production wiring passes
 * the real object and tests pass a faithful in-memory implementation.
 */
export interface ManagedSavedControlStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

/** The live scope a saved record must belong to before it can be applied. */
export interface ManagedV2SavedControlScope {
  /** The authenticated actor that committed the selections. */
  actorId: string
  /** The A0 session revision that committed the selections. */
  sessionRevision: number
  dashboardId: string
  /** The definition fingerprint the selections were made against. */
  fingerprint: string
  /** The published data reset epoch the selections were made against. */
  resetEpoch: number
}

/** The committed selections the record retains, by declared control id. */
export type ManagedSavedControlSelections = Record<string, ManagedControlValue>

/** The stored body of one record. */
export interface ManagedV2SavedControlRecord extends ManagedV2SavedControlScope {
  version: typeof MANAGED_V2_SAVED_CONTROL_VERSION
  selections: ManagedSavedControlSelections
}

/** The reader outcome. Only `current` carries selections that may be applied. */
export type ManagedV2SavedControlRead =
  | { kind: 'absent' }
  | { kind: 'malformed' }
  | { kind: 'current'; record: ManagedV2SavedControlRecord }

/** The identity one saved record is keyed by. */
export function managedSavedControlId(actorId: string, dashboardId: string): string {
  return `managed-selections\n${actorId}\n${dashboardId}`
}

/** The storage key of one actor's saved controls for one dashboard. */
export function managedV2SelectionsStorageKey(actorId: string, dashboardId: string): string {
  return `${MANAGED_V2_SELECTIONS_STORAGE_NAMESPACE}:${encodeURIComponent(actorId)}:${encodeURIComponent(dashboardId)}`
}

/**
 * Adapt committed selections to the typed stored shape.
 *
 * Only declared, supported controls are retained, so a stale key that the
 * live definition no longer declares can never come back through a record.
 */
export function savedManagedV2Controls(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
): ManagedSavedControlSelections {
  const saved: ManagedSavedControlSelections = {}
  for (const filter of declaredControls(filters)) {
    if (!isSupportedControl(filter, true) || !(filter.id in selections)) continue
    saved[filter.id] = selections[filter.id]
  }
  return saved
}


function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isOptionalString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0
}

/** Decode one stored value for one declared control, or `undefined` when unsafe. */
function isCompatibleStoredValue(
  filter: PackageFilterDefinition,
  value: unknown,
): ManagedControlValue | undefined {
  switch (filter.kind) {
    case PackageControlKind.MULTISELECT: {
      if (!Array.isArray(value) || !value.every((item) => typeof item === 'string')) return undefined
      return normalizeManagedV2Ids(value)
    }
    case PackageControlKind.SEGMENTED: {
      const slot = resolveRequestSlot(filter, true)
      if (slot === ManagedRequestSlot.PROFILE_YEAR) {
        if (typeof value !== 'number' || !isCivilYear(value)) return undefined
        return value
      }
      if (slot === ManagedRequestSlot.DIMENSION_MODE) {
        if (!isDimensionMode(value as ManagedControlValue)) return undefined
        return value as DashboardQueryDimensionMode
      }
      return typeof value === 'number' && Number.isFinite(value) ? value : undefined
    }
    case PackageControlKind.NUMBER: {
      if (typeof value !== 'number' || !Number.isFinite(value)) return undefined
      if (filter.minimum != null && value < filter.minimum) return undefined
      return value
    }
    case PackageControlKind.DATE_INTERVAL:
      if (!isCivilDateInterval(value as ManagedControlValue)) return undefined
      return { start: (value as QueryDateInterval).start, end: (value as QueryDateInterval).end }
    case PackageControlKind.SELECT: {
      if (filter.required === true) return isOptionalString(value) ? value : undefined
      if (value === null) return null
      return isOptionalString(value) ? value : undefined
    }
    default:
      return undefined
  }
}

function isSavedControlBody(raw: string): unknown {
  try {
    return JSON.parse(raw) as unknown
  } catch {
    return undefined
  }
}

function parseSavedControlRecord(value: unknown): ManagedV2SavedControlRecord | null {
  if (!isRecord(value)) return null
  if (value.version !== MANAGED_V2_SAVED_CONTROL_VERSION) return null
  if (!isOptionalString(value.actorId)) return null
  if (!isOptionalString(value.dashboardId)) return null
  if (!isOptionalString(value.fingerprint)) return null
  if (typeof value.sessionRevision !== 'number' || !Number.isInteger(value.sessionRevision)) return null
  if (typeof value.resetEpoch !== 'number' || !Number.isInteger(value.resetEpoch)) return null
  if (!isRecord(value.selections)) return null
  const selections: ManagedSavedControlSelections = {}
  for (const [controlId, stored] of Object.entries(value.selections)) {
    if (typeof stored === 'string' || stored === null ||
        (typeof stored === 'number' && Number.isFinite(stored))) {
      selections[controlId] = stored
      continue
    }
    if (Array.isArray(stored) && stored.every((item) => typeof item === 'string')) {
      selections[controlId] = [...stored]
      continue
    }
    if (isRecord(stored) && typeof stored.start === 'string' && typeof stored.end === 'string') {
      selections[controlId] = { start: stored.start, end: stored.end }
      continue
    }
    return null
  }
  return {
    version: MANAGED_V2_SAVED_CONTROL_VERSION,
    actorId: value.actorId,
    sessionRevision: value.sessionRevision,
    dashboardId: value.dashboardId,
    fingerprint: value.fingerprint,
    resetEpoch: value.resetEpoch,
    selections,
  }
}

/**
 * Read the record for one key. Never mutates or deletes the stored value.
 *
 * The body must name its own actor and dashboard and match the live
 * fingerprint, reset epoch and saved-control version. A body that names another
 * actor, dashboard, definition or epoch is reported as `absent`; a body for
 * this scope that is incomplete or has an unknown version is `malformed`. Both
 * are left in place for their owner.
 */
export function readManagedV2SavedControls(
  storage: ManagedSavedControlStorage,
  scope: ManagedV2SavedControlScope,
): ManagedV2SavedControlRead {
  let raw: string | null
  try {
    raw = storage.getItem(managedV2SelectionsStorageKey(scope.actorId, scope.dashboardId))
  } catch {
    return { kind: 'malformed' }
  }
  if (raw === null) return { kind: 'absent' }
  const parsed = isSavedControlBody(raw)
  if (parsed === undefined) return { kind: 'malformed' }
  if (!isRecord(parsed) || parsed.actorId !== scope.actorId || parsed.dashboardId !== scope.dashboardId ||
      parsed.fingerprint !== scope.fingerprint || parsed.resetEpoch !== scope.resetEpoch) {
    return { kind: 'absent' }
  }
  const record = parseSavedControlRecord(parsed)
  if (record === null) return { kind: 'malformed' }
  return { kind: 'current', record }
}

/**
 * Persist the committed selections for one scope.
 *
 * The write is refused — and nothing is stored — when the committing session is
 * no longer the live A0 session. That is the write-time authority check: a
 * debounced or late commit from a session that has since logged out can never
 * be restored by the next session. Storage failures are swallowed, because
 * losing a saved preference must never break an interactive dashboard.
 */
export function writeManagedV2Selections(
  storage: ManagedSavedControlStorage,
  scope: ManagedV2SavedControlScope,
  selections: ManagedSavedControlSelections,
): ManagedV2SavedControlRecord | null {
  if (!scope.actorId || !scope.dashboardId || !scope.fingerprint) return null
  if (!isAuthenticatedSessionCurrent(scope.sessionRevision)) return null
  const record: ManagedV2SavedControlRecord = {
    version: MANAGED_V2_SAVED_CONTROL_VERSION,
    actorId: scope.actorId,
    sessionRevision: scope.sessionRevision,
    dashboardId: scope.dashboardId,
    fingerprint: scope.fingerprint,
    resetEpoch: scope.resetEpoch,
    selections,
  }
  try {
    storage.setItem(managedV2SelectionsStorageKey(scope.actorId, scope.dashboardId), JSON.stringify(record))
  } catch {
    return null
  }
  return record
}

/** Remove one actor's saved controls for one dashboard. Idempotent. */
export function clearManagedV2Selections(
  storage: ManagedSavedControlStorage,
  actorId: string,
  dashboardId: string,
): void {
  try {
    storage.removeItem(managedV2SelectionsStorageKey(actorId, dashboardId))
  } catch {
    // Ignore unavailable storage.
  }
}

/**
 * The initial V2 selections for a freshly mounted host.
 *
 * Every declared control starts from its frozen default; a record that belongs
 * to this actor, definition and reset epoch may then override the defaults with
 * values the live definition still validates. Off-page bulk selections are
 * retained as committed: option-package validity, not this reader, decides
 * whether they still exist in the data.
 */
export function restoreManagedV2Selections(
  storage: ManagedSavedControlStorage,
  binding: DashboardPackageBinding,
  dataState: Pick<DashboardPackageDataState, 'reset_epoch'> | null | undefined,
  live: Omit<ManagedV2SavedControlScope, 'sessionRevision'>,
  defaults: ManagedControlSelections,
  sessionRevision: number,
): { selections: ManagedControlSelections; removed: Record<string, string[]> } {
  const filters = binding.snapshot.filters
  const base = { ...buildInitialSelections(filters, true), ...defaults }
  const read = readManagedV2SavedControls(storage, {
    ...live,
    fingerprint: binding.fingerprint,
    resetEpoch: dataState?.reset_epoch ?? 0,
    sessionRevision,
  })
  const removed: Record<string, string[]> = {}
  if (read.kind !== 'current') {
    return { selections: base, removed }
  }
  const restored = { ...base }
  for (const filter of declaredControls(filters)) {
    if (!(filter.id in read.record.selections) || !isSupportedControl(filter, true)) continue
    const prior = read.record.selections[filter.id]
    const value = isCompatibleStoredValue(filter, prior)
    if (value === undefined) {
      // A committed choice the live definition no longer accepts is dropped
      // rather than applied; a multiselect reports it so the view can require a
      // corrective choice. A cleared choice simply keeps the default.
      const dropped = typeof prior === 'string' && prior.length > 0
        ? [prior]
        : typeof prior === 'number' && Number.isFinite(prior) ? [String(prior)]
          : Array.isArray(prior) && prior.length > 0 && prior.every((item) => typeof item === 'string') ? [...prior] : []
      if (dropped.length > 0) {
        removed[filter.id] = dropped
        restored[filter.id] = filter.kind === PackageControlKind.MULTISELECT ? [] : defaultControlValue(filter)
      }
      continue
    }
    restored[filter.id] = value
  }
  return { selections: restored, removed }
}

/** Input consumed by {@link useManagedDashboardControls}. */
export interface UseManagedDashboardControlsParams {
  dashboardId: string
  filters: readonly PackageFilterDefinition[]
  /** The definition fingerprint; a change invalidates restored selections. */
  fingerprint: string
  /** Pre-resolved defaults, if the caller already read them from a response. */
  fallbackMeasure?: string | null
  /** The published data reset epoch; a change discards saved non-entity controls. */
  resetEpoch?: number
}

/** The controlled surface the non-entity filters and host consume. */
export interface ManagedDashboardControls {
  /** What the controls render and edit; never an input to a chart request. */
  draft: ManagedControlSelections
  /** What requests, persistence and presentation use; moves only on Apply. */
  applied: ManagedControlSelections
  /** Whether the draft differs from the applied selection. */
  dirty: boolean
  /** Whether a restored audience is awaiting authoritative validity. */
  restorePending: boolean
  setSelection: (controlId: string, value: ManagedControlValue) => void
  apply: () => ManagedV2ApplyOutcome
  settleRestore: (accepted: boolean) => void
  discard: () => void
  applyValidity: (
    pages: readonly OptionPage[],
    accepts: (selections: ManagedControlSelections) => boolean,
    evidence?: readonly ManagedV2ControlEvidence[],
  ) => void
  resetAll: () => void
}

/**
 * The scope the V2 host owns one dashboard's saved controls under.
 *
 * The host binds the A0 actor/revision it already holds, while this module
 * reads the reset epoch from the accepted data state it is given.
 */
export interface ManagedV2SavedControlsScope {
  actorId: string
  sessionRevision: number
  dashboardId: string
}

/** The outcome of an explicit Apply of the draft selection. */
export type ManagedV2ApplyOutcome =
  | 'applied'
  | 'unchanged'
  | 'pending_validity'
  | 'missing_selection'
  | 'invalid_selection'

/** The controlled surface {@link useManagedV2DashboardControls} returns. */
export interface ManagedV2DashboardControls {
  /** What the controls render and edit; never an input to a chart request. */
  draft: ManagedControlSelections
  /** What requests, persistence and presentation use; changes only on acceptance. */
  applied: ManagedControlSelections
  /** Whether the draft differs from the applied selection. */
  dirty: boolean
  /** Whether an initial audience is still awaiting authoritative validity. */
  restorePending: boolean
  /**
   * Edit one control in the draft.
   *
   * Editing never writes the saved record and never promotes the value into
   * `applied`, so an intermediate edit cannot dispatch a chart read.
   */
  setSelection: (controlId: string, value: ManagedControlValue) => void
  /**
   * Promote the draft into `applied` once its own option context has been
   * authoritatively accepted. Refuses without that acceptance.
   */
  apply: () => ManagedV2ApplyOutcome
  /**
   * Commit only the profile-year slot into `applied` immediately, without an
   * Apply click.
   *
   * The new `applied` copies every other slot from `applied` (never from
   * `draft`), so a dirty main filter stays pending and the last applied main
   * filters build the structure request; a dirty `draft` main value is left
   * untouched. `null` is a legal transition ("no explicit year"): the structure
   * key then omits `profile_year` and the server resolves the default. A
   * non-null value that already equals the applied year is a no-op. Rejected
   * while an options-first restore is pending. The saved record is rewritten,
   * but only when an audience is already applied, so a commit before the first
   * Apply cannot overwrite a valid record with a null audience.
   */
  commitProfileYear: (value: ManagedControlValue) => void
  /**
   * Settle a pending initial restore. `accepted` must come from the
   * authoritative validity of the restored audience, never from a page.
   */
  settleRestore: (accepted: boolean) => void
  /** Abandon draft edits, returning the controls to the applied selection. */
  discard: () => void
  /**
   * Record the authoritative validity of the draft's option context and prune
   * only the draft values it reports invalid. Never promotes and never writes.
   *
   * `pages` is the per-control evidence the caller judged fresh for the draft
   * (a partial set is legal: the model tolerates a missing page). `evidence`
   * names, per control, the exact context and generation each page was accepted
   * for, so the typed record states what it was established from (task 373).
   */
  applyValidity: (
    pages: readonly OptionPage[],
    accepts: (selections: ManagedControlSelections) => boolean,
    evidence?: readonly ManagedV2ControlEvidence[],
  ) => void
  resetAll: () => void
}

/** Whether two selections name exactly the same declared values. */
function sameSelections(left: ManagedControlSelections, right: ManagedControlSelections): boolean {
  const ids = new Set([...Object.keys(left), ...Object.keys(right)])
  for (const id of ids) {
    if (!sameSelectionValue(left[id], right[id])) return false
  }
  return true
}

function sameSelectionValue(
  left: ManagedControlValue | undefined,
  right: ManagedControlValue | undefined,
): boolean {
  if (left === right) return true
  if (Array.isArray(left) && Array.isArray(right)) {
    return left.length === right.length && left.every((value, index) => value === right[index])
  }
  if (typeof left === 'object' && left !== null && typeof right === 'object' && right !== null &&
      !Array.isArray(left) && !Array.isArray(right)) {
    return left.start === right.start && left.end === right.end
  }
  return false
}

/**
 * The authoritative validity of the required audience in one option-page set.
 *
 * `true`/`false` only when a page reports the audience's complete-relation
 * validity, `null` when no page covers it: a pending check is never a rejection.
 * A missing audience choice is reported as invalid.
 */
export function audienceSelectionValidity(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
  pages: readonly OptionPage[],
): boolean | null {
  const audience = findAudienceControl(filters)
  if (!audience) return true
  const value = selections[audience.id]
  if (typeof value !== 'string' || value.length === 0) return false
  const page = pages.find((candidate) => candidate.control_id === audience.id)
  if (!page || page.validity === null) return null
  const reported = new Set([...page.validity.valid, ...page.validity.invalid])
  if (!reported.has(value)) return null
  return page.validity.valid.includes(value)
}

/** The selections with the required audience cleared: the structural default. */
function withoutAudience(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
): ManagedControlSelections {
  const audience = findAudienceControl(filters)
  return audience ? { ...selections, [audience.id]: null } : selections
}

/** The selected values of one control as strings, for validity comparison. */
function selectedStrings(filter: PackageFilterDefinition, value: ManagedControlValue | undefined): string[] {
  if (filter.kind === PackageControlKind.MULTISELECT) return asStringArray(value ?? null)
  return typeof value === 'string' || typeof value === 'number' ? [String(value)] : []
}

/**
 * Selected values a snapshot explicitly reports invalid for their own control.
 *
 * A category prune defers entity and year validity to the next snapshot, so a
 * caller that is about to dispatch a request must first prove this is empty:
 * one known-invalid value is never admitted into a chart request.
 */
export function invalidSelectionValues(
  filters: readonly PackageFilterDefinition[],
  selections: ManagedControlSelections,
  pages: readonly OptionPage[],
): string[] {
  const invalid: string[] = []
  for (const page of pages) {
    if (!page.validity || page.validity.invalid.length === 0) continue
    const filter = filters.find((candidate) => candidate.id === page.control_id)
    if (!filter) continue
    const rejected = new Set(page.validity.invalid)
    invalid.push(...selectedStrings(filter, selections[filter.id]).filter((value) => rejected.has(value)))
  }
  return invalid
}

/** One mounted V2 host's draft/applied pair and its pending-restore flag. */
interface ManagedV2ControlSnapshot {
  draft: ManagedControlSelections
  applied: ManagedControlSelections
  pendingRestore: boolean
}

/**
 * The typed evidence ONE control's accepted page is authority for (task 373).
 *
 * A control's validity is established for its own option context only: the
 * record names the exact context identity (`authority`) and the data generation
 * and dashboard authority (`generationId`) the page was produced under. A page
 * whose authority no longer equals the one the current draft produces is
 * retained for display and is never validity authority.
 */
export interface ManagedV2ControlEvidence {
  /** The declared option control this page is authority for. */
  readonly controlId: string
  /**
   * The per-control option-context identity: the projection of the request onto
   * the row-predicate context that control's vocabulary reads, that control's
   * own selected values, and the data generation and dashboard authority.
   */
  readonly authority: string
  /** The data generation and dashboard authority the page was produced under. */
  readonly generationId: string
}

/** The pages a draft selection was authoritatively accepted against. */
interface ManagedV2RecordedValidity {
  draft: ManagedControlSelections
  pages: readonly OptionPage[]
  /**
   * The per-control evidence this record was established from, naming the exact
   * context and generation of every accepted page (task 373).
   */
  evidence: readonly ManagedV2ControlEvidence[]
}

/** Adaptations one capability shape hands the shared draft/applied engine. */
interface ManagedDraftControlsEngineParams {
  filters: readonly PackageFilterDefinition[]
  /** Whether the declared vocabulary and transitions are the entity-scope V2 shape. */
  entityScopeV2: boolean
  resetEpoch: number
  /** Restore the initial selections for a freshly mounted host. */
  restoreSelections: () => ManagedControlSelections
  /** Build the declared defaults when a reset discards saved controls. */
  defaultSelections: () => ManagedControlSelections
  /** Apply one draft selection change for this capability shape. */
  transitionSelection: (
    selections: ManagedControlSelections,
    controlId: string,
    value: ManagedControlValue,
  ) => ManagedControlSelections
  /** Persist one accepted applied selection. */
  persistSelections: (selections: ManagedControlSelections) => void
  /** Remove this dashboard's saved selection record. */
  clearPersistedSelections: () => void
}

/**
 * Shared draft/applied control-state engine for every managed host shape.
 *
 * The non-entity and entity-scope hooks differ only in their declared
 * vocabulary, transition rules and persistence record. The interaction rules
 * are shared here: draft edits never move `applied`; Apply promotes only a draft
 * with a recorded authoritative validity snapshot; a saved audience is a draft
 * until its own evidence accepts it; and a reset epoch discards saved, draft and
 * applied controls together.
 */
function useManagedDraftControls(
  params: ManagedDraftControlsEngineParams,
): ManagedV2DashboardControls {
  const {
    filters,
    entityScopeV2,
    resetEpoch,
    restoreSelections,
    defaultSelections,
    transitionSelection,
    persistSelections,
    clearPersistedSelections,
  } = params
  const epochRef = useRef(resetEpoch)
  const [state, setState] = useState<ManagedV2ControlSnapshot>(() => {
    const restored = restoreSelections()
    return {
      draft: restored,
      applied: withoutAudience(filters, restored),
      pendingRestore: audienceChosen(filters, restored),
    }
  })
  const stateRef = useRef(state)
  /* eslint-disable-next-line react-hooks/refs -- latest-value ref mirrors the rendered state */
  stateRef.current = state
  const validityRef = useRef<ManagedV2RecordedValidity | null>(null)

  const update = useCallback((next: ManagedV2ControlSnapshot) => {
    stateRef.current = next
    setState(next)
  }, [])

  const setSelection = useCallback((controlId: string, value: ManagedControlValue) => {
    const current = stateRef.current
    const draft = transitionSelection(current.draft, controlId, value)
    if (draft === current.draft) return
    // An explicit audience choice takes over from a pending restore; it still
    // reaches `applied` only through Apply.
    const audience = findAudienceControl(filters)
    const pendingRestore = audience && audience.id === controlId ? false : current.pendingRestore
    update({ draft, applied: current.applied, pendingRestore: !!pendingRestore })
  }, [filters, transitionSelection, update])

  const apply = useCallback((): ManagedV2ApplyOutcome => {
    const current = stateRef.current
    if (sameSelections(current.draft, current.applied)) return 'unchanged'
    const recorded = validityRef.current
    if (!recorded || !sameSelections(recorded.draft, current.draft)) return 'pending_validity'
    const audience = findAudienceControl(filters)
    if (audience) {
      const value = recorded.draft[audience.id]
      if (typeof value !== 'string' || value.length === 0) return 'missing_selection'
      const validity = audienceSelectionValidity(filters, recorded.draft, recorded.pages)
      if (validity === null) return 'pending_validity'
      if (!validity) return 'invalid_selection'
    }
    // A value the snapshot still reports invalid is never dispatched: the caller
    // waits for the revalidation of the pruned context instead.
    if (invalidSelectionValues(filters, recorded.draft, recorded.pages).length > 0) return 'invalid_selection'
    persistSelections(recorded.draft)
    update({ draft: recorded.draft, applied: recorded.draft, pendingRestore: false })
    return 'applied'
  }, [filters, persistSelections, update])

  const yearControl = filters.find(
    (filter) => resolveRequestSlot(filter, entityScopeV2) === ManagedRequestSlot.PROFILE_YEAR,
  )
  const commitProfileYear = useCallback((value: ManagedControlValue) => {
    const current = stateRef.current
    // A year committed while a restore is pending would be overwritten by, and
    // would let a dirty main-filter edit reach `applied` with, the whole-draft
    // promotion in `settleRestore`. The charts are disabled during the restore,
    // so such a commit has no visible effect; reject it instead.
    if (current.pendingRestore) return
    if (!yearControl) return
    const appliedValue = current.applied[yearControl.id]
    // `null` is a legal transition ("no explicit year"); only a non-null value
    // that already equals the applied year, or an unset re-selection, is a no-op.
    const unchanged = value === null ? appliedValue == null : value === appliedValue
    if (unchanged) return
    // The civil-year transition validates the shape and returns the same
    // selection for an illegal value, so an out-of-range edit is refused.
    const applied = transitionSelection(current.applied, yearControl.id, value)
    if (applied === current.applied) return
    // The draft keeps its dirty main values and only this slot follows the
    // applied year, so the year leaves the dirty diff.
    const draft = transitionSelection(current.draft, yearControl.id, value)
    update({ draft, applied, pendingRestore: false })
    // No Apply follows, so persist now; only with an applied audience, so a
    // commit before the first Apply cannot overwrite a valid record with a null
    // audience (the structure read is disabled then, so no key is dispatched).
    if (audienceChosen(filters, applied)) {
      persistSelections(applied)
    }
  }, [filters, persistSelections, transitionSelection, update, yearControl])

  const settleRestore = useCallback((accepted: boolean) => {
    const current = stateRef.current
    if (!current.pendingRestore) return
    if (!accepted) {
      update({ draft: withoutAudience(filters, current.draft), applied: current.applied, pendingRestore: false })
      return
    }
    const recorded = validityRef.current
    if (!recorded) return
    // Restore acceptance carries the same guards as an explicit Apply: the
    // recorded snapshot must describe the exact draft being promoted, and that
    // draft must still pass the authoritative audience and value checks. The
    // model, not only its caller, owns the "audience only via acceptance" rule.
    if (!sameSelections(recorded.draft, current.draft)) return
    const audience = findAudienceControl(filters)
    if (audience) {
      const value = recorded.draft[audience.id]
      if (typeof value !== 'string' || value.length === 0) return
      if (audienceSelectionValidity(filters, recorded.draft, recorded.pages) !== true) return
    }
    if (invalidSelectionValues(filters, recorded.draft, recorded.pages).length > 0) return
    persistSelections(recorded.draft)
    update({ draft: recorded.draft, applied: recorded.draft, pendingRestore: false })
  }, [filters, persistSelections, update])

  const discard = useCallback(() => {
    const current = stateRef.current
    validityRef.current = null
    update({ draft: current.applied, applied: current.applied, pendingRestore: false })
  }, [update])

  const applyValidity = useCallback((
    pages: readonly OptionPage[],
    accepts: (selections: ManagedControlSelections) => boolean,
    evidence: readonly ManagedV2ControlEvidence[] = [],
  ) => {
    const current = stateRef.current
    if (!accepts(current.draft)) return
    const next = revalidateSelections(filters, current.draft, pages, entityScopeV2)
    // The typed record names the exact evidence it was established from: one
    // entry per control, carrying that control's own context identity and the
    // data generation/authority it was produced under (task 373).
    validityRef.current = { draft: next.selections, pages, evidence }
    if (!Object.keys(next.removed).length) return
    // A pruned year leaves `applied` in the same update, or the structure read
    // would keep asking for a year the accepted page reported invalid. The stored
    // record is rewritten with the cleared year when an audience is applied, so a
    // reload does not restore the invalid year and repeat the prune.
    const pruneAppliedYear = !!yearControl && yearControl.id in next.removed
    const applied = pruneAppliedYear ? { ...current.applied, [yearControl.id]: null } : current.applied
    update({ draft: next.selections, applied, pendingRestore: current.pendingRestore })
    if (pruneAppliedYear && audienceChosen(filters, applied)) {
      persistSelections(applied)
    }
  }, [entityScopeV2, filters, persistSelections, update, yearControl])

  const resetAll = useCallback(() => {
    clearPersistedSelections()
    validityRef.current = null
    const defaults = defaultSelections()
    update({ draft: defaults, applied: withoutAudience(filters, defaults), pendingRestore: false })
  }, [clearPersistedSelections, defaultSelections, filters, update])

  // A changed reset epoch starts from declared defaults: stale values, validity
  // and the saved record from the previous scope are discarded before the host
  // builds its next request. Same-epoch publications keep the committed
  // controls and revalidate them against live options.
  useEffect(() => {
    if (epochRef.current === resetEpoch) return
    epochRef.current = resetEpoch
    // Clearing removes the exact saved key; a logout also clears the whole
    // authenticated namespace.
    clearPersistedSelections()
    validityRef.current = null
    const defaults = defaultSelections()
    update({ draft: defaults, applied: withoutAudience(filters, defaults), pendingRestore: false })
  }, [resetEpoch, clearPersistedSelections, defaultSelections, filters, update])

  return {
    draft: state.draft,
    applied: state.applied,
    dirty: !sameSelections(state.draft, state.applied),
    restorePending: state.pendingRestore,
    setSelection,
    apply,
    commitProfileYear,
    settleRestore,
    discard,
    applyValidity,
    resetAll,
  }
}

/**
 * Own the typed V2 control state for one actor and dashboard.
 *
 * The mounted host holds two selections. `draft` is what the controls render
 * and edit; `applied` is the only input to a chart request, to persistence and
 * to the analytical presentation. A draft edit therefore cannot dispatch a
 * chart read: the query keys are derived from `applied`, which moves only when
 * an Apply (or an accepted initial restore) succeeds.
 *
 * `applied.audience` is written only by {@link ManagedV2DashboardControls.apply}
 * and {@link ManagedV2DashboardControls.settleRestore}, both of which require an
 * authoritative validity snapshot for the very draft being promoted. The
 * initial `applied` selection clears the required audience, so a saved or
 * declared audience never reaches a request before its validity is known.
 *
 * The profile year is the one slot that may move in `applied` without an Apply:
 * {@link ManagedV2DashboardControls.commitProfileYear} promotes only that slot,
 * constructed from `applied`. The structure query requests every available year
 * once under a year-independent key, so a later year change selects the cached
 * per-year projection client-side and dispatches no read.
 *
 * A reset epoch change rebuilds the declared defaults and never re-requests with
 * a value made against the previous data, and the stored record it replaced is
 * removed so a later return cannot resurrect it. The stored record is written by
 * an Apply, an accepted restore, or a year commit that already has an applied
 * audience, and never on an ordinary edit.
 */
export function useManagedV2DashboardControls(
  binding: DashboardPackageBinding,
  scope: ManagedV2SavedControlsScope,
  dataState: Pick<DashboardPackageDataState, 'reset_epoch'> | null | undefined,
  storage: ManagedSavedControlStorage,
): ManagedV2DashboardControls {
  const { actorId, dashboardId, sessionRevision } = scope
  const resetEpoch = dataState?.reset_epoch ?? 0
  const filters = binding.snapshot.filters
  const savedScope = useMemo<ManagedV2SavedControlScope>(
    () => ({ actorId, sessionRevision, dashboardId, fingerprint: binding.fingerprint, resetEpoch }),
    [actorId, sessionRevision, dashboardId, binding.fingerprint, resetEpoch],
  )
  const restoreSelections = useCallback(
    () => restoreManagedV2Selections(storage, binding, dataState, savedScope, {}, sessionRevision).selections,
    [storage, binding, dataState, savedScope, sessionRevision],
  )
  const defaultSelections = useCallback(() => buildInitialSelections(filters, true), [filters])
  const transitionSelection = useCallback(
    (selections: ManagedControlSelections, controlId: string, value: ManagedControlValue) =>
      transitionManagedV2Selection(binding, selections, controlId, value),
    [binding],
  )
  const persistSelections = useCallback((selections: ManagedControlSelections) => {
    writeManagedV2Selections(storage, savedScope, savedManagedV2Controls(filters, selections))
  }, [storage, savedScope, filters])
  const clearSelections = useCallback(() => {
    clearManagedV2Selections(storage, actorId, dashboardId)
  }, [storage, actorId, dashboardId])
  return useManagedDraftControls({
    filters,
    entityScopeV2: true,
    resetEpoch,
    restoreSelections,
    defaultSelections,
    transitionSelection,
    persistSelections,
    clearPersistedSelections: clearSelections,
  })
}

/**
 * Own the shared draft/applied typed control state for one non-entity managed
 * dashboard.
 *
 * The engine above keeps the same rules as the entity-scope host: `draft` is
 * what controls edit and `applied` is the only input to chart requests and
 * persistence. A draft edit never writes storage; Apply promotes a draft only
 * after its per-control evidence is accepted, and a saved required audience is
 * restored as a draft until its evidence settles. Reset clears both selections
 * and the legacy saved record. Continuous controls debounce their draft commit;
 * {@link ManagedDashboardControls.resetAll} cancels any pending timer so a late
 * edit can never reach a reset state.
 */
export function useManagedDashboardControls(
  params: UseManagedDashboardControlsParams,
): ManagedDashboardControls {
  const { dashboardId, filters, fingerprint, resetEpoch = 0 } = params
  const restoreSelections = useCallback((): ManagedControlSelections => {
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
  }, [dashboardId, fingerprint, filters])
  const defaultSelections = useCallback(
    () => buildInitialSelections(filters),
    [filters],
  )
  const transitionSelection = useCallback((
    selections: ManagedControlSelections,
    controlId: string,
    value: ManagedControlValue,
  ): ManagedControlSelections => ({ ...selections, [controlId]: value }), [])
  const persist = useCallback((selections: ManagedControlSelections) => {
    const saved: ManagedControlSelections = {}
    for (const filter of declaredControls(filters)) {
      if (isSupportedControl(filter) && filter.id in selections) {
        saved[filter.id] = selections[filter.id]
      }
    }
    persistSelections(dashboardId, fingerprint, saved)
  }, [dashboardId, fingerprint, filters])
  const clear = useCallback(() => clearStoredSelections(dashboardId), [dashboardId])

  const engine = useManagedDraftControls({
    filters,
    entityScopeV2: false,
    resetEpoch,
    restoreSelections,
    defaultSelections,
    transitionSelection,
    persistSelections: persist,
    clearPersistedSelections: clear,
  })
  const {
    setSelection: commitSelection,
    apply: applyEngine,
    discard: discardEngine,
    resetAll: resetEngine,
    settleRestore,
    applyValidity,
  } = engine

  // Continuous controls debounce their draft commit; an edit never reaches
  // `applied` or a chart request until an explicit Apply.
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pendingRef = useRef<{ controlId: string; value: ManagedControlValue } | null>(null)
  const cancelPending = useCallback(() => {
    if (debounceRef.current !== null) {
      clearTimeout(debounceRef.current)
      debounceRef.current = null
    }
    pendingRef.current = null
  }, [])
  const flushPending = useCallback(() => {
    if (debounceRef.current !== null) {
      clearTimeout(debounceRef.current)
      debounceRef.current = null
    }
    const pending = pendingRef.current
    pendingRef.current = null
    if (pending) commitSelection(pending.controlId, pending.value)
  }, [commitSelection])

  const setSelection = useCallback((controlId: string, value: ManagedControlValue) => {
    const filter = declaredControls(filters).find((item) => item.id === controlId)
    if (filter && (filter.kind === PackageControlKind.DATE_INTERVAL || filter.kind === PackageControlKind.NUMBER)) {
      cancelPending()
      pendingRef.current = { controlId, value }
      debounceRef.current = setTimeout(() => {
        debounceRef.current = null
        const pending = pendingRef.current
        pendingRef.current = null
        if (pending) commitSelection(pending.controlId, pending.value)
      }, MANAGED_CONTROL_DEBOUNCE_MS)
      return
    }
    cancelPending()
    commitSelection(controlId, value)
  }, [cancelPending, commitSelection, filters])

  const apply = useCallback(() => {
    flushPending()
    return applyEngine()
  }, [applyEngine, flushPending])

  const discard = useCallback(() => {
    cancelPending()
    discardEngine()
  }, [cancelPending, discardEngine])

  const resetAll = useCallback(() => {
    cancelPending()
    resetEngine()
  }, [cancelPending, resetEngine])

  useEffect(() => () => cancelPending(), [cancelPending])
  useEffect(() => { cancelPending() }, [resetEpoch, cancelPending])

  return {
    draft: engine.draft,
    applied: engine.applied,
    dirty: engine.dirty,
    restorePending: engine.restorePending,
    setSelection,
    apply,
    settleRestore,
    discard,
    applyValidity,
    resetAll,
  }
}