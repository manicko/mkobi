import { describe, expect, it } from 'vitest'
import * as creation from '../model/dashboardCreation'
import {
  createPackageDraft,
  createPackageDraftWithNoSelection,
  packageDashboardDraftSchema,
  selectPackage,
  suggestPackageName,
  validateDashboardCreation,
} from '../model/dashboardCreation'
import type { DashboardPackageDescriptor } from '../model/dashboardPackage.types'

const THEISS: DashboardPackageDescriptor = { key: 'theiss', title: 'Тейсс · рынок', version: '2.0.0' }
const OTHER: DashboardPackageDescriptor = { key: 'retail', title: 'Retail overview', version: '1.0.0' }
const CATALOG: readonly DashboardPackageDescriptor[] = [THEISS, OTHER]

describe('template-only draft shape', () => {
  it('starts with no template selection and the shared text fields', () => {
    expect(createPackageDraftWithNoSelection()).toEqual({ package: null, name: '', description: '' })
    expect(createPackageDraft(THEISS, 'Рынок', 'Описание')).toEqual({
      package: THEISS,
      name: 'Рынок',
      description: 'Описание',
    })
  })

  it('has no legacy blank mode or generic create schema exports', () => {
    for (const removed of [
      'DASHBOARD_CREATION_MODES',
      'genericDashboardDraftSchema',
      'createBlankDraft',
      'switchCreationMode',
    ]) {
      expect(removed in creation, removed).toBe(false)
    }
  })
})

describe('template selection validation', () => {
  it('refuses a missing template selection with the required message and no request', () => {
    const result = validateDashboardCreation(createPackageDraftWithNoSelection('Valid name'))
    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.issues).toEqual([
      { field: 'package', message: 'Select a template to create a dashboard from' },
    ])
  })

  it('reports both the missing selection and field issues together', () => {
    const result = validateDashboardCreation(createPackageDraftWithNoSelection('ab'))
    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.issues.map((issue) => issue.field)).toEqual(['package', 'name'])
  })

  it('projects only name and description for the selected template', () => {
    const draft = { ...createPackageDraft(THEISS, 'Рынок Москвы', 'Café'), layout: 'grid' }
    const result = validateDashboardCreation(draft)
    expect(result).toEqual({ ok: true, request: { name: 'Рынок Москвы', description: 'Café' } })
    if (!result.ok) return
    expect(result.request).not.toHaveProperty('layout')
    expect(result.request).not.toHaveProperty('config')
    expect(result.request).not.toHaveProperty('dashboard_id')
  })

  it('accepts Unicode instance names under the shared rule', () => {
    expect(validateDashboardCreation(createPackageDraft(THEISS, 'Рынок Москвы (2026)')).ok).toBe(true)
  })

  it('bounds the name at 3 and 100 characters', () => {
    expect(validateDashboardCreation(createPackageDraft(THEISS, 'ab')).ok).toBe(false)
    expect(validateDashboardCreation(createPackageDraft(THEISS, 'a'.repeat(101))).ok).toBe(false)
    expect(validateDashboardCreation(createPackageDraft(THEISS, 'a'.repeat(100))).ok).toBe(true)
  })

  it('bounds the optional description at 200 characters and omits an empty one', () => {
    expect(validateDashboardCreation(createPackageDraft(THEISS, 'Valid', 'x'.repeat(201))).ok).toBe(false)
    expect(validateDashboardCreation(createPackageDraft(THEISS, 'Valid', 'x'.repeat(200))).ok).toBe(true)
    expect(validateDashboardCreation(createPackageDraft(THEISS, 'Valid', ''))).toEqual({
      ok: true,
      request: { name: 'Valid' },
    })
  })

  it('applies the shared 3..100 Unicode code-point rule to the draft schema', () => {
    expect(packageDashboardDraftSchema.safeParse({ name: 'Рынок Москвы' }).success).toBe(true)
    for (const name of ['ab', 'a'.repeat(100), 'a'.repeat(101), '😀'.repeat(100), '😀'.repeat(101)]) {
      expect(packageDashboardDraftSchema.safeParse({ name }).success).toBe(
        validateDashboardCreation(createPackageDraft(THEISS, name)).ok,
      )
    }
  })
})

describe('template selection policy', () => {
  it('resolves a selected descriptor only when it is in the supplied catalog', () => {
    expect(selectPackage(CATALOG, THEISS)).toBe(THEISS)
    expect(selectPackage(CATALOG, { key: 'theiss', title: 'spoofed' })).toBe(THEISS)
  })

  it('never turns arbitrary text or a stale row into an accepted selection', () => {
    expect(selectPackage(CATALOG, 'theiss')).toBeNull()
    expect(selectPackage(CATALOG, { key: 'theiss' })).toBe(THEISS)
    expect(selectPackage(CATALOG, { key: 'deleted-package' })).toBeNull()
    expect(selectPackage(CATALOG, { title: THEISS.title })).toBeNull()
    expect(selectPackage([], THEISS)).toBeNull()
    expect(selectPackage(CATALOG, null)).toBeNull()
  })
})

describe('template title suggestion', () => {
  it('fills an empty name with the title and never truncates it', () => {
    const longTitle = { ...THEISS, title: 'T'.repeat(140) }
    expect(suggestPackageName('', THEISS)).toBe(THEISS.title)
    expect(suggestPackageName('', longTitle)).toBe(longTitle.title)
    // The over-long suggestion stays editable and is reported, not cut.
    const draft = createPackageDraft(longTitle, suggestPackageName('', longTitle))
    const result = validateDashboardCreation(draft)
    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.issues[0]).toMatchObject({ field: 'name', message: 'Name must be at most 100 characters' })
  })

  it('replaces a previous suggestion but preserves a dirty name', () => {
    const first = suggestPackageName('', THEISS)
    const second = suggestPackageName(first, OTHER, first)
    expect(second).toBe(OTHER.title)
    expect(suggestPackageName('My own name', OTHER, first)).toBe('My own name')
  })

  it('preserves a dirty name across a template switch', () => {
    const dirty = suggestPackageName('Рынок мой', THEISS, '')
    expect(dirty).toBe('Рынок мой')
    expect(suggestPackageName(dirty, OTHER, '')).toBe('Рынок мой')
  })
})
