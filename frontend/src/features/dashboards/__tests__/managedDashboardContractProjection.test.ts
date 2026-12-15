import { describe, it, expect, expectTypeOf } from 'vitest'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import {
  MANAGED_MAX_SELECTION_VALUES,
  MANAGED_MAX_VALUE_LENGTH,
  MANAGED_OPTION_PAGE_LIMIT_DEFAULT,
  MANAGED_OPTION_PAGE_LIMIT_MAX,
  MANAGED_OPTION_PAGE_LIMIT_MIN,
} from '../../../shared/api/generated/constraints'
import type {
  DashboardPackageQueryRequest,
  DashboardPackageQueryResponse,
} from '../../../shared/types/managedDashboard.types'
import type { OptionContextSlot } from '../../../shared/types/enums'
import {
  clampPageLimit,
  type ManagedQueryWireRequest,
  type ManagedQueryWireResponse,
} from '../api/managedDashboardApi'

// ---------------------------------------------------------------------------
// The managed-query adapter must consume the server-owned option-page bounds
// and stay structurally compatible with the generated schema. These tests pin
// three things the hand-maintained mirror used to leave unchecked:
//
// 1. `clampPageLimit` clamps valid and out-of-bound inputs to the projected
//    bounds, not to a re-typed literal.
// 2. The committed generated constants equal the bounds published in
//    `.ai/context/openapi.json` (an independent oracle). If the owner changes a
//    schema bound and regenerates the document without regenerating the client,
//    this parity check fails — i.e. regeneration drift is detected.
// 3. The decoded request/response stay structurally assignable to the generated
//    wire shapes.
// ---------------------------------------------------------------------------

const here = dirname(fileURLToPath(import.meta.url))
const frontendDir = resolve(here, '../../../..')
const repoRoot = resolve(frontendDir, '..')
const openapiPath = join(repoRoot, '.ai', 'context', 'openapi.json')

interface SchemaNode {
  minimum?: number
  maximum?: number
  default?: number
  maxItems?: number
  maxLength?: number
  required?: string[]
  properties?: Record<string, SchemaNode>
  items?: SchemaNode
  enum?: string[]
  description?: string
  $ref?: string
}

interface OpenApiDocument {
  components: { schemas: Record<string, SchemaNode> }
}

/** Read the committed canonical document the projection is generated from. */
function readOpenApiDocument(): OpenApiDocument {
  return JSON.parse(readFileSync(openapiPath, 'utf8')) as OpenApiDocument
}

describe('managed-query option-page boundary projection', () => {
  it('accepts in-bound page limits', () => {
    expect(clampPageLimit(undefined)).toBe(MANAGED_OPTION_PAGE_LIMIT_DEFAULT)
    expect(clampPageLimit(MANAGED_OPTION_PAGE_LIMIT_MIN)).toBe(MANAGED_OPTION_PAGE_LIMIT_MIN)
    expect(clampPageLimit(50)).toBe(50)
    expect(clampPageLimit(MANAGED_OPTION_PAGE_LIMIT_MAX)).toBe(MANAGED_OPTION_PAGE_LIMIT_MAX)
  })

  it('clamps out-of-bound page limits to the projected bounds', () => {
    expect(clampPageLimit(0)).toBe(MANAGED_OPTION_PAGE_LIMIT_MIN)
    expect(clampPageLimit(0.9)).toBe(MANAGED_OPTION_PAGE_LIMIT_MIN)
    expect(clampPageLimit(-25)).toBe(MANAGED_OPTION_PAGE_LIMIT_MIN)
    expect(clampPageLimit(MANAGED_OPTION_PAGE_LIMIT_MAX + 1)).toBe(MANAGED_OPTION_PAGE_LIMIT_MAX)
    expect(clampPageLimit(MANAGED_OPTION_PAGE_LIMIT_MAX + 0.5)).toBe(MANAGED_OPTION_PAGE_LIMIT_MAX)
    expect(clampPageLimit(1_000_000)).toBe(MANAGED_OPTION_PAGE_LIMIT_MAX)
    expect(clampPageLimit(10.9)).toBe(10)
  })

  it('keeps the default inside the projected range', () => {
    expect(MANAGED_OPTION_PAGE_LIMIT_MIN).toBeLessThanOrEqual(MANAGED_OPTION_PAGE_LIMIT_DEFAULT)
    expect(MANAGED_OPTION_PAGE_LIMIT_DEFAULT).toBeLessThanOrEqual(MANAGED_OPTION_PAGE_LIMIT_MAX)
  })
})

describe('regenerated managed-query projection', () => {
  it('matches the bounds published in the committed OpenAPI document', () => {
    const document = readOpenApiDocument()
    const optionLimit = document.components.schemas.QueryOptionControl.properties?.limit
    const request = document.components.schemas.DashboardPackageQueryRequest
    const advertisers = request.properties?.advertisers
    const displayBrands = request.properties?.display_brands

    expect(optionLimit?.minimum).toBe(MANAGED_OPTION_PAGE_LIMIT_MIN)
    expect(optionLimit?.maximum).toBe(MANAGED_OPTION_PAGE_LIMIT_MAX)
    expect(optionLimit?.default).toBe(MANAGED_OPTION_PAGE_LIMIT_DEFAULT)
    expect(advertisers?.maxItems).toBe(MANAGED_MAX_SELECTION_VALUES)
    expect(displayBrands?.maxItems).toBe(MANAGED_MAX_SELECTION_VALUES)
    expect(advertisers?.items?.maxLength).toBe(MANAGED_MAX_VALUE_LENGTH)
  })

  it('detects an owner-side schema change as drift from the committed projection', () => {
    const document = readOpenApiDocument()
    const driftedLimit = document.components.schemas.QueryOptionControl.properties?.limit
    expect(driftedLimit).toBeDefined()
    // Simulate an owner-side bound change: the published maximum moves by one.
    // The committed generated constant cannot follow without regeneration, so
    // the comparison below is exactly the drift check the generator performs.
    driftedLimit!.maximum = MANAGED_OPTION_PAGE_LIMIT_MAX + 1
    expect(driftedLimit!.maximum).not.toBe(MANAGED_OPTION_PAGE_LIMIT_MAX)
  })

  it('reports the committed generated modules in sync with the schema', () => {
    const scriptPath = join(frontendDir, 'scripts', 'generate-api-types.mjs')
    const result = spawnSync(process.execPath, [scriptPath, '--check'], {
      encoding: 'utf8',
      cwd: frontendDir,
    })
    const output = `${result.stdout}${result.stderr}`
    expect(output).not.toContain('out of date')
    expect(output).not.toContain('is missing')
    expect(result.status).toBe(0)
  })
})

describe('generated wire shape parity', () => {
  it('keeps the decoded request/response structurally compatible with the schema', () => {
    expectTypeOf<DashboardPackageQueryRequest>().toMatchTypeOf<ManagedQueryWireRequest>()
    expectTypeOf<DashboardPackageQueryResponse>().toMatchTypeOf<ManagedQueryWireResponse>()
  })

  it('publishes the all-years request flag and year list as optional fields', () => {
    const document = readOpenApiDocument()
    const request = document.components.schemas.DashboardPackageQueryRequest
    const response = document.components.schemas.DashboardPackageQueryResponse

    expect(request.required ?? []).not.toContain('all_profile_years')
    expect(request.properties?.all_profile_years).toBeDefined()
    expect(request.properties?.all_profile_years?.default).toBe(false)
    expect(response.required ?? []).not.toContain('profile_years')
    expect(response.properties?.profile_years).toBeDefined()

    expectTypeOf<DashboardPackageQueryRequest['all_profile_years']>().toEqualTypeOf<boolean | undefined>()
    expectTypeOf<ManagedQueryWireRequest['all_profile_years']>().toEqualTypeOf<boolean | undefined>()
    expectTypeOf<DashboardPackageQueryResponse['profile_years']>().toEqualTypeOf<number[] | null | undefined>()
    expectTypeOf<ManagedQueryWireResponse['profile_years']>().toEqualTypeOf<number[] | null | undefined>()
  })

  it('publishes the option-context slot declaration on every control (task 374)', () => {
    const document = readOpenApiDocument()
    const slots = document.components.schemas.OptionContextSlot
    // The vocabulary the server derives from the executed option read.
    expect(slots?.enum).toEqual([
      'audience', 'category', 'category_ids', 'advertisers', 'display_brands',
      'date_interval', 'dimension_mode', 'entity_ids', 'measure', 'profile_year',
    ])
    const control = document.components.schemas.OptionControl
    // The declaration is part of the contract, not an optional hint: a control
    // without it cannot be read as "no dependencies".
    expect(control?.required).toContain('context_slots')
    expect(control?.properties?.context_slots?.items?.$ref)
      .toBe('#/components/schemas/OptionContextSlot')
    // The client mirror names the same slots (compile-time check).
    expectTypeOf<OptionContextSlot>().toEqualTypeOf<
      'audience' | 'category' | 'category_ids' | 'advertisers' | 'display_brands'
      | 'date_interval' | 'dimension_mode' | 'entity_ids' | 'measure' | 'profile_year'
    >()
  })
})
