import { describe, it, expect } from 'vitest'
import {
  loginSchema,
  registerSchema,
  createDashboardSchema,
  updateDashboardSchema,
  grantAccessSchema,
  changePasswordSchema,
} from '../formSchemas'

describe('loginSchema', () => {
  it('accepts valid email and password', () => {
    const result = loginSchema.safeParse({ email: 'user@example.com', password: '123456' })
    expect(result.success).toBe(true)
  })

  it('rejects invalid email', () => {
    const result = loginSchema.safeParse({ email: 'not-an-email', password: '123456' })
    expect(result.success).toBe(false)
  })

  it('accepts password with 1 or more characters', () => {
    const result = loginSchema.safeParse({ email: 'user@example.com', password: '12345' })
    expect(result.success).toBe(true)
  })

  it('rejects empty email', () => {
    const result = loginSchema.safeParse({ email: '', password: '123456' })
    expect(result.success).toBe(false)
  })

  it('rejects empty password', () => {
    const result = loginSchema.safeParse({ email: 'user@example.com', password: '' })
    expect(result.success).toBe(false)
  })
})

describe('registerSchema', () => {
  it('accepts valid email', () => {
    const result = registerSchema.safeParse({ email: 'user@example.com' })
    expect(result.success).toBe(true)
  })

  it('rejects invalid email format', () => {
    const result = registerSchema.safeParse({ email: 'not-an-email' })
    expect(result.success).toBe(false)
  })

  // FE-009: the client no longer duplicates the deployment blocklist. A
  // syntax-valid address reaches the server, which owns eligibility; a local
  // refusal would run before the server policy and be case- and
  // configuration-dependent.
  it.each(['user@tempmail.com', 'user@throwaway.email', 'user@TempMail.com'])(
    'accepts a syntax-valid address for a domain the server may refuse (%s)',
    (email) => {
      const result = registerSchema.safeParse({ email })
      expect(result.success).toBe(true)
    },
  )

  it('accepts an address for a domain a deployment does not block', () => {
    const result = registerSchema.safeParse({ email: 'user@gmail.com' })
    expect(result.success).toBe(true)
  })
})

describe('createDashboardSchema', () => {
  it('accepts valid name', () => {
    const result = createDashboardSchema.safeParse({ name: 'My Dashboard' })
    expect(result.success).toBe(true)
  })

  it('accepts name with description', () => {
    const result = createDashboardSchema.safeParse({ name: 'My Dashboard', description: 'A description' })
    expect(result.success).toBe(true)
  })

  it('rejects empty name', () => {
    const result = createDashboardSchema.safeParse({ name: '' })
    expect(result.success).toBe(false)
  })

  it('rejects name longer than 100 characters', () => {
    const result = createDashboardSchema.safeParse({ name: 'a'.repeat(101) })
    expect(result.success).toBe(false)
  })

  it('accepts a description of exactly 200 code points', () => {
    const result = createDashboardSchema.safeParse({ name: 'Valid', description: 'a'.repeat(200) })
    expect(result.success).toBe(true)
  })

  it('rejects a description of 201 code points', () => {
    const result = createDashboardSchema.safeParse({ name: 'Valid', description: 'a'.repeat(201) })
    expect(result.success).toBe(false)
  })

  it('counts an astral character as one code point, not two UTF-16 units', () => {
    // 200 emoji are 400 UTF-16 units but 200 code points: the server accepts
    // them, so the client must too.
    expect(createDashboardSchema.safeParse({ name: 'Valid', description: '😀'.repeat(200) }).success).toBe(true)
    expect(createDashboardSchema.safeParse({ name: 'Valid', description: '😀'.repeat(201) }).success).toBe(false)
  })

  it('rejects a description containing an unpaired surrogate', () => {
    const result = createDashboardSchema.safeParse({ name: 'Valid', description: 'ok\uD800' })
    expect(result.success).toBe(false)
  })

  it('accepts optional description as undefined', () => {
    const result = createDashboardSchema.safeParse({ name: 'Valid', description: undefined })
    expect(result.success).toBe(true)
  })
})

describe('updateDashboardSchema', () => {
  // EB-5 (EXT-007): the backend `DashboardUpdate` now declares
  // `extra="forbid"`, so any key the writer emits beyond its declared fields is
  // a request-boundary 422. The write path is
  // `adminApi.ts::updateDashboard` -> `PUT /dashboards/{dashboard_id}`, and the
  // form schema is the closed writer surface that feeds it. Pinning the key set
  // here catches a writer that gains an undeclared key; mocking the transport
  // would catch the same regression only at far greater cost.
  const DASHBOARD_UPDATE_DECLARED_KEYS = ['name', 'description', 'config', 'layout_id'] as const

  it('pins the writer key set to declared DashboardUpdate fields', () => {
    const writerKeys = Object.keys(updateDashboardSchema.shape)
    // The form writes a closed subset of the backend's declared fields.
    for (const key of writerKeys) {
      expect(DASHBOARD_UPDATE_DECLARED_KEYS).toContain(key)
    }
    // And it is exactly the two keys the SPA writer sends.
    expect(new Set(writerKeys)).toEqual(new Set(['name', 'description']))
  })

  it('accepts partial update with name only', () => {
    const result = updateDashboardSchema.safeParse({ name: 'Updated Name' })
    expect(result.success).toBe(true)
  })

  it('accepts partial update with description only', () => {
    const result = updateDashboardSchema.safeParse({ description: 'Updated description' })
    expect(result.success).toBe(true)
  })

  it('accepts an update description of exactly 200 code points', () => {
    const result = updateDashboardSchema.safeParse({ description: 'a'.repeat(200) })
    expect(result.success).toBe(true)
  })

  it('rejects an update description of 201 code points', () => {
    // F-7: the update schema used to allow 500 characters against a server bound
    // of 200, so the admin edit form sent requests the server refused with 422.
    const result = updateDashboardSchema.safeParse({ description: 'a'.repeat(201) })
    expect(result.success).toBe(false)
  })

  it('counts an astral update description by code point', () => {
    expect(updateDashboardSchema.safeParse({ description: '😀'.repeat(200) }).success).toBe(true)
    expect(updateDashboardSchema.safeParse({ description: '😀'.repeat(201) }).success).toBe(false)
  })

  it('rejects an update description containing an unpaired surrogate', () => {
    const result = updateDashboardSchema.safeParse({ description: 'ok\uDC00' })
    expect(result.success).toBe(false)
  })

  it('accepts empty object (all fields optional)', () => {
    const result = updateDashboardSchema.safeParse({})
    expect(result.success).toBe(true)
  })

  it('rejects empty name', () => {
    const result = updateDashboardSchema.safeParse({ name: '' })
    expect(result.success).toBe(false)
  })
})

describe('grantAccessSchema', () => {
  it('accepts valid UUID and permission', () => {
    const result = grantAccessSchema.safeParse({
      user_id: '550e8400-e29b-41d4-a716-446655440000',
      permission: 'view',
    })
    expect(result.success).toBe(true)
  })

  it('accepts all valid permission values', () => {
    for (const permission of ['view', 'edit', 'admin'] as const) {
      const result = grantAccessSchema.safeParse({
        user_id: '550e8400-e29b-41d4-a716-446655440000',
        permission,
      })
      expect(result.success).toBe(true)
    }
  })

  it('rejects invalid permission value', () => {
    const result = grantAccessSchema.safeParse({
      user_id: '550e8400-e29b-41d4-a716-446655440000',
      permission: 'superadmin',
    })
    expect(result.success).toBe(false)
  })

  it('rejects invalid UUID format', () => {
    const result = grantAccessSchema.safeParse({
      user_id: 'not-a-uuid',
      permission: 'view',
    })
    expect(result.success).toBe(false)
  })
})

describe('changePasswordSchema', () => {
  function parseNewPassword(newPassword: string) {
    return changePasswordSchema.safeParse({
      current_password: 'oldpass123',
      new_password: newPassword,
      confirm_password: newPassword,
    })
  }

  it('accepts matching passwords that satisfy the generated policy', () => {
    const result = changePasswordSchema.safeParse({
      current_password: 'oldpass123',
      new_password: 'newpassword123',
      confirm_password: 'newpassword123',
    })
    expect(result.success).toBe(true)
  })

  it('enforces the server letter rule the client used to omit', () => {
    // F-6 (intentional reversal): this test used to assert the client added no
    // complexity rule beyond length + a digit. The mirror is now generated from
    // server-owned metadata (`x-password-policy`), so enforcing the server's
    // ASCII-letter rule is drift-free and the server remains authoritative.
    const result = parseNewPassword('12345678')
    expect(result.success).toBe(false)
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.message)).toContain(
        'Password must contain at least one letter',
      )
    }
  })

  it('requires a decimal digit, matching Python \\d', () => {
    const result = parseNewPassword('abcdefgh')
    expect(result.success).toBe(false)
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.message)).toContain(
        'Password must contain at least one digit',
      )
    }
  })

  it('accepts a non-ASCII decimal digit (Python \\d semantics)', () => {
    // U+0660 ARABIC-INDIC DIGIT ZERO is a `\p{Nd}` decimal digit.
    expect(parseNewPassword('abcdefgh\u0660').success).toBe(true)
  })

  it('accepts a 72-byte password and rejects a 73-byte password', () => {
    const atLimit = 'a'.repeat(71) + '1'
    expect(new TextEncoder().encode(atLimit).length).toBe(72)
    expect(parseNewPassword(atLimit).success).toBe(true)

    const overLimit = 'a'.repeat(72) + '1'
    expect(new TextEncoder().encode(overLimit).length).toBe(73)
    expect(parseNewPassword(overLimit).success).toBe(false)
  })

  it('rejects a multibyte password over the 72-byte budget', () => {
    const password = 'я'.repeat(69) + 'ab1'
    expect(new TextEncoder().encode(password).length).toBeGreaterThan(72)
    const result = parseNewPassword(password)
    expect(result.success).toBe(false)
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.message)).toContain(
        'Password is too long: at most 72 bytes are allowed',
      )
    }
  })

  it('counts the 8-code-point minimum by code point, not UTF-16 unit', () => {
    // Eight code points: six astral characters (12 UTF-16 units) plus 'a1'.
    expect(parseNewPassword('😀'.repeat(6) + 'a1').success).toBe(true)
    // Seven code points: five astral characters plus 'a1' is below the minimum.
    expect(parseNewPassword('😀'.repeat(5) + 'a1').success).toBe(false)
  })

  it('rejects an unpaired surrogate instead of coercing it to U+FFFD', () => {
    const result = parseNewPassword('abcdefg1\uD800')
    expect(result.success).toBe(false)
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.message)).toContain(
        'Password contains invalid characters',
      )
    }
  })

  it('rejects when new_password and confirm_password do not match', () => {
    const result = changePasswordSchema.safeParse({
      current_password: 'oldpass123',
      new_password: 'newpassword123',
      confirm_password: 'differentpassword',
    })
    expect(result.success).toBe(false)
    if (!result.success) {
      const confirmError = result.error.issues.find((i) => i.path.includes('confirm_password'))
      expect(confirmError?.message).toBe('Passwords do not match')
    }
  })

  it('rejects new_password shorter than 8 code points', () => {
    const result = parseNewPassword('short')
    expect(result.success).toBe(false)
    if (!result.success) {
      expect(result.error.issues.map((issue) => issue.message)).toContain(
        'Password must be at least 8 characters',
      )
    }
  })

  it('rejects empty current_password', () => {
    const result = changePasswordSchema.safeParse({
      current_password: '',
      new_password: 'newpassword123',
      confirm_password: 'newpassword123',
    })
    expect(result.success).toBe(false)
  })
})
