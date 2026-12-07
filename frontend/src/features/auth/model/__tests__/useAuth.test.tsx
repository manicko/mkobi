import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { renderHook, waitFor, act } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import React from 'react'
import { MemoryRouter } from 'react-router-dom'

// Mock react-router-dom's navigate
const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

// Mock the auth API
vi.mock('../../api/authApi', () => ({
  login: vi.fn(),
  registerRequest: vi.fn(),
  getProfile: vi.fn(),
  logout: vi.fn(),
  refreshToken: vi.fn(),
  logoutClient: vi.fn(),
}))

import { useAuth } from '../useAuth'
import { login, registerRequest, getProfile, logout, refreshToken, logoutClient } from '../../api/authApi'
import {
  AuthSessionSupersededError, beginAuthenticatedSession, getAuthenticatedSessionAuthority, getToken, setToken,
} from '../../../../shared/auth/tokenStore'
import { authIdentityQueryKey } from '../../../../shared/auth/identity'
import { logout as sharedLogout, revokeLocalAuthenticatedSession } from '../../../../shared/auth/actions'

const createClient = () => new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })

const createWrapper = (queryClient = createClient()) => {
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{children}</MemoryRouter>
    </QueryClientProvider>
  )
}

const profile = {
  id: '1',
  email: 'user@test.com',
  role: 'viewer' as const,
  display_name: 'Test User',
  created_at: '',
  force_password_change: false,
  is_active: true,
}

function acceptLogin(user = profile, token = 'new-token') {
  vi.mocked(login).mockImplementation((_email, _password, _revision, accepted) => {
    const response = { access_token: token, token_type: 'bearer', user }
    accepted?.(response)
    return Promise.resolve(response)
  })
}

describe('useAuth', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    beginAuthenticatedSession()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  describe('initialization', () => {
    it('goes from loading to settled and exposes the fetched identity', async () => {
      setToken('valid-token')
      vi.mocked(getProfile).mockResolvedValue(profile)

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })

      await waitFor(() => expect(result.current.isLoading).toBe(false))
      expect(result.current.user).toEqual(profile)
      expect(result.current.accessToken).toBe('valid-token')
    })

    it('refreshes silently when no token exists', async () => {
      vi.mocked(refreshToken).mockResolvedValue({ access_token: 'new-token', token_type: 'bearer' })
      vi.mocked(getProfile).mockResolvedValue(profile)

      renderHook(() => useAuth(), { wrapper: createWrapper() })

      await waitFor(() => expect(refreshToken).toHaveBeenCalled())
      await waitFor(() => expect(getToken()).toBe('new-token'))
    })

    it('clears the token and reports no user when the silent refresh fails', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('No refresh cookie'))

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })

      await waitFor(() => expect(result.current.isLoading).toBe(false))
      expect(result.current.user).toBeNull()
      expect(getToken()).toBeNull()
    })
  })

  describe('login', () => {
    it('stores the token and the returned identity', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('no cookie'))
      acceptLogin()

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
      await waitFor(() => expect(result.current.isLoading).toBe(false))

      await act(async () => {
        await result.current.login('user@test.com', 'password123')
      })

      expect(login).toHaveBeenCalledWith('user@test.com', 'password123', expect.any(Number), expect.any(Function))
      expect(getToken()).toBe('new-token')
      await waitFor(() => expect(result.current.user).toEqual(profile))
    })

    it('clears auth state when login fails', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('no cookie'))
      vi.mocked(login).mockRejectedValue(new Error('Invalid credentials'))

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
      await waitFor(() => expect(result.current.isLoading).toBe(false))
      setToken('candidate-token')

      await act(async () => {
        await expect(result.current.login('user@test.com', 'wrong')).rejects.toThrow('Invalid credentials')
      })

      expect(getToken()).toBeNull()
      expect(result.current.user).toBeNull()
    })
  })

  describe('logout', () => {
    it('calls the logout API, clears the client token and the identity', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('no cookie'))
      vi.mocked(logout).mockResolvedValue({ message: 'Logged out successfully' })

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
      await waitFor(() => expect(result.current.isLoading).toBe(false))

      await act(async () => {
        await result.current.logout()
      })

      expect(logout).toHaveBeenCalled()
      expect(logoutClient).toHaveBeenCalled()
      expect(result.current.user).toBeNull()
    })

    it('still clears the identity when the logout API fails', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('no cookie'))
      vi.mocked(logout).mockRejectedValue(new Error('Not logged in'))

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
      await waitFor(() => expect(result.current.isLoading).toBe(false))

      await act(async () => {
        await result.current.logout()
      })

      expect(result.current.user).toBeNull()
    })
  })

  describe('registerRequest', () => {
    it('calls the registerRequest API with the email', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('no cookie'))
      vi.mocked(registerRequest).mockResolvedValue({
        message: 'Registration request submitted',
        id: 'req-123',
      })

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
      await waitFor(() => expect(result.current.isLoading).toBe(false))

      await act(async () => {
        await result.current.registerRequest('newuser@test.com')
      })

      expect(registerRequest).toHaveBeenCalledWith('newuser@test.com')
    })
  })

  describe('getProfile', () => {
    it('refreshes and caches the profile', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('no cookie'))
      vi.mocked(getProfile).mockResolvedValue(profile)

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
      await waitFor(() => expect(result.current.isLoading).toBe(false))

      await act(async () => {
        await result.current.getProfile()
      })

      await waitFor(() => expect(result.current.user).toEqual(profile))
    })

    it('clears auth state and rethrows when the profile fetch fails', async () => {
      vi.mocked(refreshToken).mockRejectedValue(new Error('no cookie'))
      vi.mocked(getProfile).mockRejectedValue(new Error('Unauthorized'))

      const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
      await waitFor(() => expect(result.current.isLoading).toBe(false))
      setToken('candidate-token')

      await act(async () => {
        await expect(result.current.getProfile()).rejects.toThrow('Unauthorized')
      })

      expect(getToken()).toBeNull()
    })
  })

  it('stages the new credential before a reentrant identity-cache subscriber runs', async () => {
    setToken('prior-credential')
    vi.mocked(getProfile).mockResolvedValue(profile)
    acceptLogin({ ...profile, display_name: 'New profile' }, 'new-credential')
    const client = createClient()
    const { result } = renderHook(() => useAuth(), { wrapper: createWrapper(client) })
    await waitFor(() => expect(result.current.user).toEqual(profile))
    const old = getAuthenticatedSessionAuthority().revision
    const seen: { revision: number; token: string | null }[] = []
    const nextKey = authIdentityQueryKey(old + 1)
    const unsubscribe = client.getQueryCache().subscribe(({ query }) => {
      const key = query.queryKey as readonly unknown[]
      if (nextKey.every((part, index) => key[index] === part)) {
        seen.push({ revision: getAuthenticatedSessionAuthority().revision, token: getToken() })
      }
    })
    await act(async () => { await result.current.login('same@example.com', 'password') })
    unsubscribe()
    expect(seen.length).toBeGreaterThan(0)
    expect(seen.every((event) => event.revision === old + 1 && event.token === 'new-credential')).toBe(true)
    expect(refreshToken).not.toHaveBeenCalled()
  })

  it.each(['shared logout', 'local revoke'])('removes only the captured identity and cancels its loader on %s', async (action) => {
    setToken('old-token')
    let settleOld!: (value: typeof profile) => void
    vi.mocked(getProfile).mockImplementation(() => new Promise((resolve) => { settleOld = resolve }))
    let settleLogout!: (value: { message: string }) => void
    vi.mocked(logout).mockImplementation(() => new Promise((resolve) => { settleLogout = resolve }))
    const client = createClient()
    const { result } = renderHook(() => useAuth(), { wrapper: createWrapper(client) })
    await waitFor(() => expect(getProfile).toHaveBeenCalledOnce())
    const old = getAuthenticatedSessionAuthority().revision
    const signal = vi.mocked(getProfile).mock.calls[0][1]
    let pending: Promise<number> | undefined
    act(() => {
      if (action === 'shared logout') pending = sharedLogout()
      else revokeLocalAuthenticatedSession()
      expect(client.getQueryState(authIdentityQueryKey(old))).toBeUndefined()
      expect(signal?.aborted).toBe(true)
    })
    const nextProfile = { ...profile, display_name: 'New same-actor identity' }
    acceptLogin(nextProfile, 'new-token')
    await act(async () => { await result.current.login('same@example.com', 'password') })
    await act(async () => {
      settleOld(profile)
      if (pending) {
        settleLogout({ message: 'Signed out' })
        await pending
      }
    })
    await waitFor(() => expect(result.current.user).toEqual(nextProfile))
    expect(client.getQueryData(authIdentityQueryKey(old + 2))).toEqual(nextProfile)
    expect(getToken()).toBe('new-token')
    expect(refreshToken).not.toHaveBeenCalled()
  })

  it.each([false, true])('fences an old manual profile completion after relogin (fails=%s)', async (fails) => {
    setToken('old-token')
    vi.mocked(getProfile).mockResolvedValueOnce(profile)
    let settle!: () => void
    vi.mocked(getProfile).mockImplementationOnce(() => new Promise((resolve, reject) => {
      settle = () => { if (fails) reject(new Error('old failure')); else resolve(profile) }
    }))
    const { result } = renderHook(() => useAuth(), { wrapper: createWrapper() })
    await waitFor(() => expect(result.current.user).toEqual(profile))
    const old = result.current.getProfile()
    const refused = fails ? expect(old).rejects.toThrow('old failure') : expect(old).rejects.toBeInstanceOf(AuthSessionSupersededError)
    const nextProfile = { ...profile, display_name: 'Fresh' }
    acceptLogin(nextProfile, 'new-token')
    await act(async () => { await result.current.login('same@example.com', 'password') })
    settle()
    await refused
    expect(getToken()).toBe('new-token')
    await waitFor(() => expect(result.current.user).toEqual(nextProfile))
  })
})
