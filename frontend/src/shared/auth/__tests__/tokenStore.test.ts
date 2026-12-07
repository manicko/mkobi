import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'

type TokenStore = typeof import('../tokenStore')

/** The key the token store uses when development persistence is enabled. */
const TOKEN_KEY = 'access_token'
/** The build-time flag that opts a development build into token storage. */
const STORAGE_OPT_IN_ENV = 'VITE_DEV_SESSION_TOKEN_STORAGE'

/**
 * Evaluate `tokenStore` as a fresh module under an explicit build premise.
 *
 * The store resolves its storage opt-in once at module evaluation, so a case
 * that changes the premise must reload the module instead of mutating a live
 * one. `vi.stubEnv('PROD', ...)` is what simulates a production build; the Vite
 * build compiles the same expression to the same hard negative.
 */
async function loadTokenStore(options: { production?: boolean; storageOptIn?: string } = {}): Promise<TokenStore> {
  vi.resetModules()
  vi.stubEnv('PROD', options.production === true)
  vi.stubEnv(STORAGE_OPT_IN_ENV, options.storageOptIn)
  return import('../tokenStore')
}

/** Count the `storage` event registrations captured by an add/remove spy. */
function storageRegistrations(calls: ReadonlyArray<ReadonlyArray<unknown>>): number {
  return calls.filter((call) => call[0] === 'storage').length
}

describe('authToken', () => {
  // Default premise for the behaviour cases below: a development build that did
  // not opt in, so only memory is used and no cross-tab listener is attached.
  let tokens: TokenStore

  beforeEach(async () => {
    sessionStorage.clear()
    tokens = await loadTokenStore()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllEnvs()
    sessionStorage.clear()
  })

  describe('development storage opt-in', () => {
    it('production build cannot persist even when the flag is supplied', async () => {
      const production = await loadTokenStore({ production: true, storageOptIn: 'true' })
      production.setToken('production-token')

      // The token lives only in this JS context...
      expect(production.getToken()).toBe('production-token')
      expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()

      // ...so a reload cannot restore it from storage.
      const reloaded = await loadTokenStore({ production: true, storageOptIn: 'true' })
      expect(reloaded.getToken()).toBeNull()
    })

    it('production build removes a stale development entry on init', async () => {
      sessionStorage.setItem(TOKEN_KEY, 'stale-token')
      const production = await loadTokenStore({ production: true, storageOptIn: 'true' })

      expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()
      expect(production.getToken()).toBeNull()
    })

    it('development with the flag absent keeps the token in memory only', async () => {
      tokens.setToken('memory-token')

      expect(tokens.getToken()).toBe('memory-token')
      expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()

      const reloaded = await loadTokenStore()
      expect(reloaded.getToken()).toBeNull()
    })

    it.each(['1', 'TRUE', 'True', 'yes', ''])('development treats the flag value %o as not opted in', async (value) => {
      const store = await loadTokenStore({ storageOptIn: value })
      store.setToken('memory-token')

      expect(store.getToken()).toBe('memory-token')
      expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()
    })

    it('development with the flag exactly true persists and restores across a reload', async () => {
      const store = await loadTokenStore({ storageOptIn: 'true' })
      store.setToken('persisted-token')

      expect(sessionStorage.getItem(TOKEN_KEY)).toBe('persisted-token')
      expect(store.getToken()).toBe('persisted-token')

      const reloaded = await loadTokenStore({ storageOptIn: 'true' })
      expect(reloaded.getToken()).toBe('persisted-token')
    })

    it('does not attach the cross-tab storage listener when the opt-in is off', () => {
      const add = vi.spyOn(window, 'addEventListener')
      const remove = vi.spyOn(window, 'removeEventListener')

      const unsubscribe = tokens.subscribeToken(vi.fn())
      expect(storageRegistrations(add.mock.calls)).toBe(0)

      unsubscribe()
      expect(storageRegistrations(remove.mock.calls)).toBe(0)
    })

    it('attaches and removes the cross-tab storage listener when the opt-in is on', async () => {
      const store = await loadTokenStore({ storageOptIn: 'true' })
      const add = vi.spyOn(window, 'addEventListener')
      const remove = vi.spyOn(window, 'removeEventListener')
      const listener = vi.fn()

      const unsubscribe = store.subscribeToken(listener)
      expect(storageRegistrations(add.mock.calls)).toBe(1)

      sessionStorage.setItem(TOKEN_KEY, 'tab-token')
      window.dispatchEvent(new StorageEvent('storage', { key: TOKEN_KEY, newValue: 'tab-token' }))
      expect(listener).toHaveBeenLastCalledWith('tab-token')

      unsubscribe()
      expect(storageRegistrations(remove.mock.calls)).toBe(1)
    })

    it('removes a stale development entry on init instead of restoring it', async () => {
      sessionStorage.setItem(TOKEN_KEY, 'stale-token')
      const store = await loadTokenStore()

      expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()
      expect(store.getToken()).toBeNull()
    })

    it('falls back to the in-memory token when a storage write is denied', async () => {
      const store = await loadTokenStore({ storageOptIn: 'true' })
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
        throw new DOMException('denied', 'SecurityError')
      })

      expect(() => store.setToken('memory-fallback')).not.toThrow()
      expect(store.getToken()).toBe('memory-fallback')
    })

    it('falls back to the in-memory token when a storage read is denied', async () => {
      const store = await loadTokenStore({ storageOptIn: 'true' })
      store.setToken('memory-fallback')
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
        throw new DOMException('denied', 'SecurityError')
      })

      expect(store.getToken()).toBe('memory-fallback')
    })

    it('clears the in-memory token even when storage removal is denied', async () => {
      const store = await loadTokenStore({ storageOptIn: 'true' })
      store.setToken('doomed-token')
      vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
        throw new DOMException('denied', 'SecurityError')
      })

      expect(() => store.removeToken()).not.toThrow()
      expect(store.getToken()).toBeNull()
    })

    it('removing the token clears the storage entry when persistence is enabled', async () => {
      const store = await loadTokenStore({ storageOptIn: 'true' })
      store.setToken('stored-token')
      expect(sessionStorage.getItem(TOKEN_KEY)).toBe('stored-token')

      store.removeToken()
      expect(sessionStorage.getItem(TOKEN_KEY)).toBeNull()
      expect(store.getToken()).toBeNull()
    })
  })

  describe('setToken / getToken', () => {
    it('stores and retrieves a token', () => {
      tokens.setToken('test-token-123')
      expect(tokens.getToken()).toBe('test-token-123')
    })

    it('returns null when no token is set', () => {
      expect(tokens.getToken()).toBeNull()
    })

    it('overwrites existing token', () => {
      tokens.setToken('first-token')
      tokens.setToken('second-token')
      expect(tokens.getToken()).toBe('second-token')
    })
  })

  describe('removeToken', () => {
    it('removes a stored token', () => {
      tokens.setToken('test-token')
      tokens.removeToken()
      expect(tokens.getToken()).toBeNull()
    })

    it('does nothing when no token exists', () => {
      expect(() => tokens.removeToken()).not.toThrow()
      expect(tokens.getToken()).toBeNull()
    })
  })

  it('only an explicit new session can restore authority after revocation', () => {
    const old = tokens.getAuthenticatedSessionAuthority().revision
    tokens.setToken('old')
    expect(tokens.revokeAuthenticatedSession()).toBe(old + 1)
    tokens.setToken('late refresh')
    expect(tokens.getToken()).toBeNull()
    expect(tokens.getAuthenticatedSessionAuthority()).toEqual({ revision: old + 1, revoked: true })
    expect(tokens.beginAuthenticatedSession()).toBe(old + 2)
    tokens.setToken('new explicit login')
    expect(tokens.getToken()).toBe('new explicit login')
  })

  describe('parseJWTPayload', () => {
    it('successfully parses valid JWT with exp', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: 'user-123', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      const result = tokens.parseJWTPayload(token)
      expect(result.sub).toBe('user-123')
      expect(result.exp).toBe(futureExp)
    })

    it('successfully parses JWT with user_id instead of sub (access token format)', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ user_id: 'user-456', email: 'test@example.com', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      const result = tokens.parseJWTPayload(token)
      expect(result.user_id).toBe('user-456')
      expect(result.exp).toBe(futureExp)
    })

    it('returns JWTPayload with optional fields', () => {
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ user_id: 'user-789', role: 'viewer' }))
      const token = `${header}.${payload}.signature`

      const result = tokens.parseJWTPayload(token)
      expect(result.user_id).toBe('user-789')
      expect(result.role).toBe('viewer')
      expect(result.exp).toBeUndefined()
    })

    it('throws explicit error for malformed token (missing parts)', () => {
      expect(() => tokens.parseJWTPayload('invalid-token')).toThrow()
    })

    it('throws explicit error for empty string', () => {
      expect(() => tokens.parseJWTPayload('')).toThrow()
    })

    it('throws explicit error for token with invalid payload JSON', () => {
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const token = `${header}..signature`

      expect(() => tokens.parseJWTPayload(token)).toThrow()
    })
  })

  describe('isTokenExpired', () => {
    it('returns false for token without exp claim', () => {
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123' }))
      const token = `${header}.${payload}.signature`

      expect(tokens.isTokenExpired(token)).toBe(false)
    })

    it('returns false for token with future expiration', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      expect(tokens.isTokenExpired(token)).toBe(false)
    })

    it('returns true for token with past expiration', () => {
      const pastExp = Math.floor(Date.now() / 1000) - 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: pastExp }))
      const token = `${header}.${payload}.signature`

      expect(tokens.isTokenExpired(token)).toBe(true)
    })

    it('returns true for malformed token', () => {
      expect(tokens.isTokenExpired('not-a-jwt')).toBe(true)
    })

    it('returns true for empty string', () => {
      expect(tokens.isTokenExpired('')).toBe(true)
    })
  })

  describe('getTokenWithExpirationCheck', () => {
    it('returns null when no token is set', () => {
      expect(tokens.getTokenWithExpirationCheck()).toBeNull()
    })

    it('returns token when it is not expired', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      tokens.setToken(token)
      expect(tokens.getTokenWithExpirationCheck()).toBe(token)
    })

    it('omits an expired token without clearing it or notifying subscribers', () => {
      const pastExp = Math.floor(Date.now() / 1000) - 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: pastExp }))
      const token = `${header}.${payload}.signature`
      // A mounted route guard and every lane observe this listener; expiration
      // of the credential is not revocation of the session, so it stays silent.
      const listener = vi.fn()
      const unsubscribe = tokens.subscribeToken(listener)

      tokens.setToken(token)
      listener.mockClear()
      expect(tokens.getTokenWithExpirationCheck()).toBeNull()
      // The request omits the credential...
      expect(listener).not.toHaveBeenCalled()
      // ...but the remembered session credential is retained for the refresh path.
      expect(tokens.getToken()).toBe(token)
      expect(tokens.getAuthenticatedSessionAuthority().revoked).toBe(false)
      unsubscribe()
      expect(tokens.getTokenWithExpirationCheck()).toBeNull()
    })

    it('omits a malformed token without clearing it', () => {
      const listener = vi.fn()
      const unsubscribe = tokens.subscribeToken(listener)

      tokens.setToken('not-a-jwt')
      listener.mockClear()
      expect(tokens.getTokenWithExpirationCheck()).toBeNull()
      expect(listener).not.toHaveBeenCalled()
      expect(tokens.getToken()).toBe('not-a-jwt')
      unsubscribe()
    })

    it('still clears the credential when an explicit logout wins', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: futureExp }))
      const token = `${header}.${payload}.signature`
      const listener = vi.fn()
      const unsubscribe = tokens.subscribeToken(listener)

      tokens.setToken(token)
      const revision = tokens.revokeAuthenticatedSession()

      expect(listener).toHaveBeenCalledWith(null)
      expect(tokens.getTokenWithExpirationCheck()).toBeNull()
      expect(tokens.getToken()).toBeNull()
      expect(tokens.getAuthenticatedSessionAuthority()).toEqual({ revision, revoked: true })
      unsubscribe()
    })
  })
})
