import { describe, it, expect, beforeEach } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority } from '../../../../shared/auth/tokenStore'
import type { DashboardPackageBinding, DashboardPackageDataState } from '../../../../shared/types/api.types'
import { DashboardQueryDimensionMode } from '../../../../shared/types/enums'
import type { OptionPage } from '../../../../shared/types/managedDashboard.types'
import {
  MANAGED_V2_SAVED_CONTROL_VERSION,
  audienceSelectionValidity,
  invalidSelectionValues,
  managedV2SelectionsStorageKey,
  useManagedV2DashboardControls,
  type ManagedSavedControlStorage,
} from '../managedDashboardState'

// Task 215 U2/U4: one mounted host keeps the selections the controls edit (the
// draft) apart from the selections requests and storage use (the applied one).
// `applied` moves only on an Apply or an accepted restore, so an intermediate
// edit can never dispatch a chart read, and only an accepted Apply writes the
// saved record.

const DASHBOARD_ID = 'managed-1'

/** The V2 filter set the state model is driven from. */
function binding(): DashboardPackageBinding {
  return {
    package_key: 'fixture', schema_version: 1, version: '1.0.0', processor_key: 'fixture',
    processor_version: 1, fingerprint: 'fp-abc', data_contract_fingerprint: 'contract-1',
    definition_revision: 7, runtime_ids: {},
    snapshot: {
      manifest: {
        key: 'fixture', schema_version: 1, version: '1.0.0', title: 'Fixture',
        processor: 'fixture', processor_version: 1, required_capabilities: ['entity_scope_v2'],
        files: { processing: 'processing', metrics: 'metrics', charts: 'charts', filters: 'filters', layout: 'layout' },
      },
      processing: {
        delimiter: ';', encoding: 'utf-8', decimal_separator: '.', date_format: '%Y-%m-%d',
        fields: [], derived_fields: [], base_grain: [], eligibility_field: 'eligible',
        eligibility_value: 'yes', channel_suffix: '', unknown_prime_values: [], unknown_prime_label: 'Unknown',
        ratings_are_supplied_sums: true, multiply_ratings_by_quantity: false, preserve_zero_duration: true,
      },
      metrics: {
        default: 'rating', duration_scale_seconds: 30, duration_families: [],
        measures: [{ id: 'rating', label: 'Rating', field: 'rating', family: 'ordinary', standardized: false, reduction: 'sum' }],
      },
      charts: [{
        id: 'annual', code: 'annual-volume', title: 'Annual volume', kind: 'stacked_bar',
        orientation: 'v', period: 'calendar_year', dimensions: ['year', 'group'],
        measure_ids: ['rating'], denominator: 'none', segment_labels: 'absolute',
      }],
      filters: [
        { id: 'audience', label: 'Audience', kind: 'select', binding: 'row', field: 'audience', scope: 'global', chart_ids: [], required: true, default_policy: 'require_choice' },
        { id: 'category', label: 'Category', kind: 'multiselect', binding: 'row', field: 'category', scope: 'global', chart_ids: [], default_policy: 'all' },
        { id: 'mode', label: 'Entity type', kind: 'select', binding: 'parameter', parameter: 'dimension_mode', scope: 'global', chart_ids: [], default: DashboardQueryDimensionMode.BRAND },
        { id: 'entities', label: 'Entities', kind: 'multiselect', binding: 'parameter', parameter: 'entity_ids', scope: 'global', chart_ids: [], default_policy: 'all' },
        { id: 'profile', label: 'Profile year', kind: 'segmented', binding: 'row', field: 'year', scope: 'profile', chart_ids: ['annual'] },
      ],
      layout: { top_filter_ids: ['audience'], sections: [{ id: 'overview', chart_ids: ['annual'], filter_ids: [] }], stack_on_narrow_screens: true },
    },
  }
}

const dataState: DashboardPackageDataState = { published_revision: 3, reset_epoch: 2, status: 'compatible' }

/** An in-memory storage port that also counts the commits it accepted. */
function memoryStorage(seed?: Record<string, string>) {
  const values = new Map<string, string>(Object.entries(seed ?? {}))
  const writes: string[] = []
  const storage: ManagedSavedControlStorage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => { writes.push(key); values.set(key, value) },
    removeItem: (key) => { values.delete(key) },
  }
  return { storage, writes, values }
}

function scope() {
  return { actorId: 'actor-1', sessionRevision: getAuthenticatedSessionAuthority().revision, dashboardId: DASHBOARD_ID }
}

/** One option page carrying authoritative validity for a control. */
function page(controlId: string, valid: string[], invalid: string[] = []): OptionPage {
  return {
    control_id: controlId, total_count: valid.length + invalid.length, offset: 0, limit: 100,
    values: valid.map((value) => ({ value, label: value })),
    validity: { control_id: controlId, valid, invalid },
  }
}

/** A saved record for this scope, as an accepted Apply would have written it. */
function savedRecord(selections: Record<string, unknown>): Record<string, string> {
  const key = managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID)
  return {
    [key]: JSON.stringify({
      version: MANAGED_V2_SAVED_CONTROL_VERSION, actorId: 'actor-1',
      sessionRevision: getAuthenticatedSessionAuthority().revision,
      dashboardId: DASHBOARD_ID, fingerprint: 'fp-abc', resetEpoch: 2, selections,
    }),
  }
}

function mount(storage: ManagedSavedControlStorage) {
  return renderHook(() => useManagedV2DashboardControls(binding(), scope(), dataState, storage))
}

const accept = () => true

beforeEach(() => {
  beginAuthenticatedSession('test-token')
})

describe('managed v2 draft and applied selections', () => {
  it('keeps an edit in the draft and writes nothing to storage', () => {
    const { storage, writes } = memoryStorage()
    const { result } = mount(storage)
    expect(result.current.draft.audience).toBeNull()
    expect(result.current.applied.audience).toBeNull()
    expect(result.current.dirty).toBe(false)
    expect(result.current.restorePending).toBe(false)

    act(() => { result.current.setSelection('audience', 'Adults 18+') })
    expect(result.current.draft.audience).toBe('Adults 18+')
    expect(result.current.applied.audience).toBeNull()
    expect(result.current.dirty).toBe(true)
    expect(writes).toEqual([])
  })

  it('refuses Apply until the draft context has an accepted validity snapshot', () => {
    const { storage, writes } = memoryStorage()
    const hook = mount(storage)
    act(() => { hook.result.current.setSelection('audience', 'Adults 18+') })
    let outcome: string | null = null
    act(() => { outcome = hook.result.current.apply() })
    expect(outcome).toBe('pending_validity')
    expect(hook.result.current.applied.audience).toBeNull()
    expect(writes).toEqual([])
  })

  it('applies the draft once the authoritative snapshot accepts it and writes the record', () => {
    const { storage, writes } = memoryStorage()
    const { result } = mount(storage)
    act(() => { result.current.setSelection('audience', 'Adults 18+') })
    act(() => { result.current.applyValidity([page('audience', ['Adults 18+'])], accept) })
    let outcome: string | null = null
    act(() => { outcome = result.current.apply() })
    expect(outcome).toBe('applied')
    expect(result.current.applied.audience).toBe('Adults 18+')
    expect(result.current.dirty).toBe(false)
    expect(writes).toEqual([managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID)])
    expect(JSON.parse(storage.getItem(managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID))!))
      .toMatchObject({ selections: { audience: 'Adults 18+' } })
  })

  it('applies an unchanged selection as a no-op with no storage write', () => {
    const { storage, writes } = memoryStorage()
    const { result } = mount(storage)
    act(() => { result.current.setSelection('audience', 'Adults 18+') })
    act(() => { result.current.applyValidity([page('audience', ['Adults 18+'])], accept) })
    act(() => { result.current.apply() })
    expect(writes).toHaveLength(1)

    let outcome: string | null = null
    act(() => { outcome = result.current.apply() })
    expect(outcome).toBe('unchanged')
    expect(writes).toHaveLength(1)
  })

  it('refuses a missing or invalid audience and never writes it', () => {
    const missing = mount(memoryStorage().storage)
    let outcome: string | null = null
    act(() => { missing.result.current.setSelection('category', ['Retail']) })
    act(() => {
      missing.result.current.applyValidity([
        page('audience', [], []), page('category', ['Retail']),
      ], accept)
    })
    act(() => { outcome = missing.result.current.apply() })
    expect(outcome).toBe('missing_selection')

    const invalid = memoryStorage()
    const hook = mount(invalid.storage)
    act(() => { hook.result.current.setSelection('audience', 'W 99+') })
    act(() => { hook.result.current.applyValidity([page('audience', [], ['W 99+'])], accept) })
    act(() => { outcome = hook.result.current.apply() })
    expect(outcome).toBe('invalid_selection')
    expect(hook.result.current.applied.audience).toBeNull()
    expect(invalid.writes).toEqual([])
  })

  it('prunes only the draft and leaves the applied selection and the record untouched', () => {
    const { storage, writes, values } = memoryStorage()
    const { result } = mount(storage)
    act(() => { result.current.setSelection('audience', 'Adults 18+') })
    act(() => { result.current.applyValidity([page('audience', ['Adults 18+'])], accept) })
    act(() => { result.current.apply() })
    const committed = values.get(managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID))
    expect(writes).toHaveLength(1)

    act(() => { result.current.setSelection('category', ['Retail', 'Unverified']) })
    act(() => {
      result.current.applyValidity([
        page('audience', ['Adults 18+']),
        page('category', ['Retail'], ['Unverified']),
      ], accept)
    })
    expect(result.current.draft.category).toEqual(['Retail'])
    expect(result.current.applied.category).toEqual([])
    expect(writes).toHaveLength(1)
    expect(values.get(managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID))).toBe(committed)
  })

  it('discards draft edits back to the applied selection', () => {
    const { storage } = memoryStorage()
    const { result } = mount(storage)
    act(() => { result.current.setSelection('audience', 'Adults 18+') })
    act(() => { result.current.setSelection('category', ['Retail']) })
    act(() => { result.current.discard() })
    expect(result.current.draft).toEqual(result.current.applied)
    expect(result.current.dirty).toBe(false)
    expect(result.current.applied.audience).toBeNull()
  })

  it('keeps a saved selection as the draft until the authoritative validity settles it', () => {
    const { storage, writes } = memoryStorage(savedRecord({ audience: 'Adults 18+', category: ['Retail'] }))
    const { result } = mount(storage)
    // A saved audience is a draft only: it is never applied before acceptance.
    expect(result.current.draft.audience).toBe('Adults 18+')
    expect(result.current.applied.audience).toBeNull()
    expect(result.current.restorePending).toBe(true)
    expect(writes).toEqual([])

    act(() => { result.current.applyValidity([
      page('audience', ['Adults 18+']), page('category', ['Retail']),
    ], accept) })
    act(() => { result.current.settleRestore(true) })
    expect(result.current.applied.audience).toBe('Adults 18+')
    expect(result.current.restorePending).toBe(false)
    expect(writes).toHaveLength(1)
  })

  it('clears an invalid saved audience and requires an explicit choice', () => {
    const { storage, writes } = memoryStorage(savedRecord({ audience: 'W 99+' }))
    const { result } = mount(storage)
    expect(result.current.restorePending).toBe(true)
    act(() => { result.current.applyValidity([page('audience', [], ['W 99+'])], accept) })
    act(() => { result.current.settleRestore(false) })
    expect(result.current.draft.audience).toBeNull()
    expect(result.current.applied.audience).toBeNull()
    expect(result.current.restorePending).toBe(false)
    expect(writes).toEqual([])
  })

  it('refuses a restore whose recorded draft no longer matches or validates', () => {
    const diverged = memoryStorage(savedRecord({ audience: 'Adults 18+' }))
    const first = mount(diverged.storage)
    act(() => { first.result.current.applyValidity([page('audience', ['Adults 18+'])], accept) })
    // The draft changed after the snapshot was recorded, so the recorded
    // acceptance no longer describes the draft being promoted.
    act(() => { first.result.current.setSelection('category', ['Retail']) })
    act(() => { first.result.current.settleRestore(true) })
    expect(first.result.current.applied.audience).toBeNull()
    expect(diverged.writes).toEqual([])

    const invalid = memoryStorage(savedRecord({ audience: 'Adults 18+' }))
    const second = mount(invalid.storage)
    // The authoritative snapshot refuses the saved audience; a caller that
    // still asked to accept must not be trusted.
    act(() => { second.result.current.applyValidity([page('audience', [], ['Adults 18+'])], accept) })
    act(() => { second.result.current.settleRestore(true) })
    expect(second.result.current.applied.audience).toBeNull()
    expect(invalid.writes).toEqual([])
  })

  it('resets both selections on a reset epoch change without restoring the old record', () => {
    const { storage, writes } = memoryStorage(savedRecord({ audience: 'Adults 18+' }))
    const { result, rerender } = renderHook(
      ({ state }: { state: DashboardPackageDataState }) =>
        useManagedV2DashboardControls(binding(), scope(), state, storage),
      { initialProps: { state: dataState } },
    )
    expect(result.current.draft.audience).toBe('Adults 18+')
    act(() => { rerender({ state: { ...dataState, reset_epoch: 3 } }) })
    expect(result.current.draft.audience).toBeNull()
    expect(result.current.applied.audience).toBeNull()
    expect(result.current.restorePending).toBe(false)
    expect(writes).toEqual([])
  })
})

describe('managed v2 validity helpers', () => {
  it('reports the audience validity only when a page covers the value', () => {
    const filters = binding().snapshot.filters
    expect(audienceSelectionValidity(filters, { audience: 'Adults 18+' }, [page('audience', ['Adults 18+'])])).toBe(true)
    expect(audienceSelectionValidity(filters, { audience: 'Adults 18+' }, [page('audience', [], ['Adults 18+'])])).toBe(false)
    expect(audienceSelectionValidity(filters, { audience: 'Adults 18+' }, [])).toBeNull()
    expect(audienceSelectionValidity(filters, { audience: null }, [page('audience', [], [])])).toBe(false)
  })

  it('reports every selected value a snapshot explicitly refuses', () => {
    const filters = binding().snapshot.filters
    const values = invalidSelectionValues(
      filters,
      { audience: 'Adults 18+', category: ['Retail', 'Unverified'], entities: ['Named'], profile: 2025 },
      [page('category', ['Retail'], ['Unverified']), page('entities', [], ['Named']), page('profile', [], ['2025'])],
    )
    expect(values).toEqual(['Unverified', 'Named', '2025'])
  })
})
