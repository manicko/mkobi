import { describe, expect, it } from 'vitest'
import { createDashboardSchema } from '../../../shared/types/formSchemas'
import {
  DASHBOARD_CREATION_MODES,
  createBlankDraft,
  createPackageDraft,
  genericDashboardDraftSchema,
  packageDashboardDraftSchema,
  selectPackage,
  suggestPackageName,
  switchCreationMode,
  validateDashboardCreation,
} from '../model/dashboardCreation'
import type { DashboardPackageDescriptor } from '../model/dashboardPackage.types'

const THEISS: DashboardPackageDescriptor = { key: 'theiss', title: 'Тейсс · рынок', version: '2.0.0' }
const OTHER: DashboardPackageDescriptor = { key: 'retail', title: 'Retail overview', version: '1.0.0' }
const CATALOG: readonly DashboardPackageDescriptor[] = [THEISS, OTHER]

describe('creation mode shape', () => {
  it('defaults to the blank mode with no package reference', () => {
    const draft = createBlankDraft()
    expect(draft.mode).toBe(DASHBOARD_CREATION_MODES.BLANK)
    expect(draft).not.toHaveProperty('package')
  })

  it('represents the package mode only through an explicit package slot', () => {
    const draft = createPackageDraft(THEISS, 'Рынок')
    expect(draft.mode).toBe(DASHBOARD_CREATION_MODES.FROM_PACKAGE)
    expect(draft.package).toBe(THEISS)
  })
})

describe('blank mode', () => {
  it('projects name, description and layout for the unchanged generic path', () => {
    const result = validateDashboardCreation(createBlankDraft('My Dashboard', 'A description', 'grid'))
    expect(result).toEqual({
      ok: true,
      request: { name: 'My Dashboard', description: 'A description', layout: 'grid' },
    })
  })

  it('accepts Unicode names under the shared code-point rule', () => {
    const result = validateDashboardCreation(createBlankDraft('Рынок Москвы'))
    expect(result.ok).toBe(true)
    if (!result.ok) return
    expect(result.request).toMatchObject({ name: 'Рынок Москвы' })
  })

  it('accepts "Рынок Москвы" in the package mode too', () => {
    const result = validateDashboardCreation(createPackageDraft(THEISS, 'Рынок Москвы'))
    expect(result.ok).toBe(true)
  })

  it('keeps the generic length bounds', () => {
    const short = validateDashboardCreation(createBlankDraft('ab'))
    const long = validateDashboardCreation(createBlankDraft('a'.repeat(101)))
    expect(short.ok).toBe(false)
    expect(long.ok).toBe(false)
  })

  it('rejects a description beyond the generic bound', () => {
    const result = validateDashboardCreation(createBlankDraft('Valid name', 'x'.repeat(201)))
    expect(result.ok).toBe(false)
  })

  it('behaves identically to the owned generic schema for the same inputs', () => {
    const inputs = [
      { name: 'My Dashboard', description: undefined, layout: undefined },
      { name: 'Рынок', description: '', layout: undefined },
      { name: 'a'.repeat(101), description: undefined, layout: 'grid' },
      { name: 'ok name', description: 'x'.repeat(201), layout: 'two-columns' },
    ] as const
    for (const input of inputs) {
      const generic = createDashboardSchema.safeParse(input)
      const local = genericDashboardDraftSchema.safeParse(input)
      expect(local.success).toBe(generic.success)
    }
  })
})

describe('package mode', () => {
  it('projects only name and description; a hidden layout never reaches the request', () => {
    const draft = { ...createPackageDraft(THEISS, 'Рынок Москвы', 'Café'), layout: 'grid' }
    const result = validateDashboardCreation(draft)
    expect(result).toEqual({ ok: true, request: { name: 'Рынок Москвы', description: 'Café' } })
    if (!result.ok) return
    expect(result.request).not.toHaveProperty('layout')
    expect(result.request).not.toHaveProperty('dashboard_id')
  })

  it('accepts Unicode instance names under the shared rule', () => {
    const result = validateDashboardCreation(createPackageDraft(THEISS, 'Рынок Москвы (2026)'))
    expect(result.ok).toBe(true)
  })

  it('rejects a missing package selection even with a valid name', () => {
    const draft = switchCreationMode(createBlankDraft('Valid name'), DASHBOARD_CREATION_MODES.FROM_PACKAGE)
    const result = validateDashboardCreation(draft)
    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.issues).toEqual([
      { field: 'package', message: 'Select a package to create a dashboard from' },
    ])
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

  it('shares one name rule with the generic schema', () => {
    const unicode = { name: 'Рынок Москвы', description: undefined }
    expect(packageDashboardDraftSchema.safeParse(unicode).success).toBe(true)
    expect(genericDashboardDraftSchema.safeParse(unicode).success).toBe(true)
    for (const name of ['ab', 'a'.repeat(100), 'a'.repeat(101), '😀'.repeat(100), '😀'.repeat(101)]) {
      const input = { name, description: undefined }
      expect(packageDashboardDraftSchema.safeParse(input).success).toBe(
        genericDashboardDraftSchema.safeParse(input).success,
      )
    }
  })
})

describe('package selection policy', () => {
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

describe('mode changes', () => {
  it('keeps the common values and drops the hidden blank layout', () => {
    const blank = createBlankDraft('Shared name', 'Shared desc', 'grid')
    const pkg = switchCreationMode(blank, DASHBOARD_CREATION_MODES.FROM_PACKAGE)
    expect(pkg).toEqual({
      mode: DASHBOARD_CREATION_MODES.FROM_PACKAGE,
      package: null,
      name: 'Shared name',
      description: 'Shared desc',
    })
    expect(pkg).not.toHaveProperty('layout')
  })

  it('drops the package reference going back to blank and keeps the text', () => {
    const pkg = createPackageDraft(THEISS, 'Kept name', 'Kept desc')
    const blank = switchCreationMode(pkg, DASHBOARD_CREATION_MODES.BLANK)
    expect(blank).toEqual({
      mode: DASHBOARD_CREATION_MODES.BLANK,
      name: 'Kept name',
      description: 'Kept desc',
      layout: undefined,
    })
  })

  it('is a no-op when the mode is unchanged', () => {
    const pkg = createPackageDraft(THEISS, 'Same')
    expect(switchCreationMode(pkg, DASHBOARD_CREATION_MODES.FROM_PACKAGE)).toBe(pkg)
  })
})

describe('package title suggestion', () => {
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

  it('preserves a dirty name across a package switch', () => {
    const dirty = suggestPackageName('Рынок мой', THEISS, '')
    expect(dirty).toBe('Рынок мой')
    expect(suggestPackageName(dirty, OTHER, '')).toBe('Рынок мой')
  })
})
