import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import type { ReactNode } from 'react'
import type { DashboardSummary, UserProfile } from '../../../shared/types/api.types'

// A real QueryClient against a mocked transport: retention is a library
// behaviour, so mocking the dashboard API would only verify the mock. This
// mirrors the behaviour model in `aggregated-stale-data.test.tsx`.
const { get, navigateMock } = vi.hoisted(() => ({ get: vi.fn(), navigateMock: vi.fn() }))

vi.mock('../../../shared/api/axiosInstance', () => ({
  default: { get },
}))

// The row handler owns its navigation through `useNavigate`; the spy proves the
// name link never also fires it. The real router still backs `RouterLink`.
vi.mock('react-router-dom', async (importOriginal) => {
  const actual = await importOriginal<typeof import('react-router-dom')>()
  return { ...actual, useNavigate: () => navigateMock }
})

// The list hook gates on a token; supply one without touching real auth.
vi.mock('../../../shared/auth/tokenStore', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../../shared/auth/tokenStore')>()
  return { ...actual, useAuthToken: () => 'test-token' }
})

// DataGrid virtualization does not lay out in jsdom, so the stand-in renders
// every column's `renderCell` (the link under test) and wires the row click the
// way the real grid does. The component under test is NOT mocked.
interface StandInGridColumn {
  field: string
  renderCell?: (params: {
    row: Record<string, unknown>
    value: unknown
    field: string
    tabIndex: 0 | -1
  }) => ReactNode
}

vi.mock('@mui/x-data-grid', () => {
  /** Plain textual cell for a column without a `renderCell`. */
  const cellText = (value: unknown): string =>
    typeof value === 'string' || typeof value === 'number' ? String(value) : ''

  return {
    GridToolbar: () => null,
    DataGrid: (props: {
      rows: Array<Record<string, unknown>>
      columns: StandInGridColumn[]
      onRowClick?: (params: { row: Record<string, unknown> }) => void
    }) => (
      <table>
        <tbody>
          {props.rows.map((row, index) => (
            <tr
              key={String(row.id)}
              data-testid={`row-${String(row.id)}`}
              onClick={() => props.onRowClick?.({ row })}
            >
              {props.columns.map((column) => (
                <td key={column.field} data-field={column.field}>
                  {column.renderCell
                    ? column.renderCell({
                        row,
                        value: row[column.field],
                        field: column.field,
                        tabIndex: index === 0 ? 0 : -1,
                      })
                    : cellText(row[column.field])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    ),
  }
})

import { myDashboardsQueryKey, useAggregatedData, useMyDashboards } from '../api/dashboardApi'
import { authIdentityQueryKey } from '../../../shared/auth/identity'
import { beginAuthenticatedSession, setToken } from '../../../shared/auth/tokenStore'
import { DashboardList } from '../ui/DashboardList'

/**
 * Every case drives the real hooks through a real QueryClient; the cost is
 * IO/CPU contention in the parallel gate rather than assertion work.
 */
const SUITE_TIMEOUT_MS = 8_000

const DASHBOARDS: DashboardSummary[] = [
  {
    id: 'd1',
    name: 'Alpha',
    description: null,
    permission: 'view',
    created_at: '2026-01-02T10:00:00Z',
  },
  {
    id: 'd2',
    name: 'Beta',
    description: null,
    permission: 'view',
    created_at: '2026-01-03T10:00:00Z',
  },
]

/** An RFC 9457 body for an explicit access withdrawal. */
const ACCESS_WITHDRAWN = {
  message: 'forbidden',
  response: { status: 403, data: { code: 'ACCESS_DENIED', detail: 'Access withdrawn' } },
}

const EMPTY_MESSAGE = 'No dashboards available. Contact an administrator to get access.'
const FAILED_MESSAGE = 'Failed to load dashboards. Please try again.'

function LocationProbe() {
  const location = useLocation()
  return <div data-testid="location">{location.pathname}</div>
}

function renderList(queryClient: QueryClient) {
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/dashboards']}>
        <Routes>
          <Route path="/dashboards" element={<DashboardList />} />
          <Route path="/dashboard/:id" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function createClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

const ACTOR_ONE: UserProfile = {
  id: 'actor-one',
  email: 'one@example.test',
  display_name: 'Actor One',
  role: 'viewer',
  created_at: '',
  force_password_change: false,
  is_active: true,
}

const ACTOR_TWO: UserProfile = {
  ...ACTOR_ONE,
  id: 'actor-two',
  email: 'two@example.test',
  display_name: 'Actor Two',
}

/** Renders both protected reads so a session transition can be observed on both. */
function SessionTransitionProbe() {
  const list = useMyDashboards()
  const aggregated = useAggregatedData('d1', { region: 'North' })
  return (
    <>
      <div data-testid="list">{(list.data ?? []).map((dashboard) => dashboard.name).join(',')}</div>
      <div data-testid="aggregate">{aggregated.data ? 'aggregate-ready' : 'aggregate-none'}</div>
    </>
  )
}

function refetchList(queryClient: QueryClient) {
  // Fire-and-forget: React Query schedules observer notifications on a timer, so
  // the assertion waits for the rendered outcome instead of the fetch promise.
  void queryClient.refetchQueries({ queryKey: myDashboardsQueryKey })
}

describe('DashboardList', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    get.mockReset()
    navigateMock.mockReset()
  })

  it('shows a retryable error on an initial failure and recovers through Retry', async () => {
    const user = userEvent.setup()
    const queryClient = createClient()
    get.mockRejectedValueOnce(new Error('backend offline'))

    renderList(queryClient)

    expect(await screen.findByText(FAILED_MESSAGE)).toBeInTheDocument()
    const retry = screen.getByRole('button', { name: 'Retry' })

    get.mockResolvedValueOnce({ data: DASHBOARDS })
    await user.click(retry)

    expect(await screen.findByRole('link', { name: 'Alpha' })).toBeInTheDocument()
  })

  it('retains the last list and marks it stale when a refetch fails, then clears the mark on success', async () => {
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)
    expect(await screen.findByRole('link', { name: 'Alpha' })).toBeInTheDocument()

    get.mockRejectedValueOnce(new Error('refetch failed'))
    refetchList(queryClient)

    await waitFor(() => {
      expect(screen.getByText(/Data may be out of date — last updated/)).toBeInTheDocument()
    })
    expect(screen.getByRole('link', { name: 'Alpha' })).toBeInTheDocument()
    expect(screen.queryByText(FAILED_MESSAGE)).not.toBeInTheDocument()

    get.mockResolvedValueOnce({ data: [DASHBOARDS[0]] })
    refetchList(queryClient)

    await waitFor(() => {
      expect(screen.queryByText(/Data may be out of date/)).not.toBeInTheDocument()
    })
    expect(screen.getByRole('link', { name: 'Alpha' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Beta' })).not.toBeInTheDocument()
  })

  it('renders a retained empty success as the empty state, not an error', async () => {
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)
    expect(await screen.findByRole('link', { name: 'Alpha' })).toBeInTheDocument()

    get.mockResolvedValueOnce({ data: [] })
    refetchList(queryClient)
    await waitFor(() => expect(screen.getByText(EMPTY_MESSAGE)).toBeInTheDocument())

    get.mockRejectedValueOnce(new Error('refetch failed'))
    refetchList(queryClient)

    await waitFor(() => {
      expect(screen.getByText(/Data may be out of date — last updated/)).toBeInTheDocument()
    })
    expect(screen.getByText(EMPTY_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByText(FAILED_MESSAGE)).not.toBeInTheDocument()
  })

  it('does not retain the list when the authorization was withdrawn', async () => {
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)
    expect(await screen.findByRole('link', { name: 'Alpha' })).toBeInTheDocument()

    get.mockRejectedValueOnce(ACCESS_WITHDRAWN)
    refetchList(queryClient)

    await waitFor(() => {
      expect(screen.getByText(FAILED_MESSAGE)).toBeInTheDocument()
    })
    expect(screen.queryByRole('link', { name: 'Alpha' })).not.toBeInTheDocument()
    expect(screen.queryByText(/Data may be out of date/)).not.toBeInTheDocument()
  })

  it('does not retain the list after the authenticated session changes', async () => {
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)
    expect(await screen.findByRole('link', { name: 'Alpha' })).toBeInTheDocument()

    act(() => {
      beginAuthenticatedSession('next-token')
    })

    get.mockRejectedValueOnce(new Error('refetch failed'))
    refetchList(queryClient)

    await waitFor(() => {
      expect(screen.getByText(FAILED_MESSAGE)).toBeInTheDocument()
    })
    expect(screen.queryByRole('link', { name: 'Alpha' })).not.toBeInTheDocument()
  })

  it('never reads the previous session list or aggregate after a session transition', async () => {
    // Two authenticated session revisions over one mounted probe. The first
    // session's results are cached; the second session's reads are left pending,
    // so anything still rendered can only be the previous session's entry.
    const queryClient = createClient()
    const never = new Promise<never>(() => {})
    let session2 = false
    get.mockImplementation((url: string) => {
      if (session2) return never
      if (url === '/dashboards/my') return Promise.resolve({ data: DASHBOARDS })
      return Promise.resolve({
        data: { graphs: [], total_rows: 0, truncated: false },
      })
    })

    act(() => {
      beginAuthenticatedSession('token-one', (revision) => {
        queryClient.setQueryData(authIdentityQueryKey(revision), ACTOR_ONE)
      })
    })

    render(
      <QueryClientProvider client={queryClient}>
        <SessionTransitionProbe />
      </QueryClientProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('list')).toHaveTextContent('Alpha,Beta')
      expect(screen.getByTestId('aggregate')).toHaveTextContent('aggregate-ready')
    })

    // Warm transition to a second authenticated session in the same tree.
    session2 = true
    act(() => {
      beginAuthenticatedSession('token-two', (revision) => {
        queryClient.setQueryData(authIdentityQueryKey(revision), ACTOR_TWO)
      })
    })

    await waitFor(() => expect(get).toHaveBeenCalled())
    expect(screen.getByTestId('list')).toBeEmptyDOMElement()
    expect(screen.getByTestId('aggregate')).toHaveTextContent('aggregate-none')
  })

  it('reuses the same session cache across a re-render and a token refresh', async () => {
    // A token refresh keeps the session revision, so the scoped key is unchanged
    // and the accepted result is reused instead of re-fetched.
    const queryClient = createClient()
    act(() => {
      beginAuthenticatedSession('token-one', (revision) => {
        queryClient.setQueryData(authIdentityQueryKey(revision), ACTOR_ONE)
      })
    })
    get.mockResolvedValue({ data: DASHBOARDS })

    render(
      <QueryClientProvider client={queryClient}>
        <SessionTransitionProbe />
      </QueryClientProvider>,
    )

    await waitFor(() => expect(screen.getByTestId('list')).toHaveTextContent('Alpha,Beta'))
    const callsAfterFirstRender = get.mock.calls.length

    // A refresh replaces the credential without changing the revision.
    act(() => {
      setToken('refreshed-token')
    })

    await waitFor(() => expect(screen.getByTestId('list')).toHaveTextContent('Alpha,Beta'))
    expect(get.mock.calls.length).toBe(callsAfterFirstRender)
  })

  it('renders the name as a real link and follows the grid roving tab index', async () => {
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)

    const alpha = await screen.findByRole('link', { name: 'Alpha' })
    const beta = screen.getByRole('link', { name: 'Beta' })
    expect(alpha).toHaveAttribute('href', '/dashboard/d1')
    // The current cell's link is the roving tab stop; every other row's link is
    // not, so Tab follows the grid convention rather than every link.
    expect(alpha).toHaveAttribute('tabindex', '0')
    expect(beta).toHaveAttribute('tabindex', '-1')
  })

  it('activates the name link from the keyboard with one navigation and no row navigation', async () => {
    const user = userEvent.setup()
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)

    const alpha = await screen.findByRole('link', { name: 'Alpha' })
    alpha.focus()
    expect(alpha).toHaveFocus()
    await user.keyboard('{Enter}')

    expect(await screen.findByTestId('location')).toHaveTextContent('/dashboard/d1')
    expect(navigateMock).not.toHaveBeenCalled()
  })

  it('navigates once on a pointer activation of the name link, without row navigation', async () => {
    const user = userEvent.setup()
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)

    await user.click(await screen.findByRole('link', { name: 'Alpha' }))

    expect(await screen.findByTestId('location')).toHaveTextContent('/dashboard/d1')
    expect(navigateMock).not.toHaveBeenCalled()
  })

  it('still navigates through the row when a non-link cell is clicked', async () => {
    const user = userEvent.setup()
    const queryClient = createClient()
    get.mockResolvedValueOnce({ data: DASHBOARDS })

    renderList(queryClient)

    await screen.findByRole('link', { name: 'Alpha' })
    await user.click(screen.getByText('d1'))

    expect(navigateMock).toHaveBeenCalledExactlyOnceWith('/dashboard/d1')
  })
})
