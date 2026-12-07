import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, screen, fireEvent, waitFor } from '@testing-library/react'
import { ChangePasswordPage } from '../ChangePasswordPage'

// Capture the navigate function so assertions can inspect it.
const navigateMock = vi.fn()

// Mock react-router-dom (per the authFlow.test.tsx pattern).
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => navigateMock,
    useSearchParams: () => [new URLSearchParams(), vi.fn()],
  }
})

// Mock the users API: the page imports changePassword from it.
vi.mock('../../api/userApi', () => ({
  changePassword: vi.fn(),
}))

// Mock toasts so the assertions do not depend on the toast renderer.
vi.mock('react-hot-toast', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
  },
}))

import { changePassword } from '../../api/userApi'
import { toast } from 'react-hot-toast'
import { beginAuthenticatedSession, getAuthenticatedSessionAuthority, getToken } from '../../../../shared/auth/tokenStore'

/**
 * Every case here drives userEvent through the real password form,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 2405 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

const mockChangePassword = vi.mocked(changePassword)

function fillAndSubmit() {
  fireEvent.change(screen.getByLabelText(/current password/i), {
    target: { value: 'TempPass123!' },
  })
  fireEvent.change(screen.getByLabelText(/^new password/i), {
    target: { value: 'NewPass123!' },
  })
  fireEvent.change(screen.getByLabelText(/confirm new password/i), {
    target: { value: 'NewPass123!' },
  })
  fireEvent.click(screen.getByRole('button', { name: /change password/i }))
}

describe('ChangePasswordPage - success path', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.clearAllMocks()
    beginAuthenticatedSession('old-token')
  })

  it('clears the client token and navigates to /login on success', async () => {
    mockChangePassword.mockResolvedValue(undefined)

    render(<ChangePasswordPage />)
    fillAndSubmit()

    await waitFor(() => {
      expect(mockChangePassword).toHaveBeenCalledTimes(1)
    })

    expect(getToken()).toBeNull()
    expect(getAuthenticatedSessionAuthority().revoked).toBe(true)
    expect(navigateMock).toHaveBeenCalledWith('/login')
    expect(navigateMock).not.toHaveBeenCalledWith('/profile')
  })

  it('raises exactly one success message, and it carries the sign-in instruction', async () => {
    mockChangePassword.mockResolvedValue(undefined)

    render(<ChangePasswordPage />)
    fillAndSubmit()

    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledTimes(1)
    })
    expect(toast.success).toHaveBeenCalledWith(
      'Password changed successfully. Please sign in again with your new password.',
    )
    // One occurrence, one message: no second success toast and nothing inline.
    expect(toast.error).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('reports a refused change once, inline, and raises no toast', async () => {
    mockChangePassword.mockRejectedValue(new Error('Password change failed'))

    render(<ChangePasswordPage />)
    fillAndSubmit()

    expect(await screen.findByRole('alert')).toHaveTextContent('Password change failed')
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    // The request opts out of the interceptor toast, so the inline failure is the
    // only surface for this occurrence.
    expect(toast.error).not.toHaveBeenCalled()
    expect(toast.success).not.toHaveBeenCalled()
  })

  it('does not clear the token when the change fails', async () => {
    mockChangePassword.mockRejectedValue(new Error('Password change failed'))

    render(<ChangePasswordPage />)
    fillAndSubmit()

    await waitFor(() => {
      expect(mockChangePassword).toHaveBeenCalledTimes(1)
    })

    expect(getToken()).toBe('old-token')
    expect(navigateMock).not.toHaveBeenCalledWith('/login')
  })

  it.each([false, true])('ignores a stale outcome after same-actor relogin (fails=%s)', async (fails) => {
    const original = getAuthenticatedSessionAuthority().revision
    let finish!: () => void
    mockChangePassword.mockImplementationOnce(() => new Promise((resolve, reject) => {
      finish = () => { if (fails) reject(new Error('old failure')); else resolve() }
    }))
    render(<ChangePasswordPage />)
    fillAndSubmit()
    await waitFor(() => expect(mockChangePassword).toHaveBeenCalledWith(expect.any(Object), original))
    let next!: number
    act(() => { next = beginAuthenticatedSession('new-token') })
    await act(() => Promise.resolve().then(finish))
    expect(getAuthenticatedSessionAuthority()).toEqual({ revision: next, revoked: false })
    expect(getToken()).toBe('new-token')
    expect(toast.success).not.toHaveBeenCalled()
    expect(toast.error).not.toHaveBeenCalled()
    // A superseded outcome produces no success notification and no inline failure.
    expect(screen.queryByRole('alert')).toBeNull()
    expect(navigateMock).not.toHaveBeenCalled()
  })
})
