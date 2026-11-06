import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { AxiosError, type AxiosRequestConfig, type InternalAxiosRequestConfig } from 'axios'
import type { ReactNode } from 'react'

const postMock = vi.hoisted(() => vi.fn())

vi.mock('../api/axiosInstance', () => ({
  axiosInstance: { post: postMock },
}))

vi.mock('react-router-dom', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react-router-dom')>()
  return {
    ...actual,
    Outlet: () => <div data-testid="outlet" />,
    Link: ({ children }: { children?: ReactNode }) => <a>{children}</a>,
  }
})

import { ErrorBoundary } from './ErrorBoundary'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority, getToken, revokeAuthenticatedSession } from '../auth/tokenStore'
import { registerRefreshHandler } from '../api/refreshHandler'

function Boom({ message }: { message: string }): ReactNode {
  throw new Error(message)
}

describe('ErrorBoundary', () => {
  beforeEach(() => {
    postMock.mockReset()
    postMock.mockResolvedValue({ status: 204 })
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('posts a caught error to the client-errors route', async () => {
    vi.stubEnv('DEV', false)

    render(
      <ErrorBoundary>
        <Boom message="kaboom" />
      </ErrorBoundary>,
    )

    await vi.waitFor(() => expect(postMock).toHaveBeenCalledTimes(1))
    const [path, payload, config] = postMock.mock.calls[0] as [
      string,
      { error: { message: string }; componentStack: string | null },
      AxiosRequestConfig,
    ]
    expect(path).toBe('/client-errors')
    expect(payload.error.message).toBe('kaboom')
    expect(config.skipErrorToast).toBe(true)
    expect(config.skipAuthRefresh).toBe(true)
    expect(config.authSessionRevision).toBe(getAuthenticatedSessionAuthority().revision)
  })

  it('does not throw out of the boundary when the report fails, and logs it', async () => {
    vi.stubEnv('DEV', false)
    postMock.mockRejectedValue(new Error('network down'))

    render(
      <ErrorBoundary>
        <Boom message="kaboom" />
      </ErrorBoundary>,
    )

    // The boundary renders its fallback and remains mounted despite the failure.
    await vi.waitFor(() => expect(postMock).toHaveBeenCalledTimes(1))
    expect(await screen.findByText(/something went wrong/i)).toBeInTheDocument()
    expect(console.error).toHaveBeenCalledWith(
      '[ErrorBoundary] failed to report client error',
      expect.any(Error),
    )
  })

  it('does not report in development builds', async () => {
    vi.stubEnv('DEV', true)

    render(
      <ErrorBoundary>
        <Boom message="dev-only" />
      </ErrorBoundary>,
    )

    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(postMock).not.toHaveBeenCalled()
  })

  it('reports anonymously through real interceptors on a revoked revision, including an original 401', async () => {
    vi.stubEnv('DEV', false)
    const { axiosInstance } = await vi.importActual<typeof import('../api/axiosInstance')>('../api/axiosInstance')
    const original = axiosInstance.defaults.adapter
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.reject(new AxiosError(
      'unauthorized', undefined, config, undefined,
      { config, status: 401, statusText: '', headers: {}, data: {} },
    )))
    axiosInstance.defaults.adapter = adapter
    const refresh = vi.fn()
    registerRefreshHandler(refresh)
    beginAuthenticatedSession('old')
    const revoked = revokeAuthenticatedSession()
    postMock.mockImplementation((path: string, payload: unknown, config: AxiosRequestConfig) => axiosInstance.post(path, payload, config))
    try {
      render(<ErrorBoundary><Boom message="logged-out report" /></ErrorBoundary>)
      await vi.waitFor(() => expect(console.error).toHaveBeenCalledWith('[ErrorBoundary] failed to report client error', expect.any(AxiosError)))
      expect(adapter).toHaveBeenCalledOnce()
      const config = adapter.mock.calls[0][0]
      expect(config.url).toBe('/client-errors')
      expect(config.authSessionRevision).toBe(revoked)
      expect(config.headers.has('Authorization')).toBe(false)
      expect(refresh).not.toHaveBeenCalled()
      expect(getToken()).toBeNull()
    } finally {
      axiosInstance.defaults.adapter = original
    }
  })

  it('does not dispatch a report captured before a replacement login', async () => {
    vi.stubEnv('DEV', false)
    const { axiosInstance } = await vi.importActual<typeof import('../api/axiosInstance')>('../api/axiosInstance')
    const original = axiosInstance.defaults.adapter
    const adapter = vi.fn()
    axiosInstance.defaults.adapter = adapter
    let release!: () => void
    const wait = new Promise<void>((resolve) => { release = resolve })
    revokeAuthenticatedSession()
    postMock.mockImplementation(async (path: string, payload: unknown, config: AxiosRequestConfig) => {
      await wait
      return axiosInstance.post(path, payload, config)
    })
    try {
      render(<ErrorBoundary><Boom message="delayed report" /></ErrorBoundary>)
      await vi.waitFor(() => expect(postMock).toHaveBeenCalledOnce())
      beginAuthenticatedSession('new')
      release()
      await vi.waitFor(() => expect(console.error).toHaveBeenCalledWith('[ErrorBoundary] failed to report client error', expect.any(Error)))
      expect(adapter).not.toHaveBeenCalled()
      expect(getToken()).toBe('new')
    } finally {
      axiosInstance.defaults.adapter = original
    }
  })
})
