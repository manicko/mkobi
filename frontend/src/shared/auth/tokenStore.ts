import { z } from 'zod'
import { useSyncExternalStore } from 'react'
import { isDevelopmentTokenStorageEnabled } from '../config/env'

// JWT payload schema for runtime validation
// Access tokens contain user_id; refresh tokens contain sub
// exp is optional to handle tokens without expiration claim
const JWTPayloadSchema = z.object({
  sub: z.string().optional(),
  exp: z.number().optional(),
  user_id: z.string().optional(),
  role: z.string().optional(),
})

// JWT payload interface matching backend token structure
// Using string types for role to match Zod validation at runtime
export interface JWTPayload {
  sub?: string
  exp?: number
  user_id?: string
  role?: string
}

/**
 * Parse and validate JWT payload with runtime type checking.
 * Throws explicit error for malformed tokens instead of returning undefined.
 */
export function parseJWTPayload(token: string): JWTPayload {
  try {
    const parts = token.split('.')
    if (parts.length !== 3) {
      throw new Error('Invalid JWT structure: token must have 3 parts')
    }

    const payloadJson = atob(parts[1])
    // Unknown type for JSON.parse result, validated by Zod schema below
    const rawPayload: unknown = JSON.parse(payloadJson)
    const result = JWTPayloadSchema.safeParse(rawPayload)

    if (!result.success) {
      throw new Error(`Invalid JWT payload: ${result.error.message}`)
    }

    return result.data
  } catch (error) {
    // Re-throw with cause to preserve the original error context
    throw new Error('Failed to parse JWT payload', { cause: error })
  }
}

// Token storage is memory-first in every build.
//
// The credential is always held in a module-level JS variable (memoryToken).
// Writing it to browser storage is an explicit development-only opt-in:
// `VITE_DEV_SESSION_TOKEN_STORAGE=true` in a build that is not a production
// build, resolved once by `isDevelopmentTokenStorageEnabled()`.
//
// With the opt-in off (the default, and always in production):
//   - Tokens are never written to disk or browser storage, so injected script
//     cannot exfiltrate them through localStorage/sessionStorage.
//   - Tokens survive only in the current JS context and are lost on a full page
//     reload; the silent refresh restores the session when the refresh cookie
//     is still valid, otherwise the user stays signed out.
//
// With the opt-in on (local development convenience only):
//   - Tokens also fall back to sessionStorage so they survive hot-reloads and
//     page refreshes, and the storage listener keeps tabs in sync.
//   - sessionStorage is cleared when the tab is closed, but any script on the
//     page can read it, which is why a production build can never enable it.

let memoryToken: string | null = null
const TOKEN_KEY = 'access_token'

export interface AuthenticatedSessionAuthority {
  readonly revision: number
  readonly revoked: boolean
}

let authority: AuthenticatedSessionAuthority = { revision: 0, revoked: false }

/** Auth work no longer belongs to the session allowed to publish or dispatch it. */
export class AuthSessionSupersededError extends Error {
  constructor(message = 'Authenticated session changed') {
    super(message)
    this.name = 'AuthSessionSupersededError'
  }
}

export function getAuthenticatedSessionAuthority(): AuthenticatedSessionAuthority {
  return authority
}

export function isAuthenticatedSessionCurrent(revision: number): boolean {
  return authority.revision === revision && !authority.revoked
}

export function isRevokedSessionCurrent(revision: number): boolean {
  return authority.revision === revision && authority.revoked
}

export function revokeAuthenticatedSession(beforeNotify?: (revision: number) => void): number {
  const revision = authority.revision + 1
  authority = { revision, revoked: true }
  clearTokenStorage()
  try {
    beforeNotify?.(revision)
  } finally {
    if (isRevokedSessionCurrent(revision)) notifyTokenListeners(null)
  }
  return revision
}

/** Stage the new credential before any identity or token subscribers can run. */
export function beginAuthenticatedSession(token?: string, seedIdentity?: (revision: number) => void): number {
  const revision = authority.revision + 1
  authority = { revision, revoked: false }
  if (token === undefined) clearTokenStorage()
  else storeToken(token)
  try {
    seedIdentity?.(revision)
  } finally {
    if (isAuthenticatedSessionCurrent(revision)) notifyTokenListeners(getCurrentToken())
  }
  return revision
}

// Check if we're in a browser environment
const isBrowser = typeof window !== 'undefined'

// The single development storage predicate: reads, writes, cleanup and the
// cross-tab listener all consult this one value. It is a hard negative in a
// production build, so supplying the flag there cannot enable persistence.
let useDevelopmentStorage = isBrowser && isDevelopmentTokenStorageEnabled()

// Subscriber list for reactive token updates
type TokenListener = (token: string | null) => void
const tokenListeners: Set<TokenListener> = new Set()

/**
 * Discard a development storage entry left behind by an earlier build.
 *
 * Runs once at module evaluation with the opt-in off. The entry is deleted and
 * never restored into memory: the in-memory default is the only credential
 * source. A storage denial is the same fallback the read and write paths use.
 */
function discardStaleDevelopmentEntry(): void {
  if (useDevelopmentStorage || !isBrowser) return
  try {
    sessionStorage.removeItem(TOKEN_KEY)
  } catch {
    // Storage unavailable: the in-memory default already applies.
  }
}

discardStaleDevelopmentEntry()

/**
 * Get the current token value for notifications.
 * Returns the correct token based on storage mode.
 */
function getCurrentToken(): string | null {
  if (authority.revoked) return null
  if (useDevelopmentStorage) {
    try {
      return sessionStorage.getItem(TOKEN_KEY)
    } catch {
      // Storage may be unavailable in development.
      useDevelopmentStorage = false
    }
  }
  return memoryToken
}

/**
 * Subscribe to token changes. Returns an unsubscribe function.
 * Used by useSyncExternalStore to enable reactive token access in React hooks.
 * The cross-tab storage listener is part of the development storage opt-in and
 * is attached only while persistence is enabled.
 */
export function subscribeToken(listener: TokenListener): () => void {
  tokenListeners.add(listener)

  // Capture the decision once so the listener is removed under the same
  // premise it was added with, even if storage access later becomes denied.
  const crossTabSync = useDevelopmentStorage
  const storageHandler = () => {
    listener(getCurrentToken())
  }
  if (crossTabSync) {
    window.addEventListener('storage', storageHandler)
  }

  return () => {
    tokenListeners.delete(listener)
    if (crossTabSync) {
      window.removeEventListener('storage', storageHandler)
    }
  }
}

/**
 * Get current token snapshot for useSyncExternalStore.
 */
export function getSnapshot(): string | null {
  return getCurrentToken()
}

/**
 * Server snapshot for useSyncExternalStore (used during SSR).
 */
export function getServerSnapshot(): string | null {
  return null
}

export function getToken(): string | null {
  return getCurrentToken()
}

function storeToken(token: string): void {
  memoryToken = token
  if (useDevelopmentStorage) {
    try {
      sessionStorage.setItem(TOKEN_KEY, token)
    } catch {
      // Keep the current token in memory when storage is unavailable.
      useDevelopmentStorage = false
    }
  }
}

function clearTokenStorage(): void {
  memoryToken = null
  if (useDevelopmentStorage) {
    try {
      sessionStorage.removeItem(TOKEN_KEY)
    } catch {
      // A storage failure must not prevent synchronous notification.
      useDevelopmentStorage = false
    }
  }
}

function notifyTokenListeners(token: string | null): void {
  const revision = authority.revision
  for (const listener of tokenListeners) {
    if (authority.revision !== revision) break
    listener(token)
  }
}

export function setToken(token: string): void {
  if (authority.revoked) return
  storeToken(token)
  notifyTokenListeners(getCurrentToken())
}

export function removeToken(): void {
  clearTokenStorage()
  notifyTokenListeners(null)
}

// Token expiration check (if JWT has expiration)
export function isTokenExpired(token: string): boolean {
  try {
    const payload = parseJWTPayload(token)
    if (!payload.exp) return false

    const expirationTime = payload.exp * 1000 // Convert to milliseconds
    return Date.now() >= expirationTime
  } catch {
    // If we can't parse the token, assume it's invalid
    return true
  }
}

/**
 * The credential to send with an authenticated request, or `null` to send none.
 *
 * An expired credential is OMITTED from the request, never cleared here: its
 * absence is a request-time decision, not a sign-out. Clearing the remembered
 * token would notify every subscriber — including the mounted route guard — and
 * a still-valid session would be unmounted mid-observation. The already
 * permitted refresh path replaces the credential, and the failed-refresh fence
 * clears it when no new credential can be obtained. An explicit logout, a new
 * authenticated session, that failed refresh and the identity/login catches
 * remain the only paths that clear the remembered credential.
 */
export function getTokenWithExpirationCheck(): string | null {
  const token = getToken()
  if (!token) return null
  if (isTokenExpired(token)) return null
  return token
}

/**
 * Reactive hook to access the current auth token.
 * Uses useSyncExternalStore to notify React when the token changes (login/logout).
 * This ensures TanStack Query hooks can re-evaluate their `enabled` state reactively.
 */
export function useAuthToken(): string | null {
  return useSyncExternalStore(subscribeToken, getSnapshot, getServerSnapshot)
}

const initialAuthority: AuthenticatedSessionAuthority = { revision: 0, revoked: false }

export function useAuthenticatedSessionAuthority(): AuthenticatedSessionAuthority {
  return useSyncExternalStore(subscribeToken, getAuthenticatedSessionAuthority, () => initialAuthority)
}
