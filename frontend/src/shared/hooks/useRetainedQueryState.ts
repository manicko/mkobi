/**
 * The retained-query state shared by list, log and profile surfaces.
 *
 * A query that has already succeeded keeps its last good result while a
 * background refetch runs, and TanStack keeps that result even when the
 * refetch fails (pinned by `features/dashboards/__tests__/aggregated-stale-data.test.tsx`).
 * Without a reader for that state the surface drops the retained result and
 * shows only the failure. This helper derives the one state model the surfaces
 * render: an initial failure, a retained result marked stale, a retained empty
 * success and a recovered success.
 *
 * The negative rule is as important as the positive one. A result is never
 * retained when the failure is authoritative — the authenticated session was
 * terminated or replaced, or access to the resource was withdrawn. Such an
 * error, or a session-boundary change, hides the protected data instead of
 * keeping it on screen beside a stale marker.
 *
 * `dataUpdatedAt` is the stale timestamp: it is the time of the retained
 * successful read, not the time of the failed attempt.
 */

import { useState } from 'react'
import { extractApiError } from '../api/errorHandler'
import { AuthSessionSupersededError } from '../auth/tokenStore'
import { ErrorCode } from '../types/enums'
import { formatDateTime } from '../utils/formatDate'

/** Shown at surface scope when a retained result could not be refreshed. */
export const STALE_DATA_MESSAGE = 'Data may be out of date — last updated {time}'

/** The query fields this helper reads; any TanStack query result satisfies it. */
export interface RetainedQuerySource<TData> {
  readonly data: TData | undefined
  readonly error: unknown
  readonly dataUpdatedAt: number
}

export interface RetainedQueryStateOptions {
  /**
   * False when the current session may no longer own the data, for example a
   * revoked authenticated session. Retention is disabled immediately.
   */
  readonly retain?: boolean
  /**
   * The authenticated session revision the data must belong to. A success seen
   * under one revision is not retained after the revision changes.
   */
  readonly boundary?: number
}

export interface RetainedQueryState<TData> {
  /** The result to render: the current or retained data, or `undefined`. */
  readonly data: TData | undefined
  /** True when a result — including an empty one — is available to render. */
  readonly hasData: boolean
  /** The last attempt failed and no result may be shown, so retry is offered. */
  readonly isInitialError: boolean
  /** The last attempt failed but a previous result is retained and marked. */
  readonly isStale: boolean
  /** Epoch milliseconds of the retained successful read, or `0` when none. */
  readonly lastUpdatedAt: number
  /** The timestamped stale wording, or an empty string when not stale. */
  readonly staleMessage: string
}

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
const AUTHORITATIVE_FAILURE_CODES: ReadonlySet<ErrorCode> = new Set([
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

/** True when the failure ends the session or withdraws access to the data. */
function isAuthoritativeFailure(error: unknown): boolean {
  if (error === null) return false
  // The request fence throws this when the session moved under the request; it
  // never carries a server problem body, so it is matched by type.
  if (error instanceof AuthSessionSupersededError) return true
  return AUTHORITATIVE_FAILURE_CODES.has(extractApiError(error).code)
}

export function useRetainedQueryState<TData>(
  source: RetainedQuerySource<TData>,
  options: RetainedQueryStateOptions = {},
): RetainedQueryState<TData> {
  const retain = options.retain ?? true
  const boundary = options.boundary

  // The session boundary and instant this surface mounted. A success that
  // predates the mount belongs to a session or a read this surface never
  // verified, so it is not trusted for retention. It may still be displayed
  // while the query is healthy, but it is never shown beside a stale marker.
  const [mounted] = useState<{ boundary: number | undefined; at: number }>(() => ({
    boundary,
    at: Date.now(),
  }))

  const error = source.error
  const sameSession = boundary === mounted.boundary && source.dataUpdatedAt >= mounted.at
  const retains = retain && sameSession && !isAuthoritativeFailure(error)

  // Without a failure the result is simply the query's current data. Only a
  // failure needs the retention decision, so a normal background refetch never
  // blanks the surface while it is in flight.
  const data = error === null ? source.data : retains ? source.data : undefined
  const hasData = data !== undefined
  const isStale = error !== null && hasData
  const isInitialError = error !== null && !hasData

  return {
    data,
    hasData,
    isInitialError,
    isStale,
    lastUpdatedAt: isStale ? source.dataUpdatedAt : 0,
    staleMessage: isStale
      ? STALE_DATA_MESSAGE.replace('{time}', formatDateTime(new Date(source.dataUpdatedAt)))
      : '',
  }
}
