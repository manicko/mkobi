import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

// Established idiom: hoisted module mock of the admin API client; no MSW.
vi.mock('../api/adminApi', () => ({
  getLogs: vi.fn(),
}))

// The grid does not lay out in jsdom; replace only the DataGrid so the filter
// controls, Apply/Clear and the error and stale Alerts (all outside the grid)
// are exercised for real. The stand-in still publishes the row count so
// retention is observable.
vi.mock('@mui/x-data-grid', () => ({
  DataGrid: (props: { rows?: unknown[] }) => (
    <div data-testid="logs-grid" data-rows={props.rows?.length ?? 0} />
  ),
}))

import { getLogs } from '../api/adminApi'
import { beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import { LogViewer } from '../ui/LogViewer'
import { LOGS_LOAD_FAILED_MESSAGE } from '../ui/LogViewer'
import type { ProcessingLog } from '../../../shared/types/api.types'

/**
 * Every case here drives userEvent through real log-filter controls,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 3268 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

const mockGetLogs = vi.mocked(getLogs)

const completedLog: ProcessingLog = {
  id: 'abcdef12-3456-7890-abcd-ef1234567890',
  dashboard_id: 'dash-1',
  dashboard_name: 'Sales',
  status: 'completed',
  message: 'done',
  started_at: '2026-01-02T10:00:00Z',
  finished_at: '2026-01-02T10:05:00Z',
}

function createClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

function renderViewer(queryClient: QueryClient = createClient()) {
  return render(
    <QueryClientProvider client={queryClient}>
      <LogViewer />
    </QueryClientProvider>,
  )
}

function refetchLogs(queryClient: QueryClient) {
  // Fire-and-forget: React Query schedules observer notifications on a timer, so
  // each assertion waits for the rendered outcome instead of the fetch promise.
  void queryClient.refetchQueries({ queryKey: ['admin', 'logs'] })
}

// The MUI Select renders an unnamed combobox (its InputLabel is not wired via
// `id`), so the filter is addressed positionally: the Dashboard select is first
// in the toolbar, the Status Filter select is second.
function statusFilterCombobox(): HTMLElement {
  const comboboxes = screen.getAllByRole('combobox')
  return comboboxes[1]
}

async function selectStatus(user: ReturnType<typeof userEvent.setup>, label: string) {
  await user.click(statusFilterCombobox())
  await user.click(await screen.findByRole('option', { name: label }))
}

const lastFilters = () => mockGetLogs.mock.calls.at(-1)?.[0]

describe('LogViewer', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('loads logs initially with no filters', async () => {
    mockGetLogs.mockResolvedValue([completedLog])

    renderViewer()

    await waitFor(() => {
      expect(mockGetLogs).toHaveBeenCalled()
    })
    expect(mockGetLogs.mock.calls[0]?.[0]).toEqual({})
  })

  it('applies the selected status filter when Apply is clicked', async () => {
    const user = userEvent.setup()
    mockGetLogs.mockResolvedValue([completedLog])

    renderViewer()
    await waitFor(() => {
      expect(mockGetLogs).toHaveBeenCalledTimes(1)
    })

    await selectStatus(user, 'failed')
    await user.click(screen.getByRole('button', { name: 'Apply' }))

    await waitFor(() => {
      expect(lastFilters()).toEqual({ status_filter: 'failed' })
    })
  })

  it('clears the filters and re-queries with none when Clear is clicked', async () => {
    const user = userEvent.setup()
    mockGetLogs.mockResolvedValue([completedLog])

    renderViewer()
    await waitFor(() => {
      expect(mockGetLogs).toHaveBeenCalledTimes(1)
    })

    await selectStatus(user, 'failed')
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => {
      expect(lastFilters()).toEqual({ status_filter: 'failed' })
    })

    await user.click(screen.getByRole('button', { name: 'Clear' }))

    await waitFor(() => {
      expect(lastFilters()).toEqual({})
    })
  })

  it('renders the served problem detail when the read fails', async () => {
    mockGetLogs.mockRejectedValue(
      Object.assign(new Error('Request failed with status code 500'), {
        isAxiosError: true,
        response: {
          status: 500,
          statusText: 'Internal Server Error',
          headers: {},
          config: {},
          data: {
            type: 'https://api.mkobi.com/errors/internal_error',
            title: 'Internal server error',
            status: 500,
            detail: 'Log store unavailable',
            code: 'INTERNAL_ERROR',
          },
        },
      }),
    )

    renderViewer()

    expect(await screen.findByText('Log store unavailable')).toBeInTheDocument()
    expect(screen.queryByText(/Request failed with status code/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('never prints the transport string when the failure has no problem body', async () => {
    mockGetLogs.mockRejectedValue(new Error('backend offline'))

    renderViewer()

    expect(await screen.findByText(LOGS_LOAD_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(/backend offline/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('does not offer Retry for an authoritative 401 without a recognised code', async () => {
    // A 401 whose body carries no recognised problem code is still a credential
    // verdict, so the failure is shown and retrying is not offered.
    mockGetLogs.mockRejectedValue(
      Object.assign(new Error('Request failed with status code 401'), {
        isAxiosError: true,
        response: {
          status: 401,
          statusText: 'Unauthorized',
          headers: {},
          config: {},
          data: { code: 'UNRECOGNISED_401_CODE', detail: 'Credential refused', title: 'Unauthorized' },
        },
      }),
    )

    renderViewer()

    expect(await screen.findByText('Credential refused')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('retains the last logs and marks them stale on a failed refetch, then clears the mark on success', async () => {
    const queryClient = createClient()
    mockGetLogs.mockResolvedValueOnce([completedLog])

    renderViewer(queryClient)
    await waitFor(() => {
      expect(screen.getByTestId('logs-grid')).toHaveAttribute('data-rows', '1')
    })

    mockGetLogs.mockRejectedValueOnce(new Error('refetch failed'))
    refetchLogs(queryClient)

    await waitFor(() => {
      expect(screen.getByText(/Data may be out of date — last updated/)).toBeInTheDocument()
    })
    expect(screen.getByTestId('logs-grid')).toHaveAttribute('data-rows', '1')
    expect(screen.queryByText(/Failed to load logs/)).not.toBeInTheDocument()

    mockGetLogs.mockResolvedValueOnce([])
    refetchLogs(queryClient)

    await waitFor(() => {
      expect(screen.queryByText(/Data may be out of date/)).not.toBeInTheDocument()
    })
    expect(screen.getByTestId('logs-grid')).toHaveAttribute('data-rows', '0')
  })

  it('does not retain logs after the authenticated session changes', async () => {
    const queryClient = createClient()
    mockGetLogs.mockResolvedValueOnce([completedLog])

    renderViewer(queryClient)
    await waitFor(() => {
      expect(screen.getByTestId('logs-grid')).toHaveAttribute('data-rows', '1')
    })

    act(() => {
      beginAuthenticatedSession('next-token')
    })

    mockGetLogs.mockRejectedValueOnce(new Error('refetch failed'))
    refetchLogs(queryClient)

    await waitFor(() => {
      expect(screen.getByText(LOGS_LOAD_FAILED_MESSAGE)).toBeInTheDocument()
    })
    expect(screen.getByTestId('logs-grid')).toHaveAttribute('data-rows', '0')
  })
})
