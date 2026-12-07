import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { toast } from 'react-hot-toast'

// The established admin-UI idiom: a hoisted module mock of the admin API client
// plus a mocked toast renderer. No MSW / axios-mock-adapter is used anywhere in
// this suite. The real key factories stay live so the invalidation assertions
// below pin the key the production module owns.
vi.mock('../api/adminApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/adminApi')>()
  return {
    ...actual,
    getRegistrationRequests: vi.fn(),
    approveRequest: vi.fn(),
    rejectRequest: vi.fn(),
    retrieveTempPassword: vi.fn(),
  }
})

vi.mock('react-hot-toast', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}))

import {
  getRegistrationRequests,
  approveRequest,
  rejectRequest,
  retrieveTempPassword,
  adminUsersQueryKey,
} from '../api/adminApi'
import { RegistrationRequests } from '../ui/RegistrationRequests'
import type { RegistrationRequestItem } from '../../../shared/types/api.types'

/**
 * Every case here drives userEvent through real approval/rejection dialogs,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 3323 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

const mockListRequests = vi.mocked(getRegistrationRequests)
const mockApproveRequest = vi.mocked(approveRequest)
const mockRejectRequest = vi.mocked(rejectRequest)
const mockRetrieveTempPassword = vi.mocked(retrieveTempPassword)
const mockToast = vi.mocked(toast)

// Both the approve and the retrieval steps travel through React Query's
// mutationFn, which appends a context argument after the variables. The first
// argument is the row id the component actually passes.
const firstArg = <T,>(fn: { mock: { calls: unknown[][] } }): T => fn.mock.calls[0]?.[0] as T

const RETRIEVAL_TOKEN = 'retrieval-token-abc'
const TEMP_PASSWORD = 'Tmp-Passw0rd!42'

const pendingRequest: RegistrationRequestItem = {
  id: 'req-1',
  email: 'pending@example.com',
  status: 'pending',
  created_at: '2026-01-02T10:00:00Z',
}

const approvedRequest: RegistrationRequestItem = {
  id: 'req-2',
  email: 'approved@example.com',
  status: 'approved',
  created_at: '2026-01-01T09:00:00Z',
}

function renderAdmin() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  const view = render(
    <QueryClientProvider client={queryClient}>
      <RegistrationRequests />
    </QueryClientProvider>,
  )
  return { ...view, queryClient }
}

describe('RegistrationRequests', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders the pending requests after the list loads', async () => {
    mockListRequests.mockResolvedValue([pendingRequest, approvedRequest])

    renderAdmin()

    expect(await screen.findByText('pending@example.com')).toBeInTheDocument()
    expect(screen.getByText('approved@example.com')).toBeInTheDocument()
    // Status cells render their chip labels.
    expect(screen.getByText('pending')).toBeInTheDocument()
    expect(screen.getByText('approved')).toBeInTheDocument()
  })

  it('only renders the Approve/Reject actions on rows whose status is pending', async () => {
    mockListRequests.mockResolvedValue([pendingRequest, approvedRequest])

    renderAdmin()
    const pendingRow = (await screen.findByText('pending@example.com')).closest('[role="row"]')
    const approvedRow = screen.getByText('approved@example.com').closest('[role="row"]')
    expect(pendingRow).not.toBeNull()
    expect(approvedRow).not.toBeNull()

    // The pending row exposes both admin actions...
    expect(within(pendingRow as HTMLElement).getByRole('menuitem', { name: 'Approve' })).toBeInTheDocument()
    expect(within(pendingRow as HTMLElement).getByRole('menuitem', { name: 'Reject' })).toBeInTheDocument()
    // ...while the already-approved row exposes neither.
    expect(within(approvedRow as HTMLElement).queryByRole('menuitem', { name: 'Approve' })).not.toBeInTheDocument()
    expect(within(approvedRow as HTMLElement).queryByRole('menuitem', { name: 'Reject' })).not.toBeInTheDocument()
  })

  it('runs the approve flow: ConfirmDialog → approveRequest → result dialog shows the token', async () => {
    const user = userEvent.setup()
    mockListRequests.mockResolvedValue([pendingRequest])
    mockApproveRequest.mockResolvedValue({
      message: 'ok',
      user_id: 'user-1',
      retrieval_token: RETRIEVAL_TOKEN,
    })
    mockRetrieveTempPassword.mockResolvedValue({ temp_password: TEMP_PASSWORD })

    renderAdmin()

    // Open the confirmation from the row action.
    await user.click(await screen.findByRole('menuitem', { name: 'Approve' }))

    const confirmDialog = await screen.findByRole('dialog')
    expect(within(confirmDialog).getByText('Approve Registration Request')).toBeInTheDocument()
    expect(within(confirmDialog).getByText(/pending@example\.com/)).toBeInTheDocument()

    // Confirming calls the API with the row's id.
    await user.click(within(confirmDialog).getByRole('button', { name: 'Approve' }))
    await waitFor(() => {
      expect(mockApproveRequest).toHaveBeenCalled()
    })
    expect(firstArg<string>(mockApproveRequest)).toBe('req-1')

    // The retrieval step is offered, and retrieving surfaces the temp password.
    const retrieveDialog = await screen.findByRole('dialog')
    expect(within(retrieveDialog).getByText('Retrieve Password')).toBeInTheDocument()
    await user.click(within(retrieveDialog).getByRole('button', { name: 'Show Password' }))

    await waitFor(() => {
      expect(mockRetrieveTempPassword).toHaveBeenCalled()
    })
    expect(firstArg<string>(mockRetrieveTempPassword)).toBe(RETRIEVAL_TOKEN)
    const resultDialog = await screen.findByRole('dialog')
    expect(within(resultDialog).getByText('Password Reset')).toBeInTheDocument()
    expect(within(resultDialog).getByDisplayValue(TEMP_PASSWORD)).toBeInTheDocument()
    expect(mockToast.success).toHaveBeenCalled()
  })

  it('shows an error toast when the approve request fails', async () => {
    const user = userEvent.setup()
    mockListRequests.mockResolvedValue([pendingRequest])
    mockApproveRequest.mockRejectedValue(new Error('boom'))

    const { queryClient } = renderAdmin()
    // An open user list from before the attempt: a failure must not refresh it.
    queryClient.setQueryData(adminUsersQueryKey, [])

    await user.click(await screen.findByRole('menuitem', { name: 'Approve' }))
    const confirmDialog = await screen.findByRole('dialog')
    await user.click(within(confirmDialog).getByRole('button', { name: 'Approve' }))

    await waitFor(() => {
      expect(mockToast.error).toHaveBeenCalledWith('Failed to approve request')
    })
    // One occurrence, one message: the approve request opted out of the
    // interceptor toast, so this local toast is the only notification.
    expect(mockToast.error).toHaveBeenCalledTimes(1)
    // No retrieval offered on failure, and neither list was invalidated.
    expect(screen.queryByText('Retrieve Password')).not.toBeInTheDocument()
    expect(queryClient.getQueryState(adminUsersQueryKey)?.isInvalidated).toBe(false)
    expect(mockListRequests).toHaveBeenCalledTimes(1)
  })

  it('refreshes the request list and an already-open user list after an approval', async () => {
    const user = userEvent.setup()
    mockListRequests.mockResolvedValue([pendingRequest])
    mockApproveRequest.mockResolvedValue({
      message: 'ok',
      user_id: 'user-1',
      retrieval_token: RETRIEVAL_TOKEN,
    })

    const { queryClient } = renderAdmin()
    // The user list is already open somewhere in Admin when the request is approved.
    queryClient.setQueryData(adminUsersQueryKey, [])

    await user.click(await screen.findByRole('menuitem', { name: 'Approve' }))
    const confirmDialog = await screen.findByRole('dialog')
    await user.click(within(confirmDialog).getByRole('button', { name: 'Approve' }))

    // An approval creates a user: the open user list is refetched...
    await waitFor(() => expect(queryClient.getQueryState(adminUsersQueryKey)?.isInvalidated).toBe(true))
    // ...and the request list loses its pending row (initial read + refetch).
    await waitFor(() => expect(mockListRequests).toHaveBeenCalledTimes(2))
    // The retrieval-token flow is unchanged: the same token opens the dialog.
    expect(await screen.findByText('Retrieve Password')).toBeInTheDocument()
    expect(mockToast.success).toHaveBeenCalledWith('Request approved successfully')
  })

  it('reports the retrieval failure inline when the temp password cannot be fetched', async () => {
    const user = userEvent.setup()
    mockListRequests.mockResolvedValue([pendingRequest])
    mockApproveRequest.mockResolvedValue({
      message: 'ok',
      user_id: 'user-1',
      retrieval_token: RETRIEVAL_TOKEN,
    })
    mockRetrieveTempPassword.mockRejectedValue(new Error('expired'))

    renderAdmin()

    await user.click(await screen.findByRole('menuitem', { name: 'Approve' }))
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Approve' }),
    )
    const retrieveDialog = await screen.findByRole('dialog')
    await user.click(within(retrieveDialog).getByRole('button', { name: 'Show Password' }))

    // One surface: the dialog stays open with its inline reason. The duplicate
    // toast is gone, so this occurrence is reported exactly once.
    expect(
      await within(screen.getByRole('dialog')).findByText('Password expired or already retrieved.'),
    ).toBeInTheDocument()
    expect(mockToast.error).not.toHaveBeenCalled()
  })

  it('rejects a pending request through the ConfirmDialog', async () => {
    const user = userEvent.setup()
    mockListRequests.mockResolvedValue([pendingRequest])
    mockRejectRequest.mockResolvedValue(undefined)

    renderAdmin()

    await user.click(await screen.findByRole('menuitem', { name: 'Reject' }))
    const confirmDialog = await screen.findByRole('dialog')
    expect(within(confirmDialog).getByText('Reject Registration Request')).toBeInTheDocument()

    await user.click(within(confirmDialog).getByRole('button', { name: 'Reject' }))
    await waitFor(() => {
      expect(mockRejectRequest).toHaveBeenCalled()
    })
    expect(firstArg<string>(mockRejectRequest)).toBe('req-1')
    expect(mockToast.success).toHaveBeenCalledWith('Request rejected successfully')
  })
})
