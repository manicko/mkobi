import { describe, it, expect, vi, beforeEach } from 'vitest'
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import type { Token } from '../../../shared/types/api.types'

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
    // 401 on /auth/refresh is the interceptor's "no refresh cookie" path: it
    // clears the token and re-rejects without redirecting, so the rejection
    // reaches the caller of the registered handler.
    installAdapter(axiosInstance, { rejectStatus: 401 })

    await import('../api/authApi')
    const handler = getRefreshHandler()
    expect(handler).not.toBeNull()

    await expect(handler?.()).rejects.toThrow()
  })
})
