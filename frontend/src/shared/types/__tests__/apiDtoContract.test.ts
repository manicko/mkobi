import { describe, it, expect, expectTypeOf } from 'vitest'
import { readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import type { components } from '../../api/generated/api'
import type {
  AuthResponse,
  DashboardDetail,
  DashboardEffectiveFilterConflict,
  DashboardEffectiveFilterDefinition,
  DashboardEffectiveFilters,
  DashboardEffectiveFilterOption,
  ProcessingStatusResponse,
  Token,
  UploadResponse,
  UserProfile,
} from '../api.types'
import type { BatchMemberStatus } from '../ingestionBatch.types'
import { ProcessingStatus, UserRole } from '../enums'

// ---------------------------------------------------------------------------
// FE-007 generated-wire contract parity.
//
// `npm run check` compares the generated modules to the committed OpenAPI
// document, but it cannot see a hand-written mirror of a generated schema.
// These assertions close that gap from both sides:
//
// 1. Type-level: every wire DTO must remain *exactly* its generated component.
//    Reintroducing a hand mirror that drifts fails `tsc -b` (`npm run build`).
// 2. Runtime: the committed document is an independent oracle for the
//    required/optional members and the finite vocabularies, so a schema change
//    that a stale derivation accepted is visible here too.
//
// There is intentionally no UI projection under a wire name: all shapes below
// are verbatim wire derivations. An intentional projection must be a distinct,
// named mapping with its own test.
// ---------------------------------------------------------------------------

const here = dirname(fileURLToPath(import.meta.url))
const frontendDir = resolve(here, '../../../..')
const repoRoot = resolve(frontendDir, '..')
const openapiPath = join(repoRoot, '.ai', 'context', 'openapi.json')

interface SchemaNode {
  enum?: string[]
  required?: string[]
  properties?: Record<string, SchemaNode>
  anyOf?: SchemaNode[]
  type?: string
  minimum?: number
}

interface OpenApiDocument {
  components: { schemas: Record<string, SchemaNode> }
}

/** Read the committed canonical document the generated modules are built from. */
function readOpenApiDocument(): OpenApiDocument {
  return JSON.parse(readFileSync(openapiPath, 'utf8')) as OpenApiDocument
}

describe('generated wire DTO derivation', () => {
  it('derives every wire DTO from its generated component', () => {
    expectTypeOf<UserProfile>().toEqualTypeOf<components['schemas']['UserRead']>()
    expectTypeOf<Token>().toEqualTypeOf<components['schemas']['Token']>()
    expectTypeOf<AuthResponse>().toEqualTypeOf<components['schemas']['TokenWithUser']>()
    expectTypeOf<UploadResponse>().toEqualTypeOf<components['schemas']['UploadResponse']>()
    expectTypeOf<ProcessingStatusResponse>().toEqualTypeOf<components['schemas']['ProcessingStatusResponse']>()
  })

  it('derives the effective-filter projection and its nested parts, never a hand mirror', () => {
    expectTypeOf<DashboardEffectiveFilters>().toEqualTypeOf<components['schemas']['EffectiveFilters']>()
    expectTypeOf<DashboardEffectiveFilterDefinition>()
      .toEqualTypeOf<components['schemas']['EffectiveFilterDefinition']>()
    expectTypeOf<DashboardEffectiveFilterOption>()
      .toEqualTypeOf<components['schemas']['EffectiveFilterOption']>()
    expectTypeOf<DashboardEffectiveFilterConflict>()
      .toEqualTypeOf<components['schemas']['EffectiveFilterConflict']>()
    // The detail read carries the projection itself, or null when it is not
    // applicable/not computed. A second shape under this name would fail here.
    expectTypeOf<DashboardDetail['effective_filters']>()
      .toEqualTypeOf<DashboardEffectiveFilters | null | undefined>()
  })

  it('pins the required and optional members the wire publishes', () => {
    const document = readOpenApiDocument()

    const user = document.components.schemas.UserRead
    expect(user.required).toEqual(
      expect.arrayContaining(['id', 'email', 'role', 'display_name', 'is_active', 'created_at']),
    )
    // Optional on the wire: no fixture may require them back.
    expect(user.required).not.toContain('updated_at')
    expect(user.required).not.toContain('force_password_change')

    const status = document.components.schemas.ProcessingStatusResponse
    expect([...(status.required ?? [])].sort()).toEqual(
      ['dashboard_id', 'filename', 'status', 'task_id'],
    )
    for (const optional of ['progress', 'started_at', 'finished_at', 'message', 'error_code', 'detail']) {
      expect(status.properties?.[optional]).toBeDefined()
      expect(status.required).not.toContain(optional)
    }

    const upload = document.components.schemas.UploadResponse
    expect([...(upload.required ?? [])].sort()).toEqual(
      ['dashboard_id', 'filename', 'message', 'status', 'task_id', 'uploaded_at'],
    )
  })

  it('pins the effective-filter projection the dashboard detail read publishes', () => {
    const document = readOpenApiDocument()

    // Both lists are required and never null: an empty list is a fact, and
    // `null` is the projection's own "not applicable / not computed" answer.
    const projection = document.components.schemas.EffectiveFilters
    expect([...(projection.required ?? [])].sort()).toEqual(['conflicts', 'definitions'])
    expect(projection.properties?.definitions).toBeDefined()
    expect(projection.properties?.conflicts).toBeDefined()

    // Every control member the panel reads is published, so nothing is
    // reconstructed from the stored `config.filters` declaration.
    const definition = document.components.schemas.EffectiveFilterDefinition
    expect([...(definition.required ?? [])].sort()).toEqual([
      'default',
      'field',
      'filter_id',
      'multi',
      'name',
      'options',
      'origins',
      'source',
      'type',
    ])

    // The conflict vocabulary the panel's sentences are keyed by.
    const reasons = document.components.schemas.EffectiveFilterConflictReason
    expect([...(reasons.enum ?? [])].sort()).toEqual([
      'conflicting_bindings',
      'conflicting_declarations',
      'duplicate_bindings',
      'filter_type_not_evaluable',
    ])

    // Optional on the wire: a detail read may omit it, which the client reads
    // as "no standalone control set".
    const detail = document.components.schemas.DashboardRead
    expect(detail.properties?.effective_filters).toBeDefined()
    expect(detail.required).not.toContain('effective_filters')
  })

  it('keeps the finite status and role vocabularies equal to the generated enums', () => {
    expectTypeOf<ProcessingStatus>().toEqualTypeOf<components['schemas']['ProcessingStatus']>()
    expectTypeOf<UserRole>().toEqualTypeOf<components['schemas']['UserRole']>()

    const document = readOpenApiDocument()
    expect([...(document.components.schemas.ProcessingStatus.enum ?? [])].sort())
      .toEqual(Object.values(ProcessingStatus).slice().sort())
    expect([...(document.components.schemas.UserRole.enum ?? [])].sort())
      .toEqual(Object.values(UserRole).slice().sort())
  })

  it('pins the optional measured stored bytes on BatchMemberStatus', () => {
    expectTypeOf<BatchMemberStatus['compressed_bytes']>()
      .toEqualTypeOf<components['schemas']['BatchMemberStatus']['compressed_bytes']>()

    const document = readOpenApiDocument()
    const member = document.components.schemas.BatchMemberStatus
    const field = member.properties?.compressed_bytes
    expect(field).toBeDefined()
    expect(member.required ?? []).not.toContain('compressed_bytes')
    // Optional nullable integer, never negative: a legacy payload may omit it
    // and an unobserved member may carry null, never a fabricated 0.
    expect((field?.anyOf ?? []).map((variant) => variant.type).sort())
      .toEqual(['integer', 'null'])
    const integer = (field?.anyOf ?? []).find((variant) => variant.type === 'integer')
    expect(integer?.minimum).toBe(0)
  })
})
