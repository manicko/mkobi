import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { useAuthIdentity } from '../../auth/identity'
import { registerLogoutHandler } from '../../auth/actions'
import { UserRole } from '../../types/enums'
import { Header } from './Header'

vi.mock('../../auth/identity', () => ({ useAuthIdentity: vi.fn() }))

function CurrentLocation() {
  const location = useLocation()
  return <output aria-label="Current location">{location.pathname}</output>
}

function renderHeader(role: UserRole | null = UserRole.ADMIN) {
  vi.mocked(useAuthIdentity).mockReturnValue({
    user: role === null ? null : {
      id: 'header-user',
      email: 'dashboard-user@example.com',
      role,
      display_name: 'Dashboard user',
      created_at: '',
      force_password_change: false,
    },
    isLoading: false,
  })
  return render(
    <MemoryRouter initialEntries={['/dashboard/example']}>
      <Header />
      <CurrentLocation />
    </MemoryRouter>,
  )
}

describe('Header', () => {
  const logoutHandler = vi.fn<() => Promise<void>>()

  beforeEach(() => {
    vi.clearAllMocks()
    logoutHandler.mockResolvedValue(undefined)
    registerLogoutHandler(logoutHandler)
  })

  it('navigates to the existing dashboard and admin destinations', async () => {
    const user = userEvent.setup()
    renderHeader()

    await user.click(screen.getByRole('button', { name: 'Dashboards' }))
    expect(screen.getByLabelText('Current location')).toHaveTextContent('/dashboards')
    await user.click(screen.getByRole('button', { name: 'Admin' }))
    expect(screen.getByLabelText('Current location')).toHaveTextContent('/admin')
  })

  it.each([UserRole.EDITOR, UserRole.VIEWER])('keeps dashboard navigation but hides Admin for %s', (role) => {
    renderHeader(role)

    expect(screen.getByRole('button', { name: 'Dashboards' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Admin' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Account menu' })).toBeInTheDocument()
  })

  it('hides authenticated actions when signed out', () => {
    renderHeader(null)

    expect(screen.getByText('MKOBI Dashboard')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('opens the named account menu with the keyboard and restores focus after Escape', async () => {
    const user = userEvent.setup()
    renderHeader()
    const account = screen.getByRole('button', { name: 'Account menu' })

    await user.tab()
    await user.tab()
    await user.tab()
    expect(account).toHaveFocus()
    expect(account).toHaveAttribute('aria-expanded', 'false')
    await user.keyboard('{Enter}')
    expect(account).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('menuitem', { name: 'Profile' })).toHaveFocus()
    await user.keyboard('{Escape}')

    await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument())
    expect(account).toHaveFocus()
    expect(account).toHaveAttribute('aria-expanded', 'false')
  })

  it('uses the existing profile destination', async () => {
    const user = userEvent.setup()
    renderHeader()

    await user.click(screen.getByRole('button', { name: 'Account menu' }))
    await user.click(screen.getByRole('menuitem', { name: 'Profile' }))

    expect(screen.getByLabelText('Current location')).toHaveTextContent('/profile')
  })

  it('invokes the shared logout callable and navigates to login', async () => {
    const user = userEvent.setup()
    renderHeader()

    await user.click(screen.getByRole('button', { name: 'Account menu' }))
    await user.click(screen.getByRole('menuitem', { name: 'Logout' }))

    expect(logoutHandler).toHaveBeenCalledOnce()
    expect(screen.getByLabelText('Current location')).toHaveTextContent('/login')
  })
})
