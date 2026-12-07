import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import type { AuthIdentity } from '../auth/identity'
import { ProtectedRoute } from './ProtectedRoute'

// Mock react-router-dom's Navigate component
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    Navigate: ({ to }: { to: string }) => <div data-testid="navigate" data-to={to} />,
  }
})

// Identity and token are read through the shared accessors; the component no
// longer imports the auth feature.
vi.mock('../auth/identity', () => ({
  useAuthIdentity: vi.fn(),
}))

vi.mock('../auth/tokenStore', () => ({
  useAuthToken: vi.fn(),
}))

// Mock MUI components
vi.mock('@mui/material', () => ({
  Alert: ({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) => (
    <div role="alert">{children}{action}</div>
  ),
  Box: ({ children }: { children: React.ReactNode }) => <div data-testid="box">{children}</div>,
  Button: ({ children, onClick }: { children: React.ReactNode; onClick?: () => void }) => (
    <button onClick={onClick}>{children}</button>
  ),
  CircularProgress: () => <div data-testid="circular-progress">Loading...</div>,
}))

import { useAuthIdentity } from '../auth/identity'
import { useAuthToken } from '../auth/tokenStore'

/** The full shared identity shape; every case starts from a settled read. */
function identity(overrides: Partial<AuthIdentity> = {}): AuthIdentity {
  return { user: null, isLoading: false, bootFailure: false, retry: vi.fn(), ...overrides }
}

describe('ProtectedRoute', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders children when authenticated', () => {
    vi.mocked(useAuthIdentity).mockReturnValue(identity())
    vi.mocked(useAuthToken).mockReturnValue('valid-token')

    render(
      <MemoryRouter>
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>
      </MemoryRouter>
    )

    expect(screen.getByText('Protected Content')).toBeInTheDocument()
  })

  it('shows loading spinner when isLoading is true', () => {
    vi.mocked(useAuthIdentity).mockReturnValue(identity({ isLoading: true }))
    vi.mocked(useAuthToken).mockReturnValue(null)

    render(
      <MemoryRouter>
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>
      </MemoryRouter>
    )

    expect(screen.getByTestId('circular-progress')).toBeInTheDocument()
    expect(screen.queryByText('Protected Content')).not.toBeInTheDocument()
  })

  it('redirects to login when not authenticated and not loading', () => {
    vi.mocked(useAuthIdentity).mockReturnValue(identity())
    vi.mocked(useAuthToken).mockReturnValue(null)

    render(
      <MemoryRouter initialEntries={['/protected']}>
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>
      </MemoryRouter>
    )

    // Navigate component should be rendered (redirect to login)
    expect(screen.getByTestId('navigate')).toBeInTheDocument()
    expect(screen.queryByText('Protected Content')).not.toBeInTheDocument()
  })

  it('preserves location state when redirecting', () => {
    vi.mocked(useAuthIdentity).mockReturnValue(identity())
    vi.mocked(useAuthToken).mockReturnValue(null)

    render(
      <MemoryRouter initialEntries={['/protected']}>
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>
      </MemoryRouter>
    )

    const navigateElement = screen.getByTestId('navigate')
    expect(navigateElement).toHaveAttribute('data-to', '/login')
  })

  it('offers a retry instead of redirecting when boot failed without a token', () => {
    vi.mocked(useAuthIdentity).mockReturnValue(identity({ bootFailure: true }))
    vi.mocked(useAuthToken).mockReturnValue(null)

    render(
      <MemoryRouter initialEntries={['/protected']}>
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>
      </MemoryRouter>
    )

    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(screen.queryByTestId('navigate')).not.toBeInTheDocument()
    expect(screen.queryByText('Protected Content')).not.toBeInTheDocument()
  })

  it('offers a retry during a reload whose refresh cookie is still being checked', () => {
    const retry = vi.fn()
    vi.mocked(useAuthIdentity).mockReturnValue(identity({ bootFailure: true, retry }))

    render(
      <MemoryRouter initialEntries={['/protected']}>
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>
      </MemoryRouter>
    )

    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(screen.queryByTestId('navigate')).not.toBeInTheDocument()
  })

  it('retries the identity read from the recovery surface', async () => {
    const retry = vi.fn()
    const user = userEvent.setup()
    vi.mocked(useAuthIdentity).mockReturnValue(identity({ bootFailure: true, retry }))
    vi.mocked(useAuthToken).mockReturnValue(null)

    render(
      <MemoryRouter>
        <ProtectedRoute>
          <div>Protected Content</div>
        </ProtectedRoute>
      </MemoryRouter>
    )

    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(retry).toHaveBeenCalledOnce()
  })
})
