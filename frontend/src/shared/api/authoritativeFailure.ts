/**
 * One client definition of an "authoritative failure".
 *
 * Two surfaces ask a version of the same question. The identity classifier
 * (`shared/auth/identityFailure.ts`) asks whether a failed credential exchange
 * ends the current session; the retained-query helper
 * (`shared/hooks/useRetainedQueryState.ts`) asks whether a failed refetch means
 * the data on screen must be dropped instead of kept behind a stale marker.
 * Before this module each answered with its own rule, and the rules disagreed on
 * a 401 whose body carried no recognised problem code: the session was treated
 * as over while the protected result stayed on screen.
 *
 * This module is the single home of that rule. Both callers import it; neither
 * keeps a private copy, and neither imports the other.
 */

import { extractApiError } from './errorHandler'
import { AuthSessionSupersededError } from '../auth/tokenStore'
import { ErrorCode } from '../types/enums'

/**
 * Failures that mean the data belongs to a session or an authorization that no
 * longer exists. Retaining it would keep protected data on screen after the
 * server already refused it, so these are never treated as transient.
 *
 * - authentication codes: the session was authoritatively rejected;
 * - authorization codes: access to the resource was explicitly withdrawn;
 * - resource-not-found codes: the protected resource is gone.
 *
 * A transport failure, a throttled request or an unavailable backing service is
 * none of these and stays retryable, so its retained result is kept.
 */
export const AUTHORITATIVE_FAILURE_CODES: ReadonlySet<ErrorCode> = new Set([
  ErrorCode.AUTHENTICATION_FAILED,
  ErrorCode.TOKEN_REVOKED,
  ErrorCode.INVALID_TOKEN,
  ErrorCode.PERMISSION_DENIED,
  ErrorCode.INSUFFICIENT_PERMISSIONS,
  ErrorCode.ACCESS_DENIED,
  ErrorCode.NOT_FOUND,
  ErrorCode.DASHBOARD_NOT_FOUND,
  ErrorCode.USER_NOT_FOUND,
])

/** The HTTP status of an axios-shaped failure, or `undefined` on transport faults. */
function responseStatus(error: unknown): number | undefined {
  if (typeof error !== 'object' || error === null || !('response' in error)) return undefined
  const response = (error as { response?: { status?: unknown } }).response
  return typeof response?.status === 'number' ? response.status : undefined
}

/**
 * True when the failure ends the session or withdraws access to the data.
 *
 * A 401 is a credential verdict even when its body carries no recognised
 * problem code: the extractor maps an unknown code to `INTERNAL_ERROR`, so the
 * code alone would misread it. Every other unmatched status stays transient.
 */
export function isAuthoritativeFailure(error: unknown): boolean {
  if (error === null) return false
  // The request fence throws this when the session moved under the request; it
  // never carries a server problem body, so it is matched by type.
  if (error instanceof AuthSessionSupersededError) return true
  if (AUTHORITATIVE_FAILURE_CODES.has(extractApiError(error).code)) return true
  return responseStatus(error) === 401
}
