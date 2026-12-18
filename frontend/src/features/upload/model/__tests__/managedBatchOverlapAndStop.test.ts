import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ErrorCode,
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../../shared/types/enums'
import type { BatchInput, BatchMemberStatus, BatchStatus } from '../../../../shared/types/ingestionBatch.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
} from '../../../../shared/auth/tokenStore'
import { resolveBatchWriteIntent, type BatchWriteIntentStorage } from '../managedBatchPersistence'
import { resolveOverlapReport, type ManagedBatchUploadPolicy } from '../managedBatchState'
import {
  activeManagedBatchLaneCount,
  createManagedBatchController,
  type ManagedBatchApiPort,
  type ManagedBatchCommandResult,
  type ManagedBatchController,
  type ManagedBatchControllerIdentity,
  type ManagedBatchMemberTransfer,
} from '../useManagedBatchController'

// ---------------------------------------------------------------------------
// 018 · handle overlap and cancel.
//
// Overlap detection is the SERVER's answer, never a local date comparison: the
// categorical overlap the producer reports (and the confirmed Load revision it
// fences on) is compared with the inventory this batch sent. These cases pin
// the 018 contract 019/020/021 consume:
//
//   * a non-overlapping batch proceeds to publication WITHOUT a Load, and the
//     one ad-hoc Load refusal is a definite "no confirm owed", never a resend;
//   * Load is enabled only for the exact current `(generation,
//     warning_revision)` tuple; a stale, repeated or foreign tuple refuses
//     before any persistence or dispatch;
//   * a repeated warning is a fresh tuple: generation moved, revision stayed;
//   * a completed batch wins over a stale failure and stays terminal history;
//   * Stop during transfer sends nothing further, keeps the sent members and
//     surfaces the exact stopped state as an explicit command result;
//   * a lost Load or a lost Cancel is an UNCERTAIN write: one sentinel, the
//     finite reconciliation budget, and no replay on repeat;
//   * hiding and disposal are not navigation commands and never Cancel.
//
// Nothing here uses React, a real timer or a wall clock.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-ovl'
const ACTOR_ID = 'actor-ovl'

/** The advertised policy these cases admit against. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 50,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 100 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})
const BATCH_ID = 'batch-ovl'

const INCOMING = ['2026-01-05', '2026-01-12'] as const
/** The days this lane's own upload indexed, when it sent them. */
const SENT_DATES = ['2026-01-05'] as const
const OVERLAP: BatchStatus['result'] = {
  counts: { source_rows: 4, eligible_rows: 3, excluded_rows: 1, aggregate_rows: 2 },
  published_revision: 2,
  incoming_dates: [...INCOMING],
}

function csv(name: string): File {
  return new File(['a,b\n1,2\n'], name, { type: 'text/csv' })
}

function member(
  overrides: Partial<BatchMemberStatus> & Pick<BatchMemberStatus, 'id' | 'ordinal'>,
): BatchMemberStatus {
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

/** The single-member admitted inventory, with its one slot accepted. */
function admitted(uploaded = 0, overrides: Partial<BatchStatus> = {}): BatchStatus {
  return status({
    members: [member({
      id: 'm-0',
      ordinal: 0,
      status: uploaded > 0 ? IngestionMemberStatus.UPLOADED : IngestionMemberStatus.DECLARED,
    })],
    uploaded_members: uploaded,
    ...overrides,
  })
}

/** The typed overlap report the producer persists for one level. */
function overlapReport(
  level: 'none' | 'date_overlap' | 'key_overlap',
  confirmationRequired: boolean,
  dates: readonly string[] = [...INCOMING],
): NonNullable<BatchStatus['overlap']> {
  const matching = confirmationRequired ? 2 : 0
  return {
    level,
    confirmation_required: confirmationRequired,
    digest: `digest-${level}-${confirmationRequired ? 'confirm' : 'notice'}-${dates.join('_')}`,
    incoming_dates: [...dates],
    overlapping_dates: [...dates],
    aggregate_rows: {
      incoming: 2,
      matching,
      new: 2 - matching,
      identical: 0,
      per_graph: [],
    },
    excluded_chart_ids: [],
  }
}

/** The publication stop the producer reports when data overlaps. */
function awaiting(
  generation: number,
  warningRevision: number | null,
  dates: readonly string[] = [...INCOMING],
  level: 'date_overlap' | 'key_overlap' = 'key_overlap',
): BatchStatus {
  return status({
    generation,
    status: IngestionBatchStatus.AWAITING_CONFIRMATION,
    members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
    uploaded_members: 1,
    prepared_members: 1,
    progress: 100,
    warning_revision: warningRevision,
    incoming_dates: warningRevision === null ? [] : [...dates],
    overlap: warningRevision === null
      ? null
      : overlapReport(level, true, dates),
    cleanup_status: IngestionCleanupStatus.PENDING,
  })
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

function deferred<T>() {
  let settled = false
  let resolve!: (value: T) => void
  let reject!: (reason: Error) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = (value) => { if (!settled) { settled = true; res(value) } }
    reject = (reason) => { if (!settled) { settled = true; rej(reason) } }
  })
  promise.catch(() => undefined)
  return { promise, resolve, reject }
}

type RecordedOp = 'create' | 'upload' | 'finalize' | 'getStatus' | 'load' | 'cancel' | 'clearData'

interface RecordedCall {
  op: RecordedOp
  batchId?: string
  generation?: number
  warningRevision?: number
  reportDigest?: string | null
  memberId?: string
}

/** A server refusal shaped like the shared RFC 9457 axios error. */
function serverFault(httpStatus: number, code: ErrorCode = ErrorCode.INVALID_TRANSITION): Error {
  return Object.assign(new Error(`server ${httpStatus}`), {
    response: { status: httpStatus, data: { code, detail: `server ${httpStatus}` } },
  })
}

/** A dispatched write whose answer was never received. */
function lostResponse(): Error {
  return Object.assign(new Error('Network Error'), { code: 'ECONNABORTED' })
}

interface PendingWrite<T> {
  resolve: (value: T) => void
  reject: (error: Error) => void
}

/** A double whose create always answers the full declared inventory. */
function createApiPort() {
  const calls: RecordedCall[] = []
  const creates: PendingWrite<BatchStatus>[] = []
  const uploads: Array<PendingWrite<BatchStatus> & { aborted: () => boolean }> = []
  const finalizes: PendingWrite<BatchStatus>[] = []
  const reads: PendingWrite<BatchStatus>[] = []
  const loads: Array<PendingWrite<BatchStatus> & { aborted: () => boolean }> = []
  const cancels: Array<PendingWrite<BatchStatus> & { aborted: () => boolean }> = []

  function gate<T>(signal: AbortSignal | undefined) {
    const pending = deferred<T>()
    signal?.addEventListener('abort', () => {
      pending.reject(Object.assign(new Error('aborted'), { code: 'ERR_CANCELED' }))
    })
    return {
      promise: pending.promise,
      resolve: pending.resolve,
      reject: pending.reject,
      aborted: () => signal?.aborted === true,
      signal,
    }
  }

  /** The admitted inventory for the declaration the case sent. */
  function admittedFor(declaration: readonly BatchInput[], uploaded = 0): BatchStatus {
    return status({
      members: declaration.map((declared, ordinal) => member({
        id: `m-${ordinal}`,
        ordinal,
        filename: declared.filename,
        extension: declared.extension,
        status: ordinal < uploaded ? IngestionMemberStatus.UPLOADED : IngestionMemberStatus.DECLARED,
      })),
      uploaded_members: uploaded,
    })
  }

  const create: ManagedBatchApiPort['create'] = (_dashboardId, members, options) => {
    calls.push({ op: 'create' })
    const entry = gate<BatchStatus>(options.signal)
    creates.push(entry)
    return entry.promise.then((value) => admittedFor(members, value.uploaded_members))
  }

  const api: ManagedBatchApiPort = {
    create,
    uploadMember: (_dashboardId, _batchId, memberId, _file, options) => {
      calls.push({ op: 'upload', memberId })
      const entry = gate<BatchStatus>(options.signal)
      uploads.push(entry)
      return entry.promise
    },
    finalize: (_dashboardId, _batchId, options) => {
      calls.push({ op: 'finalize' })
      const entry = gate<BatchStatus>(options.signal)
      finalizes.push(entry)
      return entry.promise
    },
    getStatus: (_dashboardId, batchId, options) => {
      calls.push({ op: 'getStatus', batchId })
      const entry = gate<BatchStatus>(options.signal)
      reads.push(entry)
      return entry.promise
    },
    load: (_dashboardId, batchId, request, options) => {
      calls.push({
        op: 'load',
        batchId,
        generation: request.generation,
        warningRevision: request.warning_revision,
        reportDigest: request.report_digest,
      })
      const entry = gate<BatchStatus>(options.signal)
      loads.push(entry)
      return entry.promise
    },
    cancel: (_dashboardId, batchId, options) => {
      calls.push({ op: 'cancel', batchId })
      const entry = gate<BatchStatus>(options.signal)
      cancels.push(entry)
      return entry.promise
    },
    clearData: () => Promise.reject(new Error('clearData is not part of 018')),
  }

  return { api, create, calls, creates, uploads, finalizes, reads, loads, cancels }
}

type ApiDouble = ReturnType<typeof createApiPort>

function createClock(start = 1_000) {
  let current = start
  return {
    now: (): number => current,
    advance: (ms: number): void => { current += ms },
  }
}

function currentIdentity(overrides: Partial<ManagedBatchControllerIdentity> = {}): ManagedBatchControllerIdentity {
  return {
    actorId: ACTOR_ID,
    dashboardId: DASHBOARD_ID,
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    ...overrides,
  }
}

const REVISION = (): number => getAuthenticatedSessionAuthority().revision

let storage: ReturnType<typeof createStorage>
let live: ManagedBatchController[] = []

function createLane(overrides: {
  api?: ApiDouble
  clock?: ReturnType<typeof createClock>
  storage?: BatchWriteIntentStorage
} = {}) {
  const api = overrides.api ?? createApiPort()
  const clock = overrides.clock ?? createClock()
  const controller = createManagedBatchController({
    api: api.api,
    storage: overrides.storage ?? storage,
    identity: () => currentIdentity(),
    clock: clock.now,
    // Real microtask scheduling with the real timers cleared in teardown: the
    // bounded Stop wait must be able to expire, and no poll interval runs
    // because these cases never call `observeKnownBatch`.
    setTimeout: (callback: () => void, delayMs: number) => Number(setTimeout(callback, delayMs)),
    clearTimeout: (handle: number) => clearTimeout(handle),
  })
  if (!controller.ok) throw new Error('expected an owned lane')
  controller.applyCapability({ status: 'ready', policy: POLICY })
  live.push(controller)
  return { lane: controller, api, clock }
}

/** Drain the microtask queue so a settled write publishes before a check. */
async function flush(turns = 12): Promise<void> {
  for (let index = 0; index < turns; index += 1) await Promise.resolve()
}

/** Let a chained async command (and the read it hands off to) settle. */
async function settleTurn(): Promise<void> {
  await new Promise((resolve) => { setTimeout(resolve, 0) })
  await flush()
}

type Refusal = Extract<ManagedBatchCommandResult, { ok: false }>

function expectFailure(result: ManagedBatchCommandResult): Refusal {
  if (result.ok) throw new Error('expected a refused command')
  return result
}

function transfers(lane: ManagedBatchController): readonly ManagedBatchMemberTransfer[] {
  return lane.getSnapshot().transfer
}

/** The persisted write-intent resolution for this lane's scope. */
function storedIntent() {
  return resolveBatchWriteIntent(storage, {
    actorId: ACTOR_ID,
    sessionRevision: REVISION(),
    dashboardId: DASHBOARD_ID,
  })
}

const OPS = (api: ApiDouble): RecordedOp[] => api.calls.map((call) => call.op)

/**
 * Drive the admission of one file up to `AWAITING_CONFIRMATION`.
 *
 * `sentDates` are the days the producer reported indexing for this member. When
 * they are left out the lane indexed nothing, so the warning's dates cannot be
 * explained by what it sent.
 */
async function reachWarning(
  lane: ManagedBatchController,
  api: ApiDouble,
  tuple: { generation: number; warningRevision: number | null },
  sentDates: readonly string[] = [],
  level: 'date_overlap' | 'key_overlap' = 'key_overlap',
): Promise<void> {
  lane.setFiles([csv('a.csv')])
  const command = lane.start(REVISION())
  await flush()
  api.creates[0].resolve(status())
  await flush()
  // The producer's prepared index reports the days this member contributed.
  api.uploads[0].resolve(admitted(1, { incoming_dates: [...sentDates] }))
  await flush()
  api.finalizes[0].resolve(admitted(1, { status: IngestionBatchStatus.PREPARING }))
  await flush()
  // 140: a non-terminal finalize hands the released write owner to the bounded
  // observer, so its automatic read is the first status GET of this admission.
  // Answer it and pause the loop, so every case keeps starting from the same
  // settled shape with its own reads indexed from \pi.reads[1]\.
  api.reads[0].resolve(awaiting(
    tuple.generation,
    tuple.warningRevision,
    sentDates.length > 0 ? sentDates : [...INCOMING],
    level,
  ))
  await settleTurn()
  await command
  // The handoff loop is a background read: pause it so a case's own explicit
  // refresh is the only read it indexes.
  lane.abortObservation()
  await settleTurn()
  await flush()
}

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

describe('overlap levels and the Load decision', () => {
  it('requires a Load for a Level 3 warning even when the client sent every reported date', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 1, warningRevision: 4 }, [...SENT_DATES])

    const snapshot = lane.getSnapshot()
    expect(snapshot.view).toMatchObject({ ok: true, status: IngestionBatchStatus.AWAITING_CONFIRMATION })
    // The server report is the authority: a Level 3 key overlap owes a Load even
    // when this client's own inventory explains every reported date.
    expect(snapshot.overlap).toMatchObject({
      level: 'key_overlap',
      confirmationRequired: true,
      loadOwed: true,
      incomingDates: [...SENT_DATES],
      warning: { generation: 1, warningRevision: 4 },
    })
    if (snapshot.view?.ok !== true) throw new Error('expected a published view')
    expect(snapshot.view.loadEnabled).toBe(true)
    expect(snapshot.view.load).toEqual({ generation: 1, warning_revision: 4 })
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(0)

    const command = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.calls.filter((call) => call.op === 'load')).toEqual([{
      op: 'load',
      batchId: BATCH_ID,
      generation: 1,
      warningRevision: 4,
      reportDigest: snapshot.overlap?.digest,
    }])
    api.loads[0].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 2 }))
    await expect(command).resolves.toMatchObject({ ok: true, batchId: BATCH_ID })
  })

  it('never hides a Level 3 warning locally: the confirmation is always owed', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })
    expect(lane.getSnapshot().overlap).toMatchObject({
      level: 'key_overlap',
      confirmationRequired: true,
      loadOwed: true,
    })
    // The server report is the sole authority: the same awaiting report always
    // owes the decision, with no local dismissal path.
    expect(resolveOverlapReport({ batch: awaiting(3, 7) })).toMatchObject({
      loadOwed: true,
      confirmationRequired: true,
    })
  })

  it('treats a definite refusal of an ad-hoc Load as no confirmation owed, never a resend', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 1, warningRevision: 4 })

    // The producer refuses the confirmation because nothing was owed (a 4xx),
    // which is a DEFINITE refusal of THIS decision.
    const forced = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.loads).toHaveLength(1)
    api.loads[0].reject(serverFault(409))
    const result = await forced

    expect(expectFailure(result).reason).toBe('conflict')
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(1)
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(storedIntent()).toMatchObject({ kind: 'absent' })
    // The refusal settled this tuple: asking again sends nothing more.
    await expect(lane.loadObservedWarning(REVISION())).resolves.toEqual({ ok: false, reason: 'conflict' })
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(1)
  })

  it('requires a Load for a date warning and sends its exact tuple once', async () => {
    const { lane, api } = createLane()
    await reachWarning(
      lane,
      api,
      { generation: 1, warningRevision: 4 },
      [...SENT_DATES],
      'date_overlap',
    )

    const snapshot = lane.getSnapshot()
    expect(snapshot.overlap).toMatchObject({
      level: 'date_overlap',
      confirmationRequired: true,
      loadOwed: true,
      warning: { generation: 1, warningRevision: 4 },
      overlappingDates: [...SENT_DATES],
    })
    if (snapshot.view?.ok !== true) throw new Error('expected a published view')
    expect(snapshot.view.loadEnabled).toBe(true)
    expect(snapshot.view.load).toEqual({ generation: 1, warning_revision: 4 })
    expect(snapshot.view.notices).toContainEqual(
      expect.objectContaining({ kind: 'overlap_date_warning', severity: 'warning' }),
    )
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(0)

    const command = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.calls.filter((call) => call.op === 'load')).toEqual([{
      op: 'load',
      batchId: BATCH_ID,
      generation: 1,
      warningRevision: 4,
      reportDigest: snapshot.overlap?.digest,
    }])
    api.loads[0].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 2 }))
    await expect(command).resolves.toMatchObject({ ok: true, batchId: BATCH_ID })
  })

  it('cancels a date warning on the server once and never sends a Load', async () => {
    const { lane, api } = createLane()
    await reachWarning(
      lane,
      api,
      { generation: 2, warningRevision: 5 },
      [...SENT_DATES],
      'date_overlap',
    )
    expect(lane.getSnapshot().overlap).toMatchObject({
      level: 'date_overlap',
      loadOwed: true,
    })
    api.calls.length = 0

    const command = lane.cancel(REVISION())
    await flush()
    // Cancel first reads a fresh status, then sends the server cancel.
    expect(OPS(api)).toEqual(['getStatus'])
    api.reads[1].resolve(awaiting(2, 5, [...SENT_DATES], 'date_overlap'))
    await flush()
    expect(api.calls.filter((call) => call.op === 'cancel')).toEqual([
      { op: 'cancel', batchId: BATCH_ID },
    ])
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(0)
    api.cancels[0].resolve(admitted(1, {
      status: IngestionBatchStatus.CANCELLED,
      generation: 2,
      warning_revision: 5,
    }))
    await expect(command).resolves.toMatchObject({ ok: true })
    expect(lane.getSnapshot().view).toMatchObject({
      ok: true,
      status: IngestionBatchStatus.CANCELLED,
    })
    expect(lane.getSnapshot().overlap?.loadOwed ?? false).toBe(false)
  })
})

describe('warning tuple fencing', () => {
  it('sends exactly the observed Load tuple once for a current warning', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })
    expect(lane.getSnapshot().overlap).toMatchObject({ loadOwed: true, level: 'key_overlap' })

    const command = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.calls.filter((call) => call.op === 'load')).toMatchObject([
      { op: 'load', batchId: BATCH_ID, generation: 3, warningRevision: 7 },
    ])
    api.loads[0].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 4 }))
    await expect(command).resolves.toMatchObject({ ok: true, batchId: BATCH_ID })

    expect(lane.getSnapshot().view).toMatchObject({ ok: true, status: IngestionBatchStatus.QUEUED })
    // The producer left AWAITING_CONFIRMATION, so no warning is owed anymore.
    expect(lane.getSnapshot().overlap?.loadOwed ?? false).toBe(false)
    expect(lane.getSnapshot().overlap?.warning ?? null).toBeNull()
    // Answered, so the Load sentinel is resolved with the admission intent.
    expect(storedIntent()).toMatchObject({ kind: 'absent' })
  })

  it('refuses a tuple that is not the current observed warning before any dispatch', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })

    await expect(lane.loadObservedWarning(REVISION(), {
      tuple: { generation: 2, warningRevision: 7 },
    })).resolves.toEqual({ ok: false, reason: 'stale_warning' })
    await expect(lane.loadObservedWarning(REVISION(), {
      tuple: { generation: 3, warningRevision: 6 },
    })).resolves.toEqual({ ok: false, reason: 'stale_warning' })
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(0)
    // A stale attempt left nothing behind for a reconciler.
    expect(storedIntent()).toMatchObject({ kind: 'absent' })

    // The exact current tuple is the one that dispatches.
    const current = lane.loadObservedWarning(REVISION(), { tuple: { generation: 3, warningRevision: 7 } })
    await flush()
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(1)
    api.loads[0].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 4 }))
    await expect(current).resolves.toMatchObject({ ok: true })
  })

  it('fences a stale captured observation when the server warning moved meanwhile', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })
    const observed = { generation: 3, warningRevision: 7 }

    // A concurrent observer publishes a NEW warning tuple under the same batch.
    const reading = lane.refreshStatus(REVISION())
    await flush()
    api.reads[1].resolve(awaiting(5, 8))
    await reading
    expect(lane.getSnapshot().overlap).toMatchObject({ loadOwed: true, warning: { generation: 5, warningRevision: 8 } })

    // The user's captured tuple is no longer the current one: nothing is sent.
    await expect(lane.loadObservedWarning(REVISION(), { tuple: observed }))
      .resolves.toEqual({ ok: false, reason: 'stale_warning' })
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(0)
    // The fresh tuple is the only one that can be confirmed.
    const forced = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.calls.filter((call) => call.op === 'load')).toMatchObject([
      { op: 'load', batchId: BATCH_ID, generation: 5, warningRevision: 8 },
    ])
    api.loads[0].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 6 }))
    await forced
  })

  it('refuses any Load for a completed batch and keeps the terminal history', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })
    const reading = lane.refreshStatus(REVISION())
    await flush()
    api.reads[1].resolve(admitted(1, {
      generation: 4,
      status: IngestionBatchStatus.COMPLETED,
      warning_revision: null,
      incoming_dates: [...INCOMING],
      overlap: overlapReport('key_overlap', true, [...INCOMING]),
      result: OVERLAP,
      cleanup_status: IngestionCleanupStatus.COMPLETED,
      members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.COMPLETED })],
    }))
    await reading

    expect(lane.getSnapshot().view).toMatchObject({ ok: true, completed: true, terminal: true })
    expect(lane.getSnapshot().overlap).toMatchObject({ loadOwed: false, warning: null })
    await expect(lane.loadObservedWarning(REVISION())).resolves.toEqual({ ok: false, reason: 'stale_warning' })
    // A completed batch is never re-read and never Loaded.
    await expect(lane.refreshStatus(REVISION())).resolves.toEqual({ ok: false, reason: 'budget' })
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(0)
  })

  it('keeps a repeated warning as a fresh tuple that Load sends exactly once', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })

    const first = lane.loadObservedWarning(REVISION())
    await flush()
    api.loads[0].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 4 }))
    await first
    // The queued Load answer hands the released write owner to the observer:
    // answer its automatic read and pause the loop again.
    await settleTurn()
    api.reads[1].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 4 }))
    await settleTurn()
    lane.abortObservation()
    await settleTurn()

    // The producer stops a second time with another overlap: same published
    // revision (7), new generation. This explicit refresh is read 2 (read 0 was
    // the admission's handoff, read 1 was the Load handoff).
    const reading = lane.refreshStatus(REVISION())
    await flush()
    api.reads[2].resolve(awaiting(9, 7))
    await reading
    expect(lane.getSnapshot().overlap).toMatchObject({ loadOwed: true, warning: { generation: 9, warningRevision: 7 } })
    // The explicit refresh re-opened the loop: pause it before the next Load.
    lane.abortObservation()
    await settleTurn()

    const second = lane.loadObservedWarning(REVISION())
    await flush()
    api.loads[1].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 10 }))
    await second
    // The second queued answer hands off too; let its read settle.
    await settleTurn()
    api.reads[3].resolve(admitted(1, { status: IngestionBatchStatus.QUEUED, generation: 10 }))
    await settleTurn()
    expect(api.calls.filter((call) => call.op === 'load')).toMatchObject([
      { op: 'load', batchId: BATCH_ID, generation: 3, warningRevision: 7 },
      { op: 'load', batchId: BATCH_ID, generation: 9, warningRevision: 7 },
    ])
  })
})

describe('completed wins over a stale failure', () => {
  it('keeps a completed batch completed when an older FAILED status settles after it', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: null })

    // Two reads are in flight; the newer one (the completed answer) wins.
    const older = lane.refreshStatus(REVISION())
    await flush()
    const newer = lane.refreshStatus(REVISION())
    await flush()
    // The newer answer settles first, then the older one arrives late.
    api.reads[2].resolve(admitted(1, {
      generation: 4,
      status: IngestionBatchStatus.COMPLETED,
      incoming_dates: [...INCOMING],
      result: OVERLAP,
      cleanup_status: IngestionCleanupStatus.COMPLETED,
      members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.COMPLETED })],
    }))
    await newer
    api.reads[1].resolve(admitted(1, {
      generation: 2,
      status: IngestionBatchStatus.FAILED,
      error: { code: ErrorCode.VALIDATION_ERROR, detail: 'stale failure' },
    }))
    await older

    const snapshot = lane.getSnapshot()
    expect(snapshot.view).toMatchObject({ ok: true, completed: true, status: IngestionBatchStatus.COMPLETED })
    expect(snapshot.view?.ok === true && snapshot.view.failure.code).toBeNull()
    expect(snapshot.phase).toBe('idle')
  })
})

describe('Stop during transfer', () => {
  it('sends nothing further and keeps the members that were already transferred', async () => {
    const api = createApiPort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('a.csv'), csv('b.csv'), csv('c.csv')])
    const command = lane.start(REVISION())
    await flush()
    // The create answered the full inventory; member 0 is acknowledged below.
    api.creates[0].resolve(admitted(1))
    await flush()
    api.uploads[0].resolve(admitted(1, { members: [
      member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED }),
    ] }))
    await flush()
    expect(api.uploads).toHaveLength(2)
    api.calls.length = 0

    // Stop aborts the open PUT and sends nothing further itself.
    const stopping = lane.cancel(REVISION())
    await flush()
    expect(api.uploads[1].aborted()).toBe(true)
    // Only the one fresh status read: no member, no finalize.
    expect(OPS(api)).toEqual(['getStatus'])
    // The producer reports a batch it will no longer cancel: no Cancel follows.
    api.reads[0].resolve(admitted(1, { status: IngestionBatchStatus.COMPLETED }))
    const stopped = await stopping
    expect(stopped.ok).toBe(true)
    if (!stopped.ok || !('stop' in stopped)) throw new Error('expected a stopped command')
    expect(stopped.stop).toMatchObject({
      // The aborted PUT is neither resent nor called transferred: the lane's
      // settle path already marked it `uncertain` before Stop read the ledger.
      kind: 'stopped',
      transferred: [0],
      abortedMembers: [],
      notSent: [2],
    })
    expect(OPS(api)).toEqual(['getStatus'])
    expect(transfers(lane).map((entry) => [entry.ordinal, entry.state])).toEqual([
      [0, 'transferred'],
      [1, 'uncertain'],
      [2, 'not_sent'],
    ])
    expect(lane.getSnapshot().uncertain).toBe(true)
    await command
  })

  it('reports a stopped transfer as unsent when Stop lands before any PUT', async () => {
    const api = createApiPort()
    const { lane } = createLane({ api })
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())
    await flush()

    // The create is dispatched but not answered: the whole inventory is unsent.
    const stopped = await lane.cancel(REVISION())
    expect(stopped.ok).toBe(true)
    if (!stopped.ok || !('stop' in stopped)) throw new Error('expected a stopped command')
    expect(stopped.stop).toMatchObject({ transferred: [], abortedMembers: [], notSent: [0] })
    expect(OPS(api)).toEqual(['create'])
    await command
  })
})

describe('definite refusal', () => {
  it('surfaces a refused Stop without replaying or leaving an uncertain sentinel', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: null })
    api.calls.length = 0

    const command = lane.cancel(REVISION())
    await flush()
    // `cancel` first reads fresh status: no Cancel is sent before it answers.
    expect(OPS(api)).toEqual(['getStatus'])
    // `reads[0]` is the warning read from `reachWarning`; this Stop added the
    // second one.
    api.reads[1].resolve(awaiting(3, 5))
    await flush()
    expect(OPS(api)).toEqual(['getStatus', 'cancel'])

    api.cancels[0].reject(serverFault(409))
    const result = await command
    expect(expectFailure(result).reason).toBe('conflict')
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(storedIntent()).toMatchObject({ kind: 'absent' })
    expect(OPS(api).filter((op) => op === 'cancel')).toHaveLength(1)
  })
})

describe('a lost response is uncertain, never replayed', () => {
  it('keeps the Load sentinel and the reconciliation budget, and never resends the Load', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })

    const command = lane.loadObservedWarning(REVISION())
    await flush()
    api.loads[0].reject(lostResponse())
    const result = await command
    expect(expectFailure(result).failure?.kind).toBe('timeout')

    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(storedIntent()).toMatchObject({
      kind: 'current',
      uncertain: { load: { batchId: BATCH_ID, generation: 3, warningRevision: 7 } },
    })
    // The warning is still owed, but a repeat is refused: one send per decision.
    expect(expectFailure(await lane.loadObservedWarning(REVISION())).reason).toBe('uncertain')
    expect(lane.getSnapshot().overlap).toMatchObject({ loadOwed: true, uncertain: true })
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(1)
  })

  it('keeps the Cancel sentinel on a lost response and never resends or double-dispatches Stop', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: null })
    api.calls.length = 0

    const command = lane.cancel(REVISION())
    await flush()
    api.reads[1].resolve(awaiting(3, 5))
    await flush()
    api.cancels[0].reject(lostResponse())
    const result = await command
    expect(expectFailure(result).failure?.kind).toBe('timeout')

    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(storedIntent()).toMatchObject({ kind: 'current', uncertain: { cancel: true } })
    // A second Stop is refused without another read or Cancel dispatch.
    expect(expectFailure(await lane.cancel(REVISION())).reason).toBe('uncertain')
    expect(OPS(api)).toEqual(['getStatus', 'cancel'])
  })
})

describe('hiding and navigation never Cancel', () => {
  it('sends no Cancel when the surface hides, regains focus or the lane is disposed', async () => {
    const { lane, api } = createLane()
    await reachWarning(lane, api, { generation: 3, warningRevision: 7 })
    expect(lane.getSnapshot().overlap).toMatchObject({ loadOwed: true })

    lane.setVisible(false)
    lane.setVisible(true)
    lane.focus()
    lane.dispose()

    expect(OPS(api).filter((op) => op === 'cancel')).toHaveLength(0)
    expect(OPS(api).filter((op) => op === 'load')).toHaveLength(0)
  })
})
