import { describe, it, expect, vi, beforeEach } from 'vitest'
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'

const toastError = vi.fn()

vi.mock('react-hot-toast', () => ({
  toast: {
    error: (...args: unknown[]): void => {
      toastError(...args)
    },
    success: vi.fn(),
  },
}))

import type { Token } from '../../types/api.types'
import { axiosInstance } from '../axiosInstance'
import { ErrorCode } from '../../types/enums'
import { getErrorMessage, sharedErrorMessages } from '../errorMessages'
import {
  registerFeatureErrorMessages,
  getFeatureErrorMessage,
  SESSION_EXPIRED_MESSAGE,
} from '../errorSurfaces'

/**
 * Installs an adapter that rejects every request with the given HTTP status and
 * RFC 7807 body, so the real response interceptor runs against a deterministic
 * failure without a network.
 */
function installFailureAdapter(status: number, body: Record<string, unknown>): void {
  const adapter: AxiosAdapter = (config: InternalAxiosRequestConfig) => {
    const response: AxiosResponse = {
      data: body,
      status,
      statusText: 'Error',
      headers: {},
      config,
    }
    return Promise.reject(
      Object.assign(new Error(`Request failed with status code ${status}`), {
        isAxiosError: true,
        response,
        config,
        toJSON: () => ({}),
      }),
    )
  }
  axiosInstance.defaults.adapter = adapter
}

describe('response interceptor — one error surface per context', () => {
  beforeEach(() => {
    toastError.mockClear()
    axiosInstance.defaults.adapter = undefined
  })

  it('toasts a background-refetch failure when the caller does not opt out', async () => {
    installFailureAdapter(500, {
      type: 'about:blank',
      title: 'Internal server error',
      status: 500,
      detail: 'boom',
      code: ErrorCode.INTERNAL_ERROR,
    })

    await expect(axiosInstance.get('/dashboards/my')).rejects.toThrow()
    expect(toastError).toHaveBeenCalledTimes(1)
  })

  it('does not toast a main-view failure that opted out with skipErrorToast', async () => {
    installFailureAdapter(500, {
      type: 'about:blank',
      title: 'Internal server error',
      status: 500,
      detail: 'boom',
      code: ErrorCode.INTERNAL_ERROR,
    })

    await expect(
      axiosInstance.get('/dashboards/test-dashboard', { skipErrorToast: true }),
    ).rejects.toThrow()
    expect(toastError).not.toHaveBeenCalled()
  })

  /**
   * The registry used to be a single insertion-ordered map swept on every
   * lookup, so the last feature to load owned a shared code such as
   * VALIDATION_ERROR. It is now keyed by scope; these cases register the same
   * overlapping code for several scopes and prove each scope keeps its own
   * sentence regardless of the order the maps arrived in.
   */
  it('resolves each scope to its own sentence for an overlapping code', () => {
    registerFeatureErrorMessages('dashboards', {
      [ErrorCode.VALIDATION_ERROR]: 'Dashboard data validation error',
    })
    registerFeatureErrorMessages('admin', {
      [ErrorCode.VALIDATION_ERROR]: 'Administrative data validation error',
      [ErrorCode.EMAIL_ALREADY_EXISTS]: 'A user with this email already exists',
    })
    registerFeatureErrorMessages('users', {
      [ErrorCode.VALIDATION_ERROR]: 'Profile data validation error',
    })
    registerFeatureErrorMessages('auth', {
      [ErrorCode.EMAIL_ALREADY_EXISTS]: 'A user with this email is already registered',
    })
    registerFeatureErrorMessages('upload', {
      [ErrorCode.FILE_PROCESSING_ERROR]: 'File processing error. Please check the data format.',
    })

    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'dashboards'))
      .toBe('Dashboard data validation error')
    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'users'))
      .toBe('Profile data validation error')
    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'admin'))
      .toBe('Administrative data validation error')
    expect(getFeatureErrorMessage(ErrorCode.EMAIL_ALREADY_EXISTS, 'auth'))
      .toBe('A user with this email is already registered')
    expect(getFeatureErrorMessage(ErrorCode.EMAIL_ALREADY_EXISTS, 'admin'))
      .toBe('A user with this email already exists')
    expect(getFeatureErrorMessage(ErrorCode.FILE_PROCESSING_ERROR, 'upload'))
      .toBe('File processing error. Please check the data format.')
  })

  it('keeps every scope’s answer when the maps are registered in the opposite order', () => {
    registerFeatureErrorMessages('upload', {
      [ErrorCode.FILE_PROCESSING_ERROR]: 'File processing error. Please check the data format.',
    })
    registerFeatureErrorMessages('auth', {
      [ErrorCode.EMAIL_ALREADY_EXISTS]: 'A user with this email is already registered',
    })
    registerFeatureErrorMessages('users', {
      [ErrorCode.VALIDATION_ERROR]: 'Profile data validation error',
    })
    registerFeatureErrorMessages('admin', {
      [ErrorCode.VALIDATION_ERROR]: 'Administrative data validation error',
      [ErrorCode.EMAIL_ALREADY_EXISTS]: 'A user with this email already exists',
    })
    registerFeatureErrorMessages('dashboards', {
      [ErrorCode.VALIDATION_ERROR]: 'Dashboard data validation error',
    })

    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'dashboards'))
      .toBe('Dashboard data validation error')
    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'users'))
      .toBe('Profile data validation error')
    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'admin'))
      .toBe('Administrative data validation error')
    expect(getFeatureErrorMessage(ErrorCode.EMAIL_ALREADY_EXISTS, 'auth'))
      .toBe('A user with this email is already registered')
    expect(getFeatureErrorMessage(ErrorCode.EMAIL_ALREADY_EXISTS, 'admin'))
      .toBe('A user with this email already exists')
    expect(getFeatureErrorMessage(ErrorCode.FILE_PROCESSING_ERROR, 'upload'))
      .toBe('File processing error. Please check the data format.')
  })

  it('leaves an unscoped lookup to the shared vocabulary', () => {
    registerFeatureErrorMessages('dashboards', {
      [ErrorCode.VALIDATION_ERROR]: 'Dashboard data validation error',
    })

    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR)).toBeUndefined()
    expect(getErrorMessage(ErrorCode.VALIDATION_ERROR)).toBe('Validation error')
  })

  it('selects the map by the typed request scope in the interceptor', async () => {
    registerFeatureErrorMessages('dashboards', {
      [ErrorCode.VALIDATION_ERROR]: 'Dashboard data validation error',
    })
    registerFeatureErrorMessages('admin', {
      [ErrorCode.VALIDATION_ERROR]: 'Administrative data validation error',
    })

    installFailureAdapter(422, {
      type: 'about:blank',
      title: 'Validation error',
      status: 422,
      detail: 'boom',
      code: ErrorCode.VALIDATION_ERROR,
    })

    await expect(
      axiosInstance.get('/dashboards/missing', { errorScope: 'dashboards' }),
    ).rejects.toThrow()
    await expect(
      axiosInstance.get('/admin/users', { errorScope: 'admin' }),
    ).rejects.toThrow()
    await expect(axiosInstance.get('/unscoped')).rejects.toThrow()

    // One surface per occurrence, and the scope — not the registration order —
    // selected the wording. The unscoped call keeps the shared sentence.
    expect(toastError).toHaveBeenCalledTimes(3)
    const messages = toastError.mock.calls.map(([message]) => message as string)
    expect(messages[0]).toBe('Dashboard data validation error: boom')
    expect(messages[1]).toBe('Administrative data validation error: boom')
    expect(messages[2]).toBe('Validation error: boom')
  })

  it('publishes the chart-limit catalogue sentence and the served detail in one toast', async () => {
    // D14's refusal reaches the user through this interceptor, which composes
    // `${catalogue}: ${detail}` from the RFC 9457 body. Pin the rendered
    // notification, not only the formatter seam: a scoped chart-limit refusal
    // must produce exactly one toast, led by the catalogue sentence, and never
    // the bare wire code as the message.
    const detail = 'This dashboard holds 50 charts, the configured ceiling.'
    installFailureAdapter(409, {
      type: 'https://mkobi/errors/DASHBOARD_CHART_LIMIT_EXCEEDED',
      title: 'Dashboard chart limit exceeded',
      status: 409,
      code: ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED,
      detail,
    })

    await expect(
      axiosInstance.post('/dashboards/d/package-query', {}, { errorScope: 'dashboards' }),
    ).rejects.toThrow()

    const sentence = sharedErrorMessages[ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED]
    expect(toastError).toHaveBeenCalledTimes(1)
    const message = toastError.mock.calls[0][0] as string
    expect(message).toBe(`${sentence}: ${detail}`)
    expect(message).not.toBe(detail)
    expect(message).not.toContain(ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED)
  })

  it('exposes exactly one session-expired sentence', () => {
    expect(SESSION_EXPIRED_MESSAGE).toBe('Session expired. Please login again.')
  })
})

/**
 * The 401 refresh-and-replay state machine. `axiosInstance` is loaded through a
 * fresh module registry per test (`vi.resetModules()` + dynamic `import()`),
 * because its refresh handler, `isRefreshing` flag and `failedQueue` are module
 * state: a single shared import would leak a registered handler from one test
 * into the next and make the unregistered-handler arm unreachable. Resetting
 * also keeps `authApi.ts`'s module-scope registration from firing implicitly.
 */
describe('401 refresh and replay', () => {
  beforeEach(() => {
    toastError.mockClear()
    vi.resetModules()
  })

  /**
   * Install an adapter that answers the first N calls with `firstStatus` and
   * every later call with `secondStatus` (200 + `payload`), counting calls so
   * the replay and the single-refresh assertions can read it.
   */
  function install401ThenSuccessAdapter(
    axiosInstance: { defaults: { adapter?: unknown } },
    payload: Record<string, unknown>,
    firstStatuses = 1,
  ): { calls: () => number } {
    let calls = 0
    const adapter: AxiosAdapter = (config: InternalAxiosRequestConfig) => {
      calls += 1
      const isFailure = calls <= firstStatuses
      const response: AxiosResponse = {
        data: isFailure ? { detail: 'unauthorized' } : payload,
        status: isFailure ? 401 : 200,
        statusText: isFailure ? 'Unauthorized' : 'OK',
        headers: {},
        config,
      }
      return isFailure
        ? Promise.reject(
            Object.assign(new Error('Request failed with status code 401'), {
              isAxiosError: true,
              response,
              config,
              toJSON: () => ({}),
            }),
          )
        : Promise.resolve(response)
    }
    axiosInstance.defaults.adapter = adapter
    return { calls: () => calls }
  }

  it('replays the original request after a successful refresh', async () => {
    const { axiosInstance } = await import('../axiosInstance')
    const { registerRefreshHandler } = await import('../refreshHandler')

    const handler = vi.fn(() => Promise.resolve({ access_token: 'new-token', token_type: 'bearer' }))
    registerRefreshHandler(handler)

    const { calls } = install401ThenSuccessAdapter(axiosInstance, { ok: true })

    const response = await axiosInstance.get('/protected')

    // The replay must actually happen: the caller receives the retried
    // response's payload. Without the replay line the interceptor resolves
    // `undefined` silently, which is the defect this assertion catches.
    expect(response.data).toEqual({ ok: true })
    expect(response.status).toBe(200)
    expect(handler).toHaveBeenCalledTimes(1)
    expect(calls()).toBe(2)
  })

  it('settles the queued requests when the refresh fails', async () => {
    const { axiosInstance } = await import('../axiosInstance')
    const { registerRefreshHandler } = await import('../refreshHandler')

    // Delay the failure so the second request queues behind the first refresh.
    let rejectRefresh: (() => void) | undefined
    registerRefreshHandler(
      vi.fn(
        () =>
          new Promise<Token>((_resolve, reject) => {
            rejectRefresh = () => reject(new Error('refresh failed'))
          }),
      ),
    )

    let calls = 0
    const adapter: AxiosAdapter = (config: InternalAxiosRequestConfig) => {
      calls += 1
      const response: AxiosResponse = {
        data: { detail: 'unauthorized' },
        status: 401,
        statusText: 'Unauthorized',
        headers: {},
        config,
      }
      return Promise.reject(
        Object.assign(new Error('Request failed with status code 401'), {
          isAxiosError: true,
          response,
          config,
          toJSON: () => ({}),
        }),
      )
    }
    axiosInstance.defaults.adapter = adapter

    const first = axiosInstance.get('/protected-a')
    const second = axiosInstance.get('/protected-b')

    // Let both 401s land and queue behind the single in-flight refresh.
    await new Promise((resolve) => setTimeout(resolve, 50))
    rejectRefresh?.()

    // A timeout guard turns a hang (queue never settled) into a failure rather
    // than a blocked run.
    const outcome = await Promise.race([
      Promise.allSettled([first, second]).then((results) =>
        results.every((r) => r.status === 'rejected') ? 'settled' : 'unexpected',
      ),
      new Promise((resolve) => setTimeout(() => resolve('hung'), 2000)),
    ])

    expect(outcome).toBe('settled')
    expect(calls).toBe(2)
  })

  it('replays all queued 401s after a single refresh', async () => {
    const { axiosInstance } = await import('../axiosInstance')
    const { registerRefreshHandler } = await import('../refreshHandler')

    // The refresh handler stays in-flight until released, so both 401s are
    // queued behind one refresh rather than each triggering its own.
    let releaseRefresh: (() => void) | undefined
    const handler = vi.fn(
      () =>
        new Promise<Token>((resolve) => {
          releaseRefresh = () =>
            resolve({ access_token: 'new-token', token_type: 'bearer' })
        }),
    )
    registerRefreshHandler(handler)

    let calls = 0
    const adapter: AxiosAdapter = (config: InternalAxiosRequestConfig) => {
      calls += 1
      const response: AxiosResponse = {
        data: { ok: true, call: calls },
        status: calls <= 2 ? 401 : 200,
        statusText: 'OK',
        headers: {},
        config,
      }
      return calls <= 2
        ? Promise.reject(
            Object.assign(new Error('Request failed with status code 401'), {
              isAxiosError: true,
              response,
              config,
              toJSON: () => ({}),
            }),
          )
        : Promise.resolve(response)
    }
    axiosInstance.defaults.adapter = adapter

    const first = axiosInstance.get('/protected-a')
    const second = axiosInstance.get('/protected-b')

    // Let both 401s land and queue before the refresh resolves.
    await new Promise((resolve) => setTimeout(resolve, 50))
    releaseRefresh?.()

    const [firstResponse, secondResponse] = await Promise.all([first, second])

    expect(firstResponse.status).toBe(200)
    expect(secondResponse.status).toBe(200)
    // The queue path: one refresh served both requests.
    expect(handler).toHaveBeenCalledTimes(1)
    expect(calls).toBe(4)
  })

  it('rejects with "Refresh handler not registered" when none is set', async () => {
    const { axiosInstance } = await import('../axiosInstance')

    install401ThenSuccessAdapter(axiosInstance, { ok: true })

    await expect(axiosInstance.get('/protected')).rejects.toThrow(
      'Refresh handler not registered',
    )
  })

  // The production wiring that reaches this arm in the field is authApi.ts's
  // module-scope `registerRefreshHandler(refreshToken)`. Pinning it here would
  // require this shared-layer test to pull in the auth feature module, which
  // the FSD layering guard (src/shared/__tests__/layering.test.ts) forbids: no
  // file under shared/ may reference a sibling feature layer, and that guard
  // scans dynamic references too. The registration is therefore left to a test
  // owned by the feature layer, and this block pins the interceptor's own
  // contract.
})
