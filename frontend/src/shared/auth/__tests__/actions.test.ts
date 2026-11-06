import { beforeEach, describe, expect, it, vi } from 'vitest'

describe('shared logout authority', () => {
  beforeEach(() => {
    vi.resetModules()
    sessionStorage.clear()
  })

  it('revokes synchronously even without a registered remote handler', async () => {
    const tokens = await import('../tokenStore')
    const { logout } = await import('../actions')
    tokens.setToken('old')
    const notified = vi.fn(() => expect(tokens.getAuthenticatedSessionAuthority().revoked).toBe(true))
    const unsubscribe = tokens.subscribeToken(notified)
    const completion = logout()
    expect(tokens.getAuthenticatedSessionAuthority()).toEqual({ revision: 1, revoked: true })
    expect(tokens.getToken()).toBeNull()
    expect(notified).toHaveBeenCalledWith(null)
    expect(await completion).toBe(1)
    unsubscribe()
  })

  it('clears owned records before a pending handler and fences the old final cleanup', async () => {
    const { logout, registerLogoutHandler } = await import('../actions')
    const { AUTHENTICATED_SESSION_STORAGE_PREFIX: prefix } = await import('../sessionStorage')
    const tokens = await import('../tokenStore')
    let settle!: () => void
    const remote = new Promise<void>((resolve) => { settle = resolve })
    const handler = vi.fn(() => {
      expect(tokens.getToken()).toBeNull()
      expect(sessionStorage.getItem(`${prefix}dashboard`)).toBeNull()
      return remote
    })
    registerLogoutHandler(handler)
    tokens.setToken('old')
    sessionStorage.setItem(`${prefix}dashboard`, 'old-data')
    sessionStorage.setItem('other', 'keep')
    const completion = logout()
    expect(handler).toHaveBeenCalledWith({ accessToken: 'old', revision: 1 })
    expect(tokens.getAuthenticatedSessionAuthority()).toEqual({ revision: 1, revoked: true })
    tokens.beginAuthenticatedSession()
    tokens.setToken('new')
    sessionStorage.setItem(`${prefix}dashboard`, 'new-data')
    settle()
    expect(await completion).toBe(1)
    expect(tokens.getToken()).toBe('new')
    expect(sessionStorage.getItem(`${prefix}dashboard`)).toBe('new-data')
    expect(sessionStorage.getItem('other')).toBe('keep')
  })

  it('still notifies and attempts remote logout when storage cleanup throws', async () => {
    const { logout, registerLogoutHandler } = await import('../actions')
    const tokens = await import('../tokenStore')
    tokens.setToken('old')
    const notified = vi.fn()
    const unsubscribe = tokens.subscribeToken(notified)
    const remote = vi.fn(() => Promise.reject(new Error('remote failure')))
    registerLogoutHandler(remote)
    const remove = vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => { throw new Error('storage denied') })
    try {
      await expect(logout()).rejects.toThrow('remote failure')
      expect(remote).toHaveBeenCalledWith({ accessToken: 'old', revision: 1 })
      expect(tokens.getToken()).toBeNull()
      expect(notified).toHaveBeenCalledWith(null)
    } finally {
      remove.mockRestore()
      unsubscribe()
    }
  })
})
