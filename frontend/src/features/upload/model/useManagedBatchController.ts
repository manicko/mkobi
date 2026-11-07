/**
 * The single-owner managed batch lane.
 *
 * One storage, one actor, one session revision and one dashboard have exactly
 * ONE controller object that owns every managed-ingestion command, the abort
 * decision, the operation id and the lane epoch. It is a plain callable object —
 * no React, no storage of its own, no ambient clock — so the same object drives
 * the UI and a headless programmatic caller (Agent-First / API parity rule). The
 * React subscriber added in a later slice only mounts it and re-renders from
 * {@link ManagedBatchController.getSnapshot}.
 *
 * Ownership is enforced in code, not by convention: this module keeps one
 * registry of live lanes keyed by the injected storage object, the actor, the
 * captured session revision and the dashboard. A second
 * {@link createManagedBatchController} for a live key returns
 * `{ ok: false, status: 'already_owned' }` instead of opening a parallel lane.
 *
 * Hard constraints (plan 26 "shared batch timing", task 015 / B06-A):
 *
 * - Every command takes the session revision it was dispatched under. A
 *   revision the shared authority no longer reports as current is a typed
 *   `stale_session` refusal that sends nothing — never a silent retry.
 * - The write intent (014) is recorded and verified BEFORE a mutating dispatch.
 *   When persistence throws, the command resolves `persistence_unavailable` and
 *   the request is never sent.
 * - `dispose` writes nothing: it refuses every later command, notifies once,
 *   releases the lane and sends no server Cancel.
 * - Responses are fenced by the captured revision and the lane epoch, so a
 *   reply that settles after a newer operation, a revocation or disposal is
 *   dropped instead of published.
 */

import {
  isAuthenticatedSessionCurrent,
  subscribeToken,
} from '../../../shared/auth/tokenStore'
import type {
  BatchInput,
  BatchStatus,
} from '../../../shared/types/ingestionBatch.types'
import { IngestionBatchStatus, IngestionMemberStatus } from '../../../shared/types/enums'
import { classifyIngestionBatchError, ingestionBatchApi } from '../api/ingestionBatchApi'
import {
  draftMembersFromFiles,
  isBatchTerminal,
  isDraftReadyToStart,
  resolveBatchInventory,
  resolveBatchView,
  type BatchDraftMember,
  type BatchDraftRefusalReason,
  type BatchViewResult,
} from './managedBatchState'
import {
  BatchWriteIntentStorageError,
  recordBatchWriteIntent,
  recordBatchWriteStage,
  type BatchWriteIntentStorage,
  type BatchWriteStage,
} from './managedBatchPersistence'

// ---------------------------------------------------------------------------
// Failure vocabulary
// ---------------------------------------------------------------------------

/** A failure with no transport counterpart: storage or contract fault. */
export type ManagedBatchFaultKind = 'persistence_unavailable' | 'invalid_response'

/** Every failure the lane reports. Transport kinds come from 012. */
export type ManagedBatchFailureKind = ManagedBatchFaultKind | ReturnType<typeof classifyIngestionBatchError>['kind']

/** One classified failure. `status` is `null` when no response arrived. */
export interface ManagedBatchFailure {
  kind: ManagedBatchFailureKind
  status: number | null
  message: string
  /** The original thrown value, kept for a caller that needs the cause. */
  cause: unknown
}

// ---------------------------------------------------------------------------
// Public ports
// ---------------------------------------------------------------------------

/** The identity the lane is scoped to. Read once at creation; never re-read. */
export interface ManagedBatchControllerIdentity {
  actorId: string
  dashboardId: string
  /** The authority revision captured before the lane was created. */
  sessionRevision: number
}

/** Progress reporting for one member upload, as a whole percent. */
export type ManagedBatchUploadProgress = (percent: number) => void

/** The request options every batch call carries (012's `IngestionBatchRequestOptions`). */
export interface ManagedBatchRequestOptions {
  sessionRevision: number
  signal?: AbortSignal
  onUploadProgress?: ManagedBatchUploadProgress
}

/** The exact shape of the batch HTTP client group in 012. */
export type ManagedBatchApiPort = Pick<
  typeof ingestionBatchApi,
  'create' | 'uploadMember' | 'finalize' | 'getStatus' | 'load' | 'cancel' | 'clearData'
>

/** Everything {@link createManagedBatchController} needs; nothing is ambient. */
export interface ManagedBatchControllerPorts {
  /** The batch HTTP port; production passes `ingestionBatchApi`. */
  api?: ManagedBatchApiPort
  /** The write-intent key/value port (014). */
  storage: BatchWriteIntentStorage
  /** The current actor/dashboard/revision; called exactly once. */
  identity: () => ManagedBatchControllerIdentity
  /** The injected clock, in epoch milliseconds. */
  clock: () => number
}

// ---------------------------------------------------------------------------
// Ownership registry
// ---------------------------------------------------------------------------

/** A live lane, keyed by its storage port and then by its scope. */
const LANES = new WeakMap<BatchWriteIntentStorage, Map<string, ManagedBatchController>>()
const LIVE = new Set<ManagedBatchController>()

function laneKey(identity: ManagedBatchControllerIdentity): string {
  return [identity.actorId, String(identity.sessionRevision), identity.dashboardId].join('\u0000')
}

/** The number of live lanes. Diagnostics and tests only. */
export function activeManagedBatchLaneCount(): number {
  return LIVE.size
}

/** The status cache key type shared by the controller and its callers. */
export type ManagedBatchStatusKey = readonly ['ingestionBatch', string, string, string, number]

/**
 * The exact status cache key of one batch read (plan 26 queue contract).
 *
 * Scoped by actor, dashboard, batch and session revision, so a status read of
 * another actor or of another revision can never collide with this one.
 */
export function managedBatchStatusKey(
  actorId: string,
  dashboardId: string,
  batchId: string,
  sessionRevision: number,
): ManagedBatchStatusKey {
  return ['ingestionBatch', actorId, dashboardId, batchId, sessionRevision] as const
}

// ---------------------------------------------------------------------------
// Results
// ---------------------------------------------------------------------------

/** Why a command was refused before it did any work. */
export type ManagedBatchRefusalReason =
  | 'disposed'
  | 'revoked'
  | 'stale_session'
  | 'zero_owner'
  | 'busy'
  | 'stale_draft'
  | 'frozen'
  | 'unknown_member'
  | 'invalid_ordinal'

/** Any refusal plus every classified failure kind. */
export type ManagedBatchCommandReason = ManagedBatchRefusalReason | ManagedBatchFailureKind

/** A draft mutation that changed the draft; `draft` is the new frozen list. */
export interface ManagedBatchDraftSuccess {
  ok: true
  draft: readonly BatchDraftMember[]
}

/** The typed outcome of one controller command. */
export type ManagedBatchCommandResult =
  | { ok: true; batchId: string; status: BatchStatus }
  | ManagedBatchDraftSuccess
  | { ok: false; reason: ManagedBatchCommandReason; failure?: ManagedBatchFailure; result?: BatchDraftRefusalReason }

// ---------------------------------------------------------------------------
// Snapshot
// ---------------------------------------------------------------------------

/** Every phase the lane can hold. */
export type ManagedBatchPhase =
  | 'idle'
  | 'draft'
  | 'starting'
  | 'uploading'
  | 'finalizing'
  | 'observing'
  | 'disposed'
  | 'revoked'

/** The immutable, subscribable view of the lane. Same object until an update. */
export interface ManagedBatchSnapshot {
  readonly actorId: string
  readonly dashboardId: string
  readonly sessionRevision: number
  readonly phase: ManagedBatchPhase
  /** The current draft; frozen, empty when nothing is selected. */
  readonly draft: readonly BatchDraftMember[]
  /** The known batch id, once one was observed. */
  readonly batchId: string | null
  /** The last projected view of the known batch, when any. */
  readonly view: BatchViewResult | null
  /** A storage or contract fault that is not a transport outcome. */
  readonly fault: ManagedBatchFailure | null
  /** The transfer percentage of each member uploading now, by server member id. */
  readonly progress: Readonly<Record<string, number>>
  /** The lane epoch; incremented by every published update. */
  readonly epoch: number
  readonly disposed: boolean
  readonly revoked: boolean
}

function isTransferPhase(phase: ManagedBatchPhase): boolean {
  return phase === 'starting' || phase === 'uploading' || phase === 'finalizing'
}

// ---------------------------------------------------------------------------
// Controller
// ---------------------------------------------------------------------------

/** The imperative command surface of one lane. */
export interface ManagedBatchController {
  /** The controller-owned status cache key of `batchId` (default: the known batch). */
  statusKey(batchId?: string | null): ManagedBatchStatusKey | null

  /** The current snapshot; the same object until the next published update. */
  getSnapshot(): ManagedBatchSnapshot
  /** Subscribe to snapshot updates; returns the unsubscribe function. */
  subscribe(listener: () => void): () => void

  setFiles(files: readonly File[]): ManagedBatchCommandResult
  removeDraftMember(draftId: string): ManagedBatchCommandResult
  reorderDraftMembers(fromOrdinal: number, toOrdinal: number): ManagedBatchCommandResult

  /** Admit the draft, send one create, transfer each member, then finalize once. */
  start(sessionRevision: number): Promise<ManagedBatchCommandResult>
  /** Read the known batch's authoritative status once. */
  refreshStatus(sessionRevision: number): Promise<ManagedBatchCommandResult>

  /** Release the lane synchronously. Writes nothing and sends no Cancel. */
  dispose(): void
}

/** The typed outcome of {@link createManagedBatchController}. */
export type ManagedBatchCreated =
  ({ ok: true; status: 'owned' } & ManagedBatchController)
export type ManagedBatchCreateRefused =
  { ok: false; status: 'already_owned'; reason: 'already_owned' }
export type ManagedBatchCreateResult = ManagedBatchCreated | ManagedBatchCreateRefused

/** The mutable internals of a lane. Never exposed. */
interface LaneState {
  epoch: number
  operationId: number
  phase: ManagedBatchPhase
  draft: readonly BatchDraftMember[]
  batchId: string | null
  view: BatchViewResult | null
  fault: ManagedBatchFailure | null
  progress: Readonly<Record<string, number>>
  disposed: boolean
  revoked: boolean
  abort: AbortController | null
  /** The transfer abort signal, also tracked separately so tests can see it. */
  abortSignal: AbortSignal | null
  inFlight: Promise<ManagedBatchCommandResult> | null
}

/** The phase a batch's authoritative status implies once a transfer settles. */
function restPhase(status: BatchStatus): ManagedBatchPhase {
  return isBatchTerminal(status.status) ? 'idle' : 'observing'
}

/** Classify a thrown value into the lane's failure vocabulary. */
function classifyFailure(error: unknown): ManagedBatchFailure {
  const classified = classifyIngestionBatchError(error)
  return Object.freeze({
    kind: classified.kind,
    status: classified.status,
    message: classified.message,
    cause: error,
  })
}

function storageFailure(error: unknown): ManagedBatchFailure {
  return Object.freeze({
    kind: 'persistence_unavailable',
    status: null,
    message: error instanceof Error ? error.message : 'The batch write intent could not be saved.',
    cause: error,
  })
}

function contractFailure(message: string, cause: unknown): ManagedBatchFailure {
  return Object.freeze({ kind: 'invalid_response', status: null, message, cause })
}

function refusal(reason: ManagedBatchRefusalReason): ManagedBatchCommandResult {
  return Object.freeze({ ok: false as const, reason })
}

function rejection(
  reason: ManagedBatchCommandReason,
  extra: { failure?: ManagedBatchFailure; result?: BatchDraftRefusalReason } = {},
): ManagedBatchCommandResult {
  return Object.freeze({ ok: false as const, reason, ...extra })
}

/**
 * Create the one lane for `ports.identity()`.
 *
 * Returns a plain object with typed commands and a subscribable snapshot. It
 * works outside React; the React hook in a later task only subscribes to it.
 */
export function createManagedBatchController(
  ports: ManagedBatchControllerPorts,
): ManagedBatchCreateResult {
  const identity = Object.freeze({ ...ports.identity() })
  const api = ports.api ?? ingestionBatchApi
  const key = laneKey(identity)
  let lanes = LANES.get(ports.storage)
  if (lanes?.has(key)) {
    return Object.freeze({ ok: false as const, status: 'already_owned' as const, reason: 'already_owned' as const })
  }
  if (!lanes) {
    lanes = new Map<string, ManagedBatchController>()
    LANES.set(ports.storage, lanes)
  }

  const state: LaneState = {
    epoch: 0,
    operationId: 0,
    phase: 'idle',
    draft: Object.freeze([]),
    batchId: null,
    view: null,
    fault: null,
    progress: Object.freeze({}),
    disposed: false,
    revoked: false,
    abort: null,
    abortSignal: null,
    inFlight: null,
  }

  const listeners = new Set<() => void>()
  let snapshot: ManagedBatchSnapshot = buildSnapshot()

  function buildSnapshot(): ManagedBatchSnapshot {
    return Object.freeze({
      actorId: identity.actorId,
      dashboardId: identity.dashboardId,
      sessionRevision: identity.sessionRevision,
      phase: state.phase,
      draft: state.draft,
      batchId: state.batchId,
      view: state.view,
      fault: state.fault,
      progress: state.progress,
      epoch: state.epoch,
      disposed: state.disposed,
      revoked: state.revoked,
    })
  }

  function publish(): void {
    state.epoch += 1
    snapshot = buildSnapshot()
    for (const listener of [...listeners]) listener()
  }

  function isAuthorityCurrent(): boolean {
    return isAuthenticatedSessionCurrent(identity.sessionRevision)
  }

  /**
   * Admit one command under the supplied revision.
   *
   * The single admission point: every command and every continuation checks
   * it, so a stale revision is a typed refusal rather than a retry. A mismatch
   * against the captured revision is reported as `stale_session`; the
   * authority is only consulted afterwards, so a revision that moved cannot be
   * confused with a lane that the same authority revoked.
   */
  function admit(revision: number): ManagedBatchCommandResult | null {
    if (state.disposed) return refusal('disposed')
    // A revision that does not match the captured one is the stale read the
    // ruling names: it is refused as such even when the authority also moved.
    if (revision !== identity.sessionRevision || !isAuthorityCurrent()) {
      if (!state.revoked && !isAuthorityCurrent()) revoke()
      return refusal('stale_session')
    }
    if (state.revoked) return refusal('revoked')
    return null
  }

  // -- Teardown ------------------------------------------------------------

  const unsubscribers: Array<() => void> = []
  unsubscribers.push(subscribeToken(() => {
    if (!state.disposed && !state.revoked && !isAuthorityCurrent()) revoke()
  }))

  function releaseRegistry(): void {
    const lanesForStorage = LANES.get(ports.storage)
    if (lanesForStorage?.get(key) === created) lanesForStorage.delete(key)
    LIVE.delete(created)
  }

  function stopListeners(): void {
    for (const unsubscribe of unsubscribers.splice(0)) unsubscribe()
  }

  function abortInFlight(): void {
    state.abort?.abort()
    state.abort = null
    state.abortSignal = null
  }

  /** Lay the transfer down after an authoritative terminal state. */
  function settleTerminal(status: BatchStatus): void {
    if (isBatchTerminal(status.status)) {
      state.progress = Object.freeze({})
    }
  }

  function dispose(): void {
    if (state.disposed) return
    state.disposed = true
    state.phase = 'disposed'
    abortInFlight()
    stopListeners()
    releaseRegistry()
    listeners.clear()
    // Disposal publishes one final snapshot and notifies no one: the caller
    // already holds it and no further work may observe the released lane.
    state.epoch += 1
    snapshot = buildSnapshot()
  }

  /**
   * Synchronously end this lane after its authority was revoked.
   *
   * Revocation sends nothing by itself: the transfer is aborted, listeners are
   * released and the lane is removed, but no Cancel request is ever issued.
   */
  function revoke(): void {
    if (state.disposed || state.revoked) return
    state.revoked = true
    state.phase = 'revoked'
    abortInFlight()
    stopListeners()
    releaseRegistry()
    publish()
  }

  // -- Operation bookkeeping ----------------------------------------------

  function beginOperation(phase: ManagedBatchPhase): { operationId: number } {
    state.operationId += 1
    state.phase = phase
    abortInFlight()
    const abort = new AbortController()
    state.abort = abort
    state.abortSignal = abort.signal
    return { operationId: state.operationId }
  }

  /** The operation still owns the lane and the authority is still current. */
  function isOperationCurrent(operationId: number): boolean {
    return !state.disposed &&
      !state.revoked &&
      state.operationId === operationId &&
      isAuthorityCurrent()
  }

  function finishOperation(operationId: number, phase: ManagedBatchPhase): void {
    if (state.operationId !== operationId) return
    state.phase = phase
    state.abort = null
    state.abortSignal = null
    state.inFlight = null
  }

  function publishResponse(operationId: number, batch: BatchStatus): ManagedBatchFailure | null {
    if (!isOperationCurrent(operationId)) return null
    if (batch.dashboard_id !== identity.dashboardId) {
      return contractFailure('The response names another dashboard.', batch)
    }
    if (state.batchId !== null && batch.id !== state.batchId) {
      return contractFailure('The response names another batch.', batch)
    }
    const view = resolveBatchView({ dashboardId: identity.dashboardId, batch, now: ports.clock })
    state.batchId = batch.id
    state.fault = null
    state.view = view
    state.phase = restPhase(batch)
    publish()
    return null
  }

  function failOperation(operationId: number, failure: ManagedBatchFailure): ManagedBatchCommandResult {
    if (state.disposed) return refusal('disposed')
    if (state.revoked) return refusal('revoked')
    if (state.operationId !== operationId) return refusal('stale_session')
    if (failure.kind === 'persistence_unavailable' || failure.kind === 'invalid_response') {
      state.fault = failure
    }
    finishOperation(operationId, state.draft.length > 0 ? 'draft' : 'idle')
    publish()
    return rejection(failure.kind, { failure })
  }

  /** Await the response of one call, classifying a throw as the transported failure. */
  async function dispatch<T>(
    operationId: number,
    request: () => Promise<T>,
  ): Promise<{ ok: true; value: T } | { ok: false; failure: ManagedBatchFailure }> {
    if (!isOperationCurrent(operationId)) {
      return { ok: false, failure: contractFailure('The lane stopped owning this operation before it dispatched.', null) }
    }
    try {
      const value = await request()
      if (!isOperationCurrent(operationId)) {
        return { ok: false, failure: contractFailure('The response arrived after this lane stopped owning the operation.', value) }
      }
      return { ok: true, value }
    } catch (error) {
      return { ok: false, failure: classifyFailure(error) }
    }
  }

  // -- Persistence ---------------------------------------------------------

  function writeIdentity() {
    return Object.freeze({
      actorId: identity.actorId,
      sessionRevision: identity.sessionRevision,
      dashboardId: identity.dashboardId,
    })
  }

  function draftMemberIds(): string[] {
    return state.draft.map((member) => member.id)
  }

  function recordIntent(): ManagedBatchFailure | null {
    try {
      recordBatchWriteIntent(ports.storage, {
        identity: writeIdentity(),
        dashboardId: identity.dashboardId,
        memberIds: draftMemberIds(),
        stages: { create: 'sent' },
      })
      return null
    } catch (error) {
      if (error instanceof BatchWriteIntentStorageError) return storageFailure(error)
      throw error
    }
  }

  function recordStage(stage: BatchWriteStage): ManagedBatchFailure | null {
    try {
      recordBatchWriteStage(
        ports.storage,
        { identity: writeIdentity(), dashboardId: identity.dashboardId, memberIds: draftMemberIds() },
        stage,
      )
      return null
    } catch (error) {
      if (error instanceof BatchWriteIntentStorageError) return storageFailure(error)
      throw error
    }
  }

  // -- Draft commands ------------------------------------------------------

  function draftAdmission(): ManagedBatchCommandResult | null {
    const denied = admit(identity.sessionRevision)
    if (denied) return denied
    if (isTransferPhase(state.phase)) return refusal('frozen')
    return null
  }

  function applyDraft(members: readonly BatchDraftMember[]): ManagedBatchDraftSuccess {
    state.draft = Object.freeze(members.map((member, ordinal) => Object.freeze({ ...member, ordinal })))
    state.phase = state.draft.length === 0 ? 'idle' : 'draft'
    publish()
    return Object.freeze({ ok: true as const, draft: state.draft })
  }

  function setFiles(files: readonly File[]): ManagedBatchCommandResult {
    const denied = draftAdmission()
    if (denied) return denied
    if (files.length === 0) {
      applyDraft([])
      return refusal('stale_draft')
    }
    const admitted = draftMembersFromFiles(identity.dashboardId, files, { now: ports.clock })
    if (!admitted.ok) return rejection('stale_draft', { result: admitted.reason })
    return applyDraft(admitted.members)
  }

  function removeDraftMember(draftId: string): ManagedBatchCommandResult {
    const denied = draftAdmission()
    if (denied) return denied
    if (!state.draft.some((member) => member.id === draftId)) return refusal('unknown_member')
    return applyDraft(state.draft.filter((member) => member.id !== draftId))
  }

  function reorderDraftMembers(fromOrdinal: number, toOrdinal: number): ManagedBatchCommandResult {
    const denied = draftAdmission()
    if (denied) return denied
    const length = state.draft.length
    const valid = Number.isInteger(fromOrdinal) && Number.isInteger(toOrdinal) &&
      fromOrdinal >= 0 && fromOrdinal < length && toOrdinal >= 0 && toOrdinal < length
    if (!valid) return refusal('invalid_ordinal')
    if (fromOrdinal === toOrdinal) return Object.freeze({ ok: true as const, draft: state.draft })
    const next = [...state.draft]
    const [moved] = next.splice(fromOrdinal, 1)
    next.splice(toOrdinal, 0, moved)
    return applyDraft(next)
  }

  // -- start ---------------------------------------------------------------

  function start(revision: number): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    if (state.inFlight) return Promise.resolve(refusal('busy'))
    if (!isDraftReadyToStart(state.draft)) return Promise.resolve(refusal('stale_draft'))

    const { operationId } = beginOperation('starting')
    publish()

    // The admission body runs as one owned operation; a busy flag prevents a
    // second concurrent start from beginning a parallel transfer.
    const command = runAdmission(operationId)
    state.inFlight = command
    return command.finally(() => {
      if (state.inFlight === command) state.inFlight = null
    })
  }

  /** The admission body, kept separate so `start` can own the busy flag. */
  async function runAdmission(operationId: number): Promise<ManagedBatchCommandResult> {
    // 1. The unknown-create sentinel is written and verified BEFORE dispatch.
    const intentFailure = recordIntent()
    if (intentFailure) return failOperation(operationId, intentFailure)
    if (!isOperationCurrent(operationId)) return refusal(state.disposed ? 'disposed' : 'stale_session')

    // 2. Exactly one create for the frozen draft. The operation's own signal is
    // captured so a later command that replaces `state.abort` cannot hijack it.
    const signal = state.abortSignal ?? undefined
    const inputs: BatchInput[] = state.draft.map(({ filename, extension }) => ({ filename, extension }))
    const created = await dispatch(operationId, () =>
      api.create(identity.dashboardId, inputs, { sessionRevision: identity.sessionRevision, signal }))
    if (!created.ok) return failOperation(operationId, created.failure)
    if (state.batchId !== null && state.batchId !== created.value.id) {
      return failOperation(operationId, contractFailure('The create response names another batch.', created.value))
    }
    const inventory = resolveBatchInventory(state.draft, created.value)
    if (!inventory.ok) {
      return failOperation(operationId, contractFailure(inventory.message, created.value))
    }
    const accepted = publishResponse(operationId, created.value)
    if (accepted) return failOperation(operationId, accepted)
    const batchId = inventory.batchId

    // 3. Transfer each declared member sequentially, in ordinal order.
    for (const slot of inventory.members) {
      const stageFailure = recordStage('upload')
      if (stageFailure) return failOperation(operationId, stageFailure)
      if (!isOperationCurrent(operationId)) return refusal(state.disposed ? 'disposed' : 'stale_session')
      state.phase = 'uploading'
      publish()
      const uploaded = await dispatch(operationId, () =>
        api.uploadMember(identity.dashboardId, batchId, slot.memberId, slot.file, {
          sessionRevision: identity.sessionRevision,
          signal,
          onUploadProgress: (percent) => {
            if (!isOperationCurrent(operationId)) return
            state.progress = Object.freeze({ ...state.progress, [slot.memberId]: percent })
            publish()
          },
        }))
      if (!uploaded.ok) return failOperation(operationId, uploaded.failure)
      const memberFailure = failedMember(uploaded.value, slot.memberId)
      if (memberFailure) return failOperation(operationId, memberFailure)
      const published = publishResponse(operationId, uploaded.value)
      if (published) return failOperation(operationId, published)
    }

    // 4. One finalize, only once every member is authoritatively uploaded.
    const finalizeFailure = recordStage('finalize')
    if (finalizeFailure) return failOperation(operationId, finalizeFailure)
    if (!isOperationCurrent(operationId)) return refusal(state.disposed ? 'disposed' : 'stale_session')
    state.phase = 'finalizing'
    publish()
    const finalized = await dispatch(operationId, () =>
      api.finalize(identity.dashboardId, batchId, {
        sessionRevision: identity.sessionRevision,
        signal,
      }))
    if (!finalized.ok) return failOperation(operationId, finalized.failure)
    const finalPublished = publishResponse(operationId, finalized.value)
    if (finalPublished) return failOperation(operationId, finalPublished)
    finishOperation(operationId, restPhase(finalized.value))
    settleTerminal(finalized.value)
    publish()
    return Object.freeze({
      ok: true as const,
      batchId: finalized.value.id,
      status: finalized.value,
    })
  }

  /** Why one member response forbids continuing the transfer, if it does. */
  function failedMember(batch: BatchStatus, memberId: string): ManagedBatchFailure | null {
    const member = batch.members.find((candidate) => candidate.id === memberId)
    const memberFailed = member?.status === IngestionMemberStatus.FAILED
    if (memberFailed || batch.status === IngestionBatchStatus.FAILED) {
      const detail = member?.error?.detail ?? batch.error?.detail ?? 'A member did not transfer.'
      return Object.freeze({ kind: 'invalid_response', status: null, message: detail, cause: batch })
    }
    return null
  }

  // -- refreshStatus -------------------------------------------------------

  function refreshStatus(revision: number): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    if (state.inFlight) return Promise.resolve(refusal('busy'))
    const batchId = state.batchId
    if (batchId === null) return Promise.resolve(refusal('zero_owner'))

    const { operationId } = beginOperation('observing')
    publish()
    const command = runRefresh(operationId, batchId)
    state.inFlight = command
    return command.finally(() => {
      if (state.inFlight === command) state.inFlight = null
    })
  }

  async function runRefresh(operationId: number, batchId: string): Promise<ManagedBatchCommandResult> {
    const signal = state.abortSignal ?? undefined
    const read = await dispatch(operationId, () =>
      api.getStatus(identity.dashboardId, batchId, {
        sessionRevision: identity.sessionRevision,
        signal,
      }))
    if (!read.ok) return failOperation(operationId, read.failure)
    const published = publishResponse(operationId, read.value)
    if (published) return failOperation(operationId, published)
    finishOperation(operationId, restPhase(read.value))
    settleTerminal(read.value)
    publish()
    return Object.freeze({
      ok: true as const,
      batchId: read.value.id,
      status: read.value,
    })
  }

  // -- The public object ---------------------------------------------------

  const controller: ManagedBatchController = {
    statusKey(batchId?: string | null): ManagedBatchStatusKey | null {
      const known = batchId === undefined ? state.batchId : batchId
      if (known === null) return null
      return managedBatchStatusKey(identity.actorId, identity.dashboardId, known, identity.sessionRevision)
    },
    getSnapshot(): ManagedBatchSnapshot {
      return snapshot
    },
    subscribe(listener: () => void): () => void {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
    setFiles,
    removeDraftMember,
    reorderDraftMembers,
    start,
    refreshStatus,
    dispose,
  }

  // The public object is unique: the registry stores THIS object so a refused
  // second create can never hand back a different lane than the owner holds.
  const created = Object.freeze({
    ...controller,
    ok: true as const,
    status: 'owned' as const,
  })
  lanes.set(key, created)
  LIVE.add(created)
  return created
}
