import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

// Established idiom: hoisted module mock of the admin API client; no MSW.
vi.mock('../api/adminApi', () => ({
  getLogs: vi.fn(),
}))

// The grid does not lay out in jsdom and its rows are irrelevant to the filter
// contract; replace only the DataGrid so the filter controls, Apply/Clear and
// the error Alert (all outside the grid) are exercised for real.
vi.mock('@mui/x-data-grid', () => ({
  DataGrid: () => <div data-testid="logs-grid" />,
}))

import { getLogs } from '../api/adminApi'
import { LogViewer } from '../ui/LogViewer'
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

function renderViewer() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <LogViewer />
    </QueryClientProvider>,
  )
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

  it('renders the error Alert with the failure message when the query fails', async () => {
    mockGetLogs.mockRejectedValue(new Error('backend offline'))

    renderViewer()

    expect(await screen.findByText('Failed to load logs: backend offline')).toBeInTheDocument()
  })
})
