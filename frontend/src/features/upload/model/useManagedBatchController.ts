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
import { MAX_BATCH_MEMBERS, isTransferred } from './managedBatchState'
import {
  BatchWriteIntentStorageError,
  recordBatchWriteIntent,
  recordBatchWriteStage,
  type BatchWriteIntentStorage,
  type BatchWriteStage,
} from './managedBatchPersistence'
import * as intentStore from './managedBatchPersistence'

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
  /** The injected foreground timer. Defaults to the host `setTimeout`. */
  setTimeout?: (callback: () => void, delayMs: number) => number
  /** The injected foreground timer cancel. Defaults to the host `clearTimeout`. */
  clearTimeout?: (handle: number) => void
}

// ---------------------------------------------------------------------------
// Observation budget (plan 26 "shared batch timing contract")
// ---------------------------------------------------------------------------

/**
 * Every finite observation bound, as constants so a test and a caller read the
 * same numbers instead of restating them.
 */
export const OBSERVATION_LIMITS = Object.freeze({
  /** Delay between two polls after a settled healthy foreground read. */
  pollIntervalMs: 2_000,
  /** Hard cap on polls after that settled read, so the loop cannot run forever. */
  maxPollReads: 300,
  /** The 15-minute observation budget measured from the first poll. */
  pollBudgetMs: 900_000,
  /** Backoff after each transient read; the fourth transient pauses the loop. */
  transientBackoffMs: Object.freeze([2_000, 5_000, 10_000]),
  /** The largest finite `Retry-After` a transient read may request. */
  maxRetryAfterMs: 30_000,
  /** Reads on a normal budget that is counting down, never reset. */
  boundedReads: 3,
  /** The visible window in which those bounded reads are allowed. */
  boundedWindowMs: 45_000,
  /** Reads that reconcile a dispatch whose outcome is unknown. */
  uncertainReads: 3,
  /** How long an uncertain dispatch may be reconciled. */
  uncertainWindowMs: 45_000,
})

// ---------------------------------------------------------------------------
// Admission budget (plan 26 "shared batch timing contract")
// ---------------------------------------------------------------------------

/**
 * The local admission bounds, as constants so a caller and a test read the same
 * numbers instead of restating them.
 *
 * These are the ACCEPTED bounds, not new ones: the member ceiling is the
 * mirrored producer bound (013 `MAX_BATCH_MEMBERS`) and the 110-second deadline
 * is the shared timing contract's whole local admission/transfer/finalize
 * window, measured from the create dispatch. The server may configure a shorter
 * deadline, which always remains authoritative.
 */
export const ADMISSION_LIMITS = Object.freeze({
  /** The mirrored producer inventory ceiling (1-64 files). */
  maxMembers: MAX_BATCH_MEMBERS,
  /** The whole local admission/transfer/finalize window, from create dispatch. */
  budgetMs: 110_000,
  /** The longest one member PUT may run before the local deadline clips it. */
  memberUploadMs: 30_000,
  /** Reused from 016: the finite reads a lost write may be reconciled with. */
  uncertainReads: OBSERVATION_LIMITS.uncertainReads,
  /** Reused from 016: how long those reconciliation reads stay available. */
  uncertainWindowMs: OBSERVATION_LIMITS.uncertainWindowMs,
})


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
  | 'budget'
  /**
   * A dispatched write's outcome is unknown (017). The sentinel is retained and
   * the write is reconciled, never replayed; no new write may start until it is.
   */
  | 'uncertain'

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
  /** The observed state of the foreground read loop. */
  readonly observation: ManagedBatchObservationSnapshot
  /** Whether the surface that drives observation is showing. Defaults to visible. */
  readonly visible: boolean
  /** The lane epoch; incremented by every published update. */
  readonly epoch: number
  /**
   * Each draft member's transfer, by ordinal, while an admission is running
   * (017). Empty outside a transfer, so no member is shown as sent that was not.
   */
  readonly transfer: readonly ManagedBatchMemberTransfer[]
  /**
   * Whether a dispatched write's outcome is unknown (017/019). True from the
   * moment a create/PUT/finalize was sent without a proven answer until the
   * next explicit command; it NEVER authorizes a replay.
   */
  readonly uncertain: boolean
  readonly disposed: boolean
  readonly revoked: boolean
}

/** Where one draft member stands in the running admission. */
export type ManagedBatchMemberTransferState =
  /** The member has not been dispatched yet. */
  | 'not_sent'
  /** The member PUT is in flight; `percent` is its last reported byte count. */
  | 'uploading'
  /** The producer acknowledged this exact slot as uploaded. */
  | 'transferred'
  /** The producer refused this exact slot. */
  | 'failed'
  /**
   * The slot's PUT was dispatched and its outcome was never observed. It is
   * ambiguous: it is neither resent nor skipped, and it must be reconciled.
   */
  | 'uncertain'

/** One draft member's transfer, paired with the server slot it was bound to. */
export interface ManagedBatchMemberTransfer {
  /** The zero-based draft position; also the server binding ordinal. */
  readonly ordinal: number
  /** The stable local draft identity. */
  readonly draftId: string
  /** The server member id, once the create bound it; `null` before that. */
  readonly memberId: string | null
  readonly filename: string
  readonly state: ManagedBatchMemberTransferState
  /** The last local byte percentage, or `null` when none was reported. */
  readonly percent: number | null
}

/**
 * What the read channel knows right now, kept apart from the server's status.
 *
 * `signal` is `null` when a server normal answer is the latest word (a healthy
 * status or an authoritative `FAILED`). `transient` is a failure that may
 * resolve on its own; `transport_unknown` is a dispatched read whose answer was
 * never received, and it is NEVER a server failure. The last published `view`
 * stays in place through both, so a gap cannot be shown as `FAILED`.
 */
export type ManagedBatchObservationSignal =
  | 'healthy'
  | 'transient'
  | 'transport_unknown'
  | null

/** Why the demand-driven read loop is not running. */
export type ManagedBatchObservationStop =
  | 'terminal'
  | 'transient_exhausted'
  | 'budget'
  | 'not_found'
  | 'forbidden'
  | 'hidden'
  | 'disposed'
  | 'revoked'

/** The observable state of bounded status observation. */
export interface ManagedBatchObservationSnapshot {
  /** Whether a read is dispatched or a timer is scheduled. */
  readonly active: boolean
  /** The latest read outcome; see {@link ManagedBatchObservationSignal}. */
  readonly signal: ManagedBatchObservationSignal
  /** Transient failures since the last healthy read, in the current backoff. */
  readonly retries: number
  /** Status reads dispatched by the current observation run. */
  readonly reads: number
  /** Why observation stopped, or `null` while it runs. */
  readonly stop: ManagedBatchObservationStop | null
  /** Reconciliation reads still held by the unknown-write budget. */
  readonly uncertainReadsRemaining: number
}

/** The command surface of the bounded observation loop. */
export interface ManagedBatchObservationCommands {
  /** Read the known batch now and keep polling it while it is not terminal. */
  observeKnownBatch(sessionRevision: number): Promise<ManagedBatchCommandResult>
  /** Tell the lane whether its surface is showing; hiding pauses the loop. */
  setVisible(visible: boolean): void
  /** One foreground focus: a coalesced read, or nothing when one is already running. */
  focus(): void
  /** Cancel the read in flight and every scheduled poll. Sends nothing. */
  abortObservation(): void
}

/** The reconciliation surface for a write whose outcome is unknown (017/019). */
export interface ManagedBatchReconciliationCommands {
  /**
   * Mark that a write was dispatched without a proven outcome, which arms the
   * finite read budget. Returns false when the lane cannot own it.
   */
  beginUncertainWrite(sessionRevision: number): boolean
  /** Whether one reconciliation read is still allowed right now. */
  afterUncertainWrite(): boolean
  /** The reconciliation reads still held by the budget at this moment. */
  uncertainReadsRemaining(): number
}

function isTransferPhase(phase: ManagedBatchPhase): boolean {
  return phase === 'starting' || phase === 'uploading' || phase === 'finalizing'
}

// ---------------------------------------------------------------------------
// Controller
// ---------------------------------------------------------------------------

/** The imperative command surface of one lane. */
export interface ManagedBatchController
  extends ManagedBatchObservationCommands, ManagedBatchReconciliationCommands {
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
  /** The per-member transfer ledger of the running admission (017). */
  transfer: readonly ManagedBatchMemberTransfer[]
  disposed: boolean
  revoked: boolean
  abort: AbortController | null
  /** The transfer abort signal, also tracked separately so tests can see it. */
  abortSignal: AbortSignal | null
  inFlight: Promise<ManagedBatchCommandResult> | null
}

/** The read loop's own state, separate from what the server reported. */
interface ObservationState {
  /** The id of the latest run started; a run token is never reused. */
  sequence: number
  /** The live run token, or `0` when no run is active. */
  token: number
  timer: number | null
  /** The operation id of the read in flight, when one is dispatching. */
  readOperationId: number | null
  /** Whether the read that settled last was the first poll's foreground read. */
  pollArmed: boolean
  visible: boolean
  signal: ManagedBatchObservationSignal
  retries: number
  reads: number
  startedAt: number | null
  stop: ManagedBatchObservationStop | null
  /** The one read coalesced from foreground events, when any. */
  foreground: Promise<ManagedBatchCommandResult> | null
  /** The unknown-write reconciliation budget; `null` when no write is uncertain. */
  uncertain: { readsAt: number[] } | null
}

/**
 * What the admission (017) remembers across its own awaited writes.
 *
 * `startedAt` is the injected clock read taken immediately before the create
 * dispatch; the 110-second window is measured from there. An ambiguity is
 * recorded the moment a dispatched write's outcome is unknown, so a later
 * `start()` can refuse before it dispatches anything.
 */
interface AdmissionState {
  /**
   * The clock reading at the create dispatch, or `null` before one.
   *
   * Kept as an object so a clock that legitimately reads `0` is still an opened
   * window: the presence of the reading, not its value, marks the deadline.
   */
  startedAt: { at: number } | null
  /** The stage whose outcome is unknown, or `null` when nothing is ambiguous. */
  ambiguous: BatchWriteStage | null
  /** Whether the known batch id could not be persisted after an accepted create. */
  intentsFrozen: boolean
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

// ---------------------------------------------------------------------------
// Observation helpers
// ---------------------------------------------------------------------------

/** A finite `Retry-After` header value in milliseconds, read only when present. */
function finiteRetryAfterMs(error: unknown): number | null {
  if (typeof error !== 'object' || error === null || !('response' in error)) return null
  const response = (error as { response?: { headers?: unknown } }).response
  if (typeof response !== 'object' || response === null) return null
  const headers = response.headers
  if (typeof headers !== 'object' || headers === null) return null
  const raw = (headers as Record<string, unknown>)['retry-after']
  if (typeof raw !== 'string' && typeof raw !== 'number') return null
  const seconds = Number(raw)
  if (!Number.isFinite(seconds) || seconds < 0) return null
  return Math.round(seconds * 1000)
}

/**
 * Scheduled delay after one transient read, or `null` when the rung is spent.
 *
 * The backoff ladder is 2, 5 and 10 seconds; a fourth consecutive transient
 * read has no rung and pauses the loop. A finite `Retry-After` up to 30
 * seconds raises the rung, never shortens it, so a server cannot speed the
 * loop past the contract.
 */
function transientDelay(retries: number, cause: unknown): number | null {
  const base = retries > 0 ? OBSERVATION_LIMITS.transientBackoffMs[retries - 1] : undefined
  if (base === undefined) return null
  const requested = finiteRetryAfterMs(cause)
  if (requested !== null && requested <= OBSERVATION_LIMITS.maxRetryAfterMs) {
    return Math.max(base, requested)
  }
  return base
}

/**
 * Pause conditions that end observation for this run, never retried.
 *
 * A refusal to answer is not a server failure: 401/403/404 end the run and
 * the lane keeps the last published view.
 */
function pauseStop(failure: ManagedBatchFailure): ManagedBatchObservationStop | null {
  if (failure.status === 404 || failure.kind === 'not_found') return 'not_found'
  if (failure.status === 403 || failure.kind === 'forbidden') return 'forbidden'
  if (failure.status === 401) return 'forbidden'
  return null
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
  const clock = ports.clock
  const scheduleTimeout = ports.setTimeout ??
    ((callback: () => void, delayMs: number) => Number(setTimeout(callback, delayMs)))
  const cancelTimeout = ports.clearTimeout ?? ((handle: number) => clearTimeout(handle))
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
    transfer: Object.freeze([]),
    disposed: false,
    revoked: false,
    abort: null,
    abortSignal: null,
    inFlight: null,
  }

  const observation: ObservationState = {
    sequence: 0,
    token: 0,
    timer: null,
    readOperationId: null,
    pollArmed: false,
    visible: true,
    signal: null,
    retries: 0,
    reads: 0,
    startedAt: null,
    stop: null,
    foreground: null,
    uncertain: null,
  }

  const admission: AdmissionState = {
    startedAt: null,
    ambiguous: null,
    intentsFrozen: false,
  }

  const listeners = new Set<() => void>()
  let snapshot: ManagedBatchSnapshot = buildSnapshot()

  /**
   * The unknown-write reconciliation budget: reads left, refusing past the window.
   *
   * At most three reads are allowed in any 45-second window. An empty slot is
   * opened on first use, and every consumed read is stamped in order, so a
   * fourth read inside the window is refused while the budget genuinely
   * restores once the third read's 45 seconds have passed.
   */
  function uncertainRemaining(): number {
    const window = OBSERVATION_LIMITS.uncertainWindowMs
    const limit = OBSERVATION_LIMITS.uncertainReads
    const now = clock()
    const budget = observation.uncertain
    if (budget === null) return limit
    const live = budget.readsAt.filter((at) => now - at < window)
    if (live.length !== budget.readsAt.length) budget.readsAt = live
    return Math.max(0, limit - live.length)
  }

  function buildObservation(): ManagedBatchObservationSnapshot {
    return Object.freeze({
      active: observation.token > 0 && !state.disposed && !state.revoked,
      signal: observation.signal,
      retries: observation.retries,
      reads: observation.reads,
      stop: observation.stop,
      uncertainReadsRemaining: uncertainRemaining(),
    })
  }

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
      observation: buildObservation(),
      visible: observation.visible,
      epoch: state.epoch,
      transfer: state.transfer,
      uncertain: admission.ambiguous !== null,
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

  // -- Observation teardown ------------------------------------------------

  /**
   * End the running observation: no timer and no read may continue.
   *
   * The token is cleared rather than advanced, so no response that settles
   * afterwards can match a live run. The read in flight is aborted; nothing
   * new is ever sent and no reason is recorded.
   */
  function endObservation(): void {
    observation.token = 0
    if (observation.timer !== null) {
      cancelTimeout(observation.timer)
      observation.timer = null
    }
    const readOperationId = observation.readOperationId
    observation.readOperationId = null
    observation.foreground = null
    if (readOperationId !== null && state.operationId === readOperationId) state.abort?.abort()
  }

  /** End observation and freeze why it stopped. */
  function stopObservation(stop: ManagedBatchObservationStop): void {
    endObservation()
    observation.stop = stop
  }

  /**
   * Whether the busy slot is held by a read rather than a write.
   *
   * Reads are idempotent, so a second one may overlap the first: the newer
   * operation wins and the older answer is dropped as stale. Writes stay
   * exclusive, so a read can never overlap a transfer.
   */
  function isReadInFlight(): boolean {
    return observation.readOperationId !== null && state.operationId === observation.readOperationId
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
    stopObservation('disposed')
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
   * Revocation sends nothing by itself: observation stops, the transfer is
   * aborted, listeners are released and the lane is removed, but no Cancel
   * request is ever issued.
   */
  function revoke(): void {
    if (state.disposed || state.revoked) return
    stopObservation('revoked')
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
    // A same-batch reply from a generation older than the published one is a
    // stale read: it neither advances nor rolls back the current view.
    const current = state.view
    if (current?.ok === true && batch.generation < current.generation) {
      return contractFailure('The response reports an older batch generation.', batch)
    }
    const view = resolveBatchView({ dashboardId: identity.dashboardId, batch, now: clock })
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

  /**
   * Amend the intent for a newly known batch id, mutating its stage sentinels
   * without ever rewriting the retained inventory.
   *
   * The 014 record is rewritten (it carries the known id a reconciler needs)
   * and the sentinels of an earlier attempt are carried over unchanged, so an
   * abandoned create still reads as an unknown create only when no id was ever
   * known. A storage failure here is fatal to the admission: the id is kept in
   * memory and every later write stops (`intentsFrozen`).
   */
  function amendingIntent(
    batchId: string,
    stages: Partial<Record<BatchWriteStage, 'sent'>>,
  ): ManagedBatchFailure | null {
    try {
      const read = intentStore.readBatchWriteIntent(ports.storage, writeIdentity())
      if (read.kind === 'malformed') {
        throw new BatchWriteIntentStorageError('The stored batch write intent cannot be read back.')
      }
      // The record now names the admitted batch; its sentinels keep every stage
      // already sent and mark the create observed.
      recordBatchWriteIntent(ports.storage, {
        identity: writeIdentity(),
        dashboardId: identity.dashboardId,
        memberIds: draftMemberIds(),
        known: { batchId },
        stages: { ...(read.kind === 'current' ? read.record.stages ?? {} : {}), ...stages },
      })
      return null
    } catch (error) {
      if (error instanceof BatchWriteIntentStorageError) return storageFailure(error)
      throw error
    }
  }

  /**
   * Drop the intent once a definite refusal proved that NOTHING was committed.
   *
   * A refusal with a reviewed 4xx answer is not an uncertain write: the
   * producer answered, so the sentinel of that stage no longer describes a
   * write whose outcome is unknown. Any other outcome (no answer, a timeout, an
   * ambiguous 5xx) keeps the sentinel conservatively. A failed removal also
   * keeps it: an uncertain dispatch is never forgotten by accident.
   */
  function resolveIntent(): void {
    try {
      intentStore.clearBatchWriteIntent(ports.storage, writeIdentity())
    } catch {
      // The record is conservative and stays in place; nothing is sent.
    }
  }

  // -- Draft commands ------------------------------------------------------

  function draftAdmission(): ManagedBatchCommandResult | null {
    const denied = admit(identity.sessionRevision)
    if (denied) return denied
    // A draft is frozen while a transfer runs AND while a dispatched write is
    // unresolved: an ambiguous create's inventory must not be reshaped under it.
    if (isTransferPhase(state.phase)) return refusal('frozen')
    const ambiguous = ambiguityRefusal()
    if (ambiguous) return ambiguous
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
    const admitted = draftMembersFromFiles(identity.dashboardId, files, { now: clock })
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

  /** Whether an earlier dispatched write is still waiting for reconciliation. */
  function hasAmbiguousWrite(): boolean {
    return admission.ambiguous !== null
  }

  /** The whole local admission window has passed. Never begins another write. */
  function isBudgetSpent(): boolean {
    const opened = admission.startedAt
    return opened !== null && clock() - opened.at >= ADMISSION_LIMITS.budgetMs
  }

  /** The leading-freeze every command honours while a write is ambiguous. */
  function ambiguityRefusal(): ManagedBatchCommandResult | null {
    return hasAmbiguousWrite() ? refusal('uncertain') : null
  }

  function start(revision: number): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    if (state.inFlight) return Promise.resolve(refusal('busy'))
    if (!isDraftReadyToStart(state.draft)) return Promise.resolve(refusal('stale_draft'))
    // A dispatched write whose outcome is unknown is reconciled, never replayed.
    const ambiguous = ambiguityRefusal()
    if (ambiguous) return Promise.resolve(ambiguous)
    // The budget is checked BEFORE the first dispatch: nothing is sent, and
    // nothing is persisted, when the admission window is already spent.
    if (isBudgetSpent()) return Promise.resolve(refusal('budget'))

    const { operationId } = beginOperation('starting')
    // The window opens at the create dispatch, with one clock read.
    admission.startedAt = { at: clock() }
    state.transfer = seedLedger(state.draft)
    publish()

    // The admission body runs as one owned operation; a busy flag prevents a
    // second concurrent start from beginning a parallel transfer.
    const command = runAdmission(operationId)
    // The window belongs to THIS attempt: whatever its outcome, the next
    // explicit start opens a fresh one instead of inheriting a spent deadline.
    const settled = command.finally(() => admission.startedAt = null)
    state.inFlight = settled
    return settled.finally(() => {
      if (state.inFlight === settled) state.inFlight = null
    })
  }

  /** The per-member ledger of a fresh admission: nothing has been sent yet. */
  function seedLedger(draft: readonly BatchDraftMember[]): readonly ManagedBatchMemberTransfer[] {
    return Object.freeze(draft.map((member) => Object.freeze({
      ordinal: member.ordinal,
      draftId: member.id,
      memberId: null,
      filename: member.filename,
      state: 'not_sent' as const,
      percent: null,
    })))
  }

  /**
   * Replace one member's ledger entry and publish the result.
   *
   * The ledger is part of the snapshot, so a change here must reach subscribers
   * even when the caller is about to publish a different change as well.
   */
  function patchTransfer(
    ordinal: number,
    patch: Partial<Pick<ManagedBatchMemberTransfer, 'memberId' | 'state' | 'percent'>>,
  ): void {
    state.transfer = Object.freeze(state.transfer.map((entry) =>
      entry.ordinal === ordinal ? Object.freeze({ ...entry, ...patch }) : entry))
    publish()
  }

  /**
   * Mark the dispatched write as UNCERTAIN and arm the reconciliation budget.
   *
   * Called the moment a create/PUT/finalize was sent without a proven outcome.
   * It records the stage in memory (so every later command refuses with
   * `uncertain`), keeps the persisted sentinel, and opens the finite read window
   * 016 already owns. It never resends anything.
   */
  function markUncertain(operationId: number, stage: BatchWriteStage): void {
    if (admission.ambiguous === null) admission.ambiguous = stage
    // The reconciliation budget is the one 016 defined; nothing new is added.
    if (state.batchId !== null) beginUncertainWrite(identity.sessionRevision)
    if (state.operationId === operationId) publish()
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
    if (!created.ok) return settleWriteFailure(operationId, 'create', created.failure)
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

    // The known id is persisted BEFORE the first member PUT. A failure here
    // keeps the id in memory only and stops every later write.
    const knownFailure = amendingIntent(batchId, { create: 'sent' })
    if (knownFailure) {
      admission.intentsFrozen = true
      return failOperation(operationId, knownFailure)
    }
    state.transfer = Object.freeze(state.transfer.map((entry) => Object.freeze({
      ...entry,
      memberId: inventory.members[entry.ordinal]?.memberId ?? null,
    })))
    publish()

    // 3. Transfer each declared member sequentially, in ordinal order, exactly
    // once per attempt. A budget that ran out never begins another PUT.
    for (const slot of inventory.members) {
      if (isBudgetSpent()) return budgetRefusal(operationId)
      if (admission.intentsFrozen) {
        return failOperation(operationId, frozenIntentFailure())
      }
      const stageFailure = recordStage('upload')
      if (stageFailure) return failOperation(operationId, stageFailure)
      if (!isOperationCurrent(operationId)) return refusal(state.disposed ? 'disposed' : 'stale_session')
      state.phase = 'uploading'
      patchTransfer(slot.ordinal, { state: 'uploading' })
      const uploaded = await dispatch(operationId, () =>
        api.uploadMember(identity.dashboardId, batchId, slot.memberId, slot.file, {
          sessionRevision: identity.sessionRevision,
          signal,
          onUploadProgress: (percent) => {
            if (!isOperationCurrent(operationId)) return
            state.progress = Object.freeze({ ...state.progress, [slot.memberId]: percent })
            // Byte progress is a transfer milestone, never completion: only
            // the member's own acknowledged status advances `state`.
            patchTransfer(slot.ordinal, { percent })
          },
        }))
      if (!uploaded.ok) return settleWriteFailure(operationId, 'upload', uploaded.failure, slot.ordinal)
      const memberFailure = failedMember(uploaded.value, slot.memberId)
      if (memberFailure) {
        patchTransfer(slot.ordinal, { state: 'failed' })
        return failOperation(operationId, memberFailure)
      }
      // Only the server's own acknowledgment of this slot marks it transferred.
      patchTransfer(slot.ordinal, { state: 'transferred', percent: 100 })
      const published = publishResponse(operationId, uploaded.value)
      if (published) {
        patchTransfer(slot.ordinal, { state: 'failed' })
        return failOperation(operationId, published)
      }
    }

    // 4. One finalize, only once every member is authoritatively uploaded.
    if (isBudgetSpent()) return budgetRefusal(operationId)
    if (admission.intentsFrozen) {
      return failOperation(operationId, frozenIntentFailure())
    }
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
    if (!finalized.ok) return settleWriteFailure(operationId, 'finalize', finalized.failure)
    const finalPublished = publishResponse(operationId, finalized.value)
    if (finalPublished) return failOperation(operationId, finalPublished)
    // Every write of this admission answered, so the intent is resolved.
    resolveIntent()
    finishOperation(operationId, restPhase(finalized.value))
    settleTerminal(finalized.value)
    publish()
    return Object.freeze({
      ok: true as const,
      batchId: finalized.value.id,
      status: finalized.value,
    })
  }

  /** The failure a spent admission window reports. */
  function budgetFailure(cause: unknown): ManagedBatchFailure {
    return Object.freeze({
      kind: 'timeout',
      status: null,
      message: 'The upload ran out of time; the accepted members can still be observed.',
      cause,
    })
  }

  /**
   * End the admission because the 110-second window is spent.
   *
   * Nothing further is dispatched — not the next PUT, not the finalize — and the
   * caller sees the typed `budget` refusal, so the known id and every accepted
   * member are preserved for observation or a new explicit attempt.
   */
  function budgetRefusal(operationId: number): ManagedBatchCommandResult {
    const failure = budgetFailure(null)
    if (state.operationId === operationId) {
      state.fault = null
      finishOperation(operationId, state.draft.length > 0 ? 'draft' : 'idle')
      publish()
    }
    return rejection('budget', { failure })
  }

  /**
   * The failure a frozen write intent reports.
   *
   * The known batch id could not be persisted, so the producer holds a batch
   * this lane can only observe in memory. No member PUT and no finalize may be
   * sent after that point: an untracked write must never leave the client.
   */
  function frozenIntentFailure(): ManagedBatchFailure {
    return Object.freeze({
      kind: 'persistence_unavailable',
      status: null,
      message: 'The upload state could not be saved, so no further request was sent.',
      cause: null,
    })
  }

  /**
   * Settle one dispatched write that did not answer.
   *
   * A reviewed server refusal (an answer arrived, with a 4xx status) is a
   * definite outcome: the admission stops, that exact member is marked failed
   * and the draft is retained. Anything else — no answer, a timeout, a client
   * abort after dispatch, an unexpected 5xx — is an UNCERTAIN write: it is never
   * replayed, the sentinel is kept and the reconciliation budget is armed. The
   * distinction is made on the HTTP status alone, exactly as plan 26 requires.
   */
  function settleWriteFailure(
    operationId: number,
    stage: BatchWriteStage,
    failure: ManagedBatchFailure,
    ordinal?: number,
  ): ManagedBatchCommandResult {
    if (isDefiniteRefusal(failure)) {
      if (ordinal !== undefined) patchTransfer(ordinal, { state: 'failed' })
      return failOperation(operationId, failure)
    }
    if (ordinal !== undefined) patchTransfer(ordinal, { state: 'uncertain' })
    markUncertain(operationId, stage)
    return failOperation(operationId, failure)
  }

  /** Whether the producer answered with a reviewed refusal, so nothing committed. */
  function isDefiniteRefusal(failure: ManagedBatchFailure): boolean {
    return failure.status !== null && failure.status >= 400 && failure.status < 500
  }

  /** Why one member response forbids continuing the transfer, if it does. */
  function failedMember(batch: BatchStatus, memberId: string): ManagedBatchFailure | null {
    const member = batch.members.find((candidate) => candidate.id === memberId)
    const memberFailed = member?.status === IngestionMemberStatus.FAILED
    if (memberFailed || batch.status === IngestionBatchStatus.FAILED) {
      const detail = member?.error?.detail ?? batch.error?.detail ?? 'A member did not transfer.'
      return Object.freeze({ kind: 'invalid_response', status: null, message: detail, cause: batch })
    }
    // An acknowledged PUT must establish that THIS slot advanced. Byte 100
    // alone is never an upload acknowledgment, and a member reported without a
    // status is a contract failure rather than an inferred success.
    if (member === undefined) {
      return Object.freeze({
        kind: 'invalid_response',
        status: null,
        message: 'The response does not report the member that was just sent.',
        cause: batch,
      })
    }
    if (!isTransferred(member.status)) {
      return Object.freeze({
        kind: 'invalid_response',
        status: null,
        message: 'The response does not confirm that the member was uploaded.',
        cause: batch,
      })
    }
    return null
  }

  // -- Bounded read ---------------------------------------------------------

  /**
   * Whether one read may dispatch at all right now.
   *
   * An id that the lane does not own remains explicitly unknown and sends
   * nothing. A hidden surface and terminal history never read. The returned
   * refusal is the typed outcome the caller gets.
   */
  function readAdmission(startedBy: 'observe' | 'refresh'): ManagedBatchCommandResult | null {
    if (state.disposed) return refusal('disposed')
    if (state.revoked) return refusal('revoked')
    if (!isAuthorityCurrent()) return refusal('stale_session')
    if (state.inFlight && !isReadInFlight()) return refusal('busy')
    if (state.batchId === null) return refusal('zero_owner')
    if (!observation.visible) return refusal('budget')
    const current = state.view
    if (current?.ok === true && current.terminal) return refusal('budget')
    // A dispatched write whose outcome is unknown is reconciled, never replayed:
    // observation may only spend the finite budget 016 already bound.
    if (startedBy === 'refresh' && uncertainRemaining() === 0) return refusal('budget')
    return null
  }

  /** One owned read of the known batch, then its outcome published. */
  async function readOnce(token: number | null): Promise<ManagedBatchCommandResult> {
    const batchId = state.batchId
    if (batchId === null) return refusal('zero_owner')
    // Re-checked at dispatch: a read may be coalesced after the view that
    // admitted it became terminal history, and history is never re-read.
    if (state.view?.ok === true && state.view.terminal) return refusal('budget')
    if (token !== null && (observation.token !== token || state.disposed || state.revoked)) {
      return refusal('stale_session')
    }
    const { operationId } = beginOperation('observing')
    const startedAt = observation.startedAt ?? clock()
    observation.startedAt = startedAt
    observation.reads += 1
    // Every read taken while a write's outcome is unknown spends one label of
    // the finite reconciliation budget, whichever entry point started it.
    spendUncertainRead()
    observation.readOperationId = operationId
    if (observation.pollArmed) observation.stop = null
    publish()

    const signal = state.abortSignal ?? undefined
    if (!isOperationCurrent(operationId)) {
      observation.readOperationId = null
      return refusal(state.disposed ? 'disposed' : 'stale_session')
    }
    let read: { ok: true; value: BatchStatus } | { ok: false; failure: ManagedBatchFailure }
    try {
      const value = await api.getStatus(identity.dashboardId, batchId, {
        sessionRevision: identity.sessionRevision,
        signal,
      })
      read = { ok: true, value }
    } catch (error) {
      // Every failed read is a transport outcome by definition: no answer is
      // ever the same thing as a server-reported failure.
      read = { ok: false, failure: classifyFailure(error) }
    }
    const owns = token === null || observation.token === token
    if (observation.readOperationId === operationId) observation.readOperationId = null
    if (!owns || state.disposed || state.revoked || state.operationId !== operationId) {
      return refusal(state.disposed ? 'disposed' : 'stale_session')
    }
    if (read.ok && !isOperationCurrent(operationId)) {
      return rejection('stale_session', { failure: contractFailure('The response arrived after a newer operation.', read.value) })
    }

    if (!read.ok) {
      const stop = pauseStop(read.failure)
      observation.foreground = null
      if (stop !== null) {
        // A refusal to answer is the latest word, not a transport gap: the
        // last published view is kept and the lane records why it paused.
        observation.signal = null
        state.fault = read.failure
        finishOperation(operationId, idledPhase())
        stopObservation(stop)
        publish()
        return rejection(read.failure.kind, { failure: read.failure })
      }
      const delay = transientDelay(observation.retries + 1, read.failure.cause)
      observation.signal = read.failure.kind === 'aborted' ? null : 'transport_unknown'
      finishOperation(operationId, idledPhase())
      if (read.failure.kind === 'aborted' || token === null || delay === null || !observation.visible) {
        observation.stop = observation.visible ? 'transient_exhausted' : 'hidden'
        stopObservation(observation.stop)
        publish()
        return rejection(read.failure.kind, { failure: read.failure })
      }
      // A transient gap may heal on its own, so the status is re-read on the
      // backoff ladder; the dispatched answer itself is never replayed.
      observation.signal = 'transient'
      observation.retries += 1
      if (observation.pollArmed) observation.stop = null
      if (observation.timer !== null) cancelTimeout(observation.timer)
      observation.timer = scheduleTimeout(() => {
        if (observation.token !== token) return
        observation.timer = null
        void observeRead(token)
      }, delay)
      publish()
      return rejection(read.failure.kind, { failure: read.failure })
    }

    const published = publishResponse(operationId, read.value)
    if (published) return failOperation(operationId, published)
    observation.signal = 'healthy'
    observation.retries = 0
    observation.foreground = null
    finishOperation(operationId, restPhase(read.value))
    settleTerminal(read.value)
    if (isBatchTerminal(read.value.status)) {
      stopObservation('terminal')
      publish()
    } else {
      publish()
      // The first healthy foreground read opens the poll budget; every later
      // healthy poll re-arms within the same finite budget.
      if (!observation.pollArmed) armFirstPoll(token)
      else if (token !== null) armTimer(token)
    }
    return Object.freeze({
      ok: true as const,
      batchId: read.value.id,
      status: read.value,
    })
  }

  /** The idle phase a failed read returns the lane to. */
  function idledPhase(): ManagedBatchPhase {
    return state.draft.length > 0 ? 'draft' : 'idle'
  }

  /** Arm the poll loop after the first settled healthy foreground read. */
  function armFirstPoll(token: number | null): void {
    observation.pollArmed = true
    observation.startedAt = clock()
    observation.stop = null
    if (token === null) return
    armTimer(token)
  }

  /**
   * Arm one poll only while the finite budget holds, and only while visible.
   *
   * The budget is checked on every arm: at most 300 reads and at most 15
   * minutes after the settled read. Exhausting it pauses, never fails.
   */
  function armTimer(token: number): void {
    if (observation.token !== token) return
    const startedAt = observation.startedAt
    const exhausted = observation.reads >= OBSERVATION_LIMITS.maxPollReads ||
      (startedAt !== null && clock() - startedAt >= OBSERVATION_LIMITS.pollBudgetMs)
    if (exhausted) {
      stopObservation('budget')
      publish()
      return
    }
    if (!observation.visible) {
      observation.stop = 'hidden'
      publish()
      return
    }
    if (observation.timer !== null) cancelTimeout(observation.timer)
    observation.timer = scheduleTimeout(() => {
      if (observation.token !== token) return
      observation.timer = null
      void observeRead(token)
    }, OBSERVATION_LIMITS.pollIntervalMs)
    publish()
  }

  /** The poll timer fired: one read, then re-arm or stop. */
  async function observeRead(token: number): Promise<void> {
    if (!observation.visible || observation.token !== token || state.disposed || state.revoked) return
    await readOnce(token)
  }

  // -- Public observation commands ------------------------------------------

  function observeKnownBatch(revision: number): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    const refused = readAdmission('observe')
    if (refused) return Promise.resolve(refused)

    // A new run starts a fresh budget but the same dispatched answer is never
    // replayed: there is no automatic resend anywhere in this path.
    endObservation()
    observation.sequence += 1
    observation.token = observation.sequence
    observation.pollArmed = false
    observation.reads = 0
    observation.startedAt = null
    observation.retries = 0
    observation.stop = null
    observation.signal = null
    const token = observation.token
    const command = readOnce(token)
    state.inFlight = command
    return command.finally(() => {
      if (state.inFlight === command) state.inFlight = null
    })
  }

  function refreshStatus(revision: number): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    const refused = readAdmission('refresh')
    if (refused) return Promise.resolve(refused)
    const command = readOnce(null)
    state.inFlight = command
    return command.finally(() => {
      if (state.inFlight === command) state.inFlight = null
    })
  }

  /**
   * One foreground event, coalesced.
   *
   * Reopen and focus both land here. While a read is dispatching, a poll is
   * scheduled, or the coalesced foreground read is outstanding, the event
   * joins that work and nothing new is sent. A terminal or hidden batch sends
   * nothing at all.
   */
  function foregroundRead(): void {
    if (observation.foreground !== null || isReadInFlight()) return
    if (readAdmission('refresh') !== null) return
    if (observation.timer !== null) return
    const command = readOnce(observation.pollArmed ? observation.token : null)
    observation.foreground = command
    state.inFlight = command
    void command.finally(() => {
      if (observation.foreground === command) observation.foreground = null
      if (state.inFlight === command) state.inFlight = null
    })
  }

  function setVisible(visible: boolean): void {
    if (observation.visible === visible) return
    observation.visible = visible
    if (state.disposed) return
    if (visible) {
      publish()
      foregroundRead()
      return
    }
    if (observation.timer !== null) {
      cancelTimeout(observation.timer)
      observation.timer = null
    }
    if (observation.token > 0) observation.stop = 'hidden'
    publish()
  }

  function focus(): void {
    if (state.disposed) return
    foregroundRead()
  }

  function abortObservation(): void {
    if (state.disposed) return
    stopObservation(observation.visible ? 'budget' : 'hidden')
    publish()
  }

  function beginUncertainWrite(revision: number): boolean {
    if (admit(revision) !== null) return false
    if (state.batchId === null) return false
    observation.uncertain = { readsAt: [] }
    publish()
    return true
  }

  function afterUncertainWrite(): boolean {
    if (state.disposed || state.revoked) return false
    if (uncertainRemaining() === 0) return false
    if (observation.uncertain === null) observation.uncertain = { readsAt: [] }
    observation.uncertain.readsAt = [...observation.uncertain.readsAt, clock()]
    publish()
    return true
  }

  /**
   * Spend one reconciliation read, if a write's outcome is unknown.
   *
   * This is the accounting the read itself performs, so `afterUncertainWrite`
   * and the read path share one rule: a read is never counted twice.
   */
  function spendUncertainRead(): void {
    if (observation.uncertain === null || uncertainRemaining() === 0) return
    observation.uncertain.readsAt = [...observation.uncertain.readsAt, clock()]
  }

  function uncertainReadsRemaining(): number {
    return uncertainRemaining()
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
    observeKnownBatch,
    setVisible,
    focus,
    abortObservation,
    beginUncertainWrite,
    afterUncertainWrite,
    uncertainReadsRemaining,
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
