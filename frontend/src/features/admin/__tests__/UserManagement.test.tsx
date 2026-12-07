import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { toast } from 'react-hot-toast'
import type { ReactNode } from 'react'
import type { AdminUser } from '../../../shared/types/api.types'

// The established admin-UI idiom: hoisted module mocks of the API client and the
// toast renderer. No MSW / axios-mock-adapter is used anywhere in this suite.
// The real key factories stay live so the list and its invalidations are pinned
// to the one key the production module owns.
vi.mock('../api/adminApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/adminApi')>()
  return {
    ...actual,
    getUsers: vi.fn(),
    changeUserRole: vi.fn(),
    deleteUser: vi.fn(),
    resetUserPassword: vi.fn(),
    retrieveTempPassword: vi.fn(),
  }
})

vi.mock('react-hot-toast', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}))

// DataGrid virtualization does not lay out in jsdom, and a singleSelect cell
// edit needs the portalled editor. Per the task brief, the minimal accommodation
// is to replace the grid with a simple table that still renders each column's
// `renderCell` output (so the row actions are exercised) and exposes
// `processRowUpdate` / `onProcessRowUpdateError` so the inline role-edit contract
// can be driven directly. The component under test is NOT mocked.
function renderCellText(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
}

const gridProps: {
  processRowUpdate?: (newRow: AdminUser, oldRow: AdminUser) => Promise<AdminUser>
  onProcessRowUpdateError?: (error: unknown) => void
} = {}

vi.mock('@mui/x-data-grid', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@mui/x-data-grid')>()
  return {
    ...actual,
    // The real GridActionsCellItem resolves its base icon button through the
    // DataGrid root context, which the stand-in grid below does not provide.
    // This stand-in keeps the observable contract: role="menuitem" and the
    // aria-label the real item renders from its `label` prop.
    GridActionsCellItem: (props: { label: string; icon: ReactNode; onClick?: () => void; disabled?: boolean }) => (
      <button
        type="button"
        role="menuitem"
        aria-label={props.label}
        disabled={props.disabled}
        onClick={props.onClick}
      >
        {props.icon}
      </button>
    ),
    DataGrid: (props: {
      rows: AdminUser[]
      columns: Array<{ field: string; renderCell?: (params: { row: AdminUser; value: unknown; field: string }) => ReactNode }>
      processRowUpdate?: (newRow: AdminUser, oldRow: AdminUser) => Promise<AdminUser>
      onProcessRowUpdateError?: (error: unknown) => void
    }) => {
      gridProps.processRowUpdate = props.processRowUpdate
      gridProps.onProcessRowUpdateError = props.onProcessRowUpdateError
      return (
        <table>
          <tbody>
            {props.rows.map((row) => (
              <tr key={String(row.id)} role="row" data-id={String(row.id)}>
                {props.columns.map((column) => (
                  <td key={column.field} data-field={column.field}>
                    {column.renderCell
                      ? column.renderCell({ row, value: (row as unknown as Record<string, unknown>)[column.field], field: column.field })
                      : renderCellText((row as unknown as Record<string, unknown>)[column.field])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )
    },
  }
})

import {
  getUsers,
  changeUserRole,
  deleteUser,
  resetUserPassword,
  retrieveTempPassword,
  adminUsersQueryKey,
} from '../api/adminApi'
import { UserManagement } from '../ui/UserManagement'

/**
 * Every case here drives userEvent through the real admin grid,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1670 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

const mockGetUsers = vi.mocked(getUsers)
const mockChangeUserRole = vi.mocked(changeUserRole)
const mockDeleteUser = vi.mocked(deleteUser)
const mockResetUserPassword = vi.mocked(resetUserPassword)
const mockRetrieveTempPassword = vi.mocked(retrieveTempPassword)
const mockToast = vi.mocked(toast)

const TOKEN = 'retrieval-token-xyz'
const TEMP_PASSWORD = 'Reset-P@ssw0rd'

const adminUser: AdminUser = {
  id: 'user-1',
  email: 'admin@example.com',
  role: 'admin',
  created_at: '2026-01-01T09:00:00Z',
  force_password_change: false,
}

const editorUser: AdminUser = {
  id: 'user-2',
  email: 'editor@example.com',
  role: 'editor',
  created_at: '2026-01-02T09:00:00Z',
  force_password_change: false,
}

function renderUsers() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  const view = render(
    <QueryClientProvider client={queryClient}>
      <UserManagement />
    </QueryClientProvider>,
  )
  return { ...view, queryClient }
}

function rowFor(email: string): HTMLElement {
  return (screen.getByText(email)).closest('[role="row"]') as HTMLElement
}

describe('UserManagement', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.clearAllMocks()
    delete gridProps.processRowUpdate
    delete gridProps.onProcessRowUpdateError
  })

  it('renders the users with their roles after the list loads', async () => {
    mockGetUsers.mockResolvedValue([adminUser, editorUser])

    renderUsers()

    expect(await screen.findByText('admin@example.com')).toBeInTheDocument()
    expect(screen.getByText('editor@example.com')).toBeInTheDocument()
  })

  it('calls changeUserRole with the row id and the new role, and toasts on success', async () => {
    mockGetUsers.mockResolvedValue([editorUser])
    mockChangeUserRole.mockResolvedValue({ ...editorUser, role: 'admin' })

    renderUsers()
    await screen.findByText('editor@example.com')

    const updated: AdminUser = { ...editorUser, role: 'admin' }
    await gridProps.processRowUpdate!(updated, editorUser)

    await waitFor(() => {
      expect(mockChangeUserRole).toHaveBeenCalled()
    })
    // React Query appends its mutation context after the variables; the
    // variable is the { userId, role } pair the component builds.
    expect(mockChangeUserRole.mock.calls[0]?.[0]).toBe('user-2')
    expect(mockChangeUserRole.mock.calls[0]?.[1]).toBe('admin')
    expect(mockToast.success).toHaveBeenCalledWith('Role updated successfully')
  })

  it('registers the list and its role invalidation on the exported admin users key', async () => {
    mockGetUsers.mockResolvedValue([editorUser])
    mockChangeUserRole.mockResolvedValue({ ...editorUser, role: 'admin' })

    const { queryClient } = renderUsers()
    await screen.findByText('editor@example.com')
    // The list is registered under the key the admin API exports.
    expect(queryClient.getQueryCache().find({ queryKey: adminUsersQueryKey })).toBeDefined()

    await gridProps.processRowUpdate!({ ...editorUser, role: 'admin' }, editorUser)

    // The success invalidated that exact family, so the open list refetched.
    await waitFor(() => expect(mockGetUsers).toHaveBeenCalledTimes(2))
  })

  it('does not call changeUserRole when the role is unchanged', async () => {
    mockGetUsers.mockResolvedValue([editorUser])

    renderUsers()
    await screen.findByText('editor@example.com')

    const result = await gridProps.processRowUpdate!({ ...editorUser }, editorUser)

    expect(result).toEqual(editorUser)
    expect(mockChangeUserRole).not.toHaveBeenCalled()
  })

  it('raises one row-update error toast and rethrows when the role change fails', async () => {
    mockGetUsers.mockResolvedValue([editorUser])
    mockChangeUserRole.mockRejectedValue(new Error('boom'))

    renderUsers()
    await screen.findByText('editor@example.com')

    await expect(
      gridProps.processRowUpdate!({ ...editorUser, role: 'admin' }, editorUser),
    ).rejects.toThrow('Update failed')

    // The grid reports the failure through onProcessRowUpdateError, which is what
    // the component wires to the error toast.
    gridProps.onProcessRowUpdateError!(new Error('Update failed'))
    expect(mockToast.error).toHaveBeenCalledWith('Failed to update role: Update failed')

    // The mutation's own onError must not add a second message for the same
    // failure: the grid channel above is the one local owner.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    expect(mockToast.error).toHaveBeenCalledTimes(1)
  })

  it('deletes a user through the ConfirmDialog', async () => {
    const user = userEvent.setup()
    mockGetUsers.mockResolvedValue([editorUser])
    mockDeleteUser.mockResolvedValue(undefined)

    renderUsers()
    await screen.findByText('editor@example.com')
    await user.click(within(rowFor('editor@example.com')).getByRole('menuitem', { name: 'Delete' }))

    const confirmDialog = await screen.findByRole('dialog')
    expect(within(confirmDialog).getByText('Delete User')).toBeInTheDocument()
    await user.click(within(confirmDialog).getByRole('button', { name: 'Delete' }))

    await waitFor(() => {
      expect(mockDeleteUser).toHaveBeenCalled()
    })
    expect(mockDeleteUser.mock.calls[0]?.[0]).toBe('user-2')
    expect(mockToast.success).toHaveBeenCalledWith('User deleted successfully')
  })

  it('runs the reset-password orchestration: reset → retrieve → result dialog', async () => {
    const user = userEvent.setup()
    mockGetUsers.mockResolvedValue([editorUser])
    mockResetUserPassword.mockResolvedValue({
      message: 'ok',
      user_id: 'user-2',
      retrieval_token: TOKEN,
    })
    mockRetrieveTempPassword.mockResolvedValue({ temp_password: TEMP_PASSWORD })

    renderUsers()
    await screen.findByText('editor@example.com')
    await user.click(
      within(rowFor('editor@example.com')).getByRole('menuitem', { name: 'Reset Password' }),
    )

    // Confirming issues the reset for the row's id.
    const confirmDialog = await screen.findByRole('dialog')
    expect(within(confirmDialog).getByText('Reset Password')).toBeInTheDocument()
    await user.click(within(confirmDialog).getByRole('button', { name: 'Confirm' }))
    await waitFor(() => {
      expect(mockResetUserPassword).toHaveBeenCalled()
    })
    expect(mockResetUserPassword.mock.calls[0]?.[0]).toBe('user-2')

    // The retrieval step uses the returned token and surfaces the temp password.
    const retrieveDialog = await screen.findByRole('dialog')
    expect(within(retrieveDialog).getByText('Retrieve Password')).toBeInTheDocument()
    await user.click(within(retrieveDialog).getByRole('button', { name: 'Show Password' }))
    await waitFor(() => {
      expect(mockRetrieveTempPassword).toHaveBeenCalled()
    })
    expect(mockRetrieveTempPassword.mock.calls[0]?.[0]).toBe(TOKEN)

    const resultDialog = await screen.findByRole('dialog')
    expect(within(resultDialog).getByText('Password Reset')).toBeInTheDocument()
    expect(within(resultDialog).getByDisplayValue(TEMP_PASSWORD)).toBeInTheDocument()
  })

  it('reports the retrieval failure once, inline, when the temp password cannot be fetched', async () => {
    const user = userEvent.setup()
    mockGetUsers.mockResolvedValue([editorUser])
    mockResetUserPassword.mockResolvedValue({
      message: 'ok',
      user_id: 'user-2',
      retrieval_token: TOKEN,
    })
    mockRetrieveTempPassword.mockRejectedValue(new Error('expired'))

    renderUsers()
    await screen.findByText('editor@example.com')
    await user.click(
      within(rowFor('editor@example.com')).getByRole('menuitem', { name: 'Reset Password' }),
    )
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Confirm' }),
    )
    const retrieveDialog = await screen.findByRole('dialog')
    await user.click(within(retrieveDialog).getByRole('button', { name: 'Show Password' }))

    // The dialog stays open with its inline reason, and that is the only message:
    // the request opted out of the interceptor toast and the duplicate local toast
    // is gone.
    expect(
      await within(screen.getByRole('dialog')).findByText('Password expired or already retrieved.'),
    ).toBeInTheDocument()
    expect(mockToast.error).not.toHaveBeenCalled()
  })
})
