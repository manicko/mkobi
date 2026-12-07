import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { toast } from 'react-hot-toast'
import { logout, registerLogoutHandler } from '../../../../shared/auth/actions'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority, getToken } from '../../../../shared/auth/tokenStore'
import { deleteAccount, getProfile } from '../../api/userApi'
import { UserProfile } from '../UserProfile'

/**
 * Every case here drives userEvent through the real profile form,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1856 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

const { navigateMock, logoutMock } = vi.hoisted(() => ({ navigateMock: vi.fn(), logoutMock: vi.fn() }))

vi.mock('react-router-dom', () => ({ useNavigate: () => navigateMock }))
vi.mock('../../../auth/model/useAuth', () => ({ useAuth: () => ({ logout: logoutMock }) }))
vi.mock('../../api/userApi', () => ({ deleteAccount: vi.fn(), getProfile: vi.fn() }))
vi.mock('react-hot-toast', () => ({ toast: { success: vi.fn(), error: vi.fn() } }))

async function confirmDeletion() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={queryClient}><UserProfile /></QueryClientProvider>)
  fireEvent.click(await screen.findByRole('button', { name: 'Delete Account' }))
  fireEvent.click(screen.getByRole('button', { name: /^Delete$/ }))
}

describe('account deletion authority', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.resetAllMocks()
    beginAuthenticatedSession('old-token')
    registerLogoutHandler(() => Promise.resolve())
    logoutMock.mockImplementation(logout)
    vi.mocked(getProfile).mockResolvedValue({
      id: 'same-user', email: 'user@example.com', display_name: 'User', role: 'viewer', created_at: '', force_password_change: false,
      is_active: true,
    })
  })

  it('uses shared revoke and navigates when the originating revision still owns logout', async () => {
    vi.mocked(deleteAccount).mockResolvedValue(undefined)
    const old = getAuthenticatedSessionAuthority().revision
    await confirmDeletion()
    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith('/login'))
    expect(deleteAccount).toHaveBeenCalledWith(old)
    expect(logoutMock).toHaveBeenCalledOnce()
    expect(getToken()).toBeNull()
    expect(toast.success).toHaveBeenCalledWith('Account deleted successfully')
  })

  it.each([false, true])('ignores old mutation completion after same-actor relogin (fails=%s)', async (fails) => {
    let finish!: () => void
    vi.mocked(deleteAccount).mockImplementation(() => new Promise((resolve, reject) => {
      finish = () => { if (fails) reject(new Error('old failure')); else resolve() }
    }))
    await confirmDeletion()
    act(() => { beginAuthenticatedSession('new-token') })
    await act(() => Promise.resolve().then(finish))
    expect(getToken()).toBe('new-token')
    expect(logoutMock).not.toHaveBeenCalled()
    expect(toast.success).not.toHaveBeenCalled()
    expect(toast.error).not.toHaveBeenCalled()
    expect(navigateMock).not.toHaveBeenCalled()
  })

  it('does not navigate when a replacement login wins before logout settles', async () => {
    vi.mocked(deleteAccount).mockResolvedValue(undefined)
    let settle!: () => void
    registerLogoutHandler(() => new Promise<void>((resolve) => { settle = resolve }))
    await confirmDeletion()
    await waitFor(() => expect(getAuthenticatedSessionAuthority().revoked).toBe(true))
    act(() => { beginAuthenticatedSession('new-token') })
    await act(() => Promise.resolve().then(settle))
    expect(getToken()).toBe('new-token')
    expect(navigateMock).not.toHaveBeenCalled()
  })
})
