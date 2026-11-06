/**
 * Shared-side auth action accessor.
 *
 * Mirrors `identity.ts`: the auth feature registers a logout implementation
 * once at startup, and `shared/` consumers invoke it without importing the
 * feature. The arrow stays shared ← features.
 */

import { clearAuthenticatedSessionStorage } from './sessionStorage'
import { getToken, isRevokedSessionCurrent, revokeAuthenticatedSession } from './tokenStore'

export interface LogoutContext {
  /** Captured only in memory for the authenticated remote logout attempt. */
  readonly accessToken: string | null
  readonly revision: number
}

export type LogoutHandler = (context: LogoutContext) => Promise<void>

let logoutHandler: LogoutHandler | null = null

/** Registers the logout implementation the auth feature provides. */
export function registerLogoutHandler(handler: LogoutHandler): void {
  logoutHandler = handler
}

/** Returns the registered logout handler, or `null` before registration. */
export function getLogoutHandler(): LogoutHandler | null {
  return logoutHandler
}

/** Synchronously end local authority and clear only session-owned records. */
export function revokeLocalAuthenticatedSession(beforeNotify?: (revision: number) => void): number {
  return revokeAuthenticatedSession((revision) => {
    clearAuthenticatedSessionStorage()
    beforeNotify?.(revision)
  })
}

/** Revoke before remote work and return the revision owned by this logout. */
export async function logout(): Promise<number> {
  const accessToken = getToken()
  let remote: Promise<void> | undefined
  const revision = revokeLocalAuthenticatedSession((revokedRevision) => {
    // Reserve the built-in HTTP writer before token listeners can reenter login.
    remote = getLogoutHandler()?.({ accessToken, revision: revokedRevision })
  })
  try {
    await remote
  } finally {
    if (isRevokedSessionCurrent(revision)) clearAuthenticatedSessionStorage()
  }
  return revision
}
