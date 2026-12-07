/**
 * 147 · the active authenticated view survives an access-token refresh.
 *
 * The shipped failure (`.ai/tmp/codex-b07-3f8ae528/expiry-proof.json`) was a
 * published batch that then navigated to `/login` and disposed its observer:
 * `getTokenWithExpirationCheck` called `removeToken()` inside the request
 * interceptor, `notifyTokenListeners(null)` reached the mounted `ProtectedRoute`,
 * and the guard read that temporary absence as a sign-out.
 *
 * These cases mount the REAL route guard inside a REAL router, drive a REAL
 * `createManagedBatchController` through the REAL shared Axios interceptor and
 * the REAL batch client, and swap only the wire adapter and the refresh handler.
 * The identity cache the guard reads is the production query hook, backed by a
 * registered loader, exactly as the app wires it at startup.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen } from '@testing-library/react'
import { useCallback, useSyncExternalStore } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import type { UserProfile } from '../../../shared/types/api.types'
import type { BatchStatus } from '../../../shared/types/ingestionBatch.types'
import {
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
  UserRole,
} from '../../../shared/types/enums'
import { registerIdentityLoader } from '../../../shared/auth/identity'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
  getToken,
  isTokenExpired,
  revokeAuthenticatedSession,
} from '../../../shared/auth/tokenStore'
import { SESSION_EXPIRED_MESSAGE } from '../../../shared/api/errorSurfaces'
import { ProtectedRoute } from '../../../shared/components/ProtectedRoute'

// Only the toast surface is doubled: this file asserts that the failed-refresh
// path still surfaces the one shared sentence.
vi.mock('react-hot-toast', () => ({
  toast: { error: vi.fn(), success: vi.fn() },
  default: { error: vi.fn(), success: vi.fn() },
}))

import { toast } from 'react-hot-toast'
import { axiosInstance } from '../../../shared/api/axiosInstance'
import { registerRefreshHandler } from '../../../shared/api/refreshHandler'
import { ingestionBatchApi } from '../api/ingestionBatchApi'
import type { BatchWriteIntentStorage } from '../model/managedBatchPersistence'
import {
  OBSERVATION_LIMITS,
  createManagedBatchController,
  type ManagedBatchController,
} from '../model/useManagedBatchController'

const DASHBOARD_ID = 'dash-1'
const ACTOR_ID = 'actor-1'
const OTHER_ACTOR_ID = 'actor-2'
const BATCH_ID = 'batch-1'
const DASHBOARD_PATH = `/dashboard/${DASHBOARD_ID}`
const POLL = OBSERVATION_LIMITS.pollIntervalMs
const SUITE_TIMEOUT_MS = 30_000

/** The short lifetime the shipped check's server-issued access token carried. */
const SHORT_LIFETIME_SECONDS = 20

interface Token {
  access_token: string
  token_type: string
}

interface Write {
  method: string
  kind: string
  status: number
  authorization: string | null
}

interface StatusRead {
  authorization: string | null
  skipAuthRefresh: boolean | undefined
  refreshedReplay: boolean
}

/** A structurally valid JWT that expires `seconds` from now. */
function jwt(seconds: number, actorId = ACTOR_ID): string {
  const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
  const payload = btoa(JSON.stringify({
    sub: actorId,
    user_id: actorId,
    exp: Math.floor(Date.now() / 1000) + seconds,
  }))
  return `${header}.${payload}.signature`
}

function response(config: InternalAxiosRequestConfig, status: number, data: unknown): AxiosResponse {
  return { config, status, statusText: '', headers: {}, data }
}

function authorization(config: InternalAxiosRequestConfig): string | null {
  const header = config.headers.get('Authorization')
  return typeof header === 'string' ? header : null
}

/**
 * The wire. The producer accepts `Authorization` only while it is unexpired, so
 * an expired credential answers exactly like the shipped server: a 401.
 */
function createServer() {
  const writes: Write[] = []
  const reads: StatusRead[] = []
  const rejectedReads: StatusRead[] = []
  let current: BatchStatus = status()
  const accepted = (config: InternalAxiosRequestConfig): boolean => {
    const header = authorization(config)
    if (header === null || !header.startsWith('Bearer ')) return false
    return !isTokenExpired(header.slice('Bearer '.length))
  }
  const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
    const method = config.method ?? 'get'
    const url = config.url ?? ''
    if (method === 'get') {
      const read: StatusRead = {
        authorization: authorization(config),
        skipAuthRefresh: config.skipAuthRefresh,
        refreshedReplay: config.authRefreshAttempted === true,
      }
      if (!accepted(config)) {
        rejectedReads.push(read)
        const error = new AxiosError(
          'Request failed with status code 401',
          'ERR_BAD_REQUEST',
          config,
          undefined,
          response(config, 401, { detail: 'Not authenticated', code: 'UNAUTHORIZED' }),
        )
        return Promise.reject(error)
      }
      reads.push(read)
      return Promise.resolve(response(config, 200, current))
    }
    const writeStatus = url.endsWith('/finalize') ? 202 : method === 'post' ? 201 : 200
    writes.push({ method, kind: writeKind(url), status: writeStatus, authorization: authorization(config) })
    return Promise.resolve(response(config, writeStatus, current))
  })
  return {
    adapter,
    writes,
    reads,
    rejectedReads,
    setStatus(next: BatchStatus): void { current = next },
  }
}

function writeKind(url: string): string {
  if (url.endsWith('/finalize')) return 'finalize'
  if (url.includes('/members/')) return 'upload'
  return 'create'
}

function member(overrides: Partial<BatchStatus['members'][number]> = {}): BatchStatus['members'][number] {
  return {
    id: 'm-0',
    ordinal: 0,
    filename: 'part.csv',
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.UPLOADED,
    counts: null,
    error: null,
    ...overrides,
  }
}

/** The status the fake producer reports at each point of the import. */
function status(overrides: Partial<BatchStatus> = {}): BatchStatus {
  return {
    id: BATCH_ID,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.QUEUED,
    members: [member()],
    uploaded_members: 1,
    prepared_members: 0,
    progress: 30,
    warning_revision: null,
    incoming_dates: [],
    cleanup_status: IngestionCleanupStatus.PENDING,
    cleanup_error: null,
    error: null,
    result: null,
    server_time: '2026-01-01T00:00:00.000Z',
    delivery_uncertain: null,
    ...overrides,
  }
}

function publishedTerminal(): BatchStatus {
  return status({
    status: IngestionBatchStatus.COMPLETED,
    progress: 100,
    prepared_members: 1,
    members: [member({ status: IngestionMemberStatus.COMPLETED })],
    result: {
      counts: { source_rows: 2, eligible_rows: 2, excluded_rows: 0, aggregate_rows: 1 },
      published_revision: 5,
      incoming_dates: [],
    },
  })
}

// ---------------------------------------------------------------------------
// The injected scheduler the 140 observation contract uses: a timer fires only
// when a case advances the clock to its due time.
// ---------------------------------------------------------------------------

function createScheduler(start = 10_000) {
  interface Timer { id: number; due: number; run: () => void }
  const timers = new Map<number, Timer>()
  let nextId = 1
  let current = start
  return {
    now: (): number => current,
    setTimeout: (run: () => void, delayMs: number): number => {
      const id = nextId
      nextId += 1
      timers.set(id, { id, due: current + delayMs, run })
      return id
    },
    clearTimeout: (id: number): void => { timers.delete(id) },
    advance: async (ms: number): Promise<void> => {
      for (;;) {
        const due = [...timers.values()]
          .filter((timer) => timer.due <= current)
          .sort((left, right) => left.due - right.due)[0]
        if (!due) break
        timers.delete(due.id)
        due.run()
        await settle()
      }
      current += ms
      for (;;) {
        const due = [...timers.values()]
          .filter((timer) => timer.due <= current)
          .sort((left, right) => left.due - right.due)[0]
        if (!due) return
        timers.delete(due.id)
        due.run()
        await settle()
      }
    },
  }
}

async function flush(turns = 8): Promise<void> {
  for (let index = 0; index < turns; index += 1) await Promise.resolve()
}

/** Let every pending read, render and identity query settle. */
async function settle(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => { setTimeout(resolve, 0) })
    await flush()
  })
}

function createStorage(): BatchWriteIntentStorage {
  const store = new Map<string, string>()
  return {
    getItem: (key: string): string | null => store.get(key) ?? null,
    setItem: (key: string, value: string): void => { store.set(key, value) },
    removeItem: (key: string): void => { store.delete(key) },
  }
}

const PROFILE: UserProfile = {
  id: ACTOR_ID,
  email: 'actor@example.com',
  role: UserRole.EDITOR,
  display_name: 'Actor',
  created_at: '2026-01-01T00:00:00.000Z',
  force_password_change: false,
  is_active: true,
}

// ---------------------------------------------------------------------------
// The rendered surface: the exact route shape the app uses for a dashboard.
// ---------------------------------------------------------------------------

const mounted = { controller: null as ManagedBatchController | null }

/**
 * The dashboard body: the lane's published state, observed exactly as the
 * production progress region observes the same controller.
 */
function ManagedDashboardSurface({ controller }: { controller: ManagedBatchController }) {
  const subscribe = useCallback((listener: () => void) => controller.subscribe(listener), [controller])
  const getSnapshot = useCallback(() => controller.getSnapshot(), [controller])
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, getSnapshot)
  const view = snapshot.view !== null && snapshot.view.ok ? snapshot.view : null
  return (
    <div data-testid="batch-progress">
      <span data-testid="batch-status">{view?.status ?? 'waiting'}</span>
      <span data-testid="batch-disposed">{String(snapshot.disposed)}</span>
      <span data-testid="batch-observation-stop">{String(snapshot.observation.stop)}</span>
    </div>
  )
}

function LoginPage() {
  return <div data-testid="login-page">Sign in</div>
}

function Application({ controller }: { controller: ManagedBatchController }) {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/dashboard/:id"
        element={(
          <ProtectedRoute>
            <div data-testid="dashboard-route">
              <ManagedDashboardSurface controller={controller} />
            </div>
          </ProtectedRoute>
        )}
      />
      <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
  )
}

function renderApplication(controller: ManagedBatchController) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[DASHBOARD_PATH]}>
        <Application controller={controller} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

/** Mount the guarded route and wait until the identity query stopped loading. */
async function mountApplication(controller: ManagedBatchController): Promise<void> {
  renderApplication(controller)
  await screen.findByTestId('dashboard-route')
}

/**
 * One mounted lane over the REAL batch client and the REAL interceptor.
 *
 * The controller captures the realm's current authority revision, as the host
 * does, and polls with the injected scheduler.
 */
function mountLane(): ManagedBatchController {
  const revision = getAuthenticatedSessionAuthority().revision
  const created = createManagedBatchController({
    api: ingestionBatchApi,
    storage: createStorage(),
    identity: () => ({ actorId: ACTOR_ID, dashboardId: DASHBOARD_ID, sessionRevision: revision }),
    clock: scheduler.now,
    setTimeout: scheduler.setTimeout,
    clearTimeout: scheduler.clearTimeout,
  })
  if (!created.ok) throw new Error('expected an owned lane')
  // The lane validates the draft against the producer's advertised policy (224).
  created.applyCapability({
    status: 'ready',
    policy: {
      maxMembers: 50,
      maxMemberCompressedBytes: 10 * 1024 * 1024,
      maxTotalCompressedBytes: 100 * 1024 * 1024,
      acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
      admissionTimeoutMs: 120_000,
    },
  })
  mounted.controller = created
  return created
}

/** Start and finalize the single-file admission through the real controller. */
async function runAdmission(controller: ManagedBatchController): Promise<void> {
  controller.setFiles([new File(['a,b\n1,2\n'], 'part.csv', { type: 'text/csv' })])
  await act(async () => {
    const started = await controller.start(getAuthenticatedSessionAuthority().revision)
    if (!started.ok) throw new Error(`admission refused: ${JSON.stringify(started)}`)
  })
  await settle()
}

let scheduler: ReturnType<typeof createScheduler>
let server: ReturnType<typeof createServer>

beforeEach(() => {
  sessionStorage.clear()
  mounted.controller = null
  scheduler = createScheduler()
  server = createServer()
  // The production singleton and its interceptor pair stay the ones every
  // module imports; only the wire adapter is doubled.
  axiosInstance.defaults.adapter = server.adapter
  registerIdentityLoader(() => Promise.resolve(PROFILE))
})

afterEach(() => {
  cleanup()
  const lane = mounted.controller
  if (lane !== null && !lane.getSnapshot().disposed) lane.dispose()
  mounted.controller = null
  sessionStorage.clear()
  vi.clearAllMocks()
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// The regression: the same route and lane survive ONE accepted refresh.
// ---------------------------------------------------------------------------

describe('an expired access token during a managed import', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('keeps the route and the lane mounted and polls to terminal after one refresh', async () => {
    // A real, short-lived credential the producer would issue.
    beginAuthenticatedSession(jwt(SHORT_LIFETIME_SECONDS))
    const lane = mountLane()
    await mountApplication(lane)
    expect(screen.queryByTestId('login-page')).not.toBeInTheDocument()

    // The admission runs while the credential is still valid.
    await runAdmission(lane)
    expect(server.writes.map((write) => write.kind)).toEqual(['create', 'upload', 'finalize'])
    expect(server.rejectedReads).toHaveLength(0)

    // Exactly one refresh is accepted by the producer.
    const refreshed = jwt(3600)
    const refresh = vi.fn((): Promise<Token> => Promise.resolve({ access_token: refreshed, token_type: 'bearer' }))
    registerRefreshHandler(refresh)

    // Time passes: the access token the lane holds is now expired.
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + SHORT_LIFETIME_SECONDS * 1000 + 1)
    expect(isTokenExpired(getToken() ?? '')).toBe(true)

    // The next poll goes out with NO expired credential, is refused, is
    // refreshed exactly once and is replayed once by the shared interceptor.
    await scheduler.advance(POLL)
    await settle()

    expect(refresh).toHaveBeenCalledTimes(1)
    expect(server.rejectedReads).toHaveLength(1)
    // The expired credential never left the browser...
    expect(server.rejectedReads[0].authorization).toBeNull()
    // ...and the read was the only refresh opt-in.
    expect(server.rejectedReads[0].skipAuthRefresh).toBe(false)
    const replay = server.reads.find((read) => read.refreshedReplay)
    expect(replay).toBeDefined()
    expect(replay?.authorization).toBe(`Bearer ${refreshed}`)
    expect(getToken()).toBe(refreshed)

    // The guard never saw a null token: the same route stayed mounted.
    expect(screen.getByTestId('dashboard-route')).toBeInTheDocument()
    expect(screen.queryByTestId('login-page')).not.toBeInTheDocument()
    // The lane was never disposed and is still polling.
    expect(screen.getByTestId('batch-disposed').textContent).toBe('false')
    expect(lane.getSnapshot()).toMatchObject({ disposed: false, revoked: false })
    expect(lane.getSnapshot().observation.active).toBe(true)
    expect(lane.getSnapshot().observation.stop).toBeNull()

    // Polling resumes: a further advance dispatches another status read.
    const readsBefore = server.reads.length
    await scheduler.advance(POLL)
    await settle()
    expect(server.reads.length).toBe(readsBefore + 1)

    // Terminal completion renders with no Refresh action and no second write.
    server.setStatus(publishedTerminal())
    await scheduler.advance(POLL)
    await settle()

    expect(screen.getByTestId('batch-status').textContent).toBe(IngestionBatchStatus.COMPLETED)
    expect(screen.getByTestId('batch-observation-stop').textContent).toBe('terminal')
    expect(screen.getByTestId('batch-disposed').textContent).toBe('false')
    expect(screen.queryByRole('button', { name: /refresh/i })).not.toBeInTheDocument()
    expect(lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'terminal' })
    expect(server.writes.map((write) => write.kind)).toEqual(['create', 'upload', 'finalize'])

    clock.mockRestore()
  })
})

// ---------------------------------------------------------------------------
// Every other clear path still ends or fences the session.
// ---------------------------------------------------------------------------

describe('session endings and fences around the refresh', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('ends the session when the refresh is authoritatively refused', async () => {
    beginAuthenticatedSession(jwt(SHORT_LIFETIME_SECONDS))
    const lane = mountLane()
    await mountApplication(lane)
    await runAdmission(lane)

    // A served credential verdict, not a transport fault: the refresh endpoint
    // refuses the presented session.
    const refusal = Object.assign(new Error('refresh refused'), {
      isAxiosError: true,
      response: {
        status: 401, statusText: '', headers: {}, config: {},
        data: { code: 'TOKEN_REVOKED', detail: 'Token has been revoked' },
      },
    })
    const refresh = vi.fn(() => Promise.reject(refusal))
    registerRefreshHandler(refresh)
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + SHORT_LIFETIME_SECONDS * 1000 + 1)
    const location = { href: '/dashboard' }
    Object.defineProperty(window, 'location', { configurable: true, value: location })

    await scheduler.advance(POLL)
    await settle()

    expect(refresh).toHaveBeenCalledTimes(1)
    expect(toast.error).toHaveBeenCalledWith(SESSION_EXPIRED_MESSAGE)
    expect(getToken()).toBeNull()
    expect(location.href).toBe('/login')
    // A terminal refusal ends the guarded session: the real guard sees the
    // cleared credential and leaves the authenticated view.
    expect(screen.getByTestId('login-page')).toBeInTheDocument()
    expect(screen.queryByTestId('dashboard-route')).not.toBeInTheDocument()
    clock.mockRestore()
  })

  it('keeps the guarded view mounted when the refresh fails transiently', async () => {
    beginAuthenticatedSession(jwt(SHORT_LIFETIME_SECONDS))
    const initialToken = getToken()
    const lane = mountLane()
    await mountApplication(lane)
    await runAdmission(lane)

    // A transport failure carries no server verdict, so it must not sign out.
    const refresh = vi.fn(() => Promise.reject(new Error('network unreachable')))
    registerRefreshHandler(refresh)
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + SHORT_LIFETIME_SECONDS * 1000 + 1)
    const location = { href: '/dashboard' }
    Object.defineProperty(window, 'location', { configurable: true, value: location })

    await scheduler.advance(POLL)
    await settle()

    expect(refresh).toHaveBeenCalledTimes(1)
    expect(toast.error).not.toHaveBeenCalled()
    expect(getToken()).toBe(initialToken)
    expect(location.href).toBe('/dashboard')
    // The same route and lane survive: authority is preserved for a retry.
    expect(screen.getByTestId('dashboard-route')).toBeInTheDocument()
    expect(screen.queryByTestId('login-page')).not.toBeInTheDocument()
    expect(screen.getByTestId('batch-disposed').textContent).toBe('false')
    expect(lane.getSnapshot()).toMatchObject({ disposed: false, revoked: false })
    clock.mockRestore()
  })

  it('lets an explicit logout win over a delayed refresh', async () => {
    beginAuthenticatedSession(jwt(SHORT_LIFETIME_SECONDS))
    const lane = mountLane()
    await mountApplication(lane)
    await runAdmission(lane)

    let settleRefresh!: (token: Token) => void
    registerRefreshHandler(() => new Promise<Token>((resolve) => { settleRefresh = resolve }))
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + SHORT_LIFETIME_SECONDS * 1000 + 1)

    await scheduler.advance(POLL)
    await settle()
    expect(lane.getSnapshot().disposed).toBe(false)

    // The user signs out while the refresh is still in flight.
    act(() => { revokeAuthenticatedSession() })
    await settle()
    // The real guard now navigates, and the host unmounts the lane.
    expect(screen.getByTestId('login-page')).toBeInTheDocument()
    expect(screen.queryByTestId('dashboard-route')).not.toBeInTheDocument()
    act(() => { lane.dispose() })
    expect(lane.getSnapshot().disposed).toBe(true)

    // The delayed answer must not resurrect the credential or the session.
    await act(async () => {
      settleRefresh({ access_token: jwt(3600), token_type: 'bearer' })
      await flush()
    })
    expect(getToken()).toBeNull()
    expect(getAuthenticatedSessionAuthority().revoked).toBe(true)
    expect(lane.getSnapshot().revoked).toBe(true)
    expect(screen.queryByTestId('dashboard-route')).not.toBeInTheDocument()

    // A later poll sends nothing under the revoked authority.
    const readsBefore = server.reads.length
    const rejectedBefore = server.rejectedReads.length
    await scheduler.advance(POLL * 5)
    await settle()
    expect(server.reads.length).toBe(readsBefore)
    expect(server.rejectedReads.length).toBe(rejectedBefore)
    clock.mockRestore()
  })

  it('never delivers an old response to a newer actor', async () => {
    beginAuthenticatedSession(jwt(SHORT_LIFETIME_SECONDS))
    const lane = mountLane()
    await mountApplication(lane)
    await runAdmission(lane)

    let settleRefresh!: (token: Token) => void
    registerRefreshHandler(() => new Promise<Token>((resolve) => { settleRefresh = resolve }))
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + SHORT_LIFETIME_SECONDS * 1000 + 1)

    await scheduler.advance(POLL)
    await settle()

    // A new actor takes over before the old refresh answered.
    const newer = jwt(3600, OTHER_ACTOR_ID)
    act(() => { beginAuthenticatedSession(newer) })
    await act(async () => {
      settleRefresh({ access_token: jwt(3600), token_type: 'bearer' })
      await flush()
    })

    // The old owner's answer moved nothing; the newer actor's credential stands.
    expect(getToken()).toBe(newer)
    expect(getAuthenticatedSessionAuthority().revoked).toBe(false)
    // The lane belongs to the superseded authority: it is revoked, not re-fed.
    expect(lane.getSnapshot().revoked).toBe(true)
    const dispatched = server.reads.length + server.rejectedReads.length + server.writes.length
    await scheduler.advance(POLL * 3)
    await settle()
    expect(server.reads.length + server.rejectedReads.length + server.writes.length).toBe(dispatched)
    clock.mockRestore()
  })
})
