import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import {
  getToken,
  setToken,
  removeToken,
  isTokenExpired,
  getTokenWithExpirationCheck,
  parseJWTPayload,
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
  revokeAuthenticatedSession,
  subscribeToken,
} from '../tokenStore'

// In test environment (DEV), USE_MEMORY_STORAGE is false, so sessionStorage is used.
// We clear it before/after each test to ensure isolation.

describe('authToken', () => {
  beforeEach(() => {
    sessionStorage.clear()
  })

  afterEach(() => {
    sessionStorage.clear()
  })

  describe('setToken / getToken', () => {
    it('stores and retrieves a token', () => {
      setToken('test-token-123')
      expect(getToken()).toBe('test-token-123')
    })

    it('returns null when no token is set', () => {
      expect(getToken()).toBeNull()
    })

    it('overwrites existing token', () => {
      setToken('first-token')
      setToken('second-token')
      expect(getToken()).toBe('second-token')
    })
  })

  describe('removeToken', () => {
    it('removes a stored token', () => {
      setToken('test-token')
      removeToken()
      expect(getToken()).toBeNull()
    })

    it('does nothing when no token exists', () => {
      expect(() => removeToken()).not.toThrow()
      expect(getToken()).toBeNull()
    })
  })

  it('only an explicit new session can restore authority after revocation', () => {
    const old = getAuthenticatedSessionAuthority().revision
    setToken('old')
    expect(revokeAuthenticatedSession()).toBe(old + 1)
    setToken('late refresh')
    expect(getToken()).toBeNull()
    expect(getAuthenticatedSessionAuthority()).toEqual({ revision: old + 1, revoked: true })
    expect(beginAuthenticatedSession()).toBe(old + 2)
    setToken('new explicit login')
    expect(getToken()).toBe('new explicit login')
  })

  describe('parseJWTPayload', () => {
    it('successfully parses valid JWT with exp', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: 'user-123', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      const result = parseJWTPayload(token)
      expect(result.sub).toBe('user-123')
      expect(result.exp).toBe(futureExp)
    })

    it('successfully parses JWT with user_id instead of sub (access token format)', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ user_id: 'user-456', email: 'test@example.com', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      const result = parseJWTPayload(token)
      expect(result.user_id).toBe('user-456')
      expect(result.exp).toBe(futureExp)
    })

    it('returns JWTPayload with optional fields', () => {
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ user_id: 'user-789', role: 'viewer' }))
      const token = `${header}.${payload}.signature`

      const result = parseJWTPayload(token)
      expect(result.user_id).toBe('user-789')
      expect(result.role).toBe('viewer')
      expect(result.exp).toBeUndefined()
    })

    it('throws explicit error for malformed token (missing parts)', () => {
      expect(() => parseJWTPayload('invalid-token')).toThrow()
    })

    it('throws explicit error for empty string', () => {
      expect(() => parseJWTPayload('')).toThrow()
    })

    it('throws explicit error for token with invalid payload JSON', () => {
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const token = `${header}..signature`

      expect(() => parseJWTPayload(token)).toThrow()
    })
  })

  describe('isTokenExpired', () => {
    it('returns false for token without exp claim', () => {
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123' }))
      const token = `${header}.${payload}.signature`

      expect(isTokenExpired(token)).toBe(false)
    })

    it('returns false for token with future expiration', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      expect(isTokenExpired(token)).toBe(false)
    })

    it('returns true for token with past expiration', () => {
      const pastExp = Math.floor(Date.now() / 1000) - 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: pastExp }))
      const token = `${header}.${payload}.signature`

      expect(isTokenExpired(token)).toBe(true)
    })

    it('returns true for malformed token', () => {
      expect(isTokenExpired('not-a-jwt')).toBe(true)
    })

    it('returns true for empty string', () => {
      expect(isTokenExpired('')).toBe(true)
    })
  })

  describe('getTokenWithExpirationCheck', () => {
    it('returns null when no token is set', () => {
      expect(getTokenWithExpirationCheck()).toBeNull()
    })

    it('returns token when it is not expired', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: futureExp }))
      const token = `${header}.${payload}.signature`

      setToken(token)
      expect(getTokenWithExpirationCheck()).toBe(token)
    })

    it('omits an expired token without clearing it or notifying subscribers', () => {
      const pastExp = Math.floor(Date.now() / 1000) - 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: pastExp }))
      const token = `${header}.${payload}.signature`
      // A mounted route guard and every lane observe this listener; expiration
      // of the credential is not revocation of the session, so it stays silent.
      const listener = vi.fn()
      const unsubscribe = subscribeToken(listener)

      setToken(token)
      listener.mockClear()
      expect(getTokenWithExpirationCheck()).toBeNull()
      // The request omits the credential...
      expect(listener).not.toHaveBeenCalled()
      // ...but the remembered session credential is retained for the refresh path.
      expect(getToken()).toBe(token)
      expect(getAuthenticatedSessionAuthority().revoked).toBe(false)
      unsubscribe()
      expect(getTokenWithExpirationCheck()).toBeNull()
    })

    it('omits a malformed token without clearing it', () => {
      const listener = vi.fn()
      const unsubscribe = subscribeToken(listener)

      setToken('not-a-jwt')
      listener.mockClear()
      expect(getTokenWithExpirationCheck()).toBeNull()
      expect(listener).not.toHaveBeenCalled()
      expect(getToken()).toBe('not-a-jwt')
      unsubscribe()
    })

    it('still clears the credential when an explicit logout wins', () => {
      const futureExp = Math.floor(Date.now() / 1000) + 3600
      const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
      const payload = btoa(JSON.stringify({ sub: '123', exp: futureExp }))
      const token = `${header}.${payload}.signature`
      const listener = vi.fn()
      const unsubscribe = subscribeToken(listener)

      setToken(token)
      const revision = revokeAuthenticatedSession()

      expect(listener).toHaveBeenCalledWith(null)
      expect(getTokenWithExpirationCheck()).toBeNull()
      expect(getToken()).toBeNull()
      expect(getAuthenticatedSessionAuthority()).toEqual({ revision, revoked: true })
      unsubscribe()
    })
  })
})
