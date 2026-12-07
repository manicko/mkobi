import { describe, it, expect, vi, beforeEach } from 'vitest'
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { AxiosError } from 'axios'
import type { AuthResponse, Token } from '../../../shared/types/api.types'

// The shared response interceptor calls `toast.error` on some failure paths.
// Mocking react-hot-toast keeps those paths off the DOM (no provider is mounted
// in this plain, non-React module test) without changing the handler under test.
vi.mock('react-hot-toast', () => ({
  toast: {
    error: vi.fn(),
    success: vi.fn(),
  },
}))

/**
 * authApi.ts registers its `refreshToken` handler at MODULE SCOPE:
 * `registerRefreshHandler(refreshToken)` runs when the module body is evaluated.
 * Every other auth test `vi.mock`s the module, so nothing else pins that
 * registration. This test loads the REAL module.
 *
 * The FSD layering guard (src/shared/__tests__/layering.test.ts) forbids any
 * file under shared/ from referencing a sibling feature layer, including through
 * a dynamic import — which is why this pin lives under features/auth and not in
 * shared/api/__tests__/errorSurfaces.test.ts (see the deferred-pin comment there).
 */
describe('authApi refresh-handler registration', () => {
  beforeEach(() => {
    // refreshHandler and axiosInstance keep module state (the registered handler,
    // the adapter); a fresh registry per test keeps registrations from leaking
    // between cases.
    vi.resetModules()
  })

  /**
   * Install an axios adapter that records every request URL and answers with the
   * given outcome, so the real `refreshToken()` runs against a deterministic
   * response with no network. Returns a reader for the captured URLs.
   */
  function installAdapter(
    axiosInstance: { defaults: { adapter?: unknown } },
    resolve: { status: number; data: unknown } | { rejectStatus: number },
  ): { urls: () => string[] } {
    const urls: string[] = []
    const adapter: AxiosAdapter = (config: InternalAxiosRequestConfig) => {
      urls.push(config.url ?? '')
      if ('rejectStatus' in resolve) {
        const response: AxiosResponse = {
          data: { detail: 'refresh failed' },
          status: resolve.rejectStatus,
          statusText: 'Error',
          headers: {},
          config,
        }
        return Promise.reject(
          Object.assign(new Error(`Request failed with status code ${resolve.rejectStatus}`), {
            isAxiosError: true,
            response,
            config,
            toJSON: () => ({}),
          }),
        )
      }
      const response: AxiosResponse = {
        data: resolve.data,
        status: resolve.status,
        statusText: 'OK',
        headers: {},
        config,
      }
      return Promise.resolve(response)
    }
    axiosInstance.defaults.adapter = adapter
    return { urls: () => urls }
  }

  it('registers a refresh handler at module scope when the real module loads', async () => {
    const { getRefreshHandler } = await import('../../../shared/api/refreshHandler')
    // The handler registry is untouched before authApi is imported.
    expect(getRefreshHandler()).toBeNull()

    await import('../api/authApi')

    const handler = getRefreshHandler()
    expect(handler).not.toBeNull()
    expect(typeof handler).toBe('function')
  })

  it('registers the real refreshToken behaviour, posting to /auth/refresh', async () => {
    const { axiosInstance } = await import('../../../shared/api/axiosInstance')
    const { getRefreshHandler } = await import('../../../shared/api/refreshHandler')
    const { urls } = installAdapter(axiosInstance, {
      status: 200,
      data: { access_token: 'fresh-token', token_type: 'bearer' },
    })

    await import('../api/authApi')

    const handler = getRefreshHandler()
    // The registered handler is a function, not a mock standing in for one.
    expect(handler).not.toBeNull()
    expect(vi.isMockFunction(handler)).toBe(false)

    const token = await handler?.()

    // Invoking it drives the real refreshToken: a single POST to /auth/refresh
    // whose response payload is returned unchanged.
    expect(urls()).toEqual(['/auth/refresh'])
    expect(token).toEqual({ access_token: 'fresh-token', token_type: 'bearer' } satisfies Token)
  })

  it('re-registration overwrites the previous handler (last call wins)', async () => {
    const { getRefreshHandler, registerRefreshHandler } = await import(
      '../../../shared/api/refreshHandler'
    )

    await import('../api/authApi')
    const registered = getRefreshHandler()
    expect(registered).not.toBeNull()

    const replacement = vi.fn(
      (): Promise<Token> =>
        Promise.resolve({ access_token: 'replacement', token_type: 'bearer' }),
    )
    registerRefreshHandler(replacement)

    // registerRefreshHandler has no guard: the second registration replaces the
    // first, so the axios interceptor would now call the replacement.
    expect(getRefreshHandler()).toBe(replacement)
    expect(getRefreshHandler()).not.toBe(registered)
  })

  it('rejects when the refresh call fails, and does not swallow the error', async () => {
    const { axiosInstance } = await import('../../../shared/api/axiosInstance')
    const { getRefreshHandler } = await import('../../../shared/api/refreshHandler')
    // A 401 on /auth/refresh is an opt-in request: the interceptor never replays
    // it, so the rejection reaches the caller unchanged. Deciding whether that
    // verdict ends the session belongs to the shared identity classifier, not to
    // this endpoint.
    installAdapter(axiosInstance, { rejectStatus: 401 })

    await import('../api/authApi')
    const handler = getRefreshHandler()
    expect(handler).not.toBeNull()

    await expect(handler?.()).rejects.toThrow()
  })

  it('leaves session clearing to the identity classifier when refresh is refused', async () => {
    const { axiosInstance } = await import('../../../shared/api/axiosInstance')
    const { getRefreshHandler } = await import('../../../shared/api/refreshHandler')
    const tokens = await import('../../../shared/auth/tokenStore')
    tokens.beginAuthenticatedSession(credential('actor'))
    installAdapter(axiosInstance, { rejectStatus: 401 })

    await import('../api/authApi')
    const handler = getRefreshHandler()
    await expect(handler?.()).rejects.toThrow()

    // The refresh endpoint reports the refusal; the identity surface classifies
    // it and ends only the session that issued the credential.
    expect(tokens.getToken()).toBe(credential('actor'))
  })
})

function credential(actor: string): string {
  return `header.${btoa(JSON.stringify({ user_id: actor }))}.signature`
}

function signedIn(actor: string): AuthResponse {
  return {
    access_token: credential(actor), token_type: 'bearer',
    user: { id: actor, email: `${actor}@example.com`, role: 'viewer', created_at: '', display_name: actor, force_password_change: false, is_active: true },
  }
}

async function writerFixture() {
  const { axiosInstance } = await import('../../../shared/api/axiosInstance')
  const api = await import('../api/authApi')
  const tokens = await import('../../../shared/auth/tokenStore')
  const actions = await import('../../../shared/auth/actions')
  await import('../model/useAuth') // Register the production logout handler.
  const calls: { config: InternalAxiosRequestConfig; settle: (data: unknown) => void; aborted: boolean }[] = []
  axiosInstance.defaults.adapter = (config: InternalAxiosRequestConfig) => new Promise<AxiosResponse>((resolve, reject) => {
    const respond = (data: unknown, status = 200): AxiosResponse => ({ config, data, status, statusText: '', headers: {} })
    const call = { config, settle: (data: unknown) => resolve(respond(data)), aborted: false }
    calls.push(call)
    config.signal?.addEventListener?.('abort', () => { call.aborted = true }, { once: true })
    if (config.url === '/ordinary') reject(new AxiosError('unauthorized', undefined, config, undefined, respond({}, 401)))
  })
  const urls = () => calls.map(({ config }) => config.url)
  const login = (actor: string) => api.login(`${actor}@example.com`, 'password', undefined, (response) => {
    tokens.beginAuthenticatedSession(response.access_token)
  })
  return { api, tokens, actions, calls, urls, axiosInstance, login }
}

describe('bounded per-document cookie writers', () => {
  beforeEach(() => {
    vi.resetModules()
    sessionStorage.clear()
  })

  it('opts the login request out of interceptor toasts so the form is the only surface', async () => {
    const { calls, urls, login } = await writerFixture()

    const accepted = login('new')
    await vi.waitFor(() => expect(urls()).toEqual(['/auth/login']))

    // `skipErrorToast` is the interceptor opt-out; the auth scope names the map
    // the login form's own resolution shares. One surface per failed attempt.
    expect(calls[0].config).toMatchObject({
      skipErrorToast: true, skipAuthRefresh: true, errorScope: 'auth', timeout: 15_000,
    })

    calls[0].settle(signedIn('new'))
    await accepted
  })

  it('opts the identity profile read out of interceptor toasts', async () => {
    const { api, calls, urls } = await writerFixture()
    const tokens = await import('../../../shared/auth/tokenStore')
    tokens.beginAuthenticatedSession(credential('actor'))

    const pending = api.getProfile()
    await vi.waitFor(() => expect(urls()).toEqual(['/auth/me']))

    // The shared identity surface owns the recovery message, so the read must
    // not also raise a generic toast.
    expect(calls[0].config).toMatchObject({ skipErrorToast: true, errorScope: 'auth' })
    calls[0].settle({})
    await pending
  })

  it.each([false, true])('reserves captured logout before a reentrant login (active refresh=%s)', async (refreshing) => {
    const { actions, tokens, calls, urls, axiosInstance, login } = await writerFixture()
    tokens.setToken(credential('old'))
    let staleRefusal: Promise<unknown> | undefined
    if (refreshing) {
      const stale = axiosInstance.get('/ordinary')
      staleRefusal = expect(stale).rejects.toThrow()
      await vi.waitFor(() => expect(urls()).toEqual(['/ordinary', '/auth/refresh']))
    }
    let nextLogin: Promise<AuthResponse> | undefined
    const unsubscribe = tokens.subscribeToken((token) => {
      if (token === null && tokens.getAuthenticatedSessionAuthority().revoked && !nextLogin) nextLogin = login('new')
    })
    const logout = actions.logout()
    expect(tokens.getToken()).toBeNull()
    expect(nextLogin).toBeDefined()
    if (refreshing) {
      expect(calls[1].aborted).toBe(true)
      expect(urls()).toEqual(['/ordinary', '/auth/refresh'])
      calls[1].settle({ access_token: credential('old-refresh'), token_type: 'bearer' })
      await staleRefusal
    }
    const logoutIndex = refreshing ? 2 : 0
    await vi.waitFor(() => expect(urls()[logoutIndex]).toBe('/auth/logout'))
    expect(urls()).toHaveLength(logoutIndex + 1)
    expect(calls[logoutIndex].config.headers.get('Authorization')).toBe(`Bearer ${credential('old')}`)
    expect(calls[logoutIndex].config).toMatchObject({ timeout: 15_000, skipAuthRefresh: true, skipErrorToast: true })
    calls[logoutIndex].settle({ message: 'Signed out' })
    await vi.waitFor(() => expect(urls()[logoutIndex + 1]).toBe('/auth/login'))
    calls[logoutIndex + 1].settle(signedIn('new'))
    await Promise.all([logout, nextLogin])
    unsubscribe()
    expect(urls().slice(-2)).toEqual(['/auth/logout', '/auth/login'])
    expect(tokens.getToken()).toBe(credential('new'))
  })

  it('aborts old sign-in and waits for terminal transport before sending a new one', async () => {
    const { api, actions, tokens, calls, urls, login } = await writerFixture()
    const accepted = vi.fn()
    const old = api.login('old@example.com', 'password', undefined, accepted)
    const refusal = expect(old).rejects.toThrow()
    const local = actions.logout()
    const fresh = login('new')
    expect(calls[0].aborted).toBe(true)
    expect(urls()).toEqual(['/auth/login'])
    calls[0].settle(signedIn('old'))
    await refusal
    await vi.waitFor(() => expect(urls()).toEqual(['/auth/login', '/auth/login']))
    calls[1].settle(signedIn('new'))
    await Promise.all([local, fresh])
    expect(accepted).not.toHaveBeenCalled()
    expect(tokens.getToken()).toBe(credential('new'))
  })

  it('coalesces refresh and refuses duplicate or competing reservations without cleanup', async () => {
    const { api, tokens, calls, urls, login } = await writerFixture()
    tokens.setToken(credential('old'))
    const first = api.refreshToken()
    expect(api.refreshToken()).toBe(first)
    const waiting = login('new')
    await expect(login('duplicate')).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    expect(urls()).toEqual(['/auth/refresh'])
    calls[0].settle({ access_token: credential('fresh'), token_type: 'bearer' })
    await first
    await vi.waitFor(() => expect(urls()).toEqual(['/auth/refresh', '/auth/login']))
    await expect(api.refreshToken()).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    expect(tokens.getToken()).toBe(credential('old'))
    calls[1].settle(signedIn('new'))
    await waiting
    expect(tokens.getToken()).toBe(credential('new'))
  })

  it('does not reserve a lane for delayed handler work and refuses its old context after login', async () => {
    const { api, actions, tokens, calls, urls, login } = await writerFixture()
    tokens.setToken(credential('old'))
    let release!: () => void
    const waiting = new Promise<void>((resolve) => { release = resolve })
    actions.registerLogoutHandler(async (context) => {
      await waiting
      await expect(api.logout(context)).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
      api.logoutClient(context.revision)
    })
    const local = actions.logout()
    expect(tokens.getToken()).toBeNull()
    const fresh = login('new')
    expect(urls()).toEqual(['/auth/login'])
    calls[0].settle(signedIn('new'))
    await fresh
    release()
    await local
    expect(urls()).toEqual(['/auth/login'])
    expect(tokens.getToken()).toBe(credential('new'))
  })

  it('rejects both stale pending reservations on a second revoke', async () => {
    const { api, actions, tokens, calls, urls, login } = await writerFixture()
    tokens.setToken(credential('old'))
    const refresh = expect(api.refreshToken()).rejects.toThrow()
    const firstLogout = actions.logout()
    const staleLogin = expect(login('stale')).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    const secondLogout = actions.logout()
    const fresh = login('new')
    await staleLogin
    expect(urls()).toEqual(['/auth/refresh'])
    calls[0].settle({ access_token: credential('old'), token_type: 'bearer' })
    await refresh
    await vi.waitFor(() => expect(urls()).toEqual(['/auth/refresh', '/auth/login']))
    calls[1].settle(signedIn('new'))
    await Promise.all([firstLogout, secondLogout, fresh])
    expect(tokens.getToken()).toBe(credential('new'))
  })

  it.each(['login', 'refresh', 'logout'] as const)('aborts the actual %s signal at its transport deadline', async (kind) => {
    const { api, tokens, calls, login } = await writerFixture()
    vi.useFakeTimers()
    try {
      const token = credential('old')
      tokens.setToken(token)
      const work = kind === 'login' ? login('new') : kind === 'refresh' ? api.refreshToken() : api.logout({
        accessToken: token, revision: tokens.revokeAuthenticatedSession(),
      })
      const refusal = expect(work).rejects.toThrow()
      expect(calls[0].config.timeout).toBe(15_000)
      await vi.advanceTimersByTimeAsync(14_999)
      expect(calls[0].aborted).toBe(false)
      await vi.advanceTimersByTimeAsync(1)
      expect(calls[0].aborted).toBe(true)
      calls[0].settle({})
      await refusal
    } finally {
      vi.useRealTimers()
    }
  })

  it('expires queued work at its admission deadline even before terminal transport handling', async () => {
    const { api, tokens, calls, urls, login } = await writerFixture()
    vi.useFakeTimers()
    try {
      const transport = expect(api.refreshToken()).rejects.toThrow()
      const admission = expect(login('queued')).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
      await vi.advanceTimersByTimeAsync(30_000)
      expect(calls[0].aborted).toBe(true)
      await admission
      calls[0].settle({ access_token: credential('old'), token_type: 'bearer' })
      await transport
      expect(urls()).toEqual(['/auth/refresh'])
    } finally {
      vi.useRealTimers()
    }
  })
})
