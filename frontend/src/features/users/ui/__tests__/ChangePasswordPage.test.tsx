import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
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

// Mock the auth API: the success path must call logoutClient.
vi.mock('../../../auth/api/authApi', () => ({
  logoutClient: vi.fn(),
}))

// Mock toasts so the assertions do not depend on the toast renderer.
vi.mock('react-hot-toast', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
  },
}))

import { changePassword } from '../../api/userApi'
import { logoutClient } from '../../../auth/api/authApi'

const mockChangePassword = vi.mocked(changePassword)
const mockLogoutClient = vi.mocked(logoutClient)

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

describe('ChangePasswordPage - success path', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('clears the client token and navigates to /login on success', async () => {
    mockChangePassword.mockResolvedValue(undefined)

    render(<ChangePasswordPage />)
    fillAndSubmit()

    await waitFor(() => {
      expect(mockChangePassword).toHaveBeenCalledTimes(1)
    })

    // The success path must clear the now-revoked token exactly once...
    expect(mockLogoutClient).toHaveBeenCalledTimes(1)
    // ...and send the user to the login screen, not /profile.
    expect(navigateMock).toHaveBeenCalledWith('/login')
    expect(navigateMock).not.toHaveBeenCalledWith('/profile')
  })

  it('does not clear the token when the change fails', async () => {
    mockChangePassword.mockRejectedValue(new Error('Password change failed'))

    render(<ChangePasswordPage />)
    fillAndSubmit()

    await waitFor(() => {
      expect(mockChangePassword).toHaveBeenCalledTimes(1)
    })

    expect(mockLogoutClient).not.toHaveBeenCalled()
    expect(navigateMock).not.toHaveBeenCalledWith('/login')
  })
})
