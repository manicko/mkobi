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
import {
  batchWriteIntentStorageKey,
  readBatchWriteIntent,
  type BatchWriteIntentStorage,
} from '../managedBatchPersistence'
import {
  activeManagedBatchLaneCount,
  createManagedBatchController,
  managedBatchStatusKey,
  type ManagedBatchApiPort,
  type ManagedBatchController,
  type ManagedBatchControllerIdentity,
} from '../useManagedBatchController'
import type { ManagedBatchUploadPolicy } from '../managedBatchState'

/** The advertised policy these cases admit against. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 50,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 100 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})

// ---------------------------------------------------------------------------
// The managed batch controller is the ONE lane that owns a dashboard's batch
// work for one actor under one session revision. These cases pin the 015
// contract the later slices (016-021, 024) consume:
//
//   * it is a plain callable object — no React, no host clock, no ambient
//     storage — so the same object drives a browser-free programmatic caller;
//   * a second controller for the same storage + actor + revision + dashboard
//     is refused instead of creating a parallel lane, and disposal releases it;
//   * every command carries the session revision it dispatched under, so a
//     stale read is a typed refusal that sends nothing;
//   * the write intent is written and verified BEFORE a mutating dispatch, and
//     when persistence fails the command aborts with a typed error and sends
//     nothing;
//   * an abort before dispatch produces zero network calls, and `dispose`
//     writes nothing and stops everything;
//   * a different actor (even with the same dashboard) cannot read or act on
//     another lane's batch.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-1'
const OTHER_DASHBOARD_ID = 'dash-2'
const ACTOR_ID = 'actor-1'
const BATCH_ID = 'batch-1'

function csv(name: string): File {
  return new File(['a,b\n1,2\n'], name, { type: 'text/csv' })
}

function member(overrides: Partial<BatchMemberStatus> & Pick<BatchMemberStatus, 'id' | 'ordinal'>): BatchMemberStatus {
  return {
    filename: `part-${overrides.ordinal}.csv`,
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.DECLARED,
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
    uploaded_members: 0,
    prepared_members: 0,
    progress: 0,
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

/** A faithful in-memory stand-in for the browser's session storage Web API. */
function createStorage() {
  const store = new Map<string, string>()
  return {
    store,
    getItem: (key: string): string | null => store.get(key) ?? null,
    setItem: (key: string, value: string): void => { store.set(key, value) },
    removeItem: (key: string): void => { store.delete(key) },
  }
}

/** A deferred promise the test settles by hand. */
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

/** The calls the double saw, in dispatch order. */
type RecordedOp = 'create' | 'upload' | 'finalize' | 'getStatus' | 'load' | 'cancel' | 'clear'

interface RecordedCall {
  op: RecordedOp
  dashboardId: string
  batchId?: string
  signal?: AbortSignal
}

/**
 * A faithful, abort-aware double of `ingestionBatchApi`.
 *
 * `getStatus` waits on a deferred so a case can settle it by hand or let the
 * controller abort it; every other operation resolves immediately.
 */
function createApiPort() {
  const calls: RecordedCall[] = []
  const reads: Array<{ signal?: AbortSignal; settle: (value: BatchStatus) => void }> = []

  function readCall(dashboardId: string, batchId: string, signal?: AbortSignal): Promise<BatchStatus> {
    calls.push({ op: 'getStatus', dashboardId, batchId, signal })
    const gate = deferred<BatchStatus>()
    reads.push({ signal, settle: gate.resolve })
    if (signal) {
      if (signal.aborted) gate.reject(Object.assign(new Error('aborted'), { code: 'ERR_CANCELED' }))
      else signal.addEventListener('abort', () => gate.reject(Object.assign(new Error('aborted'), { code: 'ERR_CANCELED' })))
    }
    return gate.promise
  }

  const api: ManagedBatchApiPort = {
    create: (dashboardId, members, options) => {
      calls.push({ op: 'create', dashboardId, signal: options.signal })
      return Promise.resolve(status({
        members: members.map((entry, ordinal) => member({
          id: `m-${ordinal}`,
          ordinal,
          filename: entry.filename,
          extension: entry.extension,
        })),
      }))
    },
    uploadMember: (dashboardId, batchId, memberId, _file, options) => {
      calls.push({ op: 'upload', dashboardId, batchId, signal: options.signal })
      // A real producer reports the member it just accepted as UPLOADED; an
      // acknowledged PUT is the only thing that establishes that slot advanced.
      return Promise.resolve(status({
        id: batchId,
        status: IngestionBatchStatus.ADMITTING,
        members: [member({ id: memberId, ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
        uploaded_members: 1,
      }))
    },
    finalize: (dashboardId, batchId, options) => {
      calls.push({ op: 'finalize', dashboardId, batchId, signal: options.signal })
      return Promise.resolve(status({ id: batchId, status: IngestionBatchStatus.QUEUED }))
    },
    getStatus: (dashboardId, batchId, options) => readCall(dashboardId, batchId, options.signal),
    load: (dashboardId, batchId, _request, options) => {
      calls.push({ op: 'load', dashboardId, batchId, signal: options.signal })
      return Promise.resolve(status({ id: batchId, status: IngestionBatchStatus.QUEUED }))
    },
    cancel: (dashboardId, batchId, options) => {
      calls.push({ op: 'cancel', dashboardId, batchId, signal: options.signal })
      return Promise.resolve(status({ id: batchId, status: IngestionBatchStatus.CANCELLED }))
    },
    clearData: (dashboardId, options) => {
      calls.push({ op: 'clear', dashboardId, signal: options.signal })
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

/** A controllable clock so nothing in a case depends on wall time. */
function createClock(start = 1_000) {
  let current = start
  return {
    now: (): number => current,
    advance: (ms: number): void => { current += ms },
  }
}

/** The identity the lane is scoped to, under the current authority revision. */
function currentIdentity(overrides: Partial<ManagedBatchControllerIdentity> = {}): ManagedBatchControllerIdentity {
  return {
    actorId: ACTOR_ID,
    dashboardId: DASHBOARD_ID,
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    ...overrides,
  }
}

let storage: ReturnType<typeof createStorage>

/** Let a chained async command (and the read it hands off to) settle. */
async function settleTurn(): Promise<void> {
  await new Promise((resolve) => { setTimeout(resolve, 0) })
  await Promise.resolve()
  await Promise.resolve()
}

function createLane(options: {
  api?: ReturnType<typeof createApiPort>
  storage?: BatchWriteIntentStorage
  identity?: () => ManagedBatchControllerIdentity
  clock?: ReturnType<typeof createClock>
} = {}) {
  const api = options.api ?? createApiPort()
  const clock = options.clock ?? createClock()
  const identity = options.identity ?? (() => currentIdentity())
  const controller = createManagedBatchController({
    api: api.api,
    storage: options.storage ?? storage,
    identity,
    clock: clock.now,
  })
  return { controller, api, clock, identity }
}

/**
 * Narrow a creation to its owned lane and announce the advertised policy.
 *
 * The lane refuses every Start without an effective policy (224), so every case
 * that starts a batch gets the same announced policy here.
 */
function mustOwn(result: ReturnType<typeof createManagedBatchController>): ManagedBatchController {
  if (result.ok !== true || result.status !== 'owned') throw new Error(`expected an owned lane, got ${result.status}`)
  result.applyCapability({ status: 'ready', policy: POLICY })
  return result
}

const REVISION = () => getAuthenticatedSessionAuthority().revision

beforeEach(() => {
  storage = createStorage()
  // Start every case in a live authenticated session so the lane captures the
  // revision it will dispatch under.
  beginAuthenticatedSession(undefined)
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('single owner', () => {
  it('refuses a second lane for the same storage, actor, revision and dashboard', () => {
    const first = mustOwn(createLane().controller)

    const second = createLane().controller
    expect(second.ok).toBe(false)
    if (second.ok) return
    expect(second.status).toBe('already_owned')
    expect(second.reason).toBe('already_owned')
    expect(activeManagedBatchLaneCount()).toBe(1)

    first.dispose()
    expect(activeManagedBatchLaneCount()).toBe(0)
    mustOwn(createLane().controller).dispose()
    expect(activeManagedBatchLaneCount()).toBe(0)
  })

  it('allows an independent lane for another dashboard', () => {
    const first = mustOwn(createLane().controller)
    const second = mustOwn(createLane({ identity: () => currentIdentity({ dashboardId: OTHER_DASHBOARD_ID }) }).controller)
    expect(activeManagedBatchLaneCount()).toBe(2)
    first.dispose()
    second.dispose()
    expect(activeManagedBatchLaneCount()).toBe(0)
  })

  it('releases the lane once the owner disposes', () => {
    mustOwn(createLane().controller).dispose()
    expect(activeManagedBatchLaneCount()).toBe(0)
  })
})

describe('snapshot and subscription', () => {
  it('publishes a frozen snapshot that changes identity on update and notifies subscribers', () => {
    const controller = mustOwn(createLane().controller)
    const seen: string[] = []
    const unsubscribe = controller.subscribe(() => { seen.push(controller.getSnapshot().phase) })

    const before = controller.getSnapshot()
    expect(Object.isFrozen(before)).toBe(true)
    expect(before.phase).toBe('idle')

    const admitted = controller.setFiles([csv('part.csv')])
    expect(admitted.ok).toBe(true)
    const after = controller.getSnapshot()
    expect(after).not.toBe(before)
    expect(after.phase).toBe('draft')
    expect(after.draft.map((entry) => entry.filename)).toEqual(['part.csv'])
    expect(seen).toContain('draft')

    const count = seen.length
    unsubscribe()
    controller.setFiles([])
    expect(seen.length).toBe(count)
    controller.dispose()
  })

  it('reports the actor, revision and dashboard it is scoped to', () => {
    const revision = REVISION()
    const controller = mustOwn(createLane().controller)
    const snapshot = controller.getSnapshot()
    expect(snapshot.actorId).toBe(ACTOR_ID)
    expect(snapshot.dashboardId).toBe(DASHBOARD_ID)
    expect(snapshot.sessionRevision).toBe(revision)
    expect(snapshot.disposed).toBe(false)
    expect(snapshot.revoked).toBe(false)
    controller.dispose()
  })
})

describe('status key', () => {
  it('keys a status read by actor, dashboard, batch and session revision', () => {
    expect(managedBatchStatusKey('actor-9', 'dash-9', 'batch-9', 42))
      .toEqual(['ingestionBatch', 'actor-9', 'dash-9', 'batch-9', 42])
  })
})

describe('stale revision refusal', () => {
  it('refuses a dispatch under an older revision without sending anything', async () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)
    const captured = REVISION()

    beginAuthenticatedSession('token-2')

    await expect(lane.refreshStatus(captured)).resolves.toEqual({ ok: false, reason: 'stale_session' })
    await expect(lane.start(captured)).resolves.toEqual({ ok: false, reason: 'stale_session' })
    expect(api.calls).toHaveLength(0)
    expect(lane.getSnapshot().revoked).toBe(true)
    expect(activeManagedBatchLaneCount()).toBe(0)
  })

  it('stops the lane synchronously when the captured revision is revoked', () => {
    const lane = mustOwn(createLane().controller)
    revokeAuthenticatedSession()
    expect(lane.getSnapshot().revoked).toBe(true)
    expect(activeManagedBatchLaneCount()).toBe(0)
    // Disposal is idempotent and writes nothing.
    lane.dispose()
    expect(lane.getSnapshot().disposed).toBe(true)
    expect(storage.store.size).toBe(0)
  })
})

describe('relogin isolation', () => {
  it('does not let a newer revision observe or act on the previous lane', async () => {
    const first = mustOwn(createLane().controller)
    const firstRevision = REVISION()

    beginAuthenticatedSession('token-2')

    const second = mustOwn(createLane().controller)
    expect(second.getSnapshot().sessionRevision).not.toBe(firstRevision)
    expect(first.getSnapshot().revoked).toBe(true)

    await expect(second.refreshStatus(firstRevision)).resolves.toEqual({ ok: false, reason: 'stale_session' })
    expect(second.getSnapshot().batchId).toBeNull()
    second.dispose()
  })

  it('scopes the persisted write intent to the captured actor, revision and dashboard', async () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)
    lane.setFiles([csv('part.csv')])
    const started = lane.start(REVISION())
    // The intent exists while the admission is dispatching (before the create
    // is answered), which is exactly when a later reload would reconcile it.
    await Promise.resolve()
    const key = batchWriteIntentStorageKey({ actorId: ACTOR_ID, sessionRevision: REVISION(), dashboardId: DASHBOARD_ID })
    expect(storage.getItem(key)).not.toBeNull()

    const foreign = readBatchWriteIntent(storage, {
      actorId: ACTOR_ID,
      sessionRevision: REVISION() + 100,
      dashboardId: DASHBOARD_ID,
    })
    expect(foreign.kind).toBe('absent')

    const otherActor = readBatchWriteIntent(storage, {
      actorId: 'someone-else',
      sessionRevision: REVISION(),
      dashboardId: DASHBOARD_ID,
    })
    expect(otherActor.kind).toBe('absent')

    // Every write answered, so the admission resolves its intent. The released
    // write owner then hands off to the read-only observer (140), which adds
    // exactly one automatic status GET and no further write.
    await started
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload', 'finalize', 'getStatus'])
    expect(storage.getItem(key)).toBeNull()
    lane.dispose()
  })
})

describe('persistence before dispatch', () => {
  it('writes the create sentinel before the create request is dispatched', async () => {
    const order: string[] = []
    const recorder: BatchWriteIntentStorage = {
      getItem: (key) => storage.getItem(key),
      setItem: (key, value) => { order.push('persist'); storage.setItem(key, value) },
      removeItem: (key) => storage.removeItem(key),
    }
    const api = createApiPort()
    const createGate = deferred<BatchStatus>()
    const controller = createManagedBatchController({
      api: {
        ...api.api,
        create: (dashboardId, members, options) => {
          order.push('dispatch')
          void dashboardId
          void members
          void options
          return createGate.promise.then(() => status({}))
        },
      },
      storage: recorder,
      identity: () => currentIdentity(),
      clock: () => 0,
    })
    const lane = mustOwn(controller)

    lane.setFiles([csv('part.csv')])
    const start = lane.start(REVISION())
    await Promise.resolve()

    // Persistence is synchronous and verified BEFORE the create is dispatched.
    expect(order[0]).toBe('persist')
    expect(order[1]).toBe('dispatch')

    createGate.resolve(status({}))
    await start
    lane.dispose()
  })

  it('aborts with a typed error and sends nothing when persistence throws', async () => {
    const inner = createStorage()
    let writesBlocked = false
    const port: BatchWriteIntentStorage = {
      getItem: (key) => inner.getItem(key),
      setItem: (key, value) => {
        if (writesBlocked) throw new Error('quota exceeded')
        inner.setItem(key, value)
      },
      removeItem: (key) => inner.removeItem(key),
    }
    const { controller, api } = createLane({ storage: port })
    const lane = mustOwn(controller)

    writesBlocked = true
    lane.setFiles([csv('part.csv')])
    const result = await lane.start(REVISION())

    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.reason).toBe('persistence_unavailable')
    expect(api.calls).toHaveLength(0)
    expect(lane.getSnapshot().fault?.kind).toBe('persistence_unavailable')
    expect(lane.getSnapshot().phase).toBe('draft')
    lane.dispose()
  })
})

describe('abort before dispatch', () => {
  it('sends zero network calls when the lane is disposed before start', async () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)
    lane.setFiles([csv('part.csv')])

    lane.dispose()
    await expect(lane.start(REVISION())).resolves.toEqual({ ok: false, reason: 'disposed' })
    expect(api.calls).toHaveLength(0)
  })

  it('sends no create when disposed before start and writes nothing to the network', async () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)
    lane.setFiles([csv('part.csv')])

    // Disposing before dispatch is the guaranteed zero-call path: admission
    // runs before any persistence or request.
    lane.dispose()
    const result = await lane.start(REVISION())

    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.reason).toBe('disposed')
    expect(api.calls).toHaveLength(0)
  })

  it('aborts a create that is already in flight, sends no Cancel and no finalize', async () => {
    const api = createApiPort()
    const createGate = deferred<BatchStatus>()
    const controller = createManagedBatchController({
      api: {
        ...api.api,
        create: (dashboardId, _members, options) => {
          api.calls.push({ op: 'create', dashboardId, signal: options.signal })
          const signal = options.signal
          if (signal) {
            signal.addEventListener('abort', () => createGate.reject(Object.assign(new Error('aborted'), { code: 'ERR_CANCELED' })))
          }
          return createGate.promise
        },
      },
      storage,
      identity: () => currentIdentity(),
      clock: () => 0,
    })
    const lane = mustOwn(controller)
    lane.setFiles([csv('part.csv')])

    const start = lane.start(REVISION())
    await Promise.resolve()
    expect(api.calls.map((call) => call.op)).toEqual(['create'])
    const { signal } = api.calls[0]
    expect(signal?.aborted).toBe(false)

    lane.dispose()
    expect(signal?.aborted).toBe(true)
    await start

    expect(api.calls.map((call) => call.op)).toEqual(['create'])
    expect(api.calls.filter((call) => call.op === 'cancel')).toHaveLength(0)
  })
})

describe('dispose', () => {
  it('writes nothing, releases the lane and stops notification', () => {
    const lane = mustOwn(createLane().controller)
    lane.setFiles([csv('part.csv')])
    const listener = vi.fn()
    lane.subscribe(listener)

    lane.dispose()

    expect(storage.store.size).toBe(0)
    expect(activeManagedBatchLaneCount()).toBe(0)
    expect(lane.getSnapshot().disposed).toBe(true)
    expect(lane.getSnapshot().phase).toBe('disposed')

    listener.mockClear()
    lane.setFiles([csv('other.csv')])
    expect(listener).not.toHaveBeenCalled()
    expect(lane.getSnapshot().phase).toBe('disposed')
  })

  it('aborts an in-flight status read and sends no Cancel', async () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)
    lane.setFiles([csv('part.csv')])
    await lane.start(REVISION())

    // 140: the admission already handed its released write owner to the observer,
    // so its automatic read is outstanding. Answer it as a queued batch, then
    // the explicit refresh below is the second read and the one disposed under.
    await settleTurn()
    api.reads[0].settle(status({ status: IngestionBatchStatus.QUEUED }))
    await settleTurn()
    const read = lane.refreshStatus(REVISION())
    await Promise.resolve()
    expect(api.reads).toHaveLength(2)
    const { signal } = api.reads[1]
    expect(signal?.aborted).toBe(false)

    lane.dispose()
    expect(signal?.aborted).toBe(true)
    await read
    expect(api.calls.filter((call) => call.op === 'cancel')).toHaveLength(0)
  })
})

describe('start', () => {
  it('keeps a refused draft without dispatching anything', () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)

    const refused = lane.setFiles([csv('notes.txt')])
    expect(refused.ok).toBe(false)
    if (refused.ok) return
    expect(refused.result).toBe('extension')
    expect(lane.getSnapshot().draft).toEqual([])
    expect(api.calls).toHaveLength(0)
    lane.dispose()
  })

  it('refuses start without a draft', async () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)
    const result = await lane.start(REVISION())
    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.reason).toBe('stale_draft')
    expect(api.calls).toHaveLength(0)
    lane.dispose()
  })

  it('sends exactly one create, every member in order, and one finalize', async () => {
    const { controller, api } = createLane()
    const lane = mustOwn(controller)
    lane.setFiles([csv('part.csv'), csv('other.csv'), csv('part.csv')])

    const result = await lane.start(REVISION())
    expect(result.ok).toBe(true)
    const ops = api.calls.map((call) => call.op)
    // Exactly the declared transport, then the handoff's single automatic read.
    expect(ops).toEqual(['create', 'upload', 'upload', 'upload', 'finalize', 'getStatus'])
    expect(ops.filter((op) => op === 'create')).toHaveLength(1)
    expect(ops.filter((op) => op === 'finalize')).toHaveLength(1)
    // Create carries the declared inputs; the batch id is bound by ordinal.
    expect(lane.getSnapshot().batchId).toBe(BATCH_ID)
    lane.dispose()
  })

  it('projects the lane byte ledger into the transfer channel instead of relabelling the server ratio', async () => {
    const base = createApiPort()
    // A producer whose recorded ratio (49%) is well below the bytes this lane
    // actually sent (both members reported 100% locally).
    const port: ManagedBatchApiPort = {
      ...base.api,
      create: (_dashboardId, members) => Promise.resolve(status({
        members: members.map((entry, ordinal) => member({
          id: `m-${ordinal}`,
          ordinal,
          filename: entry.filename,
          extension: entry.extension,
        })),
      })),
      uploadMember: (_dashboardId, batchId, memberId, _file, options) => {
        options.onUploadProgress?.(100)
        return Promise.resolve(status({
          id: batchId,
          status: IngestionBatchStatus.PREPARING,
          members: [member({ id: memberId, ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
          uploaded_members: 1,
          progress: 25,
        }))
      },
      finalize: (_dashboardId, batchId) => Promise.resolve(status({
        id: batchId,
        status: IngestionBatchStatus.QUEUED,
        uploaded_members: 2,
        prepared_members: 0,
        progress: 49,
      })),
    }
    const api = { ...base, api: port }
    const lane = mustOwn(createLane({ api }).controller)
    lane.setFiles([csv('a.csv'), csv('b.csv')])

    await lane.start(REVISION())

    const view = lane.getSnapshot().view
    if (view?.ok !== true) throw new Error('expected a published view')
    // The transfer channel is the client's own byte ledger; the producer's
    // recorded 49% remains the server channel.
    expect(view.transfer).toMatchObject({ mode: 'local', percent: 100, complete: false })
    expect(view.server.percent).toBe(49)
    expect(view.progressLabel).toBe('Transfer 100% \u00b7 server 49%')
    lane.dispose()
  })
})
