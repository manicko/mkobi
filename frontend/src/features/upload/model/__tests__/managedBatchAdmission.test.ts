import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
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
import {
  batchWriteIntentStorageKey,
  readBatchWriteIntent,
  resolveBatchWriteIntent,
  type BatchWriteIntentStorage,
} from '../managedBatchPersistence'
import {
  ADMISSION_LIMITS,
  activeManagedBatchLaneCount,
  admissionBudgetMs,
  createManagedBatchController,
  type ManagedBatchApiPort,
  type ManagedBatchCommandResult,
  type ManagedBatchController,
  type ManagedBatchControllerIdentity,
  type ManagedBatchMemberTransfer,
} from '../useManagedBatchController'
import type { ManagedBatchUploadPolicy } from '../managedBatchState'

// ---------------------------------------------------------------------------
// 017 · send one batch inventory.
//
// The admission is an explicit, deterministic state machine over
// `create -> upload each member exactly once, in ordinal order -> finalize`.
// These cases pin the 017 contract 018/021 consume:
//
//   * EXACT send count — one create, N sequential member PUTs in ordinal order,
//     one finalize — asserted as one literal call sequence;
//   * a duplicate draft entry is a SEPARATE member with its own ordinal;
//   * a partial transfer is visible per member, never as one global error;
//   * a 422 on create/finalize retains the draft and surfaces the typed failure;
//   * a lost create / PUT / finalize is an UNCERTAIN write: the sentinel stays,
//     the reconciliation budget is armed and the request is NEVER resent;
//   * the local admission window is DERIVED from the advertised duration (and
//     from the producer's own anchored deadline), so it refuses BEFORE the first
//     dispatch once spent, and byte 100 alone never authorizes finalize;
//   * a known-id persistence failure keeps only in-memory observation and stops
//     every further write.
//
// Nothing here uses React, a real timer or a wall clock.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-1'
const ACTOR_ID = 'actor-1'
const BATCH_ID = 'batch-1'

/** The advertised policy these cases admit against. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 50,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 100 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})

function csv(name: string, contents = 'a,b\n1,2\n'): File {
  return new File([contents], name, { type: 'text/csv' })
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

/** The admitted inventory for `inputs`, with the first `uploaded` slots accepted. */
function admitted(
  inputs: readonly BatchInput[],
  uploaded = 0,
  overrides: Partial<BatchStatus> = {},
): BatchStatus {
  return status({
    members: inputs.map((entry, ordinal) => member({
      id: `m-${ordinal}`,
      ordinal,
      filename: entry.filename,
      extension: entry.extension,
      status: ordinal < uploaded ? IngestionMemberStatus.UPLOADED : IngestionMemberStatus.DECLARED,
    })),
    uploaded_members: uploaded,
    ...overrides,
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

/** A gate the case settles in exactly one direction. */
function deferred<T>() {
  let settled = false
  let resolve!: (value: T) => void
  let reject!: (reason: Error) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = (value) => { if (!settled) { settled = true; res(value) } }
    reject = (reason) => { if (!settled) { settled = true; rej(reason) } }
  })
  // A write that is lost is never awaited by the test that caused it.
  promise.catch(() => undefined)
  return { promise, resolve, reject }
}

/** One recorded dispatch, in send order. */
type RecordedOp = 'create' | 'upload' | 'finalize'

interface RecordedCall {
  op: RecordedOp
  ordinal?: number
  memberId?: string
  filename?: string
}

/** A server refusal shaped like the shared RFC 9457 axios error. */
function serverFault(httpStatus: number, code: string): Error {
  return Object.assign(new Error(`server ${httpStatus}`), {
    response: { status: httpStatus, data: { code, detail: `server ${httpStatus}` } },
  })
}

/** A dispatched write whose answer was never received. */
function lostResponse(code = 'ECONNABORTED'): Error {
  return Object.assign(new Error('Network Error'), { code })
}

interface PendingCreate { inputs: readonly BatchInput[]; answer: (value: BatchStatus) => void; fail: (error: Error) => void }
interface PendingUpload { ordinal: number; memberId: string; file: File; answer: (value: BatchStatus) => void; fail: (error: Error) => void }
interface PendingFinalize { answer: (value: BatchStatus) => void; fail: (error: Error) => void }

/**
 * A faithful, abort-aware double of `ingestionBatchApi`.
 *
 * Every write resolves from a deferred the case settles by hand, so a case can
 * hold a write in flight and then lose its answer without racing the test.
 */
function createApiPort() {
  const calls: RecordedCall[] = []
  const creates: PendingCreate[] = []
  const uploads: PendingUpload[] = []
  const finalizes: PendingFinalize[] = []

  function track<T>(signal: AbortSignal | undefined, settle: (value: T) => void, fail: (error: Error) => void) {
    const gate = deferred<T>()
    signal?.addEventListener('abort', () => {
      gate.reject(Object.assign(new Error('aborted'), { code: 'ERR_CANCELED' }))
    })
    return { promise: gate.promise, answer: (value: T) => { settle(value); gate.resolve(value) }, fail: (error: Error) => { fail(error); gate.reject(error) } }
  }

  const api: ManagedBatchApiPort = {
    create: (_dashboardId, inputs, options) => {
      calls.push({ op: 'create' })
      const entry = track<BatchStatus>(options.signal, () => undefined, () => undefined)
      creates.push({ inputs, answer: entry.answer, fail: entry.fail })
      return entry.promise
    },
    uploadMember: (_dashboardId, _batchId, memberId, file, options) => {
      const ordinal = Number(memberId.replace(/^m-/, ''))
      calls.push({ op: 'upload', ordinal, memberId, filename: file.name })
      // A real client reports byte progress for the member it is sending; byte
      // 100 here is a transfer milestone, never server completion.
      options.onUploadProgress?.(100)
      const entry = track<BatchStatus>(options.signal, () => undefined, () => undefined)
      uploads.push({ ordinal, memberId, file, answer: entry.answer, fail: entry.fail })
      return entry.promise
    },
    finalize: (_dashboardId, _batchId, options) => {
      calls.push({ op: 'finalize' })
      const entry = track<BatchStatus>(options.signal, () => undefined, () => undefined)
      finalizes.push({ answer: entry.answer, fail: entry.fail })
      return entry.promise
    },
    getStatus: () => Promise.reject(new Error('getStatus is not part of the admission')),
    load: () => Promise.reject(new Error('load is not part of the admission')),
    cancel: () => Promise.reject(new Error('cancel is not part of the admission')),
    clearData: () => Promise.reject(new Error('clearData is not part of the admission')),
  }

  return { api, calls, creates, uploads, finalizes }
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
  monotonic?: () => number
  policy?: ManagedBatchUploadPolicy | null
} = {}) {
  const api = overrides.api ?? createApiPort()
  const clock = overrides.clock ?? createClock()
  const controller = createManagedBatchController({
    api: api.api,
    storage: overrides.storage ?? storage,
    identity: () => currentIdentity(),
    clock: clock.now,
    ...(overrides.monotonic === undefined ? {} : { monotonic: overrides.monotonic }),
  })
  if (!controller.ok) throw new Error('expected an owned lane')
  const policy = overrides.policy === undefined ? POLICY : overrides.policy
  if (policy !== null) controller.applyCapability({ status: 'ready', policy })
  live.push(controller)
  return { lane: controller, api, clock }
}

/** Drain the microtask queue so a settled write publishes before a check. */
async function flush(turns = 10): Promise<void> {
  for (let index = 0; index < turns; index += 1) await Promise.resolve()
}

type Refusal = Extract<ManagedBatchCommandResult, { ok: false }>

function expectFailure(result: ManagedBatchCommandResult): Refusal {
  if (result.ok) throw new Error('expected a refused command')
  return result
}

/** The per-member transfer ledger the lane publishes. */
function transfers(lane: ManagedBatchController): readonly ManagedBatchMemberTransfer[] {
  return lane.getSnapshot().transfer
}

/** The persisted write-intent read for this lane's scope. */
function storedIntent() {
  return readBatchWriteIntent(storage, {
    actorId: ACTOR_ID,
    sessionRevision: REVISION(),
    dashboardId: DASHBOARD_ID,
  })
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

describe('exact send count', () => {
  it('sends one create, every member once in ordinal order, then one finalize', async () => {
    const { lane, api } = createLane()
    expect(lane.setFiles([csv('part.csv'), csv('other.csv'), csv('third.csv')]).ok).toBe(true)
    const command = lane.start(REVISION())
    await flush()

    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    api.uploads[1].answer(admitted(api.creates[0].inputs, 2))
    await flush()
    api.uploads[2].answer(admitted(api.creates[0].inputs, 3))
    await flush()
    api.finalizes[0].answer(admitted(api.creates[0].inputs, 3, { status: IngestionBatchStatus.QUEUED }))

    const result = await command
    expect(result).toMatchObject({ ok: true, batchId: BATCH_ID })
    expect(api.calls).toEqual([
      { op: 'create' },
      { op: 'upload', ordinal: 0, memberId: 'm-0', filename: 'part.csv' },
      { op: 'upload', ordinal: 1, memberId: 'm-1', filename: 'other.csv' },
      { op: 'upload', ordinal: 2, memberId: 'm-2', filename: 'third.csv' },
      { op: 'finalize' },
    ])
    // The create declared exactly the frozen draft, in draft order.
    expect(api.creates[0].inputs).toEqual([
      { filename: 'part.csv', extension: FileExtensionEnum.CSV },
      { filename: 'other.csv', extension: FileExtensionEnum.CSV },
      { filename: 'third.csv', extension: FileExtensionEnum.CSV },
    ])
    expect(lane.getSnapshot().batchId).toBe(BATCH_ID)
  })

  it('sends a duplicate basename as its own member with its own ordinal', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('part.csv', 'first\n'), csv('part.csv', 'second\n')])
    const draft = lane.getSnapshot().draft
    expect(draft).toHaveLength(2)
    expect(draft.map((entry) => entry.filename)).toEqual(['part.csv', 'part.csv'])
    expect(draft[0].id).not.toBe(draft[1].id)
    expect(draft.map((entry) => entry.ordinal)).toEqual([0, 1])

    const command = lane.start(REVISION())
    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    api.uploads[1].answer(admitted(api.creates[0].inputs, 2))
    await flush()
    api.finalizes[0].answer(admitted(api.creates[0].inputs, 2, { status: IngestionBatchStatus.QUEUED }))
    await expect(command).resolves.toMatchObject({ ok: true })

    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload', 'upload', 'finalize'])
    expect(api.uploads.map((upload) => [upload.ordinal, upload.memberId])).toEqual([[0, 'm-0'], [1, 'm-1']])
    // Each PUT carries its own local file, not one file twice.
    expect(api.uploads[0].file).toBe(draft[0].file)
    expect(api.uploads[1].file).toBe(draft[1].file)
    expect(api.creates[0].inputs).toEqual([
      { filename: 'part.csv', extension: FileExtensionEnum.CSV },
      { filename: 'part.csv', extension: FileExtensionEnum.CSV },
    ])
  })

  it('transfers strictly sequentially: the next PUT waits for the previous answer', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload'])
    expect(api.uploads.map((upload) => upload.ordinal)).toEqual([0])

    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    expect(api.uploads.map((upload) => upload.ordinal)).toEqual([0, 1])
    expect(api.calls.filter((call) => call.op === 'finalize')).toHaveLength(0)

    api.uploads[1].answer(admitted(api.creates[0].inputs, 2))
    await flush()
    expect(api.calls.filter((call) => call.op === 'finalize')).toHaveLength(1)

    api.finalizes[0].answer(admitted(api.creates[0].inputs, 2, { status: IngestionBatchStatus.QUEUED }))
    await expect(command).resolves.toMatchObject({ ok: true })
  })
})

describe('partial transfer is visible per member', () => {
  it('marks the accepted member transferred and the failed one failed, and finalizes nothing', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('first.csv'), csv('second.csv'), csv('third.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    api.uploads[1].fail(serverFault(422, 'VALIDATION_ERROR'))

    const result = expectFailure(await command)
    expect(result.reason).toBe('validation')
    expect(result.failure).toMatchObject({ kind: 'validation', status: 422 })

    expect(transfers(lane).map((entry) => [entry.ordinal, entry.memberId, entry.state, entry.percent])).toEqual([
      [0, 'm-0', 'transferred', 100],
      [1, 'm-1', 'failed', 100],
      [2, 'm-2', 'not_sent', null],
    ])
    // Exactly one member is at fault; the admission stops there.
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload', 'upload'])
    expect(lane.getSnapshot().batchId).toBe(BATCH_ID)
    expect(lane.getSnapshot().draft).toHaveLength(3)
  })

  it('reports byte progress on the member being sent, never on the others', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('first.csv'), csv('second.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    expect(transfers(lane).map((entry) => [entry.ordinal, entry.state, entry.percent])).toEqual([
      [0, 'uploading', 100],
      [1, 'not_sent', null],
    ])

    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    expect(transfers(lane).map((entry) => [entry.ordinal, entry.state])).toEqual([
      [0, 'transferred'],
      [1, 'uploading'],
    ])

    api.uploads[1].answer(admitted(api.creates[0].inputs, 2))
    await flush()
    api.finalizes[0].answer(admitted(api.creates[0].inputs, 2, { status: IngestionBatchStatus.QUEUED }))
    await command
  })
})

describe('a server refusal retains the draft', () => {
  it('keeps the draft and surfaces the typed failure when create answers 422', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].fail(serverFault(422, 'VALIDATION_ERROR'))

    const result = expectFailure(await command)
    expect(result.reason).toBe('validation')
    expect(result.failure).toMatchObject({ kind: 'validation', status: 422 })
    // No data loss: the draft is intact and can be adjusted.
    expect(lane.getSnapshot().draft.map((entry) => entry.filename)).toEqual(['a.csv', 'b.csv'])
    expect(lane.getSnapshot().phase).toBe('draft')
    // Nothing after a refused create is sent.
    expect(api.calls.map((call) => call.op)).toEqual(['create'])
  })

  it('keeps the draft and surfaces the typed failure when finalize answers 422', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    api.finalizes[0].fail(serverFault(422, 'VALIDATION_ERROR'))

    const result = expectFailure(await command)
    expect(result.reason).toBe('validation')
    expect(result.failure).toMatchObject({ kind: 'validation', status: 422 })
    expect(lane.getSnapshot().draft).toHaveLength(1)
    expect(lane.getSnapshot().phase).toBe('draft')
    // Exactly one finalize, and nobody sends another.
    expect(api.calls.filter((call) => call.op === 'finalize')).toHaveLength(1)
  })
})

describe('lost dispatched writes are uncertain, never replayed', () => {
  it('keeps the unknown-create sentinel, arms reconciliation and never resends the create', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    const command = lane.start(REVISION())

    await flush()
    expect(storedIntent().kind).toBe('current')
    api.creates[0].fail(lostResponse())

    const result = expectFailure(await command)
    expect(result.failure?.kind).toBe('timeout')
    // The create is still indicated as sent with no batch id: unknown create.
    const resolution = resolveBatchWriteIntent(storage, {
      actorId: ACTOR_ID,
      sessionRevision: REVISION(),
      dashboardId: DASHBOARD_ID,
    })
    expect(resolution.kind).toBe('current')
    if (resolution.kind !== 'current') return
    expect(resolution.uncertain.create).not.toBeNull()
    expect(resolution.uncertain.create?.batchId).toBeNull()
    // The reconciliation budget is armed and the batch id stays unknown.
    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(lane.getSnapshot().batchId).toBeNull()
    expect(lane.getSnapshot().observation.uncertainReadsRemaining).toBe(ADMISSION_LIMITS.uncertainReads)
    // Exactly one create was ever sent.
    expect(api.calls.map((call) => call.op)).toEqual(['create'])
  })

  it('refuses a new start after a lost create and still sends nothing', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv')])
    const first = lane.start(REVISION())

    await flush()
    api.creates[0].fail(lostResponse())
    expectFailure(await first)
    expect(lane.getSnapshot().uncertain).toBe(true)

    // A second explicit start does NOT replay the ambiguous create.
    const second = expectFailure(await lane.start(REVISION()))
    expect(second.reason).toBe('uncertain')
    expect(api.calls.map((call) => call.op)).toEqual(['create'])
    // The draft is retained and the draft cannot be reshaped under the sentinel.
    expect(lane.getSnapshot().draft).toHaveLength(1)
    expect(expectFailure(lane.setFiles([csv('b.csv')])).reason).toBe('uncertain')
    // The unknown-create sentinel is still there for a reload to observe.
    expect(resolveBatchWriteIntent(storage, {
      actorId: ACTOR_ID,
      sessionRevision: REVISION(),
      dashboardId: DASHBOARD_ID,
    })).toMatchObject({ kind: 'current', uncertain: { create: { batchId: null } } })
  })

  it('does not resend the ambiguous member PUT after a lost answer', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    api.uploads[0].fail(lostResponse())

    const result = expectFailure(await command)
    expect(result.failure?.kind).toBe('timeout')
    expect(transfers(lane).map((entry) => [entry.ordinal, entry.state])).toEqual([
      [0, 'uncertain'],
      [1, 'not_sent'],
    ])
    const resolution = resolveBatchWriteIntent(storage, {
      actorId: ACTOR_ID,
      sessionRevision: REVISION(),
      dashboardId: DASHBOARD_ID,
    })
    expect(resolution.kind).toBe('current')
    if (resolution.kind !== 'current') return
    expect(resolution.uncertain.upload).toBe(true)
    expect(resolution.record.known.batchId).toBe(BATCH_ID)
    expect(lane.getSnapshot().uncertain).toBe(true)
    // One create and one PUT: the ambiguous slot is not resent and the second
    // member is not started, and no finalize is sent.
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload'])
  })

  it('does not resend finalize after a lost answer', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    api.finalizes[0].fail(lostResponse())

    const result = expectFailure(await command)
    expect(result.failure?.kind).toBe('timeout')
    const resolution = resolveBatchWriteIntent(storage, {
      actorId: ACTOR_ID,
      sessionRevision: REVISION(),
      dashboardId: DASHBOARD_ID,
    })
    expect(resolution.kind).toBe('current')
    if (resolution.kind !== 'current') return
    expect(resolution.uncertain.finalize).toBe(true)
    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload', 'finalize'])
  })
})

describe('admission budget', () => {
  /** One ISO instant `seconds` after a fixed base, so no wall clock is read. */
  function isoAfter(base: number, seconds: number): string {
    return new Date(base + seconds * 1000).toISOString()
  }

  it('never begins a member PUT when the derived window expires after the create', async () => {
    const clock = createClock(0)
    const { lane, api } = createLane({ clock })
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())

    await flush()
    // The create is accepted, but the create alone consumed the window.
    clock.advance(admissionBudgetMs(POLICY.admissionTimeoutMs))
    api.creates[0].answer(admitted(api.creates[0].inputs))

    const result = expectFailure(await command)
    expect(result.reason).toBe('budget')
    expect(api.calls.map((call) => call.op)).toEqual(['create'])
    // The accepted batch stays known and observable; the draft is retained.
    expect(lane.getSnapshot().batchId).toBe(BATCH_ID)
    expect(lane.getSnapshot().draft).toHaveLength(1)
  })

  it('does not start the next member when the budget is exhausted mid-transfer', async () => {
    const clock = createClock(0)
    const { lane, api } = createLane({ clock })
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    clock.advance(admissionBudgetMs(POLICY.admissionTimeoutMs))
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))

    const result = expectFailure(await command)
    expect(result.reason).toBe('budget')
    // The accepted member stays; the untouched member is never sent.
    expect(transfers(lane).map((entry) => [entry.ordinal, entry.state])).toEqual([
      [0, 'transferred'],
      [1, 'not_sent'],
    ])
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload'])
    expect(api.calls.filter((call) => call.op === 'finalize')).toHaveLength(0)
  })

  it('keeps a long admission running past the window a fixed client bound would have closed', async () => {
    const clock = createClock(0)
    const { lane, api } = createLane({
      clock,
      policy: { ...POLICY, admissionTimeoutMs: 300_000 },
    })
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    // Well past any former fixed client window, and still inside the advertised
    // one: the transfer must continue.
    clock.advance(200_000)
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload'])

    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))
    await flush()
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload', 'finalize'])
    api.finalizes[0].answer(admitted(api.creates[0].inputs, 1, {
      status: IngestionBatchStatus.QUEUED,
    }))
    await expect(command).resolves.toMatchObject({ ok: true, batchId: BATCH_ID })
  })

  it('refuses the next request once the producer-anchored deadline has passed', async () => {
    const clock = createClock(0)
    let monotonic = 5_000
    const { lane, api } = createLane({ clock, monotonic: () => monotonic })
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    const command = lane.start(REVISION())

    await flush()
    // The producer's own pair says 30 seconds remain at the instant it read
    // them, so the locally anchored window closes 20 seconds from arrival.
    api.creates[0].answer(admitted(api.creates[0].inputs, 0, {
      server_time: isoAfter(Date.UTC(2026, 0, 1), 0),
      admission_deadline: isoAfter(Date.UTC(2026, 0, 1), 30),
    }))
    await flush()
    monotonic += 20_001
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1))

    const result = expectFailure(await command)
    expect(result.reason).toBe('budget')
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload'])
    expect(transfers(lane).map((entry) => [entry.ordinal, entry.state])).toEqual([
      [0, 'transferred'],
      [1, 'not_sent'],
    ])
  })

  it('never rebases the anchored deadline from a later accepted answer', async () => {
    const clock = createClock(0)
    let monotonic = 5_000
    const { lane, api } = createLane({ clock, monotonic: () => monotonic })
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    const command = lane.start(REVISION())

    await flush()
    const base = Date.UTC(2026, 0, 1)
    api.creates[0].answer(admitted(api.creates[0].inputs, 0, {
      server_time: isoAfter(base, 0),
      admission_deadline: isoAfter(base, 30),
    }))
    await flush()
    // The window is spent before the first member's answer arrives ...
    monotonic += 20_001
    // ... and that answer carries a far-future pair. It must be ignored: the
    // window was anchored once, at the create.
    api.uploads[0].answer(admitted(api.creates[0].inputs, 1, {
      server_time: isoAfter(base, 1),
      admission_deadline: isoAfter(base, 600),
    }))

    const result = expectFailure(await command)
    expect(result.reason).toBe('budget')
    // No rebase and no replay: one create, one PUT, nothing else ever sent.
    expect(api.calls.map((call) => call.op)).toEqual(['create', 'upload'])
    expect(transfers(lane).map((entry) => [entry.ordinal, entry.state])).toEqual([
      [0, 'transferred'],
      [1, 'not_sent'],
    ])
  })

  it('never finalizes on a byte-100 transfer that the server has not acknowledged', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())

    await flush()
    api.creates[0].answer(admitted(api.creates[0].inputs))
    await flush()
    // The client has reported byte 100 for member 0; the PUT is still open and
    // the server still reports the member DECLARED.
    expect(transfers(lane)[0]).toMatchObject({ state: 'uploading', percent: 100 })
    expect(api.calls.filter((call) => call.op === 'finalize')).toHaveLength(0)

    // A response that does NOT establish the member as uploaded is a contract
    // failure: byte 100 alone is never an upload acknowledgment.
    api.uploads[0].answer(admitted(api.creates[0].inputs, 0))
    const result = expectFailure(await command)
    expect(result.reason).toBe('invalid_response')
    expect(api.calls.filter((call) => call.op === 'finalize')).toHaveLength(0)
  })
})

describe('known id persistence failure', () => {
  it('keeps the in-memory batch id, stops further writes and keeps the sentinel', async () => {
    const inner = createStorage()
    /** The first write count at which the port starts refusing (0 = never). */
    let refuseFrom = 0
    let writes = 0
    const port: BatchWriteIntentStorage = {
      getItem: (key) => inner.getItem(key),
      setItem: (key, value) => {
        writes += 1
        if (refuseFrom > 0 && writes >= refuseFrom) throw new Error('quota exceeded')
        inner.setItem(key, value)
      },
      removeItem: (key) => inner.removeItem(key),
    }
    const { lane, api } = createLane({ storage: port })
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())

    await flush()
    // The unknown-create intent write is the first write; the known-id write
    // that follows the accepted create is the second, and that one fails.
    expect(writes).toBe(1)
    refuseFrom = 2
    api.creates[0].answer(admitted(api.creates[0].inputs))

    const result = expectFailure(await command)
    expect(result.reason).toBe('persistence_unavailable')
    // Only in-memory observation continues: the id is kept, no member is sent.
    expect(lane.getSnapshot().batchId).toBe(BATCH_ID)
    expect(api.calls.map((call) => call.op)).toEqual(['create'])
    // The persisted record is still the unknown-create sentinel.
    const key = batchWriteIntentStorageKey({ actorId: ACTOR_ID, sessionRevision: REVISION(), dashboardId: DASHBOARD_ID })
    expect(inner.getItem(key)).not.toBeNull()
  })
})
