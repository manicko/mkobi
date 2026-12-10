import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
  PackageDataStatus,
} from '../../../../shared/types/enums'
import type {
  BatchClearResult,
  BatchInput,
  BatchMemberStatus,
  BatchStatus,
  DashboardPackageDataState,
  OverlapReport,
} from '../../../../shared/types/ingestionBatch.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
  revokeAuthenticatedSession,
} from '../../../../shared/auth/tokenStore'
import {
  readBatchWriteIntent,
  resolveBatchWriteIntent,
  type BatchWriteIntentStorage,
} from '../managedBatchPersistence'
import {
  activeManagedBatchLaneCount,
  admissionBudgetMs,
  createManagedBatchController,
  type ManagedBatchApiPort,
  type ManagedBatchCommandResult,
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
// 181 · a fresh managed admission after a terminal batch.
//
// Task 177/181 defect: a lane that survives dialog open/close kept the batch id
// of a finished attempt, so choosing another file and pressing Start created a
// new server batch that `runAdmission` then rejected as "another batch" — no
// member PUT, no finalize, the producer left admitting, and the completed
// result of the previous batch still rendered.
//
// The repair is an attempt-lifetime transition in the controller, not a weaker
// batch-id check. These cases pin:
//
//   * case 1 — a completed attempt is retired on the new draft, and B sends its
//     own create/PUTs/finalize with no A id, member id or file/date evidence;
//   * case 2 — the `'names another batch.'` guard still refuses a foreign id in
//     both directions (create, status read, finalize response) and keeps the
//     persisted intent;
//   * case 3 — COMPLETED/FAILED/CANCELLED/EXPIRED retire; AWAITING_CONFIRMATION
//     never does, even though a legacy `retryable` flag is true for it;
//   * case 4 — a late A response and a stale A timer cannot reach B;
//   * case 5 — B opens its own bounded window and a double Start stays single-send;
//   * case 6 — lane-lifetime state (clear tokens, visibility) and the monotonic
//     epoch survive the transition; disposed/revoked lanes refuse it;
//   * case 7 — a Load decision made for A does not satisfy B's same tuple;
//   * case 8 — a lost or refused B create is truthful and never renders A.
//
// Nothing here uses React, a real timer or a wall clock.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-1'
const ACTOR_ID = 'actor-1'
const BATCH_A = 'batch-A'
const BATCH_B = 'batch-B'
const BATCH_C = 'batch-C'
const WARNING_A = '2024-01-01'
const WARNING_B = '2024-02-02'

function csv(name: string, contents = 'a,b\n1,2\n'): File {
  return new File([contents], name, { type: 'text/csv' })
}

/** The `BatchInput` the create declares for one CSV file. */
function input(name: string): BatchInput {
  return { filename: name, extension: FileExtensionEnum.CSV }
}

function memberIdFor(batchId: string, ordinal: number): string {
  return `${batchId}:m-${ordinal}`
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
    id: overrides.id ?? BATCH_A,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.ADMITTING,
    members: [member({ id: memberIdFor(overrides.id ?? BATCH_A, 0), ordinal: 0 })],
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

/** The admitted inventory of `batchId` for `inputs`, with `uploaded` accepted. */
function admitted(
  batchId: string,
  inputs: readonly BatchInput[],
  uploaded = 0,
  overrides: Partial<BatchStatus> = {},
): BatchStatus {
  return status({
    id: batchId,
    members: inputs.map((entry, ordinal) => member({
      id: memberIdFor(batchId, ordinal),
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
  // A write whose answer is lost is never awaited by the case that caused it.
  promise.catch(() => undefined)
  return { promise, resolve, reject }
}

/** One recorded dispatch, in send order. */
type RecordedOp = 'create' | 'upload' | 'finalize' | 'status' | 'load' | 'clear'

interface RecordedCall {
  op: RecordedOp
  batchId?: string
  memberId?: string
  filename?: string
  generation?: number
  warningRevision?: number
}

function serverFault(httpStatus: number, code: string): Error {
  return Object.assign(new Error(`server ${httpStatus}`), {
    response: { status: httpStatus, data: { code, detail: `server ${httpStatus}` } },
  })
}

function lostResponse(code = 'ECONNABORTED'): Error {
  return Object.assign(new Error('Network Error'), { code })
}

function clearedResult(
  overrides: Partial<DashboardPackageDataState> = {},
): BatchClearResult {
  return {
    dashboard_id: DASHBOARD_ID,
    data_state: {
      published_revision: null,
      reset_epoch: 1,
      published_contract_fingerprint: null,
      status: PackageDataStatus.EMPTY,
      ...overrides,
    },
  }
}

interface Pending<T> { answer: (value: T) => void; fail: (error: Error) => void }

/**
 * A faithful double of `ingestionBatchApi`.
 *
 * Writes resolve from a deferred the case settles by hand. Status reads answer
 * immediately from `statusFor` unless the case opts into manual reads, which is
 * how a late response from an earlier attempt is delivered later.
 */
function createApiPort() {
  const calls: RecordedCall[] = []
  const creates: Array<Pending<BatchStatus> & { inputs: readonly BatchInput[] }> = []
  const uploads: Pending<BatchStatus>[] = []
  const finalizes: Pending<BatchStatus>[] = []
  const statusReads: Pending<BatchStatus>[] = []
  const loads: Pending<BatchStatus>[] = []
  const clears: Pending<BatchClearResult>[] = []
  let manualStatus = false
  let statusFor: (batchId: string) => BatchStatus =
    (batchId) => status({ id: batchId, status: IngestionBatchStatus.QUEUED })

  const api: ManagedBatchApiPort = {
    create: (_dashboardId, inputs) => {
      calls.push({ op: 'create' })
      const gate = deferred<BatchStatus>()
      creates.push({ inputs, answer: gate.resolve, fail: gate.reject })
      return gate.promise
    },
    uploadMember: (_dashboardId, batchId, memberId, file) => {
      const ordinal = Number(memberId.split(':m-')[1])
      calls.push({ op: 'upload', batchId, memberId, filename: file.name, generation: ordinal })
      const gate = deferred<BatchStatus>()
      uploads.push({ answer: gate.resolve, fail: gate.reject })
      return gate.promise
    },
    finalize: (_dashboardId, batchId) => {
      calls.push({ op: 'finalize', batchId })
      const gate = deferred<BatchStatus>()
      finalizes.push({ answer: gate.resolve, fail: gate.reject })
      return gate.promise
    },
    getStatus: (_dashboardId, batchId) => {
      calls.push({ op: 'status', batchId })
      if (!manualStatus) return Promise.resolve(statusFor(batchId))
      const gate = deferred<BatchStatus>()
      statusReads.push({ answer: gate.resolve, fail: gate.reject })
      return gate.promise
    },
    load: (_dashboardId, batchId, tuple) => {
      calls.push({
        op: 'load',
        batchId,
        generation: tuple.generation,
        warningRevision: tuple.warning_revision,
      })
      const gate = deferred<BatchStatus>()
      loads.push({ answer: gate.resolve, fail: gate.reject })
      return gate.promise
    },
    cancel: () => Promise.reject(new Error('cancel is not part of these cases')),
    clearData: () => {
      calls.push({ op: 'clear' })
      const gate = deferred<BatchClearResult>()
      clears.push({ answer: gate.resolve, fail: gate.reject })
      return gate.promise
    },
  }

  return {
    api,
    calls,
    creates,
    uploads,
    finalizes,
    statusReads,
    loads,
    clears,
    /** Answer every status read from `fn` instead of the default QUEUED. */
    setStatusFor(fn: (batchId: string) => BatchStatus): void { statusFor = fn },
    /** Hold status reads open so a case can settle them in its own order. */
    useManualStatusReads(): void { manualStatus = true },
    /** One publication statement's worth of calls, for isolation assertions. */
    callsFor(batchId: string): RecordedCall[] {
      return calls.filter((call) => call.batchId === batchId)
    },
  }
}

type ApiDouble = ReturnType<typeof createApiPort>

function createClock(start = 1_000) {
  let current = start
  return {
    now: (): number => current,
    advance: (ms: number): void => { current += ms },
  }
}

/** A foreground scheduler the case fires by hand: no real timer ever runs. */
function createTimers() {
  let next = 1
  const scheduled = new Map<number, () => void>()
  return {
    scheduled,
    setTimeout: (callback: () => void): number => {
      const handle = next
      next += 1
      scheduled.set(handle, callback)
      return handle
    },
    clearTimeout: (handle: number): void => { scheduled.delete(handle) },
    /** Fire every armed callback, oldest first. */
    fireAll(): void {
      for (const [handle, callback] of [...scheduled]) {
        scheduled.delete(handle)
        callback()
      }
    },
    pending(): number[] { return [...scheduled.keys()] },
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
  const timers = createTimers()
  const controller = createManagedBatchController({
    api: api.api,
    storage: overrides.storage ?? storage,
    identity: () => currentIdentity(),
    clock: clock.now,
    setTimeout: timers.setTimeout,
    clearTimeout: timers.clearTimeout,
  })
  if (!controller.ok) throw new Error('expected an owned lane')
  controller.applyCapability({ status: 'ready', policy: POLICY })
  live.push(controller)
  return { lane: controller, api, clock, timers }
}

/** Drain the microtask queue so a settled write publishes before a check. */
async function flush(turns = 12): Promise<void> {
  for (let index = 0; index < turns; index += 1) await Promise.resolve()
}

type Refusal = Extract<ManagedBatchCommandResult, { ok: false }>

function expectFailure(result: ManagedBatchCommandResult): Refusal {
  if (result.ok) throw new Error('expected a refused command')
  return result
}

function storedIntent() {
  return readBatchWriteIntent(storage, {
    actorId: ACTOR_ID,
    sessionRevision: REVISION(),
    dashboardId: DASHBOARD_ID,
  })
}

/**
 * Drive one admission to its finalize answer.
 *
 * Assumes the create was already dispatched (`start` was called and flushed).
 * Answers the create, then every member PUT in ordinal order, then the finalize
 * with `finalStatus`.
 */
async function answerAdmission(
  api: ApiDouble,
  batchId: string,
  finalStatus: IngestionBatchStatus,
  overrides: Partial<BatchStatus> = {},
): Promise<void> {
  const create = api.creates[api.creates.length - 1]
  create.answer(admitted(batchId, create.inputs))
  await flush()
  for (let ordinal = 0; ordinal < create.inputs.length; ordinal += 1) {
    const upload = api.uploads[api.uploads.length - 1]
    upload.answer(admitted(batchId, create.inputs, ordinal + 1))
    await flush()
  }
  const finalize = api.finalizes[api.finalizes.length - 1]
  finalize.answer(admitted(batchId, create.inputs, create.inputs.length, {
    status: finalStatus,
    ...overrides,
  }))
  await flush()
}

/** Complete A from a fresh draft, leaving a terminal view on the lane. */
async function completeA(
  lane: ManagedBatchController,
  api: ApiDouble,
  finalStatus: IngestionBatchStatus = IngestionBatchStatus.COMPLETED,
  overrides: Partial<BatchStatus> = {},
): Promise<void> {
  lane.setFiles([csv('a.csv')])
  const command = lane.start(REVISION())
  await flush()
  await answerAdmission(api, BATCH_A, finalStatus, overrides)
  const result = await command
  expect(result.ok).toBe(true)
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

// ---------------------------------------------------------------------------
// Case 1 — a completed attempt is retired for a new admission
// ---------------------------------------------------------------------------

describe('case 1: a terminal attempt is retired by the new draft', () => {
  it('stops presenting A, then admits B on B ids only', async () => {
    const { lane, api } = createLane()
    await completeA(lane, api)
    expect(lane.getSnapshot().view).toMatchObject({
      ok: true,
      batchId: BATCH_A,
      status: IngestionBatchStatus.COMPLETED,
      terminal: true,
    })
    const callsAfterA = api.calls.length

    // Choosing B must stop presenting A's outcome: a new draft is never the old
    // batch's success. Before the transition exists this is still A's view.
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    expect(lane.getSnapshot().view).toBeNull()
    expect(lane.getSnapshot().batchId).toBeNull()

    const second = lane.start(REVISION())
    await flush()
    expect(api.creates).toHaveLength(2)
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.QUEUED)
    await expect(second).resolves.toMatchObject({ ok: true, batchId: BATCH_B })

    // Exactly one create, B's own member PUTs and one finalize, in order (the
    // hand-off's read-only status poll is not a write).
    expect(
      api.calls.slice(callsAfterA)
        .map((call) => call.op)
        .filter((op) => op !== 'status'),
    ).toEqual(['create', 'upload', 'finalize'])
    expect(api.callsFor(BATCH_B).filter((call) => call.op !== 'status')).toEqual([
      { op: 'upload', batchId: BATCH_B, memberId: memberIdFor(BATCH_B, 0), filename: 'b.csv', generation: 0 },
      { op: 'finalize', batchId: BATCH_B },
    ])
    expect(lane.getSnapshot().batchId).toBe(BATCH_B)

    // No A id, member id or file/date evidence entered B's admission.
    const bCalls = JSON.stringify(api.calls.slice(callsAfterA))
    expect(bCalls).not.toContain(BATCH_A)
    expect(bCalls).not.toContain('a.csv')
    const bCreate = api.creates[1]
    expect(bCreate.inputs).toEqual([{ filename: 'b.csv', extension: FileExtensionEnum.CSV }])

    // A further Start while B is live answers a foreign create id: the guard is
    // untouched, so nothing is transferred and nothing is finalized.
    const uploadsBefore = api.uploads.length
    const finalizesBefore = api.finalizes.length
    const third = lane.start(REVISION())
    await flush()
    api.creates[2].answer(admitted(BATCH_C, api.creates[2].inputs))
    const refused = expectFailure(await third)
    expect(refused.reason).toBe('invalid_response')
    expect(refused.failure?.message).toBe('The create response names another batch.')
    expect(api.uploads).toHaveLength(uploadsBefore)
    expect(api.finalizes).toHaveLength(finalizesBefore)
    // B is still the lane's batch and still live.
    expect(lane.getSnapshot().batchId).toBe(BATCH_B)
    expect(lane.getSnapshot().view).toMatchObject({ ok: true, batchId: BATCH_B })
  })

  // The headless path the seam exists for: a caller outside React starts again
  // on the SAME draft, with no `setFiles` in between. Only `start` can retire
  // the settled attempt there, so this case fails if that call site is removed
  // even while every draft-driven case stays green.
  it('retires the attempt on start alone, with the unchanged draft', async () => {
    const { lane, api } = createLane()
    await completeA(lane, api)
    expect(lane.getSnapshot().batchId).toBe(BATCH_A)
    expect(lane.getSnapshot().view).toMatchObject({
      ok: true,
      batchId: BATCH_A,
      terminal: true,
    })
    const callsAfterA = api.calls.length

    // No file selection: the draft still holds A's members.
    const second = lane.start(REVISION())
    await flush()

    // The start call itself retired the settled attempt...
    expect(lane.getSnapshot().view).toBeNull()
    expect(lane.getSnapshot().batchId).toBeNull()
    // ...and exactly one create left the client.
    expect(
      api.calls.slice(callsAfterA).map((call) => call.op),
    ).toEqual(['create'])

    // Answering it with a new batch continues on B's own ids.
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.COMPLETED)
    await expect(second).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
    expect(api.callsFor(BATCH_B).map((call) => call.op)).toEqual([
      'upload',
      'finalize',
    ])
    expect(api.callsFor(BATCH_B)[0]).toMatchObject({
      batchId: BATCH_B,
      memberId: memberIdFor(BATCH_B, 0),
      filename: 'a.csv',
    })
    expect(JSON.stringify(api.calls.slice(callsAfterA))).not.toContain(BATCH_A)
    expect(lane.getSnapshot().batchId).toBe(BATCH_B)
  })
})

// ---------------------------------------------------------------------------
// Case 2 — the mismatch guard is pinned in both directions
// ---------------------------------------------------------------------------

describe('case 2: the batch-id guard survives in both directions', () => {
  it('accepts a new id after a terminal settled attempt', async () => {
    const { lane, api } = createLane()
    await completeA(lane, api)
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    const command = lane.start(REVISION())
    await flush()
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.COMPLETED)
    await expect(command).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
    expect(api.creates).toHaveLength(2)
  })

  it('refuses a status read naming a foreign batch and keeps the view', async () => {
    const { lane, api } = createLane()
    api.useManualStatusReads()
    await completeA(lane, api, IngestionBatchStatus.QUEUED)
    await flush()
    // The hand-off read answers the batch this lane owns.
    api.statusReads[0].answer(admitted(BATCH_A, [input('a.csv')], 1, {
      status: IngestionBatchStatus.QUEUED,
    }))
    await flush()
    const viewBefore = lane.getSnapshot().view

    const refresh = lane.refreshStatus(REVISION())
    await flush()
    api.statusReads[1].answer(admitted(BATCH_B, [input('a.csv')], 1, {
      status: IngestionBatchStatus.QUEUED,
    }))
    const refused = expectFailure(await refresh)
    expect(refused.reason).toBe('invalid_response')
    expect(refused.failure?.message).toBe('The response names another batch.')
    // The read answered a foreign id: it neither advances nor clears the view.
    expect(lane.getSnapshot().view).toEqual(viewBefore)
    expect(lane.getSnapshot().batchId).toBe(BATCH_A)
    expect(api.callsFor(BATCH_B)).toEqual([])
  })

  it('refuses a finalize response naming a foreign batch and keeps the intent', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())
    await flush()
    api.creates[0].answer(admitted(BATCH_A, api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(BATCH_A, api.creates[0].inputs, 1))
    await flush()
    // The finalize answers with a different batch id.
    api.finalizes[0].answer(admitted(BATCH_B, api.creates[0].inputs, 1, {
      status: IngestionBatchStatus.COMPLETED,
    }))

    const refused = expectFailure(await command)
    expect(refused.reason).toBe('invalid_response')
    expect(refused.failure?.message).toBe('The response names another batch.')
    // The persisted attempt still names the batch this lane actually created.
    const intent = storedIntent()
    expect(intent.kind).toBe('current')
    if (intent.kind === 'current') expect(intent.record.known.batchId).toBe(BATCH_A)
    expect(lane.getSnapshot().batchId).toBe(BATCH_A)
  })
})

// ---------------------------------------------------------------------------
// Case 3 — terminal variants
// ---------------------------------------------------------------------------

describe.each([
  IngestionBatchStatus.COMPLETED,
  IngestionBatchStatus.FAILED,
  IngestionBatchStatus.CANCELLED,
  IngestionBatchStatus.EXPIRED,
])('case 3: a new admission after %s', (terminalStatus) => {
  it('retires the terminal attempt and admits B', async () => {
    const { lane, api } = createLane()
    await completeA(lane, api, terminalStatus)
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    const command = lane.start(REVISION())
    await flush()
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.COMPLETED)
    await expect(command).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
  })
})

describe('case 3: AWAITING_CONFIRMATION is not terminal', () => {
  it('is never retired by a new draft and still refuses a foreign create id', async () => {
    const { lane, api } = createLane()
    const awaiting = admitted(BATCH_A, [input('a.csv')], 1, {
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      generation: 2,
      warning_revision: 5,
      incoming_dates: [WARNING_A],
    })
    api.setStatusFor(() => awaiting)
    await completeA(lane, api, IngestionBatchStatus.AWAITING_CONFIRMATION, {
      generation: 2,
      warning_revision: 5,
      incoming_dates: [WARNING_A],
    })
    await flush()
    const viewBefore = lane.getSnapshot().view
    expect(viewBefore).toMatchObject({ ok: true, status: IngestionBatchStatus.AWAITING_CONFIRMATION })
    const epochBefore = lane.getSnapshot().epoch

    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    // Not terminal: the attempt is not retired, so its outcome stays presented.
    expect(lane.getSnapshot().batchId).toBe(BATCH_A)
    expect(lane.getSnapshot().view).toEqual(viewBefore)

    const command = lane.start(REVISION())
    await flush()
    api.creates[1].answer(admitted(BATCH_B, api.creates[1].inputs))
    const refused = expectFailure(await command)
    expect(refused.reason).toBe('invalid_response')
    expect(refused.failure?.message).toBe('The create response names another batch.')
    // No PUT and no finalize for the refused create, and A's attempt survives.
    expect(api.uploads).toHaveLength(1)
    expect(api.finalizes).toHaveLength(1)
    expect(lane.getSnapshot().batchId).toBe(BATCH_A)
    expect(lane.getSnapshot().view).toEqual(viewBefore)
    expect(lane.getSnapshot().epoch).toBeGreaterThan(epochBefore)
    // The foreign id was never recorded as this lane's known batch.
    const intentAfter = storedIntent()
    expect(intentAfter.kind).toBe('current')
    if (intentAfter.kind === 'current') {
      expect(intentAfter.record.known.batchId ?? null).not.toBe(BATCH_B)
    }
  })
})

// ---------------------------------------------------------------------------
// Case 4 — late A response and stale A timer cannot reach B
// ---------------------------------------------------------------------------

describe('case 4: A cannot reach B after the transition', () => {
  it('drops a late A status response and a stale A timer', async () => {
    const { lane, api } = createLane()
    api.useManualStatusReads()
    // A is admitted and finalized queued: the observer arms one poll.
    lane.setFiles([csv('a.csv')])
    const first = lane.start(REVISION())
    await flush()
    api.creates[0].answer(admitted(BATCH_A, api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(BATCH_A, api.creates[0].inputs, 1))
    await flush()
    api.finalizes[0].answer(admitted(BATCH_A, api.creates[0].inputs, 1, {
      status: IngestionBatchStatus.QUEUED,
    }))
    await first
    await flush()
    expect(api.statusReads).toHaveLength(1)
    const lateARead = api.statusReads[0]

    // A newer read supersedes the pending poll read and reports A terminal.
    const refresh = lane.refreshStatus(REVISION())
    await flush()
    expect(api.statusReads).toHaveLength(2)
    api.statusReads[1].answer(admitted(BATCH_A, api.creates[0].inputs, 1, {
      status: IngestionBatchStatus.COMPLETED,
    }))
    await expect(refresh).resolves.toMatchObject({ ok: true })
    expect(lane.getSnapshot().view).toMatchObject({ status: IngestionBatchStatus.COMPLETED, terminal: true })

    // B is admitted on its own attempt.
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    const second = lane.start(REVISION())
    await flush()
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.QUEUED)
    await expect(second).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
    await flush()
    const batchAfterB = lane.getSnapshot().batchId
    const viewAfterB = lane.getSnapshot().view
    const intentAfterB = storedIntent()
    const callsAfterB = api.calls.length

    // The late A answer settles now, long after A was retired.
    lateARead.answer(admitted(BATCH_A, api.creates[0].inputs, 1, {
      status: IngestionBatchStatus.COMPLETED,
    }))
    await flush()

    expect(lane.getSnapshot().batchId).toBe(batchAfterB)
    expect(lane.getSnapshot().view).toEqual(viewAfterB)
    expect(storedIntent()).toEqual(intentAfterB)
    expect(api.calls.slice(callsAfterB)).toEqual([])
  })

  it('ignores a stale A timer callback after B is admitted', async () => {
    const { lane, api, timers } = createLane()
    await completeA(lane, api, IngestionBatchStatus.QUEUED)
    await flush()
    // A's observer armed one poll while A was still live; keep that callback.
    const armed = timers.pending()[0]
    expect(armed).toBeDefined()
    const staleCallback = timers.scheduled.get(armed)
    if (staleCallback === undefined) throw new Error('expected an armed poll timer')
    timers.scheduled.delete(armed)

    // That poll reports A terminal, so the attempt can be retired.
    api.setStatusFor(() => admitted(BATCH_A, [input('a.csv')], 1, {
      status: IngestionBatchStatus.COMPLETED,
    }))
    staleCallback()
    await flush()
    expect(lane.getSnapshot().view).toMatchObject({
      status: IngestionBatchStatus.COMPLETED,
      terminal: true,
    })

    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    const second = lane.start(REVISION())
    await flush()
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.COMPLETED)
    await expect(second).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
    const batchAfterB = lane.getSnapshot().batchId
    const viewAfterB = lane.getSnapshot().view
    const callsAfterB = api.calls.length

    // The already-fired callback runs again, long after A was retired.
    staleCallback()
    await flush()

    expect(lane.getSnapshot().batchId).toBe(batchAfterB)
    expect(lane.getSnapshot().view).toEqual(viewAfterB)
    expect(api.calls.slice(callsAfterB)).toEqual([])
  })
})

// ---------------------------------------------------------------------------
// Case 5 — fresh bounded budget and single-send Start
// ---------------------------------------------------------------------------

describe('case 5: B opens its own admission window', () => {
  it('admits B after A budget is long spent, and a double Start sends one create', async () => {
    const clock = createClock(0)
    const { lane, api } = createLane({ clock })
    await completeA(lane, api, IngestionBatchStatus.COMPLETED)
    // A's window is long gone before B is chosen.
    clock.advance(admissionBudgetMs(POLICY.admissionTimeoutMs) * 3)
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)

    const createsBefore = api.creates.length
    const first = lane.start(REVISION())
    const second = lane.start(REVISION())
    await flush()
    expect(expectFailure(await second).reason).toBe('busy')
    // Exactly one create left the client for B.
    expect(api.creates.length).toBe(createsBefore + 1)

    await answerAdmission(api, BATCH_B, IngestionBatchStatus.COMPLETED)
    await expect(first).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
    expect(api.creates.length).toBe(createsBefore + 1)
  })
})

// ---------------------------------------------------------------------------
// Case 6 — lane-lifetime state and monotonic fences
// ---------------------------------------------------------------------------

describe('case 6: lane-lifetime state survives the transition', () => {
  it('keeps A spent clear token, epoch growth and B visibility', async () => {
    const { lane, api } = createLane()
    await completeA(lane, api, IngestionBatchStatus.COMPLETED)
    const epochAfterA = lane.getSnapshot().epoch

    const firstClear = lane.clearData({
      sessionRevision: REVISION(),
      confirmation: {
        dashboardId: DASHBOARD_ID,
        actorId: ACTOR_ID,
        sessionRevision: REVISION(),
        token: 'confirm-A',
      },
    })
    await flush()
    api.clears[0].answer(clearedResult())
    expect((await firstClear).ok).toBe(true)

    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    const advanced = lane.getSnapshot().epoch
    expect(advanced).toBeGreaterThan(epochAfterA)

    // The token A spent is lane-lifetime: B must not honour it again.
    const reused = await lane.clearData({
      sessionRevision: REVISION(),
      confirmation: {
        dashboardId: DASHBOARD_ID,
        actorId: ACTOR_ID,
        sessionRevision: REVISION(),
        token: 'confirm-A',
      },
    })
    expect(expectFailure(reused).reason).toBe('stale_confirmation')
    expect(api.clears).toHaveLength(1)

    // A hidden surface stays hidden across the transition: B polls nothing.
    lane.setVisible(false)
    const second = lane.start(REVISION())
    await flush()
    // Every dispatched status read is recorded in `calls` whatever the mode, so
    // this count is the real proof that nothing was read; `statusReads` alone
    // would be empty by construction outside manual mode.
    const statusReadsBefore = api.calls.filter((call) => call.op === 'status').length
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.QUEUED)
    await expect(second).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
    await flush()
    expect(lane.getSnapshot().visible).toBe(false)
    expect(lane.getSnapshot().observation.active).toBe(false)
    expect(
      api.calls.filter((call) => call.op === 'status').length,
    ).toBe(statusReadsBefore)
    expect(api.calls.filter((call) => call.op === 'status')).toEqual([])
    expect(lane.getSnapshot().epoch).toBeGreaterThan(advanced)
  })

  it('never retires a disposed or revoked lane', async () => {
    const disposed = createLane()
    await completeA(disposed.lane, disposed.api)
    disposed.lane.dispose()
    expect(expectFailure(disposed.lane.setFiles([csv('b.csv')])).reason).toBe('disposed')

    const revoked = createLane()
    await completeA(revoked.lane, revoked.api)
    revokeAuthenticatedSession()
    expect(revoked.lane.getSnapshot().revoked).toBe(true)
    const callsBefore = revoked.api.calls.length
    expect(expectFailure(revoked.lane.setFiles([csv('b.csv')])).reason).toBe('stale_session')
    // A refused transition touches nothing and sends nothing.
    expect(revoked.lane.getSnapshot().batchId).toBe(BATCH_A)
    expect(revoked.api.calls.slice(callsBefore)).toEqual([])
  })
})

// ---------------------------------------------------------------------------
// Case 7 — Load decisions are per attempt
// ---------------------------------------------------------------------------

describe('case 7: a Load decision does not cross attempts', () => {
  it('owes B a fresh Load for the same generation/warning tuple', async () => {
    const { lane, api } = createLane()
    const awaiting = (batchId: string, dates: string[]): BatchStatus =>
      admitted(batchId, [input(batchId === BATCH_A ? 'a.csv' : 'b.csv')], 1, {
        status: IngestionBatchStatus.AWAITING_CONFIRMATION,
        generation: 2,
        warning_revision: 5,
        incoming_dates: dates,
      })
    api.setStatusFor((batchId) => awaiting(batchId, [WARNING_A]))

    // A owes a Load for generation 2 / revision 5 and takes it.
    await completeA(lane, api, IngestionBatchStatus.AWAITING_CONFIRMATION, {
      generation: 2,
      warning_revision: 5,
      incoming_dates: [WARNING_A],
    })
    await flush()
    expect(lane.getSnapshot().overlap?.loadOwed).toBe(true)

    const firstLoad = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.loads).toHaveLength(1)
    expect(api.calls[api.calls.length - 1]).toMatchObject({
      op: 'load',
      batchId: BATCH_A,
      generation: 2,
      warningRevision: 5,
    })
    api.loads[0].answer(admitted(BATCH_A, [input('a.csv')], 1, {
      status: IngestionBatchStatus.COMPLETED,
      generation: 2,
    }))
    await expect(firstLoad).resolves.toMatchObject({ ok: true })

    // The Load completed A: the attempt is terminal history now.
    expect(lane.getSnapshot().view).toMatchObject({ status: IngestionBatchStatus.COMPLETED, terminal: true })

    // B reports the same tuple; the map is keyed by "<generation>:<revision>",
    // so a reused decision would silently refuse this Load without dispatching.
    api.setStatusFor((batchId) => awaiting(batchId, [WARNING_B]))
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)
    const second = lane.start(REVISION())
    await flush()
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.AWAITING_CONFIRMATION, {
      generation: 2,
      warning_revision: 5,
      incoming_dates: [WARNING_B],
    })
    await expect(second).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
    await flush()
    expect(lane.getSnapshot().overlap?.loadOwed).toBe(true)

    const secondLoad = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.loads).toHaveLength(2)
    expect(api.calls[api.calls.length - 1]).toMatchObject({
      op: 'load',
      batchId: BATCH_B,
      generation: 2,
      warningRevision: 5,
    })
    api.loads[1].answer(awaiting(BATCH_B, [WARNING_B]))
    await expect(secondLoad).resolves.toMatchObject({ ok: true })
  })
})

// ---------------------------------------------------------------------------
// Case 8 — a lost or refused B create
// ---------------------------------------------------------------------------

describe('case 8: a lost or refused create is truthful and never A', () => {
  it('keeps an unknown-create sentinel, never replays it and never shows A', async () => {
    const { lane, api } = createLane()
    await completeA(lane, api, IngestionBatchStatus.COMPLETED)
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)

    const createsBefore = api.creates.length
    const first = lane.start(REVISION())
    await flush()
    api.creates[createsBefore].fail(lostResponse())
    const failed = expectFailure(await first)
    expect(failed.reason).toBe('timeout')

    // Truthful: the write is uncertain, no batch is known, A's result is gone.
    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(lane.getSnapshot().batchId).toBeNull()
    expect(lane.getSnapshot().view).toBeNull()
    expect(api.uploads).toHaveLength(1)
    expect(api.finalizes).toHaveLength(1)
    // The intent survives for a reload to reconcile; nothing is auto-replayed.
    const resolution = resolveBatchWriteIntent(storage, {
      actorId: ACTOR_ID,
      sessionRevision: REVISION(),
      dashboardId: DASHBOARD_ID,
    })
    expect(resolution.kind).toBe('current')
    if (resolution.kind === 'current') {
      expect(resolution.uncertain.create).not.toBeNull()
      expect(resolution.uncertain.create?.batchId).toBeNull()
    }
    // A later explicit Start reconciles rather than replaying the create.
    expect(expectFailure(await lane.start(REVISION())).reason).toBe('uncertain')
    expect(api.creates).toHaveLength(createsBefore + 1)
  })

  it('reports a refused create as that refusal and is ready for a real attempt', async () => {
    const { lane, api } = createLane()
    await completeA(lane, api, IngestionBatchStatus.COMPLETED)
    expect(lane.setFiles([csv('b.csv')]).ok).toBe(true)

    const createsBefore = api.creates.length
    const first = lane.start(REVISION())
    await flush()
    api.creates[createsBefore].fail(serverFault(422, 'VALIDATION_ERROR'))
    const refused = expectFailure(await first)
    expect(refused.reason).toBe('validation')
    expect(lane.getSnapshot().batchId).toBeNull()
    expect(lane.getSnapshot().view).toBeNull()
    expect(api.uploads).toHaveLength(1)
    expect(api.finalizes).toHaveLength(1)

    // The lane is still usable: a genuinely new Start is admitted again.
    const second = lane.start(REVISION())
    await flush()
    await answerAdmission(api, BATCH_B, IngestionBatchStatus.COMPLETED)
    await expect(second).resolves.toMatchObject({ ok: true, batchId: BATCH_B })
  })
})

// ---------------------------------------------------------------------------
// Queue pressure (PERF-204) — an answered 503 is definite but retryable
// ---------------------------------------------------------------------------

describe('queue pressure refusal', () => {
  it('treats a refused finalize as definite: no uncertainty, intent retained', async () => {
    const { lane, api } = createLane()
    lane.setFiles([csv('a.csv')])
    const command = lane.start(REVISION())
    await flush()
    api.creates[0].answer(admitted(BATCH_A, api.creates[0].inputs))
    await flush()
    api.uploads[0].answer(admitted(BATCH_A, api.creates[0].inputs, 1))
    await flush()

    api.finalizes[0].fail(serverFault(503, 'UPLOAD_QUEUE_UNAVAILABLE'))
    const refused = expectFailure(await command)

    expect(refused.reason).toBe('queue_unavailable')
    // The producer promised no durable transition, so the lane must NOT be
    // stranded as uncertain; a retry is allowed after the advertised interval.
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(lane.getSnapshot().fault).toBeNull()

    // The draft and the acknowledged member are retained, and the persisted
    // attempt still names the batch and its sent finalize: a retry is the same
    // identity, never a second create or member PUT.
    expect(lane.getSnapshot().draft).toHaveLength(1)
    expect(lane.getSnapshot().batchId).toBe(BATCH_A)
    expect(lane.getSnapshot().transfer[0].state).toBe('transferred')
    const intent = storedIntent()
    expect(intent.kind).toBe('current')
    if (intent.kind === 'current') {
      expect(intent.record.known.batchId).toBe(BATCH_A)
      expect(intent.record.stages?.finalize).toBe('sent')
    }
    // Nothing was re-created and no member was re-PUT for this refusal.
    expect(api.creates).toHaveLength(1)
    expect(api.uploads).toHaveLength(1)
  })

  it('replays the same load tuple after a 503 instead of stranding the lane', async () => {
    const { lane, api } = createLane()
    const awaiting = (batchId: string): BatchStatus =>
      admitted(batchId, [input('a.csv')], 1, {
        status: IngestionBatchStatus.AWAITING_CONFIRMATION,
        generation: 2,
        warning_revision: 5,
        incoming_dates: [WARNING_A],
      })
    api.setStatusFor((batchId) => awaiting(batchId))

    await completeA(lane, api, IngestionBatchStatus.AWAITING_CONFIRMATION, {
      generation: 2,
      warning_revision: 5,
      incoming_dates: [WARNING_A],
    })
    await flush()

    const first = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.loads).toHaveLength(1)
    api.loads[0].fail(serverFault(503, 'UPLOAD_QUEUE_UNAVAILABLE'))
    const refused = expectFailure(await first)
    expect(refused.reason).toBe('queue_unavailable')

    // Not uncertain: the confirmation is still owed and the exact tuple can be
    // replayed once the queue drains.
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(lane.getSnapshot().overlap?.loadOwed).toBe(true)

    const second = lane.loadObservedWarning(REVISION())
    await flush()
    expect(api.loads).toHaveLength(2)
    expect(api.calls[api.calls.length - 1]).toMatchObject({
      op: 'load',
      batchId: BATCH_A,
      generation: 2,
      warningRevision: 5,
    })
    api.loads[1].answer(admitted(BATCH_A, [input('a.csv')], 1, {
      status: IngestionBatchStatus.COMPLETED,
      generation: 3,
    }))
    await expect(second).resolves.toMatchObject({ ok: true })
  })
})
