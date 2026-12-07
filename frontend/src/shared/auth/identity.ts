/**
 * Shared-side identity accessor.
 *
 * Layer rule: `shared/` must never import from `features/`. The auth feature
 * owns *how* identity is fetched; this module owns *where* it is read. The auth
 * feature registers a loader once at startup, and every `shared/` consumer —
 * the header, the route guards — reads the single cached identity through the
 * hook below. That keeps one identity source regardless of how many components
 * mount, and keeps the dependency arrow pointing shared ← features.
 */

import { useCallback, useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { UserProfile } from '../types/api.types'
import {
  AuthSessionSupersededError, getAuthenticatedSessionAuthority, isAuthenticatedSessionCurrent,
  removeToken, subscribeToken, useAuthenticatedSessionAuthority,
} from './tokenStore'
import { classifyIdentityFailure, IdentityFailureKind } from './identityFailure'

/** The one cache key under which the signed-in identity lives. */
export const AUTH_IDENTITY_QUERY_KEY = ['auth', 'identity'] as const

export function authIdentityQueryKey(revision: number) {
  return [...AUTH_IDENTITY_QUERY_KEY, revision] as const
}

/** Loads the signed-in profile, or `null` when nobody is signed in. */
export type IdentityLoader = (revision: number, signal: AbortSignal) => Promise<UserProfile | null>

let identityLoader: IdentityLoader | null = null

/**
 * Registers the loader the auth feature uses to fetch the profile.
 * Called once at app startup; the shared layer never imports the feature.
 */
export function registerIdentityLoader(loader: IdentityLoader): void {
  identityLoader = loader
}

/** Returns the registered loader, or `null` before registration. */
export function getIdentityLoader(): IdentityLoader | null {
  return identityLoader
}

/** The shape every shared consumer reads. */
export interface AuthIdentity {
  user: UserProfile | null
  isLoading: boolean
  /**
   * True when the first identity resolution failed for a recoverable reason:
   * the visitor is neither signed in nor signed out. A protected route must
   * offer a retry instead of redirecting to the login page.
   */
  bootFailure: boolean
  /** Retries the identity read in place after a recoverable boot failure. */
  retry: () => void
}

/**
 * Reads the single cached identity.
 *
 * React Query deduplicates concurrent consumers on the same key, so N mounted
 * components issue at most one profile fetch — identity no longer depends on
 * how many components called this hook.
 *
 * A terminal credential rejection ends only the session that issued it and
 * publishes the anonymous identity; a transient fault is rethrown so a cached
 * identity survives and the first load becomes a recoverable boot state.
 */
export function useAuthIdentity(): AuthIdentity {
  const { revision, revoked } = useAuthenticatedSessionAuthority()
  const queryClient = useQueryClient()
  useEffect(() => subscribeToken(() => {
    if (getAuthenticatedSessionAuthority().revision !== revision) {
      queryClient.removeQueries({ queryKey: authIdentityQueryKey(revision), exact: true })
    }
  }), [queryClient, revision])
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: authIdentityQueryKey(revision),
    enabled: !revoked,
    queryFn: async ({ queryKey: [, , requestedRevision], signal }): Promise<UserProfile | null> => {
      if (!isAuthenticatedSessionCurrent(requestedRevision)) throw new AuthSessionSupersededError()
      const loader = getIdentityLoader()
      if (!loader) return null
      try {
        const profile = await loader(requestedRevision, signal)
        signal.throwIfAborted()
        if (!isAuthenticatedSessionCurrent(requestedRevision)) throw new AuthSessionSupersededError()
        return profile
      } catch (failure) {
        const terminal = classifyIdentityFailure(failure) === IdentityFailureKind.TERMINAL
        if (!terminal || !isAuthenticatedSessionCurrent(requestedRevision)) throw failure
        // The server refused this session's credential: end only this session
        // and let the query publish the anonymous identity.
        removeToken()
        return null
      }
    },
  })
  const bootFailure = !revoked && isError && data === undefined
    && classifyIdentityFailure(error) === IdentityFailureKind.TRANSIENT
  const retry = useCallback(() => { void refetch() }, [refetch])
  return { user: revoked ? null : data ?? null, isLoading: !revoked && isLoading, bootFailure, retry }
}
