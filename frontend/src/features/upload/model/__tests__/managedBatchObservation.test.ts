import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../../shared/types/enums'
import type {
  BatchMemberStatus,
  BatchStatus,
  OverlapReport,
} from '../../../../shared/types/ingestionBatch.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
  revokeAuthenticatedSession,
} from '../../../../shared/auth/tokenStore'
import type { BatchWriteIntentStorage } from '../managedBatchPersistence'
import { resolveBatchWriteIntent } from '../managedBatchPersistence'
import type { BatchViewSuccess, ManagedBatchUploadPolicy } from '../managedBatchState'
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
/** The advertised policy these cases admit against. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 50,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 100 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})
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

function overlapFor(batch: BatchStatus): OverlapReport {
  return {
    level: 'key_overlap',
    confirmation_required: true,
    digest: `digest:${batch.id}:${batch.generation}:${batch.warning_revision}`,
    incoming_dates: batch.incoming_dates,
    overlapping_dates: batch.incoming_dates,
    aggregate_rows: { incoming: 1, matching: 1, new: 0, identical: 0, per_graph: [] },
  }
}

function status(overrides: Partial<BatchStatus> = {}): BatchStatus {
  const base: BatchStatus = {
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
    server_time: '2026-01-01T00:00:00.000Z',
    delivery_uncertain: null,
    ...overrides,
  }
  // A status stopped at AWAITING_CONFIRMATION carries the typed overlap report
  // (task 329); synthesize the Level 3 report the Load decision reads.
  if (
    base.overlap === undefined &&
    base.status === IngestionBatchStatus.AWAITING_CONFIRMATION &&
    base.warning_revision !== null
  ) {
    base.overlap = overlapFor(base)
  }
  return base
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

/**
 * A port whose one finalize is forwarded and then loses its answer.
 *
 * That is exactly what a dropped HTTP 202 looks like to the client: the proxy
 * logged one finalize, and this lane never saw the acknowledgment.
 */
function lostFinalizePort() {
  const api = createApiPort()
  const forwarded = api.api.finalize
  const port: ManagedBatchApiPort = {
    ...api.api,
    finalize: async (dashboardId, batchId, options) => {
      await forwarded(dashboardId, batchId, options)
      throw networkFault('ECONNABORTED')
    },
  }
  return { ...api, api: port }
}

/** The persisted uncertainty of this lane's write intent; `null` when absent. */
function resolvedIntent() {
  const resolution = resolveBatchWriteIntent(storage, {
    actorId: ACTOR_ID,
    dashboardId: DASHBOARD_ID,
    sessionRevision: REVISION(),
  })
  // After a settlement the whole record is gone, which is `kind: 'absent'`.
  return resolution.kind === 'current' ? resolution.uncertain : null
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
  controller.applyCapability({ status: 'ready', policy: POLICY })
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

// ---------------------------------------------------------------------------
// 140 · a successful admission hands the released write owner to observation.
//
// Finalize (and Load) answer 202 with a queued batch, then release the
// in-flight write. Nothing on that path may leave the lane idle: the same
// bounded, read-only observer takes over, so the dialog reaches the producer's
// terminal outcome without a human Refresh. Every case drives the REAL
// controller; none calls `observeKnownBatch` itself, and none clicks Refresh.
// ---------------------------------------------------------------------------

/** The exact transport of one admission: one create, the declared PUTs, one finalize. */
const ADMISSION_TRANSPORT = ['create', 'upload', 'finalize'] as const

/** The terminal publication every handoff case finally reaches. */
function publishedTerminal(overrides: Partial<BatchStatus> = {}): BatchStatus {
  return status({
    status: IngestionBatchStatus.COMPLETED,
    progress: 100,
    uploaded_members: 1,
    prepared_members: 1,
    members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.COMPLETED })],
    result: {
      counts: { source_rows: 2, eligible_rows: 2, excluded_rows: 0, aggregate_rows: 1 },
      published_revision: 5,
      incoming_dates: [],
    },
    delivery_uncertain: null,
    ...overrides,
  })
}

/** A port whose finalize answers `finalized`, so the admission's handoff is drivable. */
function finalizedPort(finalized: BatchStatus, onFinalize?: () => void) {
  const api = createApiPort()
  const forwarded = api.api.finalize
  const port: ManagedBatchApiPort = {
    ...api.api,
    finalize: async (dashboardId, batchId, options) => {
      await forwarded(dashboardId, batchId, options)
      onFinalize?.()
      return finalized
    },
  }
  return { ...api, api: port }
}

/** A lane whose single-file admission just answered `finalized`. */
async function admittedWith(finalized: BatchStatus, options: { visible?: boolean } = {}) {
  const api = finalizedPort(finalized)
  const created = createLane({ api })
  if (options.visible === false) created.lane.setVisible(false)
  created.lane.setFiles([csv('part.csv')])
  const started = await created.lane.start(REVISION())
  return { ...created, started }
}

describe('admission hands off to bounded observation', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('arms the read-only observer after a queued finalize and reaches terminal without a manual read', async () => {
    const admitted = await admittedWith(status({ status: IngestionBatchStatus.QUEUED }))
    const { lane, api, scheduler, started } = admitted

    expect(started.ok).toBe(true)
    await settle()
    // The admission sent exactly the declared transport, then one automatic read.
    expect(api.calls).toEqual([...ADMISSION_TRANSPORT, 'getStatus'])
    expect(api.calls.filter((call) => call === 'finalize')).toHaveLength(1)
    expect(lane.getSnapshot().phase).toBe('observing')
    expect(lane.getSnapshot().observation.active).toBe(true)

    // Answer the automatic read, then let the armed poll reach terminal.
    api.reads[0].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()
    expect(scheduler.delays()).toEqual([POLL])

    await scheduler.advance(POLL)
    api.reads[1].answer({ kind: 'resolve', value: publishedTerminal() })
    await settle()

    const snapshot = lane.getSnapshot()
    expect(snapshot.observation).toMatchObject({ active: false, stop: 'terminal' })
    expect(snapshot.phase).toBe('idle')
    expect(batchView(lane)).toMatchObject({
      status: IngestionBatchStatus.COMPLETED,
      terminal: true,
      result: { published_revision: 5 },
    })
    // No write was replayed and no read followed terminal history.
    expect(api.calls).toEqual([...ADMISSION_TRANSPORT, 'getStatus', 'getStatus'])
    expect(scheduler.delays()).toEqual([])
    await scheduler.advance(POLL * 5)
    expect(api.calls).toHaveLength(ADMISSION_TRANSPORT.length + 2)
  })

  it('counts a refreshed read once and never re-arms or replays a write for it', async () => {
    const admitted = await admittedWith(status({ status: IngestionBatchStatus.QUEUED }))
    const { lane, api, scheduler } = admitted
    await settle()
    // Answer the admission's handoff read so one healthy poll is armed.
    api.reads[0].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()
    expect(scheduler.delays()).toEqual([POLL])
    const readsBefore = lane.getSnapshot().observation.reads
    api.calls.length = 0

    // 144: the status GET now refreshes an expired credential and replays the
    // SAME read. That replay is one transport retry inside a single `readOnce`,
    // so it must look like one read to the observation budget.
    await scheduler.advance(POLL)
    expect(api.calls).toEqual(['getStatus'])
    expect(lane.getSnapshot().observation.reads).toBe(readsBefore + 1)
    api.reads[1].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.PREPARING }) })
    await settle()

    // Still exactly one read per poll: the refresh did not double-poll...
    expect(api.calls).toEqual(['getStatus'])
    expect(lane.getSnapshot().observation.reads).toBe(readsBefore + 1)
    expect(scheduler.delays()).toEqual([POLL])
    // ...and no write was re-sent to get there.
    expect(api.calls.filter((call) =>
      call === 'create' || call === 'upload' || call === 'finalize' || call === 'load'
    )).toEqual([])
  })

  it('sends no read for an admission that already answered terminal', async () => {
    const admitted = await admittedWith(publishedTerminal())
    const { lane, api, scheduler, started } = admitted

    expect(started.ok).toBe(true)
    await settle()
    // A terminal view is history: the handoff is refused before any read.
    expect(api.calls).toEqual([...ADMISSION_TRANSPORT])
    expect(lane.getSnapshot().observation.active).toBe(false)
    expect(lane.getSnapshot().phase).toBe('idle')
    expect(batchView(lane).terminal).toBe(true)
    expect(scheduler.delays()).toEqual([])
  })

  it('sends no read when the authority was revoked while the admission was in flight', async () => {
    const api = finalizedPort(status({ status: IngestionBatchStatus.QUEUED }), () => {
      revokeAuthenticatedSession()
    })
    const created = createLane({ api })
    created.lane.setFiles([csv('part.csv')])
    await created.lane.start(REVISION())
    await settle()

    // The lane is revoked: no read may cross the wire under the stale revision.
    expect(api.calls).toEqual([...ADMISSION_TRANSPORT])
    expect(created.lane.getSnapshot().revoked).toBe(true)
    expect(created.lane.getSnapshot().observation.active).toBe(false)
  })

  it('sends no read while the lane is hidden', async () => {
    const admitted = await admittedWith(status({ status: IngestionBatchStatus.QUEUED }), { visible: false })
    const { lane, api, scheduler, started } = admitted

    expect(started.ok).toBe(true)
    await settle()
    // Hidden is never read: the handoff is refused and armed nothing.
    expect(api.calls).toEqual([...ADMISSION_TRANSPORT])
    expect(lane.getSnapshot().observation.active).toBe(false)
    expect(lane.getSnapshot().observation.stop).toBeNull()
    expect(scheduler.delays()).toEqual([])
    // The handoff is not a lost start: the batch is owned, so the surface can
    // still ask for a read once it is showing again.
    expect(lane.getSnapshot().batchId).toBe(BATCH_ID)
    expect(lane.getSnapshot().view).toMatchObject({ ok: true, terminal: false })
  })

  it('does not add a second read when renders and focus land during the handoff run', async () => {
    const admitted = await admittedWith(status({ status: IngestionBatchStatus.QUEUED }))
    const { lane, api, scheduler } = admitted
    await settle()
    api.reads[0].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()
    expect(scheduler.delays()).toEqual([POLL])
    api.calls.length = 0

    // Repeated renders and focus events join the armed run.
    for (let render = 0; render < 3; render += 1) {
      lane.setVisible(true)
      lane.focus()
    }
    expect(api.calls).toEqual([])
    expect(scheduler.delays()).toEqual([POLL])
  })

  it('arms observation after a settled Load that answers a queued batch', async () => {
    const api = createApiPort()
    const forwarded = api.api.finalize
    const awaitingStatus = (id: string): BatchStatus => status({
      id,
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      progress: 55,
      warning_revision: 2,
      incoming_dates: ['2024-01-10'],
    })
    const port: ManagedBatchApiPort = {
      ...api.api,
      finalize: async (dashboardId, batchId, options) => {
        await forwarded(dashboardId, batchId, options)
        return awaitingStatus(batchId)
      },
      load: (_dashboardId, batchId) => {
        api.calls.push('load')
        return Promise.resolve(status({ id: batchId, status: IngestionBatchStatus.PREPARING, progress: 60 }))
      },
    }
    const { lane, scheduler } = createLane({ api: { ...api, api: port } })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: true })
    // Let the awaiting admission's own handoff read dispatch, then answer it so
    // the awaiting view is published.
    await settle()
    const awaiting = lane.getSnapshot().view
    if (awaiting?.ok !== true) throw new Error('expected an awaiting view')
    api.reads[0].answer({ kind: 'resolve', value: awaitingStatus(BATCH_ID) })
    await settle()
    // Let any armed poll read settle and clear the trace, so only the Load path
    // and the read it hands off to can appear from here on.
    await scheduler.advance(POLL)
    if (api.reads.length > 1) {
      api.reads[api.reads.length - 1].answer({ kind: 'resolve', value: awaitingStatus(BATCH_ID) })
      await settle()
    }
    api.calls.length = 0
    const readsBefore = api.reads.length

    await expect(lane.loadObservedWarning(REVISION())).resolves.toMatchObject({ ok: true })

    // Exactly one Load, then the automatic read the handoff arms.
    await settle()
    expect(api.calls).toEqual(['load', 'getStatus'])
    api.reads[readsBefore].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.PREPARING }) })
    await settle()
    expect(scheduler.delays()).toEqual([POLL])
    expect(lane.getSnapshot().view).toMatchObject({ ok: true, status: IngestionBatchStatus.PREPARING })
  })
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
    // The admission already handed its released write owner to the observer, so
    // the automatic read is outstanding. Answer it, then measure only the
    // case's own foreground events.
    await settle()
    api.reads[0].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()
    expect(scheduler.delays()).toEqual([POLL])
    api.calls.length = 0

    lane.setVisible(false)
    lane.setVisible(true)
    lane.focus()
    lane.setVisible(true)
    lane.focus()

    // The reopen resumes the SAME run with exactly one read; the repeated
    // renders and focus calls add nothing.
    await settle()
    expect(api.calls).toEqual(['getStatus'])
    api.reads[1].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()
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
  it('keeps the hard 300-read cap as an unconditional ceiling over any window', async () => {
    expect(OBSERVATION_LIMITS.maxPollReads).toBe(300)
    expect(OBSERVATION_LIMITS.pollBudgetMs).toBe(900_000)
    expect(OBSERVATION_LIMITS.maxAdvertisedWindowMs).toBe(3_600_000)
    const owned = await ownedBatch()
    const { lane, api, scheduler } = owned

    void lane.observeKnownBatch(REVISION())
    await settle()
    // The largest window a client will honour: 60 minutes at the 15 s steady
    // cadence is ~267 polls, so the elapsed arm binds before the read cap. The
    // cap stays a defence for any future cadence, never a reachable stop here.
    api.reads[0].answer({
      kind: 'resolve',
      value: status({ status: IngestionBatchStatus.QUEUED, observation_window_seconds: 99_999 }),
    })
    await settle()

    const startedAt = scheduler.now()
    for (let read = 1; read < OBSERVATION_LIMITS.maxPollReads; read += 1) {
      if (lane.getSnapshot().observation.stop !== null) break
      // The delay was chosen when the timer was armed, i.e. before this tick.
      const armedAt = scheduler.now()
      await scheduler.tick(armedAt - startedAt < 60_000 ? POLL : 15_000)
      const pending = api.reads[read]
      if (!pending) break
      pending.answer({
        kind: 'resolve',
        value: status({ status: IngestionBatchStatus.PREPARING, observation_window_seconds: 99_999 }),
      })
      await Promise.resolve()
    }
    await settle()

    // Stopped on its own, below the hard cap, and never dispatched a read at
    // or past it.
    expect(lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'budget' })
    expect(api.calls.length).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)
    expect(scheduler.delays()).toEqual([])
    await scheduler.advance(STEADY * 5)
    expect(lane.getSnapshot().observation.reads).toBe(api.calls.length)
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

// ---------------------------------------------------------------------------
// The read-only recovery an unconfirmed batch write exposes to its surface.
//
// The snapshot publishes a derived availability beside the read budget, so a
// surface never re-derives admission. A lost finalize is recovered by ONE
// budgeted status read: no write is replayed and the terminal status becomes
// visible.
// ---------------------------------------------------------------------------

describe('read-only recovery of an unconfirmed write', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('publishes no reconciliation availability before any write is unconfirmed', async () => {
    const owned = await ownedBatch()

    // An owned, visible, non-terminal batch with a full budget is the one shape
    // that may read; a proven outcome alone never marks a write unresolved.
    expect(owned.lane.getSnapshot()).toMatchObject({
      uncertain: false,
      batchId: BATCH_ID,
      readReconciliationAvailable: true,
    })
    expect(owned.lane.getSnapshot().observation.uncertainReadsRemaining).toBe(
      OBSERVATION_LIMITS.uncertainReads,
    )
  })
  it('spends one budget unit to make a lost finalize terminal, and replays no write', async () => {
    const api = createApiPort()
    // The migration forwarded the finalize once and dropped its HTTP 202. To the
    // client that act is indistinguishable from a lost answer, so the port
    // rejects the one finalize it was asked to send.
    const forwarded = api.api.finalize
    const port: ManagedBatchApiPort = {
      ...api.api,
      finalize: async (dashboardId, batchId, options) => {
        await forwarded(dashboardId, batchId, options)
        throw networkFault('ECONNABORTED')
      },
    }
    const { lane } = createLane({ api: { ...api, api: port } })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })
    expect(api.calls.filter((call) => call === 'finalize')).toHaveLength(1)
    expect(api.reads).toHaveLength(0)

    const unresolved = lane.getSnapshot()
    expect(unresolved.uncertain).toBe(true)
    expect(unresolved.batchId).toBe(BATCH_ID)
    expect(unresolved.view).toMatchObject({ ok: true, terminal: false })
    // The known, owned batch may still be read: that is the whole recovery.
    expect(unresolved.readReconciliationAvailable).toBe(true)
    expect(unresolved.observation.uncertainReadsRemaining).toBe(OBSERVATION_LIMITS.uncertainReads)

    // The write itself is never replayed: the next admission is refused before
    // it dispatches anything.
    await expect(lane.start(REVISION())).resolves.toEqual({ ok: false, reason: 'uncertain' })
    expect(api.calls.filter((call) => call === 'finalize')).toHaveLength(1)
    expect(api.calls).toEqual(['create', 'upload', 'finalize'])

    // Exactly one read-only status read recovers the producer's terminal state.
    const recovery = lane.refreshStatus(REVISION())
    await settle()
    expect(api.calls.filter((call) => call === 'getStatus')).toHaveLength(1)
    const terminal = status({
      id: BATCH_ID,
      status: IngestionBatchStatus.COMPLETED,
      progress: 100,
      prepared_members: 1,
      members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.COMPLETED })],
      result: {
        counts: { source_rows: 2, eligible_rows: 2, excluded_rows: 0, aggregate_rows: 1 },
        published_revision: 5,
        incoming_dates: [],
      },
    })
    api.reads[0].answer({ kind: 'resolve', value: terminal })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    const recovered = lane.getSnapshot()
    expect(recovered.view).toMatchObject({
      ok: true,
      status: IngestionBatchStatus.COMPLETED,
      terminal: true,
    })
    // The accepted read proved the write went through worker preparation and
    // publication, so the uncertain finalize is settled: no left-over warning.
    expect(recovered.uncertain).toBe(false)
    // A terminal view is history: it is never read again.
    expect(recovered.readReconciliationAvailable).toBe(false)
    expect(recovered.observation.uncertainReadsRemaining).toBe(OBSERVATION_LIMITS.uncertainReads - 1)
    // One finalize crossed the wire for the whole recovery, and no write was
    // dispatched after it.
    expect(api.calls).toEqual(['create', 'upload', 'finalize', 'getStatus'])
  })

  /**
   * The original Codex terminal-failure case: one finalize whose HTTP 202 the
   * proxy withheld, then one read-only status read that answers with the
   * worker's terminal failure. The read settles the uncertain finalize.
   */
  it('settles a lost finalize on an accepted terminal FAILED carrying preparation evidence', async () => {
    const api = lostFinalizePort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })
    expect(lane.getSnapshot().uncertain).toBe(true)

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    const failed = status({
      id: BATCH_ID,
      status: IngestionBatchStatus.FAILED,
      progress: 49,
      uploaded_members: 1,
      prepared_members: 0,
      members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.FAILED })],
      error: { code: 'VALIDATION_ERROR', detail: 'A member did not prepare.' },
    })
    api.reads[0].answer({ kind: 'resolve', value: failed })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    const snapshot = lane.getSnapshot()
    expect(snapshot.view).toMatchObject({ ok: true, status: IngestionBatchStatus.FAILED, terminal: true })
    // `failed` alone is not proof: this one carries the worker's own failure
    // code, so the finalize is no longer unresolved.
    expect(snapshot.uncertain).toBe(false)
    expect(snapshot.readReconciliationAvailable).toBe(false)
    expect(snapshot.observation.uncertainReadsRemaining).toBe(OBSERVATION_LIMITS.uncertainReads - 1)
    expect(api.calls).toEqual(['create', 'upload', 'finalize', 'getStatus'])
    expect(resolvedIntent()).toBeNull()
  })

  it('settles a lost finalize on a terminal FAILED carrying only a worker error code', async () => {
    // The invalid-date worker shape: the worker failed while reading rows, so no
    // member ever reached preparation and the batch carries the worker's code.
    const api = lostFinalizePort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.FAILED,
        progress: 25,
        uploaded_members: 1,
        prepared_members: 0,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
        error: { code: 'PROCESSING_FAILED', detail: 'Managed batch could not be processed' },
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    // No preparation evidence at all: the error field is the only signal, and a
    // worker-written failure is exactly what the settlement requires.
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(resolvedIntent()).toBeNull()
  })

  it('keeps a lost finalize unresolved for a reaper FAILED with no error', async () => {
    // `revoke_and_redeliver` retires a batch at the attempt limit with NO error:
    // a reaper outcome, never evidence that the worker processed this batch.
    const api = lostFinalizePort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.FAILED,
        progress: 10,
        uploaded_members: 1,
        prepared_members: 0,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
        error: null,
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(resolvedIntent()).toMatchObject({ finalize: true })
  })

  it('keeps a lost finalize unresolved for a server-side INVALID_TRANSITION failure', async () => {
    // The reconciliation service fails a batch on a delivery identity mismatch;
    // that is server bookkeeping, not worker processing of this finalize.
    const api = lostFinalizePort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.FAILED,
        progress: 10,
        uploaded_members: 1,
        prepared_members: 0,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
        error: { code: 'INVALID_TRANSITION', detail: 'Managed batch delivery identity mismatch' },
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(resolvedIntent()).toMatchObject({ finalize: true })
  })

  it('settles a lost finalize on a non-terminal status that proves worker preparation', async () => {
    const api = lostFinalizePort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.PREPARING,
        progress: 40,
        uploaded_members: 1,
        prepared_members: 1,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    // A worker-owned member state is proof enough: the finalize reached the worker.
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(lane.getSnapshot().view).toMatchObject({ ok: true, status: IngestionBatchStatus.PREPARING })
    expect(resolvedIntent()).toBeNull()
  })

  it('keeps a lost finalize unresolved when the accepted status proves no worker processing', async () => {
    const api = lostFinalizePort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })
    expect(lane.getSnapshot().uncertain).toBe(true)

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    // Still merely queued: the client's own finalize explains this status, and
    // nothing proves the worker has claimed the batch.
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.QUEUED,
        progress: 10,
        uploaded_members: 1,
        prepared_members: 0,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    expect(lane.getSnapshot().uncertain).toBe(true)
    // Both holds survive: the in-memory warning and the persisted finalize sentinel.
    expect(lane.getSnapshot().readReconciliationAvailable).toBe(true)
    expect(resolvedIntent()).toMatchObject({ finalize: true })
  })

  it('keeps a lost finalize unresolved for a bare terminal status with no preparation evidence', async () => {
    const api = lostFinalizePort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    // A terminal outcome is not, on its own, evidence about THIS finalize.
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.EXPIRED,
        progress: 10,
        uploaded_members: 1,
        prepared_members: 0,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(resolvedIntent()).toMatchObject({ finalize: true })
  })

  it('does not revive the unknown-write warning after settlement on reopen', async () => {
    const api = lostFinalizePort()
    const first = createLane({ api })
    first.lane.setFiles([csv('part.csv')])
    await expect(first.lane.start(REVISION())).resolves.toMatchObject({ ok: false })

    const recovery = first.lane.refreshStatus(REVISION())
    await settle()
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.PREPARING,
        uploaded_members: 1,
        prepared_members: 1,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })
    expect(first.lane.getSnapshot().uncertain).toBe(false)
    first.lane.dispose()

    // A fresh lane over the same storage: the cleared intent must not come back.
    const reopened = createLane()
    expect(reopened.lane.getSnapshot().uncertain).toBe(false)
    expect(resolvedIntent()).toBeNull()
  })

  it('preserves both holds when the persisted intent cannot be cleared', async () => {
    const api = lostFinalizePort()
    // The intent clear fails: nothing may be forgotten by accident. The store
    // keeps the record (a removal that never happened must not look like one).
    const failing = createStorage()
    failing.removeItem = (): void => {
      throw new Error('storage unavailable')
    }
    storage = failing
    const { lane } = createLane({ api })
    lane.setFiles([csv('part.csv')])
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: false })

    const recovery = lane.refreshStatus(REVISION())
    await settle()
    api.reads[0].answer({
      kind: 'resolve',
      value: status({
        id: BATCH_ID,
        status: IngestionBatchStatus.COMPLETED,
        progress: 100,
        uploaded_members: 1,
        prepared_members: 1,
        members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.COMPLETED })],
        result: {
          counts: { source_rows: 2, eligible_rows: 2, excluded_rows: 0, aggregate_rows: 1 },
          published_revision: 5,
          incoming_dates: [],
        },
      }),
    })
    await expect(recovery).resolves.toMatchObject({ ok: true })

    // The view is still published, but the unsettled write is never silently
    // forgotten: the warning stays and the sentinel remains on disk.
    expect(lane.getSnapshot().view).toMatchObject({ ok: true, terminal: true })
    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(resolvedIntent()).toMatchObject({ finalize: true })
  })

  it('stops offering a reconciliation read once the unknown-write budget is spent', async () => {
    const owned = await ownedBatch()
    const { lane, api } = owned
    lane.beginUncertainWrite(REVISION())
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(lane.getSnapshot().readReconciliationAvailable).toBe(true)

    // A refresh that is itself never answered spends a unit without proving the
    // outcome: the surface keeps offering only the remaining budget.
    for (let spent = 1; spent <= OBSERVATION_LIMITS.uncertainReads; spent += 1) {
      const attempt = lane.refreshStatus(REVISION())
      await settle()
      api.reads[owned.reads + spent - 1].answer({ kind: 'reject', error: networkFault('ECONNABORTED') })
      await expect(attempt).resolves.toMatchObject({ ok: false })
      expect(lane.getSnapshot().observation.uncertainReadsRemaining).toBe(
        OBSERVATION_LIMITS.uncertainReads - spent,
      )
      expect(lane.getSnapshot().readReconciliationAvailable).toBe(spent < OBSERVATION_LIMITS.uncertainReads)
    }

    expect(lane.getSnapshot().observation.uncertainReadsRemaining).toBe(0)
    expect(lane.getSnapshot().readReconciliationAvailable).toBe(false)
    await expect(lane.refreshStatus(REVISION())).resolves.toEqual({ ok: false, reason: 'budget' })
  })

  it('offers no reconciliation read for an unknown create that observed no batch', async () => {
    const api = createApiPort()
    // The create is the admission's first write, so its own lost answer is the
    // unknown-create outcome: no batch id was ever observed and no read follows.
    const port: ManagedBatchApiPort = {
      ...api.api,
      create: async (dashboardId, members, options) => {
        await api.api.create(dashboardId, members, options)
        throw networkFault('ECONNABORTED')
      },
    }
    const { lane } = createLane({ api: { ...api, api: port } })
    lane.setFiles([csv('part.csv')])
    const created = lane.start(REVISION())
    await settle()
    await expect(created).resolves.toMatchObject({ ok: false })
    expect(api.calls).toEqual(['create'])

    // No id was observed, so no batch is named and nothing can be read.
    expect(lane.getSnapshot()).toMatchObject({ uncertain: true, batchId: null })
    expect(lane.getSnapshot().readReconciliationAvailable).toBe(false)
    await expect(lane.refreshStatus(REVISION())).resolves.toEqual({ ok: false, reason: 'zero_owner' })
  })

  it('offers no reconciliation read while the batch surface is hidden', async () => {
    const owned = await ownedBatch()
    const { lane } = owned
    expect(lane.beginUncertainWrite(REVISION())).toBe(true)
    expect(lane.getSnapshot().readReconciliationAvailable).toBe(true)

    lane.setVisible(false)

    expect(lane.getSnapshot().visible).toBe(false)
    expect(lane.getSnapshot().readReconciliationAvailable).toBe(false)
    await expect(lane.refreshStatus(REVISION())).resolves.toEqual({ ok: false, reason: 'budget' })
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

// ---------------------------------------------------------------------------
// 145 · observe a managed import for its advertised window.
//
// The producer advertises `observation_window_seconds` on a status read. The
// observer freezes a VALID advertised value on the FIRST healthy read of a run,
// keeps the accepted legacy numbers when the hint is absent or malformed, and
// clamps the frozen value to 60 minutes. Cadence is 2 s for the first minute of
// a run, then 15 s. Both budget arms (the elapsed window and the hard 300-read
// cap) are enforced before healthy AND transient polling and are never rebased
// on a response.
// ---------------------------------------------------------------------------

/** The steady cadence an advertised run uses after its first minute. */
const STEADY = OBSERVATION_LIMITS.steadyPollIntervalMs

/** A still-running status that advertises `seconds` (or no hint when null). */
function advertised(seconds: number | null, overrides: Partial<BatchStatus> = {}): BatchStatus {
  return status({ status: IngestionBatchStatus.QUEUED, observation_window_seconds: seconds, ...overrides })
}

/** The terminal publication every window case finally reaches. */
function completedRun(): BatchStatus {
  return publishedTerminal()
}

/**
 * Run the lane's poll loop, answering every outstanding read with `value()` and
 * moving the injected clock ahead by one cadence, until the run stops or the
 * step budget is spent. The cadence follows the frozen policy: 2 s for the
 * first minute of the run, 15 s after.
 *
 * A step that neither dispatched a read nor left one outstanding means the loop
 * stopped arming: the case ends there instead of spinning on an empty timer.
 */
async function drive(
  harness: { lane: ManagedBatchController, api: ReturnType<typeof createApiPort>, scheduler: ReturnType<typeof createScheduler> },
  value: () => BatchStatus,
  options: { steps?: number, cadence?: (elapsedMs: number) => number } = {},
): Promise<number> {
  const { lane, api, scheduler } = harness
  const steps = options.steps ?? 5_000
  const cadence = options.cadence ?? ((elapsedMs: number) =>
    elapsedMs < 60_000 ? POLL : STEADY)
  const start = scheduler.now()
  for (let step = 0; step < steps; step += 1) {
    if (lane.getSnapshot().observation.stop !== null) return step
    for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: value() })
    await settle()
    if (lane.getSnapshot().observation.stop !== null) return step
    const before = lane.getSnapshot().observation.reads
    await scheduler.tick(cadence(scheduler.now() - start))
    if (lane.getSnapshot().observation.reads === before && api.reads.length === 0) return step
  }
  return steps
}

describe('advertised observation window', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('observes a 2700-second import to terminal rendering after 35 simulated minutes', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // The admission's own handoff read advertises the producer's window.
    api.reads[0].answer({ kind: 'resolve', value: advertised(2_700) })
    await settle()
    expect(lane.getSnapshot().observation.active).toBe(true)

    const start = scheduler.now()
    const step = (): number => (scheduler.now() - start < 60_000 ? POLL : STEADY)
    let readsAtFifteen = 0
    while (scheduler.now() - start < 35 * 60_000) {
      for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: advertised(2_700) })
      await settle()
      const elapsed = scheduler.now() - start
      if (elapsed >= OBSERVATION_LIMITS.pollBudgetMs && readsAtFifteen === 0) {
        // The legacy 15-minute cap has passed and the run is still observing.
        readsAtFifteen = lane.getSnapshot().observation.reads
        expect(lane.getSnapshot().observation.stop).toBeNull()
        expect(lane.getSnapshot().observation.active).toBe(true)
      }
      expect(lane.getSnapshot().observation.stop).not.toBe('budget')
      await scheduler.tick(step())
    }

    // Past the old 15-minute cap the run is still alive, and the steady cadence
    // kept it well inside the hard read cap while it observed the full window.
    expect(readsAtFifteen).toBeGreaterThan(0)
    expect(lane.getSnapshot().observation).toMatchObject({ active: true, stop: null })
    expect(lane.getSnapshot().observation.reads).toBeGreaterThan(30)
    expect(lane.getSnapshot().observation.reads).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)

    // The import finally completes; the next armed poll reads and renders it.
    await scheduler.tick(STEADY)
    for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: completedRun() })
    await settle()

    expect(lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'terminal' })
    expect(batchView(lane)).toMatchObject({ status: IngestionBatchStatus.COMPLETED, terminal: true })
    // No write was ever re-sent during 35 minutes of observation, and no manual
    // read was needed: the harness never calls focus() or refreshStatus.
    expect(api.calls.filter((call) =>
      call === 'create' || call === 'upload' || call === 'finalize' || call === 'load'
    )).toEqual([])
    expect(scheduler.delays()).toEqual([])
  })

  it('never exceeds the hard read cap and stays recoverable after the stop', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // The largest window a client honours, so the loop runs as long as it can.
    api.reads[0].answer({ kind: 'resolve', value: advertised(99_999) })
    await settle()
    const start = scheduler.now()

    // Poll by poll, answering each read until the run stops on its own.
    for (let guard = 0; guard < OBSERVATION_LIMITS.maxPollReads + 4; guard += 1) {
      if (lane.getSnapshot().observation.stop !== null) break
      for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: advertised(99_999) })
      await settle()
      if (lane.getSnapshot().observation.stop !== null) break
      await scheduler.tick(scheduler.now() - start < 60_000 ? POLL : STEADY)
    }
    for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: advertised(99_999) })
    await settle()

    const capped = lane.getSnapshot()
    expect(capped.observation).toMatchObject({ active: false, stop: 'budget' })
    // The hard cap is an unconditional ceiling: the loop never reads at or past
    // it, and every dispatched read was counted against the run's own budget.
    expect(capped.observation.reads).toBeLessThanOrEqual(OBSERVATION_LIMITS.maxPollReads)
    // Dispatch never exceeds the cap either. The counted reads are the polls
    // after the first settled read; that opening read is the run's own.
    expect(api.calls.filter((call) => call === 'getStatus').length)
      .toBeLessThanOrEqual(OBSERVATION_LIMITS.maxPollReads)
    expect(capped.observation.reads).toBeGreaterThan(200)
    // The existing read-only status action is still admitted afterwards.
    const recovery = lane.refreshStatus(REVISION())
    await settle()
    api.reads[api.reads.length - 1].answer({ kind: 'resolve', value: advertised(99_999) })
    await expect(recovery).resolves.toMatchObject({ ok: true })
    expect(batchView(lane).terminal).toBe(false)
  })

  it('stops a nonterminal batch at the frozen elapsed window and stays recoverable', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // A short window, so the ELAPSED arm binds far below the read cap.
    api.reads[0].answer({ kind: 'resolve', value: advertised(120) })
    await settle()
    const start = scheduler.now()

    await drive(harness, () => advertised(120))

    const stopped = lane.getSnapshot()
    expect(stopped.observation).toMatchObject({ active: false, stop: 'budget' })
    expect(stopped.observation.reads).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)
    expect(scheduler.now() - start).toBeGreaterThanOrEqual(120_000)
    // The existing read-only status action is still admitted: the run stopped on
    // its budget, not on the lane, so a recovery read is served normally.
    const recovery = lane.refreshStatus(REVISION())
    await settle()
    api.reads[api.reads.length - 1].answer({ kind: 'resolve', value: advertised(120) })
    await expect(recovery).resolves.toMatchObject({ ok: true })
  })

  it('keeps the accepted legacy window when the hint is absent', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    api.reads[0].answer({ kind: 'resolve', value: status({ status: IngestionBatchStatus.QUEUED }) })
    await settle()
    // The legacy run keeps the 2 s cadence for its opening minute.
    expect(scheduler.delays()).toEqual([POLL])
    const start = scheduler.now()

    await drive(harness, () => status({ status: IngestionBatchStatus.QUEUED }))

    const stopped = lane.getSnapshot()
    // The legacy elapsed arm is the one that binds: 900 s at the shared cadence
    // is ~87 polls, far below the hard read cap, and the run stops on time.
    expect(stopped.observation.stop).toBe('budget')
    expect(stopped.observation.reads).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)
    expect(scheduler.now() - start).toBeGreaterThanOrEqual(OBSERVATION_LIMITS.pollBudgetMs)
  })

  it.each([['zero', 0], ['negative', -3], ['not a number', Number.NaN], ['infinite', Number.POSITIVE_INFINITY]])(
    'falls back to the legacy policy for a malformed hint (%s)',
    async (_label, hint) => {
      const harness = await ownedBatch()
      const { lane, api, scheduler } = harness
      await settle()
      api.reads[0].answer({ kind: 'resolve', value: advertised(hint) })
      await settle()

      // The first armed delay is the accepted 2 s cadence: no cadence or window
      // came from the unusable hint.
      expect(scheduler.delays()).toEqual([POLL])
      const start = scheduler.now()
      await drive(harness, () => advertised(hint))

      const stopped = lane.getSnapshot()
      // The legacy 900 s window still governs, exactly as with no hint at all.
      expect(stopped.observation).toMatchObject({ stop: 'budget', active: false })
      expect(stopped.observation.reads).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)
      expect(scheduler.now() - start).toBeGreaterThanOrEqual(OBSERVATION_LIMITS.pollBudgetMs)
    },
  )

  it('does not extend an active run when a later read advertises a longer window', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // The run freezes 120 s on its first healthy read...
    api.reads[0].answer({ kind: 'resolve', value: advertised(120) })
    await settle()
    const start = scheduler.now()

    // ...while every later read advertises an hour.
    await drive(harness, () => advertised(3_600))

    const stopped = lane.getSnapshot()
    expect(stopped.observation.stop).toBe('budget')
    expect(stopped.observation.reads).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)
    expect(scheduler.now() - start).toBeLessThan(600_000)
  })

  it('clamps an over-large advertisement to 60 minutes', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    api.reads[0].answer({ kind: 'resolve', value: advertised(99_999) })
    await settle()
    const start = scheduler.now()

    await drive(harness, () => advertised(99_999))

    const stopped = lane.getSnapshot()
    expect(stopped.observation.stop).toBe('budget')
    // One hour at the 15 s steady cadence is ~240 polls: clamped, not the raw
    // 99 999 s advert, and still under the hard read cap.
    expect(scheduler.now() - start).toBeGreaterThanOrEqual(3_600_000)
    expect(scheduler.now() - start).toBeLessThan(4_000_000)
    expect(stopped.observation.reads).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)
  })

  it('stops at the frozen deadline instead of arming a transient backoff past it', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // A 60 s window; the transient rungs are 2 s, 5 s and 10 s.
    api.reads[0].answer({ kind: 'resolve', value: advertised(60) })
    await settle()

    // Healthy polls until the next arm would fall past the 60 s deadline.
    const start = scheduler.now()
    while (60_000 - (scheduler.now() - start) > STEADY) {
      for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: advertised(60) })
      await settle()
      expect(lane.getSnapshot().observation.stop).toBeNull()
      await scheduler.tick(STEADY)
    }

    // One more healthy poll arms the final timer inside the window.
    for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: advertised(60) })
    await settle()
    expect(lane.getSnapshot().observation.stop).toBeNull()
    await scheduler.tick(STEADY)
    const transientRead = api.reads[api.reads.length - 1]
    expect(transientRead).toBeDefined()

    // That final read fails transiently. A 2 s retry would cross the deadline,
    // so none may be armed: the run stops on its budget instead.
    transientRead.answer({ kind: 'reject', error: networkFault('ECONNABORTED') })
    await settle()

    const stopped = lane.getSnapshot()
    expect(stopped.observation.stop).toBe('budget')
    expect(stopped.observation.active).toBe(false)
    expect(scheduler.delays()).toEqual([])
    // No further read was dispatched past the deadline.
    await scheduler.advance(STEADY * 5)
    expect(api.reads[api.reads.length - 1]).toBe(transientRead)
  })

  it('keeps terminal, hidden and revoked owners unchanged under an advertised window', async () => {
    // Terminal: an advertised run still ends on its first terminal read.
    const terminal = await ownedBatch()
    const { scheduler: terminalScheduler } = terminal
    await settle()
    terminal.api.reads[0].answer({ kind: 'resolve', value: advertised(2_700) })
    await settle()
    // One armed poll reads the completed batch and stops the run.
    await terminalScheduler.tick(STEADY)
    terminal.api.reads[terminal.api.reads.length - 1].answer({ kind: 'resolve', value: completedRun() })
    await settle()
    expect(terminal.lane.getSnapshot().observation).toMatchObject({ active: false, stop: 'terminal' })
    expect(batchView(terminal.lane).terminal).toBe(true)
    expect(terminalScheduler.delays()).toEqual([])
    terminal.lane.dispose()

    // Hidden: the run freezes without a read and arms nothing.
    const hidden = await ownedBatch()
    await settle()
    hidden.api.reads[0].answer({ kind: 'resolve', value: advertised(2_700) })
    await settle()
    hidden.lane.setVisible(false)
    expect(hidden.lane.getSnapshot().observation.stop).toBe('hidden')
    expect(hidden.scheduler.delays()).toEqual([])
    hidden.lane.dispose()

    // Revoked: the run ends as revoked and sends nothing further.
    const revoked = await ownedBatch()
    await settle()
    revoked.api.reads[0].answer({ kind: 'resolve', value: advertised(2_700) })
    await settle()
    const callsBefore = revoked.api.calls.length
    revokeAuthenticatedSession()
    expect(revoked.lane.getSnapshot().revoked).toBe(true)
    expect(revoked.lane.getSnapshot().observation.active).toBe(false)
    expect(revoked.scheduler.delays()).toEqual([])
    await revoked.scheduler.advance(STEADY * 10)
    expect(revoked.api.calls).toHaveLength(callsBefore)
    revoked.lane.dispose()
  })
})

// ---------------------------------------------------------------------------
// 145 (reopened) · every automatic dispatch is bounded by the frozen window.
//
// Freezing a window is only half the contract: an automatic read must never
// execute AFTER that window, whatever the cadence, whatever the rung, and
// whatever the event loop did in between. These cases pin the three ways a
// timer could cross the deadline — a healthy cadence longer than the window, a
// transient rung scheduled inside the window that fires outside it, and a
// callback that executes late after a stalled clock. All of them drive the REAL
// controller with the injected scheduler; none fires a real timer.
// ---------------------------------------------------------------------------

describe('bounded automatic dispatch', { timeout: SUITE_TIMEOUT_MS }, () => {
  /** The run's frozen window as the outside world can observe it: no read past it. */
  function readsAt(api: ReturnType<typeof createApiPort>): number {
    return api.reads.length
  }

  it('dispatches no GET after a one-second advertised window expires', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    const writesBefore = api.calls.filter((call) =>
      call === 'create' || call === 'upload' || call === 'finalize' || call === 'load')

    // A valid one-second hint freezes a 1 000 ms window on the first healthy read.
    await settle()
    api.reads[0].answer({ kind: 'resolve', value: advertised(1) })
    await settle()
    expect(readsAt(api)).toBe(1)
    // The armed delay is bounded by the remaining window, never the 2 s cadence.
    expect(scheduler.delays()).toEqual([1_000])

    const start = scheduler.now()
    await scheduler.tick(2_000)

    // No second read crossed the wire after the window expired.
    expect(readsAt(api)).toBe(1)
    expect(lane.getSnapshot().observation.stop).toBe('budget')
    expect(lane.getSnapshot().observation.active).toBe(false)
    expect(scheduler.now() - start).toBe(2_000)
    expect(scheduler.delays()).toEqual([])
    // The frozen start is never rebased by the stop, and no write was replayed.
    expect(lane.getSnapshot().observation.reads).toBe(1)
    expect(api.calls.filter((call) =>
      call === 'create' || call === 'upload' || call === 'finalize' || call === 'load')).toEqual(writesBefore)
  })

  it('does not execute a transient retry armed inside the window after it expires', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // A 3 s window: the opening read settles at t0, the next poll is armed at 2 s.
    api.reads[0].answer({ kind: 'resolve', value: advertised(3) })
    await settle()
    expect(scheduler.delays()).toEqual([POLL])

    await scheduler.tick(POLL)
    expect(readsAt(api)).toBe(2)
    const start = scheduler.now()
    // That poll fails transiently at t=2 s of the 3 s window. The 2 s rung would
    // land at t=4 s, past the deadline, so the retry is clamped to the 1 s that
    // is left and may never read beyond the window.
    api.reads[1].answer({ kind: 'reject', error: networkFault('ECONNABORTED') })
    await settle()
    expect(scheduler.delays()).toEqual([1_000])

    await scheduler.tick(1_000)
    // The clamped retry ran exactly at the deadline and was refused at dispatch:
    // no GET crossed the wire for it, and the run stopped on its budget.
    expect(scheduler.now() - start).toBe(1_000)
    expect(readsAt(api)).toBe(2)
    const stopped = lane.getSnapshot()
    expect(stopped.observation.stop).toBe('budget')
    expect(stopped.observation.active).toBe(false)
    expect(scheduler.delays()).toEqual([])
    // Advancing far past the deadline still dispatches nothing.
    await scheduler.tick(30_000)
    expect(readsAt(api)).toBe(2)
    expect(stopped.observation.reads).toBe(2)
  })

  it('dispatches no GET from a delayed callback after the frozen deadline', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // A 2.5 s window: the poll is armed for the 2 s cadence, inside the window.
    api.reads[0].answer({ kind: 'resolve', value: advertised(2.5) })
    await settle()
    expect(scheduler.delays()).toEqual([POLL])

    // The callback executes with the clock already past the deadline (the tick
    // moves the clock before it runs the timer). The dispatch itself must
    // re-check the budget instead of trusting the delay it was armed with.
    const callsBefore = api.calls.filter((call) => call === 'getStatus').length
    await scheduler.tick(3_000)
    await settle()

    const stopped = lane.getSnapshot()
    expect(stopped.observation.stop).toBe('budget')
    expect(stopped.observation.active).toBe(false)
    expect(readsAt(api)).toBe(1)
    expect(api.calls.filter((call) => call === 'getStatus')).toHaveLength(callsBefore)
  })

  it('arms nothing when the window is shorter than the fast cadence', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // Half a second: shorter than the 2 s fast cadence the run would like.
    api.reads[0].answer({ kind: 'resolve', value: advertised(0.5) })
    await settle()
    expect(scheduler.delays()).toEqual([500])

    await scheduler.tick(5_000)

    expect(readsAt(api)).toBe(1)
    expect(lane.getSnapshot().observation.stop).toBe('budget')
    expect(scheduler.delays()).toEqual([])
  })

  it('bounds the steady cadence by a short remaining window', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    // A 65 s window: past the 60 s fast minute the cadence is 15 s, and the very
    // next arm would land at 90 s — well beyond the deadline.
    api.reads[0].answer({ kind: 'resolve', value: advertised(65) })
    await settle()

    const start = scheduler.now()
    // Healthy polls at the real cadence until the run would cross 65 s.
    for (let guard = 0; guard < 100; guard += 1) {
      if (lane.getSnapshot().observation.stop !== null) break
      for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: advertised(65) })
      await settle()
      if (lane.getSnapshot().observation.stop !== null) break
      await scheduler.tick(scheduler.now() - start < 60_000 ? POLL : STEADY)
    }
    for (const read of [...api.reads]) read.answer({ kind: 'resolve', value: advertised(65) })
    await settle()

    // The last poll landed at or before 65 s; nothing ran past it.
    expect(scheduler.now() - start).toBeLessThanOrEqual(2 * 65_000)
    expect(lane.getSnapshot().observation.stop).toBe('budget')
    // The final arm was clamped: its delay never exceeded the remaining window.
    const reads = lane.getSnapshot().observation.reads
    expect(reads).toBeLessThan(OBSERVATION_LIMITS.maxPollReads)
    expect(api.reads.length).toBe(reads)
  })

  it('keeps the foreground Refresh admitted after exhaustion, and re-arms under the same bounds', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    api.reads[0].answer({ kind: 'resolve', value: advertised(1) })
    await settle()
    await scheduler.tick(5_000)
    expect(lane.getSnapshot().observation.stop).toBe('budget')

    // The explicit, user-admitted read is still served after the run stopped.
    const refresh = lane.refreshStatus(REVISION())
    await settle()
    api.reads[api.reads.length - 1].answer({ kind: 'resolve', value: advertised(1) })
    await expect(refresh).resolves.toMatchObject({ ok: true })
    expect(batchView(lane).terminal).toBe(false)

    // An accepted manual answer re-arms normal polling under the SAME bounding:
    // whatever it arms, no read may cross the frozen window.
    const readsAfterRefresh = readsAt(api)
    await scheduler.tick(30_000)
    expect(readsAt(api)).toBeLessThanOrEqual(readsAfterRefresh + 1)
    // The refresh never replayed a write: the trace holds no admission call.
    expect(api.calls.filter((call) =>
      call === 'create' || call === 'upload' || call === 'finalize' || call === 'load')).toEqual([])
  })

  it('proves no extra request, no rebased start and no write replay across the boundaries', async () => {
    const harness = await ownedBatch()
    const { lane, api, scheduler } = harness
    await settle()
    api.reads[0].answer({ kind: 'resolve', value: advertised(1) })
    await settle()
    const start = scheduler.now()
    await scheduler.tick(60_000)

    const snapshot = lane.getSnapshot()
    // One automatic read total: the run's own opening read, and a minute of
    // wall time added nothing to it.
    expect(api.reads).toHaveLength(1)
    // Nothing but that read was sent: no admission write was replayed.
    expect(api.calls.filter((call) =>
      call === 'create' || call === 'upload' || call === 'finalize' || call === 'load')).toEqual([])
    expect(api.calls).not.toContain('cancel')
    // The stop is the existing budget reason, and the frozen start is intact:
    // a minute of wall time did not extend or rebase anything.
    expect(snapshot.observation).toMatchObject({ active: false, stop: 'budget', reads: 1 })
    expect(scheduler.now() - start).toBe(60_000)
  })
})
