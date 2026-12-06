/**
 * Rendered integration for admin dashboard creation.
 *
 * The dialog, the task-172 model (`dashboardCreation`), the task-172 package
 * client (`dashboardPackageApi`) and the task-173 picker are the real modules.
 * Only the transport boundaries are controlled:
 *
 * - `createDashboard` (the generic client) is a hoisted module mock.
 * - The shared Axios adapter answers catalog reads and apply POSTs, so the
 *   client's real request configuration, session fencing and error mapping run.
 *
 * A catalog read resolves directly; an apply POST is deferred so a test controls
 * whether it completes, is refused, or never answers.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { toast } from 'react-hot-toast'
import type { ReactNode } from 'react'

import type { DashboardPackageCatalogPage, DashboardPackageDescriptor } from '../model/dashboardPackage.types'
import type { DashboardAdmin } from '../../../shared/types/api.types'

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
// context, absent from this stand-in. It keeps the observable contract
// (role="menuitem", aria-label from `label`, disabled).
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

import { getDashboardsAdmin, createDashboard, updateDashboard, deleteDashboard } from '../api/adminApi'
import { DashboardManagement } from '../ui/DashboardManagement'
import { axiosInstance } from '../../../shared/api/axiosInstance'
import {
  beginAuthenticatedSession,
  revokeAuthenticatedSession,
} from '../../../shared/auth/tokenStore'

const mockGetDashboards = vi.mocked(getDashboardsAdmin)
const mockCreateDashboard = vi.mocked(createDashboard)
const mockUpdateDashboard = vi.mocked(updateDashboard)
const mockDeleteDashboard = vi.mocked(deleteDashboard)
const mockToast = vi.mocked(toast)

const CATALOG_PATH = '/dashboards/packages'
const DEBOUNCE_MS = 300
const RETURNED_ID = '7f7f7f7f-1a1a-4b4b-8c8c-0d0d0d0d0d0d'

const theiss: DashboardPackageDescriptor = { key: 'theiss', title: 'Theiss', version: '2.0.0' }
const retail: DashboardPackageDescriptor = { key: 'retail', title: 'Retail overview', version: '1.0.0' }
const catalog: DashboardPackageDescriptor[] = [theiss, retail]

const salesDashboard: DashboardAdmin = {
  id: 'dash-1',
  name: 'Sales',
  description: 'Sales overview',
  created_at: '2026-01-01T09:00:00Z',
  updated_at: '2026-01-02T09:00:00Z',
}

/** A row the refreshed admin list returns after a creation. */
function adminRow(id: string, name: string): DashboardAdmin {
  return {
    id,
    name,
    description: '',
    created_at: '2026-01-03T09:00:00Z',
    updated_at: '2026-01-03T09:00:00Z',
  }
}

// ---------------------------------------------------------------------------
// Transport boundaries
// ---------------------------------------------------------------------------

function axiosResponse(config: InternalAxiosRequestConfig, data: unknown, status = 200): AxiosResponse {
  return { config, status, statusText: '', headers: {}, data }
}

function axiosRefusal(config: InternalAxiosRequestConfig, status: number, data: unknown): AxiosError {
  return new AxiosError('refused', undefined, config, undefined, axiosResponse(config, data, status))
}

function unauthorized(config: InternalAxiosRequestConfig): AxiosError {
  return new AxiosError('unauthorized', undefined, config, undefined, axiosResponse(config, {}, 401))
}

function accessToken(actor: string): string {
  return `header.${btoa(JSON.stringify({ user_id: actor }))}.signature`
}

interface PendingApply {
  readonly url: string
  readonly payload: unknown
  readonly config: InternalAxiosRequestConfig
  resolve: (data: unknown) => void
  reject: (error: unknown) => void
}

let catalogItems: DashboardPackageDescriptor[] = []
let catalogReads: Array<{ url: string; params: unknown }> = []
let catalogFailure: 'network' | 'server' | null = null
let applyCalls: unknown[] = []
let applyUrls: string[] = []
let pendingApplies: PendingApply[] = []

function catalogPage(q: string | undefined, offset: number, limit: number): DashboardPackageCatalogPage {
  const needle = (q ?? '').trim().toLowerCase()
  const matching = catalogItems.filter(
    (item) => needle === '' || item.title.toLowerCase().includes(needle) || item.key.toLowerCase().includes(needle),
  )
  return {
    items: matching.slice(offset, offset + limit),
    total_count: matching.length,
    offset,
    limit,
  }
}

/** The shared adapter: reads answer immediately, applies are held by the test. */
function transportAdapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  if (config.method === 'get' && config.url === CATALOG_PATH) {
    catalogReads.push({ url: config.url, params: config.params })
    if (catalogFailure === 'network') return Promise.reject(new AxiosError('Network Error', 'ERR_NETWORK', config))
    if (catalogFailure === 'server') return Promise.reject(axiosRefusal(config, 500, { code: 'INTERNAL_ERROR', detail: 'boom' }))
    const params = (config.params ?? {}) as { q?: string; offset?: number; limit?: number }
    return Promise.resolve(axiosResponse(config, catalogPage(params.q, params.offset ?? 0, params.limit ?? 20)))
  }
  if (config.method === 'post' && typeof config.url === 'string' && /^\/dashboards\/packages\/.+\/apply$/.test(config.url)) {
    applyCalls.push(config.data)
    applyUrls.push(config.url)
    return new Promise<AxiosResponse>((resolve, reject) => {
      pendingApplies.push({
        url: config.url as string,
        payload: typeof config.data === 'string' ? JSON.parse(config.data) : config.data,
        config,
        resolve: (data) => resolve(axiosResponse(config, data)),
        reject: (error: unknown) => reject(error instanceof Error ? error : new Error(String(error))),
      })
    })
  }
  return Promise.reject(new AxiosError(`unexpected ${String(config.method)} ${String(config.url)}`, 'ERR_BAD_REQUEST', config))
}

function successfulApply(dashboardId = RETURNED_ID) {
  const apply = pendingApplies.shift()
  if (apply === undefined) throw new Error('no apply request is pending')
  apply.resolve({ dashboard_id: dashboardId, changed: true, binding: {}, data_state: 'empty', preview: {} })
}

/** Refuse a pending apply with a structured RFC 9457-style server reply. */
function refuseApply(status: number, data: unknown, index = 0) {
  const [apply] = pendingApplies.splice(index, 1)
  if (apply === undefined) throw new Error('no apply request is pending')
  apply.reject(axiosRefusal(apply.config, status, data))
}

/** Deliver every settled reply to the query client and to React. */
async function flush(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0))
    await new Promise((resolve) => setTimeout(resolve, 0))
    await new Promise((resolve) => setTimeout(resolve, 20))
  })
}

async function advanceDebounce(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, DEBOUNCE_MS + 50))
  })
}

// ---------------------------------------------------------------------------
// Render harness
// ---------------------------------------------------------------------------

/** Every distinct path the router committed, in order. */
const visited: string[] = []

function CurrentLocation() {
  const location = useLocation()
  // Consecutive re-renders are not navigations; a path change is.
  if (visited[visited.length - 1] !== location.pathname) visited.push(location.pathname)
  return <div data-testid="location">{location.pathname}</div>
}

/** Every list invalidation the view issued, in order. */
const invalidated: string[][] = []

/**
 * A query client whose list invalidations are recorded.
 *
 * A `vi.spyOn` on one instance is fragile: other suites in the same process can
 * leave the TanStack prototype wrapped, so the spy would observe the wrapper
 * instead of this client's calls. A per-test client class records its own calls.
 */
function createRecordingQueryClient(): QueryClient {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false } },
  })
  const original = client.invalidateQueries.bind(client)
  const impl = ((filters?: { queryKey?: readonly unknown[] }, options?: unknown) => {

    if (filters?.queryKey !== undefined) invalidated.push(filters.queryKey.map(String))
    return original(filters as never, options as never)
  }) as typeof client.invalidateQueries
  client.invalidateQueries = impl
  return client
}

function renderAdmin() {
  invalidated.length = 0
  visited.length = 0
  const queryClient = createRecordingQueryClient()


  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/admin']}>
        <Routes>
          <Route path="/admin" element={<DashboardManagement />} />
          <Route path="/dashboard/:id" element={<CurrentLocation />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { ...view, queryClient }
}

const firstArg = <T,>(fn: { mock: { calls: unknown[][] } }): T => fn.mock.calls[0]?.[0] as T

async function openCreateDialog(): Promise<HTMLElement> {
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: /create dashboard/i }))
  return screen.findByRole('dialog')
}

async function choosePackage(user: ReturnType<typeof userEvent.setup>, title: string): Promise<void> {
  const field = screen.getByRole('combobox')
  fireEvent.mouseDown(field, { button: 0 })
  await waitFor(() => expect(screen.queryByRole('group', { name: 'Package catalog pages' })).not.toBeNull())
  await advanceDebounce()
  await flush()
  await user.click(await screen.findByRole('option', { name: new RegExp(title) }))
}

function createButton(dialog: HTMLElement): HTMLElement {
  return within(dialog).getByRole('button', { name: /^(create|creating…)$/i })
}

const SUITE_TIMEOUT_MS = 20_000

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  catalogItems = [...catalog]
  catalogReads = []
  catalogFailure = null
  applyCalls = []
  applyUrls = []
  pendingApplies = []
  axiosInstance.defaults.adapter = transportAdapter
  beginAuthenticatedSession(accessToken('admin'))
  mockGetDashboards.mockResolvedValue([salesDashboard])
  mockDeleteDashboard.mockResolvedValue(undefined)
  mockUpdateDashboard.mockResolvedValue(undefined as never)
})

afterEach(() => {
  revokeAuthenticatedSession()
  axiosInstance.defaults.adapter = undefined
  vi.restoreAllMocks()
})

describe('DashboardManagement — generic creation', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('defaults to Blank and sends the unchanged generic payload', async () => {
    const user = userEvent.setup()
    mockCreateDashboard.mockResolvedValue({ id: 'new-1', name: 'New Board' } as never)
    mockGetDashboards
      .mockResolvedValueOnce([salesDashboard])
      .mockResolvedValue([salesDashboard, adminRow('new-1', 'New Board')])

    renderAdmin()
    const dialog = await openCreateDialog()

    expect(within(dialog).getByRole('button', { name: 'Blank dashboard' })).toHaveAttribute('aria-pressed', 'true')
    await user.type(within(dialog).getByLabelText('Name'), 'New Board')
    await user.click(within(dialog).getByRole('combobox'))
    await user.click(await screen.findByRole('option', { name: 'Two columns' }))
    await user.click(createButton(dialog))

    await waitFor(() => expect(mockCreateDashboard).toHaveBeenCalled())
    expect(firstArg<{ name: string; description: string; layout?: string }>(mockCreateDashboard)).toMatchObject({
      name: 'New Board',
      layout: 'two-columns',
    })
    // No package apply was sent for a blank dashboard.
    expect(applyCalls).toHaveLength(0)
    // The generic mutation invalidates both list caches; the blank flow stays in Admin.
    await waitFor(() => expect(invalidated).toContainEqual(['admin', 'dashboards']))
    expect(invalidated).toContainEqual(['dashboards', 'my'])
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    // The location probe only renders on /dashboard/:id: blank creation never went there.
    expect(screen.queryByTestId('location')).toBeNull()
    expect(visited).toEqual([])
    // The refreshed admin list shows the new dashboard in place.
    expect(await screen.findByText('New Board')).toBeInTheDocument()
  })

  it('blank creation stays in Admin, closes the form, invalidates both lists and navigates nowhere', async () => {
    const user = userEvent.setup()
    mockCreateDashboard.mockResolvedValue({ id: 'blank-keep', name: 'Stays Here' } as never)
    mockGetDashboards
      .mockResolvedValueOnce([salesDashboard])
      .mockResolvedValue([salesDashboard, adminRow('blank-keep', 'Stays Here')])

    renderAdmin()
    const dialog = await openCreateDialog()
    await user.type(within(dialog).getByLabelText('Name'), 'Stays Here')
    await user.click(createButton(dialog))

    await waitFor(() => expect(mockCreateDashboard).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.queryByTestId('location')).toBeNull()
    expect(visited).toEqual([])
    expect(invalidated).toContainEqual(['admin', 'dashboards'])
    expect(invalidated).toContainEqual(['dashboards', 'my'])
    // The refreshed admin list shows the created row without leaving the page.
    expect(await screen.findByText('Stays Here')).toBeInTheDocument()

    // The form was reset: the next open is a fresh blank form in Admin.
    const reopened = await openCreateDialog()
    expect(within(reopened).getByLabelText('Name')).toHaveValue('')
    expect(visited).toEqual([])
  })

  it('a refused blank creation keeps the form, the input and the Admin route', async () => {
    const user = userEvent.setup()
    mockCreateDashboard.mockRejectedValue({
      response: { status: 403, data: { code: 'PERMISSION_DENIED', detail: 'not allowed' } },
    })
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.type(within(dialog).getByLabelText('Name'), 'Denied Board')
    await user.click(createButton(dialog))

    expect(await within(dialog).findByText(/Correct the fields/)).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(within(dialog).getByLabelText('Name')).toHaveValue('Denied Board')
    expect(screen.queryByTestId('location')).toBeNull()
    expect(visited).toEqual([])
    expect(invalidated).toHaveLength(0)
  })

  it('blocks submission and shows the generic ASCII field error for an invalid name', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.type(within(dialog).getByLabelText('Name'), 'ab')
    await user.click(createButton(dialog))

    expect(await within(dialog).findByText('Name must be at least 3 characters')).toBeInTheDocument()
    expect(mockCreateDashboard).not.toHaveBeenCalled()
  })

  it('keeps the form open and reports the refusal when the generic client rejects', async () => {
    const user = userEvent.setup()
    mockCreateDashboard.mockRejectedValue({
      response: { status: 400, data: { code: 'VALIDATION_ERROR', detail: 'bad payload' } },
    })
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.type(within(dialog).getByLabelText('Name'), 'Good Name')
    await user.click(within(dialog).getByRole('combobox'))
    await user.click(await screen.findByRole('option', { name: 'Two columns' }))
    await user.click(createButton(dialog))

    // The mutation reported the refusal through the shared toast; the form keeps its input.
    await waitFor(() => expect(mockToast.error).toHaveBeenCalledWith('Administrative data validation error'))
    // One owner per occurrence: the create request opted out of the interceptor
    // toast, and this local toast is the only notification for the refusal.
    expect(mockToast.error).toHaveBeenCalledTimes(1)
    expect(await within(screen.getByRole('dialog')).findByText(/Correct the fields/)).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})

describe('DashboardManagement — package creation', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('sends exactly one apply POST with the chosen package, name and description', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')

    // The package supplies the layout: the generic Layout selector is gone.
    expect(within(dialog).queryByLabelText('Layout')).toBeNull()
    expect(within(dialog).getByText(/supplies the charts, filters and layout/i)).toBeInTheDocument()

    const name = within(dialog).getByLabelText(/^Name/)
    expect(name).toHaveValue('Theiss')
    await user.clear(name)
    await user.type(name, 'Рынок Москвы')
    await user.type(within(dialog).getByLabelText('Description'), 'Café · рынок')

    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    successfulApply()
    await flush()

    expect(applyUrls).toEqual([`${CATALOG_PATH}/theiss/apply`])
    expect(applyCalls).toHaveLength(1)
    expect(pendingApplies).toHaveLength(0)
    // The apply body is exactly name + description: no dashboard id, layout,
    // config or acknowledgment.
    expect(JSON.parse(String(applyCalls[0]))).toEqual({ name: 'Рынок Москвы', description: 'Café · рынок' })
    // No generic create or metadata update accompanied it.
    expect(mockCreateDashboard).not.toHaveBeenCalled()
  })

  it('navigates to the returned id and invalidates both real list caches', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    successfulApply('01234567-89ab-4cde-8f01-23456789abcd')
    await flush()

    expect(await screen.findByTestId('location')).toHaveTextContent('/dashboard/01234567-89ab-4cde-8f01-23456789abcd')
    expect(invalidated).toContainEqual(['admin', 'dashboards'])
    expect(invalidated).toContainEqual(['dashboards', 'my'])
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('package creation navigates exactly once to the returned id and invalidates both lists', async () => {
    const user = userEvent.setup()
    const returned = 'fedcba98-7654-4321-8abc-def012345678'
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    const submit = createButton(dialog)
    // Two clicks in one task must still dispatch a single apply.
    await act(async () => {
      submit.click()
      submit.click()
      await Promise.resolve()
    })
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    successfulApply(returned)
    await flush()

    // Exactly one navigation, to the exact id the apply returned.
    await waitFor(() => expect(visited).toEqual([`/dashboard/${returned}`]))
    expect(await screen.findByTestId('location')).toHaveTextContent(`/dashboard/${returned}`)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(applyCalls).toHaveLength(1)
    expect(mockCreateDashboard).not.toHaveBeenCalled()
    expect(invalidated).toContainEqual(['admin', 'dashboards'])
    expect(invalidated).toContainEqual(['dashboards', 'my'])
  })

  it('cannot send twice on a duplicate click, Enter, or re-render', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    const submit = createButton(dialog)

    // Two clicks in the same task, then Enter on the focused field.
    await act(async () => {
      submit.click()
      submit.click()
      await Promise.resolve()
    })
    await user.type(within(dialog).getByLabelText(/^Name/), '{Enter}')
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    expect(applyCalls).toHaveLength(1)
    // The controls are frozen while the dispatch is in flight.
    expect(within(dialog).getByRole('button', { name: 'From package' })).toBeDisabled()
    expect(within(dialog).getByLabelText(/^Name/)).toBeDisabled()

    successfulApply()
    await flush()
    expect(applyCalls).toHaveLength(1)
  })

  it('keeps input and allows correction after a definite validation refusal', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    refuseApply(422, { code: 'VALIDATION_ERROR', detail: 'description too long' })
    await flush()

    expect(await screen.findByText('Administrative data validation error')).toBeInTheDocument()
    expect(within(dialog).getByLabelText(/^Name/)).toHaveValue('Theiss')
    expect(applyCalls).toHaveLength(1)

    // Correcting the input clears the refusal and re-enables submission.
    await user.type(within(dialog).getByLabelText('Description'), 'x')
    expect(within(dialog).queryByText('Administrative data validation error')).toBeNull()
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    expect(applyCalls).toHaveLength(2)
  })

  it('reports a duplicate name (409) as a correctable refusal, not uncertainty', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    refuseApply(409, { code: 'DUPLICATE_RESOURCE', detail: 'A dashboard with this name already exists' })
    await flush()

    // The conflict is shown in the form as a definite refusal; the view turns
    // it into a correctable error, keeps the input and offers no uncertainty.
    expect(await within(dialog).findByText('Duplicate resource')).toBeInTheDocument()
    expect(screen.queryByText('The dashboard may have been created')).toBeNull()
    expect(createButton(dialog)).toBeEnabled()
    expect(applyCalls).toHaveLength(1)
    expect(screen.queryByTestId('location')).toBeNull()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('rejects a 401 auth failure as uncertainty without a refresh or a retry', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    const [apply] = pendingApplies.splice(0, 1)
    apply.reject(unauthorized(apply.config))
    await flush()

    expect(await within(dialog).findByText('The dashboard may have been created')).toBeInTheDocument()
    // Exactly one dispatch: the client opts out of the refresh-and-replay,
    // and a 401 is an unknown outcome, not a definite refusal.
    expect(applyCalls).toHaveLength(1)
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(invalidated).toHaveLength(0)
  })

  it('states that the dashboard may have been created after a lost response and does not resend', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    // A transport failure: no reply ever reached the client.
    pendingApplies.shift()!.reject(new AxiosError('Network Error', 'ERR_NETWORK'))
    await flush()

    expect(await screen.findByText('The dashboard may have been created')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Refresh the dashboard list' })).toBeInTheDocument()
    expect(createButton(dialog)).toBeDisabled()
    // Pressing Enter on the form cannot resend either.
    await user.type(within(dialog).getByLabelText(/^Name/), '{Enter}')
    await flush()
    expect(applyCalls).toHaveLength(1)
    // No navigation and no cache side effect from an unknown outcome.
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(invalidated).toHaveLength(0)
  })

  it('never navigates or caches when the session is replaced mid-flight', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))

    // Another administrator takes over while the apply is on the wire.
    revokeAuthenticatedSession()
    beginAuthenticatedSession(accessToken('next'))
    const apply = pendingApplies.shift()!
    apply.resolve({ dashboard_id: RETURNED_ID })

    await flush()
    // The late success belongs to the previous session: it is neither reported
    // as a success nor written into the next session's caches.
    expect(screen.getByText('Your session ended before the dashboard could be created.')).toBeInTheDocument()
    expect(screen.queryByText('The dashboard may have been created')).toBeNull()
    expect(invalidated).toHaveLength(0)
  })

  it('never silently overwrites an edited name when another package is selected', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    const name = within(dialog).getByLabelText(/^Name/)
    await user.clear(name)
    await user.type(name, 'My own market')

    await choosePackage(user, 'Retail overview')
    expect(within(dialog).getByLabelText(/^Name/)).toHaveValue('My own market')
  })

  it('retains typed values across a mode change', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.type(within(dialog).getByLabelText('Name'), 'Shared name')
    await user.type(within(dialog).getByLabelText('Description'), 'Shared description')
    await user.click(within(dialog).getByRole('button', { name: 'From package' }))

    expect(within(dialog).getByLabelText(/^Name/)).toHaveValue('Shared name')
    expect(within(dialog).getByLabelText('Description')).toHaveValue('Shared description')
  })

  it('is reachable and operable by keyboard alone', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    // The mode switch is a keyboard-operable button group. MUI focuses the
    // dialog's paper container first; two Tab presses reach the second toggle.
    await user.tab()
    const fromPackage = within(dialog).getByRole('button', { name: 'From package' })
    while (!fromPackage.contains(document.activeElement) && document.activeElement !== fromPackage) {
      const before = document.activeElement
      await user.tab()
      if (document.activeElement === before) break
    }
    expect(fromPackage).toHaveFocus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(within(dialog).getByRole('button', { name: 'From package' })).toHaveAttribute('aria-pressed', 'true'))

    // The package field is focusable and opens its searchable popup.
    await user.tab()
    const field = within(dialog).getByRole('combobox')
    expect(field).toHaveFocus()
    // A press on the field opens the popup, which reads its first page.
    fireEvent.mouseDown(field, { button: 0 })
    await waitFor(() => expect(screen.queryByRole('group', { name: 'Package catalog pages' })).not.toBeNull())
    await waitFor(() => expect(screen.getAllByRole('option').length).toBeGreaterThan(0))

    // Arrow + Enter accepts the highlighted package without a pointer.
    await user.keyboard('{ArrowDown}')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(within(dialog).getByLabelText(/^Name/)).toHaveValue('Theiss'))

    // The form submits with Enter from the name field.
    await user.type(within(dialog).getByLabelText(/^Name/), '{Enter}')
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
  })

  it('fills the viewport on a narrow layout', async () => {
    const original = window.matchMedia
    window.matchMedia = ((query: string): MediaQueryList => ({
      matches: query.includes('max-width'),
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }))

    try {
      renderAdmin()
      const dialog = await openCreateDialog()
      // MUI's `fullScreen` dialog is the narrow-layout contract: it covers the viewport.
      expect(dialog.closest('.MuiDialog-root')?.querySelector('.MuiDialog-paperFullScreen')).not.toBeNull()
    } finally {
      window.matchMedia = original
    }
  })

  it('lets the user check the list, dismiss an unknown outcome and start a new explicit attempt', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await choosePackage(user, 'Theiss')
    await user.click(createButton(dialog))
    await waitFor(() => expect(pendingApplies).toHaveLength(1))
    pendingApplies.shift()!.reject(new AxiosError('Network Error', 'ERR_NETWORK'))
    await flush()

    expect(await screen.findByText('The dashboard may have been created')).toBeInTheDocument()

    // Checking the list invalidates both lists once; the form itself stays.
    await user.click(within(dialog).getByRole('button', { name: 'Refresh the dashboard list' }))
    await waitFor(() => expect(invalidated).toContainEqual(['admin', 'dashboards']))
    expect(invalidated).toContainEqual(['dashboards', 'my'])
    expect(applyCalls).toHaveLength(1)
    expect(screen.getByRole('dialog')).toBeInTheDocument()

    // Dismissing is allowed, and the next open is a fresh form with no leaked state.
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    const reopened = await openCreateDialog()
    expect(within(reopened).getByRole('button', { name: 'Blank dashboard' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(reopened).getByLabelText('Name')).toHaveValue('')
    expect(screen.queryByText('The dashboard may have been created')).toBeNull()
  })
})

describe('DashboardManagement — package catalog availability', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('keeps Blank creation independent when the catalog fails to load', async () => {
    const user = userEvent.setup()
    catalogFailure = 'network'
    mockCreateDashboard.mockResolvedValue({ id: 'blank-1', name: 'Blank One' } as never)
    mockGetDashboards
      .mockResolvedValueOnce([salesDashboard])
      .mockResolvedValue([salesDashboard, adminRow('blank-1', 'Blank One')])

    renderAdmin()
    const dialog = await openCreateDialog()
    await user.type(within(dialog).getByLabelText('Name'), 'Blank One')
    await user.click(createButton(dialog))

    await waitFor(() => expect(mockCreateDashboard).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    // Blank creation stays in Admin even when the package catalog is unavailable.
    expect(screen.queryByTestId('location')).toBeNull()
    expect(visited).toEqual([])
    expect(invalidated).toContainEqual(['admin', 'dashboards'])
    expect(invalidated).toContainEqual(['dashboards', 'my'])
    expect(await screen.findByText('Blank One')).toBeInTheDocument()
  })

  it('refuses packaged creation without an accepted selection on an empty catalog', async () => {
    const user = userEvent.setup()
    catalogItems = []
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    await user.click(createButton(dialog))

    expect(await within(dialog).findByText('Select a package to create a dashboard from')).toBeInTheDocument()
    expect(applyCalls).toHaveLength(0)
    expect(mockCreateDashboard).not.toHaveBeenCalled()
  })

  it('shows a catalog read failure as unavailable, not as an empty result', async () => {
    const user = userEvent.setup()
    catalogFailure = 'server'
    renderAdmin()
    const dialog = await openCreateDialog()

    await user.click(within(dialog).getByRole('button', { name: 'From package' }))
    fireEvent.mouseDown(within(dialog).getByRole('combobox'), { button: 0 })
    await advanceDebounce()
    await flush()

    // The picker's footer announces the failure inside the popup; the empty
    // result wording never appears for a failed read.
    expect(await screen.findAllByText('Packages are unavailable')).not.toHaveLength(0)
    expect(screen.queryByText('No packages match this search')).toBeNull()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
    // Blank creation is still available.
    await user.click(within(dialog).getByRole('button', { name: 'Blank dashboard' }))
    expect(within(dialog).getByLabelText('Name')).toBeEnabled()
  })
})

describe('DashboardManagement — existing management actions', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('deletes a dashboard through the ConfirmDialog after confirming', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const row = (await screen.findByText('Sales')).closest('[role="row"]') as HTMLElement
    await user.click(within(row).getByRole('menuitem', { name: 'Delete' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Delete Dashboard')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))

    await waitFor(() => expect(mockDeleteDashboard).toHaveBeenCalled())
    expect(firstArg<string>(mockDeleteDashboard)).toBe('dash-1')
    expect(mockToast.success).toHaveBeenCalledWith('Dashboard deleted successfully')
  })

  it('reports a refused deletion once, through one local toast', async () => {
    const user = userEvent.setup()
    mockDeleteDashboard.mockRejectedValue({
      response: { status: 403, data: { code: 'PERMISSION_DENIED', detail: 'not allowed' } },
    })
    renderAdmin()

    const row = (await screen.findByText('Sales')).closest('[role="row"]') as HTMLElement
    await user.click(within(row).getByRole('menuitem', { name: 'Delete' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))

    await waitFor(() => expect(mockToast.error).toHaveBeenCalledWith('Insufficient permissions for administrative operation'))
    // The delete request opted out of the interceptor: one occurrence, one message.
    expect(mockToast.error).toHaveBeenCalledTimes(1)
  })

  it('keeps the Access action disabled', async () => {
    renderAdmin()
    await screen.findByText('Sales')
    expect(screen.getByRole('menuitem', { name: 'Access (coming soon)' })).toBeDisabled()
  })

  it('omits an unchanged legacy name so an unrelated edit is allowed', async () => {
    const user = userEvent.setup()
    const legacy: DashboardAdmin = {
      id: 'dash-legacy',
      name: 'ab', // 2 code points: below the current 3..100 rule
      description: 'Old description',
      created_at: '2026-01-01T09:00:00Z',
      updated_at: '2026-01-02T09:00:00Z',
    }
    mockGetDashboards.mockResolvedValue([legacy])

    renderAdmin()
    const row = (await screen.findByText('ab')).closest('[role="row"]') as HTMLElement
    await user.click(within(row).getByRole('menuitem', { name: 'Edit' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByLabelText('Name')).toHaveValue('ab')

    // Change only the description; the legacy name stays untouched.
    const description = within(dialog).getByLabelText('Description')
    await user.clear(description)
    await user.type(description, 'New description')
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(mockUpdateDashboard).toHaveBeenCalledTimes(1))
    const [id, data] = mockUpdateDashboard.mock.calls[0] as [string, Record<string, unknown>]
    expect(id).toBe('dash-legacy')
    expect(data).toEqual({ description: 'New description' })
    expect(Object.keys(data)).not.toContain('name')
    expect(mockToast.error).not.toHaveBeenCalled()
  })

  it('refuses a changed out-of-bounds name before sending the request', async () => {
    const user = userEvent.setup()
    renderAdmin()
    const row = (await screen.findByText('Sales')).closest('[role="row"]') as HTMLElement
    await user.click(within(row).getByRole('menuitem', { name: 'Edit' }))

    const dialog = await screen.findByRole('dialog')
    const name = within(dialog).getByLabelText('Name')
    await user.clear(name)
    await user.type(name, 'ab')
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))

    await waitFor(() =>
      expect(mockToast.error).toHaveBeenCalledWith('Name must be at least 3 characters'),
    )
    expect(mockUpdateDashboard).not.toHaveBeenCalled()
  })
})

describe('DashboardManagement — edit invalidation', { timeout: SUITE_TIMEOUT_MS }, () => {
  // Two detail entries under one authority. Only the edited dashboard's family
  // may be invalidated; the sibling dashboard (and the my-dashboards list) must
  // stay valid, which is what "refresh exactly the affected family" means.
  const editedId = 'dash-1'
  const otherId = 'dash-2'
  const detailKey = (id: string) => ['dashboards', id, 'admin', 1]

  async function openEditDialogForSales(user: ReturnType<typeof userEvent.setup>): Promise<HTMLElement> {
    const row = (await screen.findByText('Sales')).closest('[role="row"]') as HTMLElement
    await user.click(within(row).getByRole('menuitem', { name: 'Edit' }))
    return screen.findByRole('dialog')
  }

  it('refreshes both lists and only the edited dashboard detail family', async () => {
    const user = userEvent.setup()
    mockUpdateDashboard.mockResolvedValue({ id: editedId, name: 'Sales renamed' } as never)
    const { queryClient } = renderAdmin()
    queryClient.setQueryData(detailKey(editedId), { id: editedId })
    queryClient.setQueryData(detailKey(otherId), { id: otherId })
    queryClient.setQueryData(['dashboards', 'my'], [])

    const dialog = await openEditDialogForSales(user)
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(mockUpdateDashboard).toHaveBeenCalledTimes(1))
    // The edited id comes from the mutation's own variables, not a stale closure.
    expect(mockUpdateDashboard.mock.calls[0]?.[0]).toBe(editedId)
    expect(invalidated).toContainEqual(['admin', 'dashboards'])
    expect(invalidated).toContainEqual(['dashboards', 'my'])
    expect(invalidated).toContainEqual(['dashboards', editedId])
    // The edited dashboard's detail family is refetched...
    await waitFor(() => expect(queryClient.getQueryState(detailKey(editedId))?.isInvalidated).toBe(true))
    // ...while the sibling dashboard's detail and the untouched families stay valid.
    expect(invalidated).not.toContainEqual(['dashboards', otherId])
    expect(queryClient.getQueryState(detailKey(otherId))?.isInvalidated).toBe(false)
    expect(mockToast.success).toHaveBeenCalledWith('Dashboard updated successfully')
  })

  it('invalidates nothing when the edit is refused', async () => {
    const user = userEvent.setup()
    mockUpdateDashboard.mockRejectedValue({
      response: { status: 400, data: { code: 'VALIDATION_ERROR', detail: 'bad name' } },
    })
    const { queryClient } = renderAdmin()
    queryClient.setQueryData(detailKey(editedId), { id: editedId })

    const dialog = await openEditDialogForSales(user)
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(mockToast.error).toHaveBeenCalledWith('Administrative data validation error'))
    // A refused edit reports exactly once: the local toast, not the toast plus
    // the interceptor.
    expect(mockToast.error).toHaveBeenCalledTimes(1)
    // The form keeps the input, nothing was refreshed and no detail was dropped.
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(invalidated).toHaveLength(0)
    expect(queryClient.getQueryState(detailKey(editedId))?.isInvalidated).toBe(false)
  })
})
