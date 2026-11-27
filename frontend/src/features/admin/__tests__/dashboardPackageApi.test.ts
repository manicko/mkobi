import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { describe, expect, it, vi } from 'vitest'

vi.mock('react-hot-toast', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))

const CATALOG_PATH = '/dashboards/packages'

function response(config: InternalAxiosRequestConfig, data: unknown = {}, status = 200): AxiosResponse {
  return { config, status, statusText: '', headers: {}, data }
}

function unauthorized(config: InternalAxiosRequestConfig): AxiosError {
  return new AxiosError('unauthorized', undefined, config, undefined, response(config, {}, 401))
}

function refusal(config: InternalAxiosRequestConfig, status: number, data: unknown): AxiosError {
  return new AxiosError('refused', undefined, config, undefined, response(config, data, status))
}

function accessToken(actor: string): string {
  return `header.${btoa(JSON.stringify({ user_id: actor }))}.signature`
}

async function loadModule() {
  vi.resetModules()
  sessionStorage.clear()
  const api = await import('../api/dashboardPackageApi')
  const axios = await import('../../../shared/api/axiosInstance')
  const refresh = await import('../../../shared/api/refreshHandler')
  const tokens = await import('../../../shared/auth/tokenStore')
  return { api, axiosInstance: axios.axiosInstance, refresh, tokens }
}

type Loaded = Awaited<ReturnType<typeof loadModule>>

/** The adapter signature a deferred response/rejection substitutes. */
type AdapterFn = (config: InternalAxiosRequestConfig) => Promise<AxiosResponse>

/** A signed-in session: a fresh revision plus a live credential. */
function signIn(loaded: Loaded): number {
  const revision = loaded.tokens.beginAuthenticatedSession(accessToken('admin'))
  return revision
}

describe('listDashboardPackages', () => {
  it('reads the bounded catalog page with only the supplied query parameters', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, { items: [], total_count: 0, offset: 20, limit: 5 })))
    loaded.axiosInstance.defaults.adapter = adapter

    const page = await loaded.api.listDashboardPackages({ q: ' Teiss ', offset: 20, limit: 5 })

    const [config] = adapter.mock.calls[0]
    expect(config.method).toBe('get')
    expect(config.url).toBe(CATALOG_PATH)
    expect(config.params).toEqual({ q: ' Teiss ', offset: 20, limit: 5 })
    expect(page).toEqual({ items: [], total_count: 0, offset: 20, limit: 5 })
  })

  it('omits omitted bounds instead of inventing client-side defaults', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, { items: [], total_count: 0, offset: 0, limit: 20 })))
    loaded.axiosInstance.defaults.adapter = adapter

    await loaded.api.listDashboardPackages()

    expect(adapter.mock.calls[0][0].params).toEqual({ q: undefined, offset: undefined, limit: undefined })
  })

  it('forwards the caller AbortSignal to the transport', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const controller = new AbortController()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      controller.abort()
      return Promise.reject(new AxiosError('canceled', AxiosError.ERR_CANCELED, config))
    })
    loaded.axiosInstance.defaults.adapter = adapter

    await expect(loaded.api.listDashboardPackages({ q: 'x' }, controller.signal)).rejects.toMatchObject({
      code: AxiosError.ERR_CANCELED,
    })
    expect(adapter.mock.calls[0][0].signal).toBe(controller.signal)
  })

  it('may use the existing single refresh, which replays only the read', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const refreshed = accessToken('refreshed')
    const refresh = vi.fn(() => Promise.resolve({ access_token: refreshed, token_type: 'bearer' }))
    loaded.refresh.registerRefreshHandler(refresh)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      if (config.headers.get('Authorization') === `Bearer ${refreshed}`) {
        return Promise.resolve(response(config, { items: [], total_count: 0, offset: 0, limit: 20 }))
      }
      return Promise.reject(unauthorized(config))
    })
    loaded.axiosInstance.defaults.adapter = adapter

    await expect(loaded.api.listDashboardPackages()).resolves.toMatchObject({ total_count: 0 })
    expect(refresh).toHaveBeenCalledOnce()
    expect(adapter.mock.calls.map(([config]) => config.url)).toEqual([CATALOG_PATH, CATALOG_PATH])
  })
})

describe('createDashboardFromPackage', () => {
  it('posts exactly once to the encoded apply path with only name and description', async () => {
    const loaded = await loadModule()
    const revision = signIn(loaded)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, { dashboard_id: '11111111-1111-4111-8111-111111111111' })))
    loaded.axiosInstance.defaults.adapter = adapter
    const authority = loaded.api.captureSessionAuthority()

    const result = await loaded.api.createDashboardFromPackage(
      'theiss/v2', { name: 'Рынок Москвы', description: 'Café · рынок' }, authority,
    )

    expect(adapter).toHaveBeenCalledOnce()
    const [config] = adapter.mock.calls[0]
    expect(config.method).toBe('post')
    expect(config.url).toBe('/dashboards/packages/theiss%2Fv2/apply')
    expect(JSON.parse(String(config.data))).toEqual({ name: 'Рынок Москвы', description: 'Café · рынок' })
    expect(config.headers.get('Authorization')).toBe(`Bearer ${accessToken('admin')}`)
    expect(config.authSessionRevision).toBe(revision)
    expect(config.skipAuthRefresh).toBe(true)
    expect(result).toEqual({ dashboardId: '11111111-1111-4111-8111-111111111111' })
  })

  it('omits an empty description from the payload', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, { dashboard_id: 'id-1' })))
    loaded.axiosInstance.defaults.adapter = adapter

    await loaded.api.createDashboardFromPackage('theiss', { name: 'Plain' }, loaded.api.captureSessionAuthority())

    expect(JSON.parse(String(adapter.mock.calls[0][0].data))).toEqual({ name: 'Plain' })
  })

  it('tolerates additive response fields and projects only the dashboard id', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, {
        dashboard_id: '22222222-2222-4222-8222-222222222222',
        changed: true,
        binding: { package_key: 'theiss', snapshot: { charts: [] } },
        data_state: { status: 'empty' },
        preview: { changes: [] },
        future_field: { nested: true },
      })))
    loaded.axiosInstance.defaults.adapter = adapter

    const result = await loaded.api.createDashboardFromPackage(
      'theiss', { name: 'Additive' }, loaded.api.captureSessionAuthority(),
    )

    expect(result).toEqual({ dashboardId: '22222222-2222-4222-8222-222222222222' })
    expect(Object.keys(result)).toEqual(['dashboardId'])
  })

  it('surfaces a 409 duplicate as a structured definite refusal without retry', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const conflict = { type: 'about:blank', title: 'Conflict', status: 409, code: 'DUPLICATE_RESOURCE', detail: 'A dashboard with this name already exists' }
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.reject(refusal(config, 409, conflict)))
    loaded.axiosInstance.defaults.adapter = adapter
    const authority = loaded.api.captureSessionAuthority()

    const failure = loaded.api.createDashboardFromPackage('theiss', { name: 'Taken' }, authority)

    await expect(failure).rejects.toBeInstanceOf(loaded.api.DashboardPackageCreationError)
    await expect(failure).rejects.toMatchObject({
      apiError: { code: 'DUPLICATE_RESOURCE', message: 'A dashboard with this name already exists' },
    })
    expect(adapter).toHaveBeenCalledOnce()
    expect(loaded.api.isSessionAuthorityCurrent(authority)).toBe(true)
  })

  it('surfaces a 422 as a structured validation refusal', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const validation = { type: 'about:blank', title: 'Unprocessable', status: 422, code: 'VALIDATION_ERROR', detail: 'description too long' }
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.reject(refusal(config, 422, validation)))
    loaded.axiosInstance.defaults.adapter = adapter

    await expect(loaded.api.createDashboardFromPackage(
      'theiss', { name: 'Bad' }, loaded.api.captureSessionAuthority(),
    )).rejects.toMatchObject({ apiError: { code: 'VALIDATION_ERROR', message: 'description too long' } })
    expect(adapter).toHaveBeenCalledOnce()
  })
})

describe('createDashboardFromPackage against the real shared interceptor', () => {
  it('sends no refresh and no replay after a 401, and yields no usable success', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    const refresh = vi.fn(() => Promise.resolve({ access_token: accessToken('refreshed'), token_type: 'bearer' }))
    loaded.refresh.registerRefreshHandler(refresh)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.reject(unauthorized(config)))
    loaded.axiosInstance.defaults.adapter = adapter

    const failure = loaded.api.createDashboardFromPackage(
      'theiss', { name: 'Unauthorized' }, loaded.api.captureSessionAuthority(),
    )

    await expect(failure).rejects.toBeInstanceOf(loaded.api.DashboardPackageCreationError)
    await expect(failure).rejects.toMatchObject({ apiError: { code: 'INTERNAL_ERROR' } })
    expect(refresh).not.toHaveBeenCalled()
    // Exactly one dispatch and no second (replayed) request.
    expect(adapter).toHaveBeenCalledOnce()
  })

  it('cannot yield a usable success when the authority is stale before dispatch', async () => {
    const loaded = await loadModule()
    const staleRevision = signIn(loaded)
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, { dashboard_id: 'must-not-be-returned' })))
    loaded.axiosInstance.defaults.adapter = adapter
    const staleAuthority = loaded.api.captureSessionAuthority()
    expect(staleAuthority.revision).toBe(staleRevision)

    // Another administrator session replaces the one that captured the authority.
    loaded.tokens.revokeAuthenticatedSession()
    loaded.tokens.beginAuthenticatedSession(accessToken('next'))

    await expect(loaded.api.createDashboardFromPackage('theiss', { name: 'Stale' }, staleAuthority))
      .rejects.toBeInstanceOf(loaded.tokens.AuthSessionSupersededError)
    // The synchronous request interceptor refused before the adapter ran.
    expect(adapter).not.toHaveBeenCalled()
  })

  it('cannot yield a usable success when the authority goes stale during the response', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    let settle: ((value: AxiosResponse) => void) | undefined
    const adapter = vi.fn<AdapterFn>(() => new Promise<AxiosResponse>((resolve) => {
      settle = (value) => resolve(value)
    }))
    loaded.axiosInstance.defaults.adapter = adapter
    const authority = loaded.api.captureSessionAuthority()

    const pending = loaded.api.createDashboardFromPackage('theiss', { name: 'Racing' }, authority)
    await vi.waitFor(() => expect(adapter).toHaveBeenCalledOnce())
    // The session is replaced while the applied creation is still on the wire.
    loaded.tokens.revokeAuthenticatedSession()
    loaded.tokens.beginAuthenticatedSession(accessToken('next'))
    const inFlightConfig = adapter.mock.calls[0][0]
    if (!settle) throw new Error('adapter did not capture its resolver')
    settle(response(inFlightConfig, { dashboard_id: 'late-success' }))

    await expect(pending).rejects.toBeInstanceOf(loaded.tokens.AuthSessionSupersededError)
    expect(loaded.api.isSessionAuthorityCurrent(authority)).toBe(false)
  })

  it('cannot publish a definite refusal under a session that is no longer current', async () => {
    const loaded = await loadModule()
    signIn(loaded)
    let settle: ((error: unknown) => void) | undefined
    const adapter = vi.fn<AdapterFn>(() => new Promise<AxiosResponse>((_resolve, reject) => {
      settle = (error) => reject(error instanceof Error ? error : new Error(String(error)))
    }))
    loaded.axiosInstance.defaults.adapter = adapter
    const authority = loaded.api.captureSessionAuthority()

    const pending = loaded.api.createDashboardFromPackage('theiss', { name: 'Late refusal' }, authority)
    await vi.waitFor(() => expect(adapter).toHaveBeenCalledOnce())
    loaded.tokens.revokeAuthenticatedSession()
    loaded.tokens.beginAuthenticatedSession(accessToken('next'))
    if (!settle) throw new Error('adapter did not capture its rejector')
    settle(unauthorized(adapter.mock.calls[0][0]))

    await expect(pending).rejects.toBeInstanceOf(loaded.tokens.AuthSessionSupersededError)
  })
})
