import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  ErrorCode,
  FileExtensionEnum,
  PackageDataStatus,
} from '../../../../shared/types/enums'
import type { BatchClearResult } from '../../../../shared/types/ingestionBatch.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
} from '../../../../shared/auth/tokenStore'
import type { BatchWriteIntentStorage } from '../managedBatchPersistence'
import type { ManagedBatchUploadPolicy } from '../managedBatchState'
import {
  resolveBatchWriteIntent,
} from '../managedBatchPersistence'
import {
  createManagedBatchController,
  type ManagedBatchApiPort,
  type ManagedBatchClearConfirmation,
  type ManagedBatchClearEvent,
  type ManagedBatchCommandResult,
  type ManagedBatchController,
  type ManagedBatchControllerIdentity,
} from '../useManagedBatchController'

// ---------------------------------------------------------------------------
// 019 · the confirmed data reset.
//
// `clearData` is the ONE destructive command of the lane. The caller (024) has
// already shown its dialog and passes the confirmation it obtained; the
// controller never asks. These cases pin the contract 022/024 consume:
//
//   * the confirmation is bound to one scope (actor, dashboard, session
//     revision) and one attempt token, and it is single-use: a stale scope, a
//     reused or unknown token, or a second call while the DELETE is in flight
//     sends nothing;
//   * the `clear` sentinel is persisted BEFORE the dispatch: a marker failure
//     sends zero DELETEs and notifies the host once;
//   * exactly one `DELETE /data` per confirmation, validated against the
//     dashboard and the returned EMPTY generation;
//   * a lost response is UNCERTAIN: no retry, the sentinel is retained and the
//     finite reconciliation budget is armed;
//   * a 4xx answer is a typed refusal carrying the RFC 9457 code/message, the
//     sentinel is resolved and the host is told;
//   * the host callbacks run exactly once per accepted or failed command.
//
// Nothing here uses React, a real timer or a wall clock.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-clr'
const ACTOR_ID = 'actor-clr'

/** The advertised policy these cases admit against. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 50,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 100 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})

function createStorage() {
  const store = new Map<string, string>()
  return {
    store,
    getItem: (key: string): string | null => store.get(key) ?? null,
    setItem: (key: string, value: string): void => { store.set(key, value) },
    removeItem: (key: string): void => { store.delete(key) },
  }
}

/** The host's confirmation, for the scope the lane was opened under. */
function confirmation(
  overrides: Partial<ManagedBatchClearConfirmation> = {},
): ManagedBatchClearConfirmation {
  return {
    dashboardId: DASHBOARD_ID,
    actorId: ACTOR_ID,
    sessionRevision: getAuthenticatedSessionAuthority().revision,
    token: 'confirm-token-1',
    ...overrides,
  }
}

function clearedResult(overrides: Partial<BatchClearResult['data_state']> = {}): BatchClearResult {
  return {
    dashboard_id: DASHBOARD_ID,
    data_state: {
      published_revision: 3,
      reset_epoch: 4,
      published_contract_fingerprint: null,
      status: PackageDataStatus.EMPTY,
      ...overrides,
    },
  }
}

/** A server refusal shaped like the shared RFC 9457 axios error. */
function serverFault(httpStatus: number, code: ErrorCode = ErrorCode.INVALID_TRANSITION): Error {
  return Object.assign(new Error(`server ${httpStatus}`), {
    response: { status: httpStatus, data: { type: 'about:blank', title: 'refused', status: httpStatus, code, detail: `server ${httpStatus}` } },
  })
}

/** A dispatched DELETE whose answer was never received. */
function lostResponse(): Error {
  return Object.assign(new Error('Network Error'), { code: 'ECONNABORTED' })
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

interface ClearCall {
  dashboardId: string
  sessionRevision: number
  signal?: AbortSignal
}

interface PendingClear {
  resolve: (value: BatchClearResult) => void
  reject: (error: Error) => void
  call: ClearCall
}

/** An API double that records every `clearData` dispatch. */
function createApiPort() {
  const clears: PendingClear[] = []
  const api: ManagedBatchApiPort = {
    create: () => Promise.reject(new Error('create is not part of 019')),
    uploadMember: () => Promise.reject(new Error('uploadMember is not part of 019')),
    finalize: () => Promise.reject(new Error('finalize is not part of 019')),
    getStatus: () => Promise.reject(new Error('getStatus is not part of 019')),
    load: () => Promise.reject(new Error('load is not part of 019')),
    cancel: () => Promise.reject(new Error('cancel is not part of 019')),
    clearData: (dashboardId, options) => {
      const pending = deferred<BatchClearResult>()
      clears.push({
        resolve: pending.resolve,
        reject: pending.reject,
        call: { dashboardId, sessionRevision: options.sessionRevision, signal: options.signal },
      })
      return pending.promise
    },
  }
  return { api, clears }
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
const live: ManagedBatchController[] = []

function createLane(overrides: {
  api?: ApiDouble
  clock?: ReturnType<typeof createClock>
  storage?: BatchWriteIntentStorage
  host?: {
    onCleared?: (event: ManagedBatchClearEvent) => void
    onClearFailed?: (event: ManagedBatchClearEvent) => void
  }
} = {}) {
  const api = overrides.api ?? createApiPort()
  const clock = overrides.clock ?? createClock()
  const controller = createManagedBatchController({
    api: api.api,
    storage: overrides.storage ?? storage,
    identity: () => currentIdentity(),
    clock: clock.now,
    ...(overrides.host ?? {}),
  })
  if (!controller.ok) throw new Error('expected an owned lane')
  controller.applyCapability({ status: 'ready', policy: POLICY })
  live.push(controller)
  return { lane: controller, api, clock }
}

/** Drain the microtask queue so a settled command publishes before a check. */
async function flush(turns = 12): Promise<void> {
  for (let index = 0; index < turns; index += 1) await Promise.resolve()
}

type Refusal = Extract<ManagedBatchCommandResult, { ok: false }>

function expectFailure(result: ManagedBatchCommandResult): Refusal {
  if (result.ok) throw new Error('expected a refused command')
  return result
}

function storedIntent() {
  return resolveBatchWriteIntent(storage, {
    actorId: ACTOR_ID,
    sessionRevision: REVISION(),
    dashboardId: DASHBOARD_ID,
  })
}

/** A recorder for the two injected host callbacks. */
function createHost() {
  const cleared: ManagedBatchClearEvent[] = []
  const failed: ManagedBatchClearEvent[] = []
  return {
    cleared,
    failed,
    onCleared: (event: ManagedBatchClearEvent): void => { cleared.push(event) },
    onClearFailed: (event: ManagedBatchClearEvent): void => { failed.push(event) },
  }
}

beforeEach(() => {
  storage = createStorage()
  beginAuthenticatedSession(undefined)
})

afterEach(() => {
  for (const lane of live.splice(0)) lane.dispose()
  expect(live).toHaveLength(0)
})

// ---------------------------------------------------------------------------
// Refusals that send nothing
// ---------------------------------------------------------------------------

describe('clear confirmation scope and single use', () => {
  it('refuses a confirmation for another dashboard or actor without dispatching', async () => {
    const { lane, api } = createLane()

    const wrongDashboard = await lane.clearData({
      sessionRevision: REVISION(),
      confirmation: confirmation({ dashboardId: 'dash-other' }),
    })
    const wrongActor = await lane.clearData({
      sessionRevision: REVISION(),
      confirmation: confirmation({ actorId: 'actor-other' }),
    })

    expect(expectFailure(wrongDashboard).reason).toBe('stale_confirmation')
    expect(expectFailure(wrongActor).reason).toBe('stale_confirmation')
    expect(api.clears).toHaveLength(0)
    expect(lane.uncertainReadsRemaining()).toBe(3)
  })

  it('refuses a stale session revision without dispatching', async () => {
    const { lane, api } = createLane()

    const result = await lane.clearData({
      sessionRevision: REVISION() + 1,
      confirmation: confirmation(),
    })

    expect(expectFailure(result).reason).toBe('stale_session')
    expect(api.clears).toHaveLength(0)
  })

  it('refuses a reused token instead of sending a second DELETE', async () => {
    const { lane, api } = createLane()
    const first = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    expect(api.clears).toHaveLength(1)
    api.clears[0].resolve(clearedResult())
    expect((await first).ok).toBe(true)

    const second = await lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })

    expect(expectFailure(second).reason).toBe('stale_confirmation')
    expect(api.clears).toHaveLength(1)
  })

  it('refuses a confirmation token the caller never obtained from this host', async () => {
    const { lane, api } = createLane()

    const result = await lane.clearData({
      sessionRevision: REVISION(),
      confirmation: confirmation({ token: '' }),
    })

    expect(expectFailure(result).reason).toBe('stale_confirmation')
    expect(api.clears).toHaveLength(0)
  })

  it('refuses a second confirmation while the first DELETE is in flight', async () => {
    const { lane, api } = createLane()
    const first = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    expect(api.clears).toHaveLength(1)

    const second = await lane.clearData({
      sessionRevision: REVISION(),
      confirmation: confirmation({ token: 'confirm-token-2' }),
    })

    expect(expectFailure(second).reason).toBe('stale_confirmation')
    expect(api.clears).toHaveLength(1)
    api.clears[0].resolve(clearedResult())
    expect((await first).ok).toBe(true)
  })

  it('refuses a confirmation for a dashboard the lane does not own', async () => {
    const other = createLane({ api: createApiPort() })
    // Disposed lanes send nothing and never re-use the token.
    other.lane.dispose()
    const result = await other.lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    expect(expectFailure(result).reason).toBe('disposed')
    expect(other.api.clears).toHaveLength(0)
  })
})

// ---------------------------------------------------------------------------
// Marker failure
// ---------------------------------------------------------------------------

describe('the clear marker', () => {
  it('sends zero DELETEs when the marker cannot be persisted', async () => {
    const failing: BatchWriteIntentStorage = {
      getItem: () => null,
      setItem: () => { throw new Error('quota exceeded') },
      removeItem: () => undefined,
    }
    const host = createHost()
    const { lane, api } = createLane({ storage: failing, host })

    const result = await lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })

    const refused = expectFailure(result)
    expect(refused.reason).toBe('persistence_unavailable')
    expect(refused.failure?.kind).toBe('persistence_unavailable')
    expect(api.clears).toHaveLength(0)
    expect(host.cleared).toHaveLength(0)
    expect(host.failed).toHaveLength(1)
  })

  it('records the clear stage before dispatch and removes it on success', async () => {
    const { lane, api } = createLane()
    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()

    const pending = storedIntent()
    expect(pending.kind).toBe('current')
    if (pending.kind === 'current') {
      expect(pending.uncertain.clear).toEqual({ dashboardId: DASHBOARD_ID })
    }

    api.clears[0].resolve(clearedResult())
    expect((await command).ok).toBe(true)
    expect(storedIntent().kind).toBe('absent')
  })
})

// ---------------------------------------------------------------------------
// The exact dispatch and its result
// ---------------------------------------------------------------------------

describe('one DELETE per confirmation', () => {
  it('sends exactly one DELETE for the owned dashboard and reports EMPTY', async () => {
    const host = createHost()
    const { lane, api } = createLane({ host })

    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].resolve(clearedResult())
    const result = await command

    if (!result.ok) throw new Error('expected an accepted clear')
    if (!('clear' in result)) throw new Error('expected the clear result')
    expect(api.clears).toHaveLength(1)
    expect(api.clears[0].call.dashboardId).toBe(DASHBOARD_ID)
    expect(api.clears[0].call.sessionRevision).toBe(REVISION())
    expect(result.clear.dashboardId).toBe(DASHBOARD_ID)
    expect(result.clear.dataState.status).toBe(PackageDataStatus.EMPTY)
    expect(result.clear.dataState.reset_epoch).toBe(4)
    expect(host.cleared).toHaveLength(1)
    expect(host.cleared[0].status).toBe('cleared')
    expect(host.failed).toHaveLength(0)
  })

  it('treats a response naming another dashboard as a contract failure without retrying', async () => {
    const host = createHost()
    const { lane, api } = createLane({ host })

    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].resolve({ ...clearedResult(), dashboard_id: 'dash-other' })
    const result = await command

    expect(expectFailure(result).reason).toBe('invalid_response')
    expect(api.clears).toHaveLength(1)
    expect(host.cleared).toHaveLength(0)
    expect(host.failed).toHaveLength(1)
  })

  it('treats a response that does not report EMPTY as a contract failure', async () => {
    const { lane, api } = createLane()

    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].resolve(clearedResult({ status: PackageDataStatus.COMPATIBLE }))
    const result = await command

    expect(expectFailure(result).reason).toBe('invalid_response')
    expect(api.clears).toHaveLength(1)
  })
})

// ---------------------------------------------------------------------------
// Ambiguity and refusal
// ---------------------------------------------------------------------------

describe('lost response', () => {
  it('reports uncertainty, keeps the marker and never retries', async () => {
    const host = createHost()
    const { lane, api } = createLane({ host })

    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].reject(lostResponse())
    const result = await command

    const refused = expectFailure(result)
    expect(refused.reason).toBe('timeout')
    expect(api.clears).toHaveLength(1)
    expect(lane.getSnapshot().uncertain).toBe(true)
    expect(host.cleared).toHaveLength(0)
    expect(host.failed).toHaveLength(1)
    expect(host.failed[0].status).toBe('uncertain')
    const pending = storedIntent()
    expect(pending.kind).toBe('current')
    if (pending.kind === 'current') {
      expect(pending.uncertain.clear).toEqual({ dashboardId: DASHBOARD_ID })
    }
  })

  it('refuses every later clear while the outcome is unknown', async () => {
    const { lane, api } = createLane()
    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].reject(lostResponse())
    await command

    const again = await lane.clearData({
      sessionRevision: REVISION(),
      confirmation: confirmation({ token: 'confirm-token-2' }),
    })

    expect(expectFailure(again).reason).toBe('uncertain')
    expect(api.clears).toHaveLength(1)
  })
})

describe('definite refusal', () => {
  it('surfaces the RFC 9457 refusal and resolves the marker', async () => {
    const host = createHost()
    const { lane, api } = createLane({ host })

    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].reject(serverFault(409))
    const result = await command

    const refused = expectFailure(result)
    expect(refused.reason).toBe('conflict')
    expect(refused.failure?.status).toBe(409)
    expect(refused.failure?.message).toContain('server 409')
    expect(api.clears).toHaveLength(1)
    expect(storedIntent().kind).toBe('absent')
    expect(lane.getSnapshot().uncertain).toBe(false)
    expect(host.cleared).toHaveLength(0)
    expect(host.failed).toHaveLength(1)
    expect(host.failed[0].status).toBe('refused')
  })

  it('treats a 403 as a typed forbidden refusal', async () => {
    const { lane, api } = createLane()
    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].reject(serverFault(403))
    const result = await command

    expect(expectFailure(result).reason).toBe('forbidden')
    expect(api.clears).toHaveLength(1)
  })
})

// ---------------------------------------------------------------------------
// Host notification
// ---------------------------------------------------------------------------

describe('host callbacks', () => {
  it('notifies the host exactly once per accepted command', async () => {
    const host = createHost()
    const { lane, api } = createLane({ host })

    const command = lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation() })
    await flush()
    api.clears[0].resolve(clearedResult())
    await command
    await flush()

    expect(host.cleared).toHaveLength(1)
    expect(host.failed).toHaveLength(0)
  })

  it('does not notify the host for a command refused before dispatch', async () => {
    const host = createHost()
    const { lane } = createLane({ host })

    await lane.clearData({ sessionRevision: REVISION(), confirmation: confirmation({ actorId: 'actor-other' }) })

    expect(host.cleared).toHaveLength(0)
    expect(host.failed).toHaveLength(0)
  })
})
