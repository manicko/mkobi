import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { toast } from 'react-hot-toast'
import type { ReactNode } from 'react'

// Established idiom: hoisted module mocks of the API client and the toast
// renderer. No MSW.
vi.mock('../api/adminApi', () => ({
  getDashboardsAdmin: vi.fn(),
  createDashboard: vi.fn(),
  updateDashboard: vi.fn(),
  deleteDashboard: vi.fn(),
}))

vi.mock('react-hot-toast', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
}))

// The real GridActionsCellItem resolves its base button through the DataGrid
// context, absent from the stand-in grid below. This stand-in preserves the
// observable contract (role="menuitem", aria-label from `label`, disabled).
/** Render a plain cell value the way DataGrid would: only primitives are text. */
function renderCellText(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
}

vi.mock('@mui/x-data-grid', () => ({
  GridActionsCellItem: (props: { label: string; icon: ReactNode; onClick?: () => void; disabled?: boolean }) => (
    <button type="button" role="menuitem" aria-label={props.label} disabled={props.disabled} onClick={props.onClick}>
      {props.icon}
    </button>
  ),
  DataGrid: (props: {
    rows: Array<Record<string, unknown>>
    columns: Array<{ field: string; renderCell?: (params: { row: Record<string, unknown>; value: unknown; field: string }) => ReactNode }>
  }) => (
    <table>
      <tbody>
        {props.rows.map((row) => (
          <tr key={String(row.id)} role="row" data-id={String(row.id)}>
            {props.columns.map((column) => (
              <td key={column.field} data-field={column.field}>
                {column.renderCell
                  ? column.renderCell({ row, value: row[column.field], field: column.field })
                  : renderCellText(row[column.field])}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  ),
}))

import { getDashboardsAdmin, createDashboard, deleteDashboard } from '../api/adminApi'
import { DashboardManagement } from '../ui/DashboardManagement'
import type { DashboardAdmin } from '../../../shared/types/api.types'

const mockGetDashboards = vi.mocked(getDashboardsAdmin)
const mockCreateDashboard = vi.mocked(createDashboard)
const mockDeleteDashboard = vi.mocked(deleteDashboard)
const mockToast = vi.mocked(toast)

const salesDashboard: DashboardAdmin = {
  id: 'dash-1',
  name: 'Sales',
  description: 'Sales overview',
  created_at: '2026-01-01T09:00:00Z',
  updated_at: '2026-01-02T09:00:00Z',
}

function renderAdmin() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <DashboardManagement />
    </QueryClientProvider>,
  )
}

const firstArg = <T,>(fn: { mock: { calls: unknown[][] } }): T => fn.mock.calls[0]?.[0] as T

/**
 * The create-form case drives userEvent through a real dialog and measured
 * 5 297 ms and 5 065 ms in full-gate runs, i.e. it already crosses the 5 s
 * default. The file maximum was 4 482 ms in my two clean verbose samples, so
 * 8 s covers both the observed miss and the surrounding cases with ~1.5x
 * headroom over the worst miss.
 */
const SUITE_TIMEOUT_MS = 8_000

describe('DashboardManagement', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('creates a dashboard from the validated form and calls createDashboard with the payload', async () => {
    const user = userEvent.setup()
    mockGetDashboards.mockResolvedValue([])
    mockCreateDashboard.mockResolvedValue({ id: 'new-1', name: 'New Board' } as never)

    renderAdmin()
    await user.click(await screen.findByRole('button', { name: /create dashboard/i }))

    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('Name'), 'New Board')

    // Select the optional layout: the create dialog has a single combobox.
    await user.click(within(dialog).getByRole('combobox'))
    await user.click(await screen.findByRole('option', { name: 'Two columns' }))

    await user.click(within(dialog).getByRole('button', { name: 'Create' }))

    await waitFor(() => {
      expect(mockCreateDashboard).toHaveBeenCalled()
    })
    expect(firstArg<{ name: string; description: string; layout?: string }>(mockCreateDashboard)).toMatchObject({
      name: 'New Board',
      layout: 'two-columns',
    })
  })

  it('blocks submission and shows the field error when the name is invalid', async () => {
    const user = userEvent.setup()
    mockGetDashboards.mockResolvedValue([])

    renderAdmin()
    await user.click(await screen.findByRole('button', { name: /create dashboard/i }))

    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('Name'), 'ab')
    await user.click(within(dialog).getByRole('button', { name: 'Create' }))

    expect(await within(dialog).findByText('Name must be at least 3 characters')).toBeInTheDocument()
    expect(mockCreateDashboard).not.toHaveBeenCalled()
  })

  it('renders the error Alert from the API failure inside the create dialog', async () => {
    const user = userEvent.setup()
    mockGetDashboards.mockResolvedValue([])
    mockCreateDashboard.mockRejectedValue({
      response: { status: 400, data: { code: 'VALIDATION_ERROR', detail: 'bad payload' } },
    })

    renderAdmin()
    await user.click(await screen.findByRole('button', { name: /create dashboard/i }))

    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('Name'), 'Good Name')
    // The layout select is required by the form's zod resolution; pick one so the
    // submit reaches the API and the error path is exercised.
    await user.click(within(dialog).getByRole('combobox'))
    await user.click(await screen.findByRole('option', { name: 'Two columns' }))
    await user.click(within(dialog).getByRole('button', { name: 'Create' }))

    // adminErrorMessages overrides VALIDATION_ERROR for the admin surface.
    expect(await within(dialog).findByText('Administrative data validation error')).toBeInTheDocument()
  })

  it('deletes a dashboard through the ConfirmDialog after confirming', async () => {
    const user = userEvent.setup()
    mockGetDashboards.mockResolvedValue([salesDashboard])
    mockDeleteDashboard.mockResolvedValue(undefined)

    renderAdmin()
    const row = (await screen.findByText('Sales')).closest('[role="row"]') as HTMLElement
    await user.click(within(row).getByRole('menuitem', { name: 'Delete' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Delete Dashboard')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))

    await waitFor(() => {
      expect(mockDeleteDashboard).toHaveBeenCalled()
    })
    expect(firstArg<string>(mockDeleteDashboard)).toBe('dash-1')
    expect(mockToast.success).toHaveBeenCalledWith('Dashboard deleted successfully')
  })

  it('renders the Access action as disabled', async () => {
    mockGetDashboards.mockResolvedValue([salesDashboard])

    renderAdmin()
    await screen.findByText('Sales')

    expect(screen.getByRole('menuitem', { name: 'Access (coming soon)' })).toBeDisabled()
  })
})
