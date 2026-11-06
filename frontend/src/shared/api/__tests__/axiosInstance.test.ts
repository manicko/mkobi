import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('react-hot-toast', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))

function response(config: InternalAxiosRequestConfig, status = 200): AxiosResponse {
  return { config, status, statusText: '', headers: {}, data: {} }
}

function unauthorized(config: InternalAxiosRequestConfig): AxiosError {
  return new AxiosError('unauthorized', undefined, config, undefined, response(config, 401))
}

function accessToken(actor: string): string {
  return `header.${btoa(JSON.stringify({ user_id: actor }))}.signature`
}

describe('Axios request authority', () => {
  beforeEach(() => {
    vi.resetModules()
    sessionStorage.clear()
  })

  it('synchronously rethrows the authority rejection without reaching the real adapter', async () => {
    const { axiosInstance } = await import('../axiosInstance')
    const tokens = await import('../../auth/tokenStore')
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.resolve(response(config)))
    axiosInstance.defaults.adapter = adapter
    tokens.setToken(accessToken('old'))
    const { revision } = tokens.getAuthenticatedSessionAuthority()
    tokens.revokeAuthenticatedSession()
    tokens.beginAuthenticatedSession()
    tokens.setToken(accessToken('new'))
    const stale = axiosInstance.get('/protected', { authSessionRevision: revision })
    expect(adapter).not.toHaveBeenCalled()
    await expect(stale).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    expect(adapter).not.toHaveBeenCalled()
  })

  it('returns the original opt-in 401 and limits ordinary requests to one replay', async () => {
    const { axiosInstance } = await import('../axiosInstance')
    const { registerRefreshHandler } = await import('../refreshHandler')
    const refresh = vi.fn(() => Promise.resolve({ access_token: accessToken('actor'), token_type: 'bearer' }))
    registerRefreshHandler(refresh)
    const errors: AxiosError[] = []
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      const error = unauthorized(config)
      errors.push(error)
      return Promise.reject(error)
    })
    axiosInstance.defaults.adapter = adapter
    const single = axiosInstance.get('/single', { skipAuthRefresh: true })
    await expect(single).rejects.toBe(errors[0])
    expect(refresh).not.toHaveBeenCalled()
    await expect(axiosInstance.get('/legacy')).rejects.toThrow('unauthorized')
    expect(refresh).toHaveBeenCalledOnce()
    expect(adapter.mock.calls.map(([config]) => config.url)).toEqual(['/single', '/legacy', '/legacy'])
    expect(adapter.mock.calls[2][0].headers.get('Authorization')).toBe(`Bearer ${accessToken('actor')}`)
  })

  it('allows only exact public routes after revoke and sends anonymous reports without Authorization', async () => {
    const { axiosInstance } = await import('../axiosInstance')
    const { registerRefreshHandler } = await import('../refreshHandler')
    const tokens = await import('../../auth/tokenStore')
    const refresh = vi.fn()
    registerRefreshHandler(refresh)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      expect(config.headers.has('Authorization')).toBe(false)
      return config.url === '/client-errors' ? Promise.reject(unauthorized(config)) : Promise.resolve(response(config))
    })
    axiosInstance.defaults.adapter = adapter
    const revoked = tokens.revokeAuthenticatedSession()
    await expect(axiosInstance.post('/client-errors', {}, { headers: { Authorization: 'Bearer ignored' } })).rejects.toThrow('unauthorized')
    await expect(axiosInstance.post('/auth/register-request', {})).resolves.toMatchObject({ status: 200 })
    await expect(axiosInstance.get('/client-errors')).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    await expect(axiosInstance.post('/client-errors?other=true', {})).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    await expect(axiosInstance.post('/client-errors', {}, { baseURL: 'https://unrelated.invalid' })).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    tokens.beginAuthenticatedSession()
    tokens.setToken(accessToken('new'))
    await expect(axiosInstance.post('/client-errors', {}, { authSessionRevision: revoked })).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    expect(refresh).not.toHaveBeenCalled()
    expect(adapter.mock.calls.map(([config]) => config.url)).toEqual(['/client-errors', '/auth/register-request'])
    expect(tokens.getToken()).toBe(accessToken('new'))
  })

  it('does not let an older refresh owner publish, replay, or clear a newer owner', async () => {
    const { axiosInstance } = await import('../axiosInstance')
    const { registerRefreshHandler } = await import('../refreshHandler')
    const tokens = await import('../../auth/tokenStore')
    let settleOld!: (token: { access_token: string; token_type: string }) => void
    let settleNew!: (token: { access_token: string; token_type: string }) => void
    const oldRefresh = new Promise<{ access_token: string; token_type: string }>((resolve) => { settleOld = resolve })
    const newRefresh = new Promise<{ access_token: string; token_type: string }>((resolve) => { settleNew = resolve })
    const refresh = vi.fn(() => newRefresh).mockReturnValueOnce(oldRefresh)
    registerRefreshHandler(refresh)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => config.authRefreshAttempted
      ? Promise.resolve(response(config)) : Promise.reject(unauthorized(config)))
    axiosInstance.defaults.adapter = adapter
    const old = axiosInstance.get('/old')
    const oldRefusal = expect(old).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce())
    tokens.revokeAuthenticatedSession()
    tokens.beginAuthenticatedSession()
    tokens.setToken(accessToken('new'))
    const current = axiosInstance.get('/current')
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(2))
    settleOld({ access_token: accessToken('old refresh'), token_type: 'bearer' })
    await oldRefusal
    expect(tokens.getToken()).toBe(accessToken('new'))
    const queued = axiosInstance.get('/queued')
    // Adapter invocation is synchronous. Let the queued 401 enter the async
    // response interceptor before completing the in-flight refresh.
    await new Promise<void>((resolve) => setTimeout(resolve, 0))
    expect(adapter).toHaveBeenCalledTimes(3)
    expect(refresh).toHaveBeenCalledTimes(2)
    settleNew({ access_token: accessToken('new refresh'), token_type: 'bearer' })
    await Promise.all([current, queued])
    expect(refresh).toHaveBeenCalledTimes(2)
    expect(adapter.mock.calls.map(([config]) => config.url)).toEqual(['/old', '/current', '/queued', '/current', '/queued'])
  })
})
