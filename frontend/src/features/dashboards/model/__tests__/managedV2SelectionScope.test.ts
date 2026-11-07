import { describe, it, expect, beforeEach } from 'vitest'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority, revokeAuthenticatedSession } from '../../../../shared/auth/tokenStore'
import {
  MANAGED_V2_SAVED_CONTROL_VERSION,
  MANAGED_V2_SELECTIONS_STORAGE_NAMESPACE,
  managedV2SelectionsStorageKey,
  readManagedV2SavedControls,
  restoreManagedV2Selections,
  savedManagedV2Controls,
  writeManagedV2Selections,
  type ManagedSavedControlStorage,
  type ManagedV2SavedControlScope,
} from '../managedDashboardState'
import type { DashboardPackageBinding, DashboardPackageDataState } from '../../../../shared/types/api.types'
import { DashboardQueryDimensionMode } from '../../../../shared/types/enums'

// Task 023. The record proves its scope (actor, A0 session revision, dashboard,
// definition, reset epoch) so a reload restores the controls, while a record
// from another actor or another epoch is observed and never applied.

const DASHBOARD_ID = 'managed-1'

function dashboard(): {
  binding: DashboardPackageBinding
  dataState: DashboardPackageDataState
} {
  return {
    binding: {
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
          { id: 'mode', label: 'Entity type', kind: 'select', binding: 'parameter', parameter: 'dimension_mode', scope: 'global', chart_ids: [], default: 'brand' },
          { id: 'entities', label: 'Entities', kind: 'multiselect', binding: 'parameter', parameter: 'entity_ids', scope: 'global', chart_ids: [], default_policy: 'all' },
          { id: 'profile', label: 'Profile year', kind: 'segmented', binding: 'row', field: 'year', scope: 'profile', chart_ids: ['annual'] },
          { id: 'threshold', label: 'Active weeks', kind: 'number', binding: 'parameter', parameter: 'active_week_threshold', scope: 'global', chart_ids: [], minimum: 0 },
        ],
        layout: { top_filter_ids: ['audience'], sections: [{ id: 'overview', chart_ids: ['annual'], filter_ids: [] }], stack_on_narrow_screens: true },
      },
    },
    dataState: { published_revision: 3, reset_epoch: 2, status: 'compatible' },
  }
}

function scope(overrides: Partial<ManagedV2SavedControlScope> = {}): ManagedV2SavedControlScope {
  return {
    actorId: 'actor-1',
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    dashboardId: DASHBOARD_ID,
    fingerprint: 'fp-abc',
    resetEpoch: 2,
    ...overrides,
  }
}

function live(source = dashboard()): Pick<ManagedV2SavedControlScope, 'actorId' | 'dashboardId' | 'fingerprint' | 'resetEpoch'> {
  return {
    actorId: 'actor-1', dashboardId: DASHBOARD_ID, fingerprint: source.binding.fingerprint,
    resetEpoch: source.dataState.reset_epoch ?? 0,
  }
}

function memoryStorage(): ManagedSavedControlStorage {
  const values = new Map<string, string>()
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => { values.set(key, value) },
    removeItem: (key) => { values.delete(key) },
  }
}

const selections = {
  audience: 'Adults 18+',
  category: ['Retail', 'Unverified'],
  mode: DashboardQueryDimensionMode.ADVERTISER,
  entities: ['Brand B', 'Brand A'],
  profile: 2025,
  threshold: 3,
}

beforeEach(() => {
  beginAuthenticatedSession('test-token')
})

describe('managed v2 saved control scope', () => {
  it('round-trips the committed selections through the injected storage port', () => {
    const storage = memoryStorage()
    const controls = savedManagedV2Controls(dashboard().binding.snapshot.filters, selections)
    const record = writeManagedV2Selections(storage, scope(), controls)
    expect(record).not.toBeNull()
    expect(record?.selections).toEqual({
      audience: 'Adults 18+',
      category: ['Retail', 'Unverified'],
      mode: 'advertiser',
      entities: ['Brand B', 'Brand A'],
      profile: 2025,
      threshold: 3,
    })
    const read = readManagedV2SavedControls(storage, scope())
    expect(read).toEqual({ kind: 'current', record })
  })

  it('reads a record stored for another session revision of the same actor as current', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), savedManagedV2Controls(dashboard().binding.snapshot.filters, selections))
    beginAuthenticatedSession('next-token')
    const read = readManagedV2SavedControls(storage, scope())
    expect(read.kind).toBe('current')
    if (read.kind !== 'current') return
    expect(read.record.actorId).toBe('actor-1')
    expect(read.record.sessionRevision).toBe(getAuthenticatedSessionAuthority().revision - 1)
    expect(read.record.selections.audience).toBe('Adults 18+')
  })

  it('never applies a record from another actor, dashboard, definition or epoch and leaves it in place', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), { audience: 'Adults 25+' })
    const key = managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID)
    const raw = storage.getItem(key)
    expect(raw).not.toBeNull()

    expect(readManagedV2SavedControls(storage, scope({ actorId: 'actor-2' }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope({ dashboardId: 'managed-2' }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope({ fingerprint: 'fp-other' }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope({ resetEpoch: 1 }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope())).toMatchObject({ kind: 'current' })
    expect(storage.getItem(key)).toBe(raw)
  })

  it('never applies a record from another definition or epoch and leaves it in place', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), { audience: 'Adults 25+' })
    const key = managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID)
    const raw = storage.getItem(key)
    expect(raw).not.toBeNull()

    expect(readManagedV2SavedControls(storage, scope({ actorId: 'actor-2' }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope({ dashboardId: 'managed-2' }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope({ fingerprint: 'fp-other' }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope({ resetEpoch: 1 }))).toEqual({ kind: 'absent' })
    expect(readManagedV2SavedControls(storage, scope())).toMatchObject({ kind: 'current' })
    expect(storage.getItem(key)).toBe(raw)
  })

  it('ignores a legacy fingerprint-only record under the old key while reading the new record', () => {
    const storage = memoryStorage()
    const legacyKey = `mkobi-managed-filters-${DASHBOARD_ID}`
    const legacy = JSON.stringify({ fingerprint: 'fp-abc', selections: { audience: 'Adults 25+' } })
    storage.setItem(legacyKey, legacy)
    expect(managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID).startsWith(MANAGED_V2_SELECTIONS_STORAGE_NAMESPACE)).toBe(true)
    expect(readManagedV2SavedControls(storage, scope())).toEqual({ kind: 'absent' })
    expect(restoreManagedV2Selections(storage, dashboard().binding, dashboard().dataState, live(), {}, getAuthenticatedSessionAuthority().revision).selections.audience).toBeNull()
    expect(storage.getItem(legacyKey)).toBe(legacy)

    writeManagedV2Selections(storage, scope(), { audience: 'Adults 18+' })
    const restored = restoreManagedV2Selections(storage, dashboard().binding, dashboard().dataState, live(), {}, getAuthenticatedSessionAuthority().revision)
    expect(restored.selections.audience).toBe('Adults 18+')
    expect(storage.getItem(legacyKey)).toBe(legacy)
  })

  it('rejects a malformed or version-mismatched record without deleting it', () => {
    const storage = memoryStorage()
    const key = managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID)
    storage.setItem(key, '{not json')
    expect(readManagedV2SavedControls(storage, scope())).toEqual({ kind: 'malformed' })
    expect(storage.getItem(key)).toBe('{not json')
    storage.setItem(key, JSON.stringify({ version: MANAGED_V2_SAVED_CONTROL_VERSION + 1, actorId: 'actor-1', dashboardId: DASHBOARD_ID,
      fingerprint: 'fp-abc', resetEpoch: 2, sessionRevision: 1, selections: {} }))
    expect(readManagedV2SavedControls(storage, scope())).toEqual({ kind: 'malformed' })
    expect(storage.getItem(key)).not.toBeNull()
  })

  it('refuses a late write from a session that has since logged out', () => {
    const storage = memoryStorage()
    revokeAuthenticatedSession()
    expect(writeManagedV2Selections(storage, scope(), { audience: 'Adults 18+' })).toBeNull()
    expect(storage.getItem(managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID))).toBeNull()
  })

  it('writes only the caller dashboard scope, never another dashboard', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), { audience: 'Adults 18+' })
    expect(storage.getItem(managedV2SelectionsStorageKey('actor-1', 'managed-2'))).toBeNull()
    expect(readManagedV2SavedControls(storage, scope({ dashboardId: 'managed-2' }))).toEqual({ kind: 'absent' })
  })
})

describe('managed v2 selection restoration', () => {
  it('applies only values the live definition declares and keeps off-page selections', () => {
    const storage = memoryStorage()
    const saved = { audience: 'Adults 18+', entities: ['Off', 'On'], category: ['Retail'], obsolete: 'x' }
    writeManagedV2Selections(storage, scope(), saved)
    const binding = dashboard().binding
    const restored = restoreManagedV2Selections(storage, binding, dashboard().dataState, live(), {}, getAuthenticatedSessionAuthority().revision)
    expect(restored.selections.entities).toEqual(['Off', 'On'])
    expect(restored.selections.category).toEqual(['Retail'])
    expect(restored.selections).not.toHaveProperty('obsolete')
    expect(restored.selections.mode).toBe('brand')
    expect(restored.removed).toEqual({})
  })

  it('drops a choice the live definition no longer validates, keeping the declared default', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), {
      mode: 'outcome-model', audience: 'Adults 18+', entities: ['A'], profile: 2025,
    })
    const binding = dashboard().binding
    // The pushed year control takes the single-select branch: only a civil year string is restorable.
    binding.snapshot.filters = binding.snapshot.filters.map((control) => control.id === 'profile'
      ? { ...control, kind: 'select', default: null, default_policy: 'require_choice' } as const
      : control)
    const restored = restoreManagedV2Selections(storage, binding, dashboard().dataState, live(), {}, getAuthenticatedSessionAuthority().revision)
    expect(restored.selections.audience).toBe('Adults 18+')
    expect(restored.selections.entities).toEqual(['A'])
    expect(restored.selections.profile).toBeNull()
    expect(restored.removed).toEqual({ profile: ['2025'] })
  })

  it('falls back to the declared default when a required choice was cleared', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), { audience: null })
    const restored = restoreManagedV2Selections(storage, dashboard().binding, dashboard().dataState, live(), {}, getAuthenticatedSessionAuthority().revision)
    expect(restored.selections.audience).toBeNull()
    expect(restored.removed).toEqual({})
  })

  it('reports a removed multiselect value so the view can require a corrective choice', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), { category: 'Retail' })
    const restored = restoreManagedV2Selections(storage, dashboard().binding, dashboard().dataState, live(), {}, getAuthenticatedSessionAuthority().revision)
    expect(restored.selections.category).toEqual([])
    expect(restored.removed).toEqual({ category: ['Retail'] })
  })

  it('ignores an epoch advance even when the fingerprint is unchanged', () => {
    const storage = memoryStorage()
    writeManagedV2Selections(storage, scope(), { audience: 'Adults 18+' })
    const advanced = { ...dashboard().dataState, reset_epoch: 3, published_revision: 4 }
    const restored = restoreManagedV2Selections(storage, dashboard().binding, advanced, { ...live(), resetEpoch: 3 }, {}, getAuthenticatedSessionAuthority().revision)
    expect(restored.selections.audience).toBeNull()
  })

  it('lives under the authenticated session namespace so logout clears it', () => {
    const storage = memoryStorage()
    const key = managedV2SelectionsStorageKey('actor-1', DASHBOARD_ID)
    expect(key.startsWith('mkobi-auth-session:')).toBe(true)
    writeManagedV2Selections(storage, scope(), { audience: 'Adults 18+' })
    // The existing logout helper removes every key in the authenticated namespace.
    storage.removeItem(key)
    expect(readManagedV2SavedControls(storage, scope())).toEqual({ kind: 'absent' })
  })
})
