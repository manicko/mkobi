/**
 * One client classification for a failed identity or credential exchange.
 *
 * The identity query (`shared/auth/identity.ts`), the manual profile read
 * (`features/auth/model/useAuth.ts`) and the refresh interceptor
 * (`shared/api/axiosInstance.ts`) must agree on what a failure means: only an
 * authoritative credential rejection ends the current session, while a transport
 * fault, throttling or an unavailable dependency is recoverable. The verdict is
 * read from the typed problem contract (`ErrorCode` plus the HTTP status), never
 * from a message string.
 */

import { isAuthoritativeFailure } from '../api/authoritativeFailure'
import { extractApiError } from '../api/errorHandler'
import { ErrorCode } from '../types/enums'
import { AuthSessionSupersededError } from './tokenStore'

export const IdentityFailureKind = {
  /** The work no longer belongs to the current session; ignore its outcome. */
  SUPERSEDED: 'superseded',
  /** The server authoritatively rejected the presented credential. */
  TERMINAL: 'terminal',
  /** A retryable or recoverable fault; the session authority is preserved. */
  TRANSIENT: 'transient',
} as const

export type IdentityFailureKind = (typeof IdentityFailureKind)[keyof typeof IdentityFailureKind]

/** Problem codes that mean the server refused the credential itself. */
const TERMINAL_CODES: ReadonlySet<ErrorCode> = new Set([
  ErrorCode.AUTHENTICATION_FAILED,
  ErrorCode.TOKEN_REVOKED,
  ErrorCode.INVALID_TOKEN,
])

/** Problem codes that mean a dependency or quota is temporarily unavailable. */
const TRANSIENT_CODES: ReadonlySet<ErrorCode> = new Set([
  ErrorCode.SERVICE_UNAVAILABLE,
  ErrorCode.RATE_LIMIT_EXCEEDED,
])

/** The HTTP status of an axios-shaped failure, or `undefined` on transport faults. */
function responseStatus(error: unknown): number | undefined {
  if (typeof error !== 'object' || error === null || !('response' in error)) return undefined
  const response = (error as { response?: { status?: unknown } }).response
  return typeof response?.status === 'number' ? response.status : undefined
}

/**
 * Classifies a failed identity read, refresh or replay.
 *
 * - `SUPERSEDED`: the outcome belongs to another session and must be dropped.
 * - `TERMINAL`: the credential was refused. The rule is shared with result
 *   retention (`shared/api/authoritativeFailure.ts`), so a 401 whose body
 *   carries no recognised problem code is terminal in both places.
 * - `TRANSIENT`: no response (transport, timeout, cancellation), throttling,
 *   an unavailable backing service or another server-side 4xx/5xx. Keep the
 *   session authority and retry in place.
 */
export function classifyIdentityFailure(error: unknown): IdentityFailureKind {
  if (error instanceof AuthSessionSupersededError) return IdentityFailureKind.SUPERSEDED

  const status = responseStatus(error)
  if (status === undefined) return IdentityFailureKind.TRANSIENT

  const { code } = extractApiError(error)
  if (TRANSIENT_CODES.has(code)) return IdentityFailureKind.TRANSIENT
  // TERMINAL_CODES is this module's documented credential vocabulary (the
  // sign-off in `shared/types/__tests__/enums.test.ts` cross-checks it against
  // the server's status map); the unmatched-status rule is the shared predicate.
  if (TERMINAL_CODES.has(code)) return IdentityFailureKind.TERMINAL
  return isAuthoritativeFailure(error)
    ? IdentityFailureKind.TERMINAL
    : IdentityFailureKind.TRANSIENT
}
