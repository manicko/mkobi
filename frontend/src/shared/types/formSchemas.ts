import { z } from 'zod'

import {
  DASHBOARD_DESCRIPTION_MAX_LENGTH,
  PASSWORD_POLICY,
} from '../api/generated/constraints'

/**
 * True when the string contains no unpaired surrogate code unit.
 *
 * `TextEncoder` silently replaces an unpaired surrogate with U+FFFD, so a byte
 * length measured on a malformed string would describe a different value than
 * the one the server receives. Every length rule rejects a malformed string
 * explicitly instead of coercing it.
 */
export function isWellFormedUnicode(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index)
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = value.charCodeAt(index + 1)
      if (next >= 0xdc00 && next <= 0xdfff) {
        index += 1
        continue
      }
      return false
    }
    if (code >= 0xdc00 && code <= 0xdfff) {
      return false
    }
  }
  return true
}

/**
 * Count Unicode code points, matching Python's `len`.
 *
 * A surrogate pair (one astral character) counts once. This is the unit the
 * server measures for `max_length`, unlike JavaScript's `.length` which counts
 * UTF-16 code units.
 */
export function countCodePoints(value: string): number {
  let count = 0
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index)
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = value.charCodeAt(index + 1)
      if (next >= 0xdc00 && next <= 0xdfff) {
        index += 1
      }
    }
    count += 1
  }
  return count
}

/** Count UTF-8 bytes. Callers must reject unpaired surrogates first. */
export function utf8ByteLength(value: string): number {
  return new TextEncoder().encode(value).length
}

/**
 * A string bounded by a number of Unicode code points.
 *
 * The bound is the server-owned value (for example
 * `DASHBOARD_DESCRIPTION_MAX_LENGTH`), never a hand-written literal, so the
 * client cannot drift from the published contract.
 */
export function boundedCodePoints(max: number, message: string): z.ZodString {
  return z.string().refine(
    (value) => isWellFormedUnicode(value) && countCodePoints(value) <= max,
    { error: message },
  )
}

/**
 * The server-owned password policy, mirrored from generated metadata.
 *
 * The backend validator remains authoritative; this schema only narrows the
 * request before it is sent. It counts code points for the minimum length and
 * UTF-8 bytes for the ceiling, exactly as `validate_password_or_raise` does.
 * The deliberate change from "the client imposes no complexity rule" (F-6) is
 * safe *because* this rule set is generated from server-owned metadata.
 */
const newPasswordSchema = z
  .string()
  .refine((value) => isWellFormedUnicode(value), {
    error: 'Password contains invalid characters',
  })
  .refine((value) => countCodePoints(value) >= PASSWORD_POLICY.minLength, {
    error: `Password must be at least ${PASSWORD_POLICY.minLength} characters`,
  })
  .refine(
    (value) => !PASSWORD_POLICY.requiresAsciiLetter || /[a-zA-Z]/.test(value),
    { error: 'Password must contain at least one letter' },
  )
  .refine(
    (value) => !PASSWORD_POLICY.requiresDecimalDigit || /\p{Nd}/u.test(value),
    { error: 'Password must contain at least one digit' },
  )
  .refine(
    (value) =>
      isWellFormedUnicode(value) &&
      utf8ByteLength(value) <= PASSWORD_POLICY.maxBytes,
    {
      error: `Password is too long: at most ${PASSWORD_POLICY.maxBytes} bytes are allowed`,
    },
  )

// Login form schema
export const loginSchema = z.object({
  email: z.email({ error: 'Invalid email format' }),
  password: z.string().min(1, { error: 'Password is required' }),
})

export type LoginFormData = z.infer<typeof loginSchema>

/**
 * Registration form schema: email syntax only.
 *
 * Eligibility is server policy. The route decides whether a domain is blocked,
 * whether a request or account already exists, and answers every refusal with
 * one coarse problem detail. A local copy of the deployment blocklist cannot
 * track that policy — it is case- and configuration-dependent — so it would
 * refuse a valid address before the server ever considered it.
 */
export const registerSchema = z.object({
  email: z.email({ error: 'Invalid email format' }),
})

export type RegisterFormData = z.infer<typeof registerSchema>

// Dashboard creation schema
export const createDashboardSchema = z.object({
  name: z.string()
    .min(3, { error: 'Name must be at least 3 characters' })
    .max(100, { error: 'Name must be at most 100 characters' })
    .regex(/^[a-zA-Z0-9\s-]+$/, {
      error: 'Name can only contain letters, numbers, spaces, and hyphens',
    }),
  description: boundedCodePoints(
    DASHBOARD_DESCRIPTION_MAX_LENGTH,
    `Description must be at most ${DASHBOARD_DESCRIPTION_MAX_LENGTH} characters`,
  ).optional(),
  layout: z.enum(['single-column', 'two-columns', 'grid']).optional(),
})

export type CreateDashboardFormData = z.infer<typeof createDashboardSchema>

// Dashboard update schema
export const updateDashboardSchema = z.object({
  name: z.string().min(1, { error: 'Dashboard name is required' }).max(100, { error: 'Dashboard name is too long' }).optional(),
  description: boundedCodePoints(
    DASHBOARD_DESCRIPTION_MAX_LENGTH,
    'Description is too long',
  ).optional(),
})

export type UpdateDashboardFormData = z.infer<typeof updateDashboardSchema>

// Grant dashboard access schema
export const grantAccessSchema = z.object({
  user_id: z.uuid({ error: 'Invalid user ID' }),
  permission: z.enum(['view', 'edit', 'admin']),
})

export type GrantAccessFormData = z.infer<typeof grantAccessSchema>

// Change password schema
export const changePasswordSchema = z.object({
  current_password: z.string().min(1, { error: 'Current password is required' }),
  new_password: newPasswordSchema,
  confirm_password: z.string().min(1, { error: 'Password confirmation is required' }),
}).refine((data) => data.new_password === data.confirm_password, {
  error: 'Passwords do not match',
  path: ['confirm_password'],
})

export type ChangePasswordFormData = z.infer<typeof changePasswordSchema>
