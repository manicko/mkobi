import { describe, it, expect, expectTypeOf } from 'vitest'
import { readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import type { components } from '../../api/generated/api'
import type { AuthResponse, ProcessingStatusResponse, Token, UploadResponse, UserProfile } from '../api.types'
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

  it('keeps the finite status and role vocabularies equal to the generated enums', () => {
    expectTypeOf<ProcessingStatus>().toEqualTypeOf<components['schemas']['ProcessingStatus']>()
    expectTypeOf<UserRole>().toEqualTypeOf<components['schemas']['UserRole']>()

    const document = readOpenApiDocument()
    expect([...(document.components.schemas.ProcessingStatus.enum ?? [])].sort())
      .toEqual(Object.values(ProcessingStatus).slice().sort())
    expect([...(document.components.schemas.UserRole.enum ?? [])].sort())
      .toEqual(Object.values(UserRole).slice().sort())
  })
})
