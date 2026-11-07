import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../../shared/types/enums'
import type { BatchMemberStatus, BatchStatus } from '../../../../shared/types/ingestionBatch.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
  revokeAuthenticatedSession,
} from '../../../../shared/auth/tokenStore'
import type { BatchWriteIntentStorage } from '../managedBatchPersistence'
import type { BatchViewSuccess } from '../managedBatchState'
import {
  OBSERVATION_LIMITS,
  activeManagedBatchLaneCount,
  createManagedBatchController,
  type ManagedBatchApiPort,
  type ManagedBatchController,
  type ManagedBatchControllerIdentity,
} from '../useManagedBatchController'

// ---------------------------------------------------------------------------
// 016 · observe a known batch safely.
//
// The controller must observe only the ONE batch and ONE session revision it
// owns, with a finite budget and an injected scheduler, and it must never turn
// a missing answer into a server fault — or a server fault into a transport
// problem. Every case below drives the scheduler by hand: no real timer runs.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-1'
const ACTOR_ID = 'actor-1'
const BATCH_ID = 'batch-1'

const POLL = OBSERVATION_LIMITS.pollIntervalMs
const BACKOFF = OBSERVATION_LIMITS.transientBackoffMs

function csv(name: string): File {
  return new File(['a,b\n1,2\n'], name, { type: 'text/csv' })
}

function member(overrides: Partial<BatchMemberStatus> & Pick<BatchMemberStatus, 'id' | 'ordinal'>): BatchMemberStatus {
  return {
    filename: `part-${overrides.ordinal}.csv`,
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.UPLOADED,
    counts: null,
    error: null,
    ...overrides,
  }
}

function status(overrides: Partial<BatchStatus> = {}): BatchStatus {
  return {
    id: BATCH_ID,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.ADMITTING,
    members: [member({ id: 'm-0', ordinal: 0 })],
    uploaded_members: 1,
    prepared_members: 0,
    progress: 10,
    warning_revision: null,
    incoming_dates: [],
    cleanup_status: IngestionCleanupStatus.PENDING,
    cleanup_error: null,
    error: null,
    result: null,
    delivery_uncertain: null,
    ...overrides,
  }
}

function createStorage() {
  const store = new Map<string, string>()
  return {
    store,
    getItem: (key: string): string | null => store.get(key) ?? null,
    setItem: (key: string, value: string): void => { store.set(key, value) },
    removeItem: (key: string): void => { store.delete(key) },
  }
}

/** The published view, asserted to be a success so its fields are readable. */
function batchView(lane: ManagedBatchController): BatchViewSuccess {
  const { view } = lane.getSnapshot()
  if (view === null || !view.ok) throw new Error('expected a published batch view')
  return view
}

/** A transport fault with no response: a network gap or a client timeout. */
function networkFault(code = 'ECONNABORTED'): Error {
  return Object.assign(new Error('Network Error'), { code })
}

/** A server answer: an RFC 9457 problem for the given status. */
function serverFault(statusCode: number, errorCode: string): Error {
  return Object.assign(new Error(`server ${statusCode}`), {
    response: { status: statusCode, data: { code: errorCode, detail: `server ${statusCode}` } },
  })
}

/** A transient server answer that names its own finite retry delay. */
function retryAfterFault(seconds: string): Error {
  return Object.assign(new Error('server 503'), {
    response: {
      status: 503,
      data: { code: 'DEPENDENCY_UNAVAILABLE', detail: 'server 503' },
      headers: { 'retry-after': seconds },
    },
  })
}

/**
 * An injected scheduler. A timer only fires when the case advances the clock
 * to its due time, so nothing depends on wall time and nothing leaks.
 */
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
    /** Fire only the timers due now, yielding to microtasks only (fast path). */
    tick: async (ms: number): Promise<void> => {
      current += ms
      for (;;) {
        const due = [...timers.values()]
          .filter((timer) => timer.due <= current)
          .sort((left, right) => left.due - right.due)[0]
        if (!due) return
        timers.delete(due.id)
        due.run()
        await flush(16)
      }
    },
    /** Every scheduled delay, in scheduling order. */
    delays: (): number[] => [...timers.values()].map((timer) => timer.due - current).sort((a, b) => a - b),
    /**
     * Fire every timer due now or within `ms` of the current time.
     *
     * Due timers run first, then the clock moves; a timer armed during those
     * runs is therefore honoured on the next advance, which is what keeps an
     * unbounded scheduler from looping forever inside one call.
     */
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

type Answer = { kind: 'resolve'; value: BatchStatus } | { kind: 'reject'; error: unknown }

function createApiPort() {
  const calls: string[] = []
  const reads: Array<{
    dashboardId: string
    batchId: string
    sessionRevision: number
    signal?: AbortSignal
    answer: (result: Answer) => void
  }> = []

  const api: ManagedBatchApiPort = {
    create: (_dashboardId, members) => {
      calls.push('create')
      return Promise.resolve(status({
        members: members.map((entry, ordinal) => member({
          id: `m-${ordinal}`,
          ordinal,
          filename: entry.filename,
          extension: entry.extension,
          status: IngestionMemberStatus.DECLARED,
        })),
        uploaded_members: 0,
      }))
    },
    uploadMember: (_dashboardId, batchId) => {
      calls.push('upload')
      return Promise.resolve(status({ id: batchId }))
    },
    finalize: (_dashboardId, batchId) => {
      calls.push('finalize')
      return Promise.resolve(status({ id: batchId, status: IngestionBatchStatus.QUEUED }))
    },
    getStatus: (dashboardId, batchId, options) => {
      calls.push('getStatus')
      // The pending answer is kept out of the returned promise chain so a
      // case that rejects it before awaiting never reports an unhandled
      // rejection; the read itself settles through `settleRead`.
      const pending = new Promise<BatchStatus>((resolve, reject) => {
        let settled = false
        const settle = (result: Answer): void => {
          if (settled) return
          settled = true
          if (result.kind === 'resolve') resolve(result.value)
          else reject(result.error instanceof Error ? result.error : new Error(String(result.error)))
        }
        reads.push({
          dashboardId,
          batchId,
          sessionRevision: options.sessionRevision,
          signal: options.signal,
          answer: settle,
        })
        options.signal?.addEventListener('abort', () => {
          settle({ kind: 'reject', error: networkFault('ERR_CANCELED') })
        })
      })
      pending.catch(() => undefined)
      return pending
    },
    load: (_dashboardId, batchId) => {
      calls.push('load')
      return Promise.resolve(status({ id: batchId }))
    },
    cancel: (_dashboardId, batchId) => {
      calls.push('cancel')
      return Promise.resolve(status({ id: batchId, status: IngestionBatchStatus.CANCELLED }))
    },
    clearData: (dashboardId) => {
      calls.push('clear')
      return Promise.resolve({
        dashboard_id: dashboardId,
        data_state: {
          published_revision: null,
          reset_epoch: 1,
          published_contract_fingerprint: null,
          status: 'empty',
        },
      })
    },
  }
  return { api, calls, reads }
}

/** Drain the microtask queue so a settled read publishes before a check. */
async function flush(turns = 8): Promise<void> {
  for (let index = 0; index < turns; index += 1) await Promise.resolve()
}

/** Let independent awaiting chains settle without firing an injection timer. */
async function settle(): Promise<void> {
  await new Promise((resolve) => { setTimeout(resolve, 0) })
  await flush()
}

function currentIdentity(overrides: Partial<ManagedBatchControllerIdentity> = {}): ManagedBatchControllerIdentity {
  return {
    actorId: ACTOR_ID,
    dashboardId: DASHBOARD_ID,
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    ...overrides,
  }
}

/** Observation spans real async reads, so every suite gets a generous bound. */
const SUITE_TIMEOUT_MS = 30_000

let storage: BatchWriteIntentStorage
let live: ManagedBatchController[] = []

function createLane(options: { api?: ReturnType<typeof createApiPort>; scheduler?: ReturnType<typeof createScheduler> } = {}) {
  const api = options.api ?? createApiPort()
  const scheduler = options.scheduler ?? createScheduler()
  const controller = createManagedBatchController({
    api: api.api,
    storage,
    identity: () => currentIdentity(),
    clock: scheduler.now,
    setTimeout: scheduler.setTimeout,
    clearTimeout: scheduler.clearTimeout,
  })
  if (!controller.ok) throw new Error('expected an owned lane')
  live.push(controller)
  return { lane: controller, api, scheduler, reads: 0 }
}

/**
 * A lane that already owns a known batch, as after one successful admission.
 *
 * `reads` is the number of status reads the admission itself made; a case
 * indexes its own reads from there, so `api.reads[owned.reads]` is the first
 * read of the case's own observation.
 */
async function ownedBatch() {
  const created = createLane()
  created.lane.setFiles([csv('part.csv')])
  const started = await created.lane.start(REVISION())
  expect(started.ok).toBe(true)
  // The cases below start from the admission's settled, non-terminal view.
  expect(created.lane.getSnapshot().view).toMatchObject({ ok: true, terminal: false })
  created.api.calls.length = 0
  return { ...created, reads: created.api.reads.length }
}

const REVISION = (): number => getAuthenticatedSessionAuthority().revision

beforeEach(() => {
  storage = createStorage()
  beginAuthenticatedSession(undefined)
  live = []
})

afterEach(() => {
  for (const lane of live) lane.dispose()
  live = []
  expect(activeManagedBatchLaneCount()).toBe(0)
  vi.restoreAllMocks()
})

describe('observeKnownBatch', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('reads immediately, then polls every two seconds until the batch is terminal', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned

    const observation = lane.observeKnownBatch(REVISION())
    expect(api.calls).toEqual(['getStatus'])

    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await observation
    expect(scheduler.delays()).toEqual([POLL])
    expect(lane.getSnapshot().observation.active).toBe(true)

    await scheduler.advance(POLL)
    expect(api.calls).toEqual(['getStatus', 'getStatus'])
    api.reads[owned.reads + 1].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.PREPARING }) })
    await flush()

    await scheduler.advance(POLL)
    api.reads[owned.reads + 2].answer({
      kind: 'resolve',
      value: status({ status: IngestionBatchStatus.COMPLETED, progress: 100 }),
    })
    await flush()

    // A terminal status ends observation: no further timer and no further read.
    expect(scheduler.delays()).toEqual([])
    expect(lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'terminal' })
    await scheduler.advance(POLL * 10)
    expect(api.calls).toEqual(['getStatus', 'getStatus', 'getStatus'])
  })

  it('keeps every read scoped to the owned batch, dashboard and revision', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned

    void lane.observeKnownBatch(REVISION())
    await settle()
    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await flush()

    expect(api.reads[0]).toMatchObject({
      batchId: BATCH_ID,
      dashboardId: DASHBOARD_ID,
      sessionRevision: REVISION(),
    })
    await scheduler.advance(POLL)
    expect(api.reads[1].batchId).toBe(BATCH_ID)
  })

  it('refuses to observe when the lane owns no batch (the id stays explicitly unknown)', async () => {
    const { lane, api } = createLane()

    await expect(lane.observeKnownBatch(REVISION())).resolves.toEqual({ ok: false, reason: 'zero_owner' })
    expect(api.calls).toEqual([])
    expect(lane.getSnapshot().batchId).toBeNull()
    expect(lane.getSnapshot().observation.active).toBe(false)
  })

  it('refuses observation under a revision the lane does not own', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned
    beginAuthenticatedSession('token-2')

    await expect(lane.observeKnownBatch(REVISION())).resolves.toEqual({ ok: false, reason: 'stale_session' })
    expect(api.calls).toEqual([])
  })
})

describe('foreground coalescing', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('coalesces one reopen and one focus into a single read', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned

    lane.setVisible(false)
    lane.setVisible(true)
    lane.focus()
    lane.setVisible(true)
    lane.focus()

    expect(api.calls).toEqual(['getStatus'])
    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await flush()
    expect(api.calls).toEqual(['getStatus'])
    lane.dispose()
    await scheduler.advance(POLL)
  })

  it('sends nothing on a foreground event while the batch is terminal history', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()
    api.reads[owned.reads].answer({
      kind: 'resolve',
      value: status({ status: IngestionBatchStatus.COMPLETED, progress: 100 }),
    })
    await flush()
    api.calls.length = 0

    lane.setVisible(false)
    lane.setVisible(true)
    lane.focus()

    expect(api.calls).toEqual([])
    expect(batchView(lane).terminal).toBe(true)
  })

  it('sends nothing on a foreground event while a read is already in flight', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned

    void lane.refreshStatus(REVISION())
    await flush()
    expect(api.calls).toEqual(['getStatus'])

    lane.setVisible(true)
    lane.focus()
    expect(api.calls).toEqual(['getStatus'])

    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await flush()
  })

  it('pauses the poll loop while hidden and resumes on one reopen', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()
    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await flush()

    lane.setVisible(false)
    expect(scheduler.delays()).toEqual([])
    await scheduler.advance(POLL * 5)
    expect(api.calls).toEqual(['getStatus'])

    lane.setVisible(true)
    expect(api.calls).toEqual(['getStatus', 'getStatus'])
    api.reads[owned.reads + 1].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.PREPARING }) })
    await flush()
    expect(scheduler.delays()).toEqual([POLL])
  })
})

describe('transport failure versus a server-reported FAILED status', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('backs off 2 s, 5 s then 10 s and pauses, without collapsing into FAILED', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    expect(BACKOFF).toEqual([2_000, 5_000, 10_000])

    void lane.observeKnownBatch(REVISION())
    await settle()

    for (const [rung, delay] of BACKOFF.entries()) {
      api.reads[owned.reads + rung].answer({ kind: 'reject', error: networkFault() })
      await settle()
      // The last published view is kept: a transport gap never becomes a
      // server-reported FAILED, and it may still heal or stay unknown.
      expect(lane.getSnapshot().view).toMatchObject({ ok: true, status: IngestionBatchStatus.QUEUED, terminal: false })
      expect(['transport_unknown', 'transient']).toContain(lane.getSnapshot().observation.signal)
      if (rung < BACKOFF.length - 1) expect(scheduler.delays()).toEqual([delay])
      await scheduler.advance(delay)
    }

    // The fourth consecutive transient has no rung left and pauses for real.
    api.reads[owned.reads + 3].answer({ kind: 'reject', error: networkFault() })
    await settle()
    expect(lane.getSnapshot().observation).toMatchObject({
      active: false,
      stop: 'transient_exhausted',
      signal: 'transport_unknown',
      retries: 3,
    })
    expect(batchView(lane).status).toBe(IngestionBatchStatus.QUEUED)
    expect(lane.getSnapshot().fault).toBeNull()
    expect(scheduler.delays()).toEqual([])
    await scheduler.advance(60_000)
    expect(api.calls).toHaveLength(4)
  })

  it('resets the transient budget after one healthy read', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()

    api.reads[owned.reads].answer({ kind: 'reject', error: networkFault() })
    await settle()
    expect(lane.getSnapshot().observation).toMatchObject({ retries: 1, signal: 'transient' })
    await scheduler.advance(BACKOFF[0])
    api.reads[owned.reads + 1].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()
    expect(lane.getSnapshot().observation).toMatchObject({ retries: 0, signal: 'healthy' })

    await scheduler.advance(POLL)
    api.reads[owned.reads + 2].answer({ kind: 'reject', error: networkFault('ETIMEDOUT') })
    await settle()
    expect(lane.getSnapshot().observation).toMatchObject({ retries: 1, signal: 'transient' })
  })

  it('honours a finite Retry-After up to 30 seconds', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()

    api.reads[owned.reads].answer({ kind: 'reject', error: retryAfterFault('20') })
    await settle()
    expect(lane.getSnapshot().observation.retries).toBe(1)
    expect(lane.getSnapshot().observation.signal).toBe('transient')
    expect(scheduler.delays()).toEqual([20_000])
    await scheduler.advance(20_000)

    api.reads[owned.reads + 1].answer({ kind: 'reject', error: retryAfterFault('120') })
    await settle()
    // Above the 30-second ceiling the header is ignored and the ladder keeps
    // its fixed third rung; retries are counted once per transient read.
    expect(lane.getSnapshot().observation.retries).toBe(2)
  })

  it('publishes a FAILED status as authoritative failure with no retry and no transport fault', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()

    api.reads[owned.reads].answer({
      kind: 'resolve',
      value: status({
        status: IngestionBatchStatus.FAILED,
        error: { code: 'VALIDATION_ERROR', detail: 'The source file is invalid.' },
      }),
    })
    await flush()

    const snapshot = lane.getSnapshot()
    expect(snapshot.view).toMatchObject({ status: IngestionBatchStatus.FAILED, code: 'failed', terminal: true })
    expect(snapshot.observation).toMatchObject({ signal: 'healthy', stop: 'terminal', active: false })
    expect(snapshot.fault).toBeNull()
    expect(scheduler.delays()).toEqual([])
    await scheduler.advance(POLL * 3)
    expect(api.calls).toEqual(['getStatus'])
  })
})

describe('bounded reconciliation', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('stops polling at the hard 300-read cap even while the batch stays healthy', async () => {
    expect(OBSERVATION_LIMITS.maxPollReads).toBe(300)
    expect(OBSERVATION_LIMITS.pollBudgetMs).toBe(900_000)
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned

    void lane.observeKnownBatch(REVISION())
    await settle()
    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()

    // Every poll answers healthy; after the cap the loop pauses instead of
    // scheduling read 301. Each answer settles through the microtask queue,
    // so 300 reads stay far below one real second.
    for (let read = 1; read < OBSERVATION_LIMITS.maxPollReads; read += 1) {
      await scheduler.tick(POLL)
      api.reads[owned.reads + read].answer({
        kind: 'resolve',
        value: status({ status: IngestionBatchStatus.PREPARING }),
      })
      await Promise.resolve()
    }
    await settle()

    expect(api.calls).toHaveLength(OBSERVATION_LIMITS.maxPollReads)
    expect(scheduler.delays()).toEqual([])
    expect(lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'budget' })
    await scheduler.advance(POLL * 5)
    expect(api.calls).toHaveLength(OBSERVATION_LIMITS.maxPollReads)
  })

  it('allows at most three status GETs in 45 seconds for an uncertain write', async () => {
    const { lane, scheduler } = createLane()
    expect(OBSERVATION_LIMITS.uncertainReads).toBe(3)
    expect(OBSERVATION_LIMITS.uncertainWindowMs).toBe(45_000)

    expect([1, 2, 3].map(() => lane.afterUncertainWrite())).toEqual([true, true, true])
    expect(lane.afterUncertainWrite()).toBe(false)
    expect(lane.uncertainReadsRemaining()).toBe(0)

    await scheduler.advance(45_000)
    expect(lane.uncertainReadsRemaining()).toBe(3)
  })

  it('counts the reads of an uncertain refresh against the three-read budget', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned
    expect(lane.beginUncertainWrite(REVISION())).toBe(true)
    expect(lane.uncertainReadsRemaining()).toBe(3)

    for (let index = 0; index < 3; index += 1) {
      const command = lane.refreshStatus(REVISION())
      await flush()
      api.reads[owned.reads + index].answer({ kind: 'reject', error: networkFault() })
      await expect(command).resolves.toMatchObject({ ok: false })
      await settle()
      expect(lane.uncertainReadsRemaining()).toBe(2 - index)
    }

    await expect(lane.refreshStatus(REVISION())).resolves.toEqual({ ok: false, reason: 'budget' })
    await settle()
    expect(api.calls).toHaveLength(3)
  })
})

describe('lost responses and lost requests', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('surfaces transport_unknown (not FAILED) when a read times out, and replays nothing', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned

    const read = lane.refreshStatus(REVISION())
    await flush()
    api.reads[owned.reads].answer({ kind: 'reject', error: networkFault('ECONNABORTED') })
    await expect(read).resolves.toMatchObject({ ok: false, reason: 'timeout' })

    const snapshot = lane.getSnapshot()
    expect(snapshot.observation.signal).toBe('transport_unknown')
    expect(batchView(lane).status).toBe(IngestionBatchStatus.QUEUED)
    expect(batchView(lane).terminal).toBe(false)
    expect(api.calls).toEqual(['getStatus'])
    await scheduler.advance(60_000)
    expect(api.calls).toEqual(['getStatus'])
  })

  it('never resends a read that was aborted before it answered', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned

    const read = lane.refreshStatus(REVISION())
    await flush()
    expect(api.calls).toEqual(['getStatus'])
    lane.abortObservation()
    await expect(read).resolves.toMatchObject({ ok: false, reason: 'aborted' })
    expect(api.calls).toEqual(['getStatus'])
  })
})

describe('stale results and pause conditions', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('does not publish a read from a superseded operation', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned

    const first = lane.refreshStatus(REVISION())
    await flush()
    const second = lane.refreshStatus(REVISION())
    await flush()
    expect(api.calls).toEqual(['getStatus', 'getStatus'])

    api.reads[owned.reads].answer({
      kind: 'resolve',
      value: status({ status: IngestionBatchStatus.COMPLETED, progress: 100 }),
    })
    await expect(first).resolves.toMatchObject({ ok: false })
    expect(batchView(lane).status).toBe(IngestionBatchStatus.QUEUED)

    api.reads[owned.reads + 1].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await expect(second).resolves.toMatchObject({ ok: true })
    expect(batchView(lane).status).toBe(IngestionBatchStatus.QUEUED)
  })

  it('does not publish a same-generation read that settles after a newer one', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned

    void lane.refreshStatus(REVISION())
    await flush()
    void lane.refreshStatus(REVISION())
    await flush()

    api.reads[owned.reads + 1].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.PREPARING, generation: 1 }) })
    await flush()
    expect(batchView(lane).status).toBe(IngestionBatchStatus.PREPARING)

    api.reads[owned.reads].answer({
      kind: 'resolve',
      value: status({ status: IngestionBatchStatus.COMPLETED, generation: 1, progress: 100 }),
    })
    await flush()
    expect(batchView(lane).status).toBe(IngestionBatchStatus.PREPARING)
  })

  it.each([
    ['not_found', 404, 'NOT_FOUND'],
    ['forbidden', 403, 'PERMISSION_DENIED'],
  ] as const)('pauses observation on a %s answer without inventing a status', async (kind, httpStatus, code) => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()

    api.reads[owned.reads].answer({ kind: 'reject', error: serverFault(httpStatus, code) })
    await flush()

    const snapshot = lane.getSnapshot()
    expect(snapshot.observation).toMatchObject({ active: false, stop: kind, signal: null })
    expect(snapshot.fault?.kind).toBe(kind)
    expect(batchView(lane).status).toBe(IngestionBatchStatus.QUEUED)
    expect(scheduler.delays()).toEqual([])
  })

  it('pauses observation and revokes the lane on a 401 answer', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()

    api.reads[owned.reads].answer({ kind: 'reject', error: serverFault(401, 'UNAUTHORIZED') })
    await settle()

    // A 401 pauses observation for this run; the shared authority, not this
    // lane, owns the logout that then releases it. Nothing is retried.
    expect(lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'forbidden' })
    expect(lane.getSnapshot().fault?.kind).toBe('unknown')
    expect(scheduler.delays()).toEqual([])
    await scheduler.advance(POLL * 5)
    expect(api.calls).toEqual(['getStatus'])
    expect(api.calls.filter((call) => call === 'cancel')).toHaveLength(0)
  })

  it('stops the whole observation when the authority revision is revoked', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()
    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await flush()

    revokeAuthenticatedSession()

    expect(lane.getSnapshot().revoked).toBe(true)
    expect(scheduler.delays()).toEqual([])
    expect(lane.getSnapshot().observation.stop).toBe('revoked')
    expect(api.calls).toEqual(['getStatus'])
  })

  it('stops observation when the lane is disposed', async () => {
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned
    void lane.observeKnownBatch(REVISION())
    await settle()
    api.reads[owned.reads].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await flush()

    lane.dispose()

    expect(scheduler.delays()).toEqual([])
    expect(lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'disposed' })
    await scheduler.advance(POLL * 3)
    expect(api.calls).toEqual(['getStatus'])
  })
})
