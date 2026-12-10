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
  BatchClearResult,
  BatchInput,
  BatchStatus,
  DashboardPackageDataState,
} from '../../../shared/types/ingestionBatch.types'
import {
  ErrorCode,
  IngestionBatchStatus,
  IngestionMemberStatus,
  PackageDataStatus,
} from '../../../shared/types/enums'
import { classifyIngestionBatchError, ingestionBatchApi } from '../api/ingestionBatchApi'
import {
  draftMembersFromFiles,
  isBatchTerminal,
  isDraftReadyToStart,
  isStopEnabled,
  resolveBatchInventory,
  resolveOverlapReport,
  resolveBatchView,
  type BatchDraftMember,
  type BatchDraftRefusalReason,
  type BatchOverlapView,
  type BatchViewResult,
  type ManagedBatchUploadPolicy,
} from './managedBatchState'
import { isTransferred } from './managedBatchState'
import {
  ADMISSION_TRAVEL_ALLOWANCE_MS,
  admissionBudgetMs,
  anchoredAdmissionDeadline,
} from './managedBatchAdmissionPolicy'
import {
  BatchWriteIntentStorageError,
  recordBatchWriteIntent,
  recordBatchWriteStage,
  type BatchWriteIntentStorage,
  type BatchWriteStage,
} from './managedBatchPersistence'
import * as intentStore from './managedBatchPersistence'
import {
  advertisedWindowMs,
  boundedReadBudgetSpent,
  healthyCadenceMs,
  pauseStop,
  transientDelay,
  withinWindowDelay,
} from './managedBatchObservationPolicy'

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
  /**
   * The injected monotonic clock, in milliseconds. Defaults to
   * `performance.now()`; it is the only basis an observed server deadline is
   * anchored on, so it must never move when the wall clock does.
   */
  monotonic?: () => number
  /** The injected foreground timer. Defaults to the host `setTimeout`. */
  setTimeout?: (callback: () => void, delayMs: number) => number
  /** The injected foreground timer cancel. Defaults to the host `clearTimeout`. */
  clearTimeout?: (handle: number) => void
  /**
   * How long Stop may wait for the fresh status read it needs before reading
   * again, and how long it waits for the transfer it aborted to settle (018).
   * Defaults follow the shared batch timing contract's 10-second status read.
   */
  timeouts?: ManagedBatchCommandTimeouts
  /**
   * The host's clear-data notifications (019): called exactly once per clear
   * command, after its accepted or failed outcome. The host owns the dashboard
   * barrier; the lane only reports the result and never touches the cache.
   */
  onCleared?: (event: ManagedBatchClearEvent) => void
  /** The host's clear-data failure notification (019). See {@link onCleared}. */
  onClearFailed?: (event: ManagedBatchClearEvent) => void
}

/** The finite bounds Stop (018) waits inside; nothing here polls. */
export interface ManagedBatchCommandTimeouts {
  /** A fresh status read for a Stop decision must answer this fast. */
  stopReadMs: number
  /** How long the aborted transfer gets to settle before its outcome is unknown. */
  transferSettleMs: number
}

// ---------------------------------------------------------------------------
// Effective upload policy
// ---------------------------------------------------------------------------

/**
 * What the lane knows about the effective upload policy right now.
 *
 * `unset` means no read has been announced yet, `loading` means one is in
 * flight, `ready` carries the validated policy and `unavailable` carries why
 * the last read failed. Only `ready` can admit a draft or start a batch: there
 * is no default policy and no "unlimited" mode anywhere in this union.
 */
export type ManagedBatchCapabilityView =
  | { readonly status: 'unset'; readonly policy: null; readonly failure: null }
  | { readonly status: 'loading'; readonly policy: null; readonly failure: null }
  | { readonly status: 'ready'; readonly policy: ManagedBatchUploadPolicy; readonly failure: null }
  | { readonly status: 'unavailable'; readonly policy: null; readonly failure: ManagedBatchFailure }

/** What a capability read announced to the lane. */
export type ManagedBatchCapabilityAnnouncement =
  | { readonly status: 'loading' }
  | { readonly status: 'ready'; readonly policy: ManagedBatchUploadPolicy }
  | { readonly status: 'unavailable'; readonly failure: ManagedBatchFailure }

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
  /** The legacy observation budget measured from the first poll. */
  pollBudgetMs: 900_000,
  /**
   * How long a run keeps the fast cadence. The rest of an advertised window
   * runs at the steady cadence, which is what makes a long window affordable
   * inside {@link maxPollReads}.
   */
  fastCadenceMs: 60_000,
  /** Delay between two polls once a run is past its fast opening minute. */
  steadyPollIntervalMs: 15_000,
  /**
   * The largest advertised window a client will honour, whatever the producer
   * sends. The advert is a recommendation; this ceiling is the client's own.
   */
  maxAdvertisedWindowMs: 3_600_000,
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
 * The member ceiling and the admission duration are NOT here: both are the
 * producer's policy, announced by the capability read and validated against it
 * on every draft. The one local admission constant left is the travel allowance
 * the derived window subtracts from the advertised duration (owned by
 * {@link ./managedBatchAdmissionPolicy} and re-exported below), so the last
 * request of an admission still lands inside the server's own deadline.
 */
export const ADMISSION_LIMITS = Object.freeze({
  /** The longest one member PUT may run before the local deadline clips it. */
  memberUploadMs: 30_000,
  /** Reused from 016: the finite reads a lost write may be reconciled with. */
  uncertainReads: OBSERVATION_LIMITS.uncertainReads,
  /** Reused from 016: how long those reconciliation reads stay available. */
  uncertainWindowMs: OBSERVATION_LIMITS.uncertainWindowMs,
})

/**
 * The pure admission-window policy, re-exported here.
 *
 * The behaviour lives in {@link ./managedBatchAdmissionPolicy}; the lane, the
 * index barrel and the existing tests already import the lane's frozen bounds
 * from this module, so the public surface stays where it was.
 */
export { ADMISSION_TRAVEL_ALLOWANCE_MS, admissionBudgetMs, anchoredAdmissionDeadline }

// ---------------------------------------------------------------------------
// Command bounds (plan 26 "shared batch timing contract")
// ---------------------------------------------------------------------------

/**
 * The finite bounds Stop (018) waits inside.
 *
 * Both values are the accepted shared timing contract's 10-second status read:
 * a Stop decision is one fresh status read, and the transfer it aborted is
 * given that same single read window to settle. Nothing here repeats a request;
 * a bound that passes leaves the desired state in place as an unknown outcome.
 */
export const COMMAND_TIMEOUTS: ManagedBatchCommandTimeouts = Object.freeze({
  stopReadMs: 10_000,
  transferSettleMs: 10_000,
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
   * No effective upload policy is available, so no draft can be validated and
   * no admission can be sent. There is deliberately no fallback: the caller
   * must retry the capability read.
   */
  | 'capability_unavailable'
  /**
   * A dispatched write's outcome is unknown (017). The sentinel is retained and
   * the write is reconciled, never replayed; no new write may start until it is.
   */
  | 'uncertain'
  /**
   * Load (018) was asked for a tuple that is not the warning the lane currently
   * holds, or the lane holds no warning a Load could confirm.
   */
  | 'stale_warning'
  /**
   * Load (018) was asked for a batch the producer did not stop for a reason this
   * client's own inventory does not already explain: no confirmation is owed.
   */
  | 'no_confirmation_owed'
  /**
   * Clear (019) was asked for a confirmation that is not this lane's to honour
   * right now: another actor, dashboard or session revision, an empty token, a
   * token already spent, or a second clear while the first DELETE is in flight.
   * Nothing is persisted and nothing is sent.
   */
  | 'stale_confirmation'

/** Any refusal plus every classified failure kind. */
export type ManagedBatchCommandReason = ManagedBatchRefusalReason | ManagedBatchFailureKind

/** A draft mutation that changed the draft; `draft` is the new frozen list. */
export interface ManagedBatchDraftSuccess {
  ok: true
  draft: readonly BatchDraftMember[]
}

/**
 * What Stop (018) did to the running transfer.
 *
 * The arrays are draft ordinals taken from the lane's own ledger, so a caller
 * renders the exact transfer state instead of a derived percentage.
 */
export interface ManagedBatchStopOutcome {
  readonly kind: 'stopped'
  /** Members the producer acknowledged before Stop was asked for. */
  readonly transferred: readonly number[]
  /** The member whose PUT was in flight; its outcome is now unknown. */
  readonly abortedMembers: readonly number[]
  /** Members that were never dispatched. */
  readonly notSent: readonly number[]
}

/**
 * A Stop that stopped the transfer locally but could not settle it.
 *
 * `outcome` is `null` when the transfer could not be given a definite answer
 * before the finite settle bound, so the lane keeps the unknown state until
 * authoritative evidence arrives.
 */
export interface ManagedBatchStoppedCommand {
  ok: true
  stop: ManagedBatchStopOutcome
  /** The authoritative status read for the Stop, when one answered. */
  status: BatchStatus | null
}

/** A Load that the producer accepted. */
export interface ManagedBatchLoadedCommand {
  ok: true
  batchId: string
  status: BatchStatus
  /** The exact tuple that was sent, as the producer returned it. */
  tuple: { generation: number; warningRevision: number }
}

/** The accepted data reset (019): the EMPTY state the producer returned. */
export interface ManagedBatchClearedCommand {
  ok: true
  clear: {
    dashboardId: string
    dataState: DashboardPackageDataState
  }
}

/** The typed outcome of one controller command. */
export type ManagedBatchCommandResult =
  | { ok: true; batchId: string; status: BatchStatus }
  | ManagedBatchLoadedCommand
  | ManagedBatchStoppedCommand
  | ManagedBatchClearedCommand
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
  /**
   * The server's overlap evidence against the inventory this lane sent (018).
   * `null` when the batch reported no dates at all. It is display evidence and
   * the Load fence; it never authorizes a write on its own.
   */
  readonly overlap: BatchOverlapView | null
  /**
   * Whether ONE read-only status read may dispatch right now for this lane.
   *
   * This is the reconciliation affordance of an unconfirmed write, derived by
   * the controller from the same lane state {@link readAdmission} reads (never
   * a bypass of it): the lane is neither disposed nor revoked, its authority is
   * current, it owns a known batch id, its surface is visible, the batch is not
   * present terminal history, no write holds the busy slot, and the finite
   * unknown-write budget has a read left. A surface shows its recovery action
   * from this field alone, so a read-only path needs no duplicated admission
   * logic; the command still re-admits and may refuse.
   */
  readonly readReconciliationAvailable: boolean
  /**
   * The effective upload policy this lane validates against, and the state of
   * the read that supplies it. Only a `ready` capability can admit a draft or
   * start a batch; a surface renders its read-recovery state from this field.
   */
  readonly capability: ManagedBatchCapabilityView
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

/** The warning-confirmation surface (018). */
export interface ManagedBatchConfirmationCommands {
  /**
   * Confirm the warning the user was shown by sending the exact
   * `(generation, warning_revision)` tuple the producer returned.
   *
   * Load is dispatched at most once per decision: a tuple that is not the
   * current observed one is a `stale_warning` refusal that persists nothing,
   * a batch whose overlap this client's own inventory explains is
   * `no_confirmation_owed`, and a Load that was already sent without a proven
   * outcome is `uncertain` — never resent.
   */
  loadObservedWarning(sessionRevision: number, options?: ManagedBatchLoadOptions): Promise<ManagedBatchCommandResult>
  /**
   * Stop the transfer and ask the producer to cancel the batch, exactly once.
   *
   * During a local transfer Stop sends nothing further, keeps the members the
   * producer already acknowledged and aborts the PUT in flight. Afterwards it
   * reads one fresh status and dispatches at most one server-admissible Cancel.
   * A lost Cancel is `uncertain` and is never resent. Hiding the surface and
   * disposing the lane are not Stop commands and never cancel.
   */
  cancel(sessionRevision: number): Promise<ManagedBatchCommandResult>
  /**
   * Hide the current Level 3 overlap warning locally, sending no request.
   *
   * It hides the warning for this session by keying the report digest and leaves
   * the batch `AWAITING_CONFIRMATION` and loadable; a reload re-reads the
   * server's still-pending confirmation. It never routes through `cancel`, which
   * stops a transfer and moves the batch to terminal `CANCELLED`.
   */
  dismissOverlapWarning(sessionRevision: number): void
}

/** Options for one Load confirmation (018). */
export interface ManagedBatchLoadOptions {
  /** The tuple the user was shown; defaults to the lane's current warning. */
  tuple?: { generation: number; warningRevision: number }
}

// ---------------------------------------------------------------------------
// Clear data (019)
// ---------------------------------------------------------------------------

/**
 * The explicit confirmation the caller obtained from its own dialog.
 *
 * The controller never asks a question: the host (024) shows the destructive
 * confirmation, and hands the scope it was obtained for plus a token unique to
 * that one user decision. Every field is checked against the lane's captured
 * scope, and the token is spent by the first accepted command.
 */
export interface ManagedBatchClearConfirmation {
  /** The dashboard the user confirmed the reset of. */
  dashboardId: string
  /** The actor the confirmation was shown to. */
  actorId: string
  /** The session authority revision the confirmation was shown under. */
  sessionRevision: number
  /** The one-decision token the host minted for this confirmation. Must be non-empty. */
  token: string
}

/** Everything one `clearData` call is scoped by. */
export interface ManagedBatchClearRequest {
  /** The session revision the command is dispatched under. */
  sessionRevision: number
  /** The confirmation the host obtained from its dialog. */
  confirmation: ManagedBatchClearConfirmation
}

/**
 * The host notification a clear command produces, exactly once.
 *
 * `cleared` carries the EMPTY state the producer returned; `refused` carries
 * the classified failure of a definite answer; `uncertain` means the DELETE was
 * dispatched and its outcome was never observed — the dashboard must be
 * reconciled read-only, never re-cleared.
 */
export type ManagedBatchClearEvent =
  | {
    readonly status: 'cleared'
    readonly dashboardId: string
    readonly dataState: DashboardPackageDataState
  }
  | {
    readonly status: 'refused' | 'uncertain'
    readonly dashboardId: string
    readonly failure: ManagedBatchFailure
  }

/** The data-reset surface (019). */
export interface ManagedBatchClearCommands {
  /**
   * Send exactly one `DELETE /data` for the dashboard the confirmation was
   * obtained for.
   *
   * The `clear` sentinel is persisted and verified BEFORE the dispatch; a
   * marker failure sends nothing. A confirmation for another scope, a spent or
   * empty token, or a second call while the DELETE is in flight is a
   * `stale_confirmation` refusal that sends nothing. An accepted answer must
   * name this dashboard and report EMPTY, and is reported to `onCleared` once.
   * A 4xx answer is a typed refusal reported to `onClearFailed`; a lost answer
   * is `uncertain` — the sentinel is retained, the finite reconciliation budget
   * is armed, and nothing is ever resent.
   */
  clearData(request: ManagedBatchClearRequest): Promise<ManagedBatchCommandResult>
}


/** The decision the lane recorded for one warning tuple (018). */
export type ManagedBatchLoadDecision = 'sent' | 'refused' | 'unexplained'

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

/** One calendar day a sent member indexed in the producer's prepared data. */
export interface IndexedBatchDate {
  readonly draftId: string
  readonly date: string
}

// ---------------------------------------------------------------------------
// Controller
// ---------------------------------------------------------------------------

/** The imperative command surface of one lane. */
export interface ManagedBatchController
  extends
    ManagedBatchObservationCommands,
    ManagedBatchReconciliationCommands,
    ManagedBatchConfirmationCommands,
    ManagedBatchClearCommands {
  /** The controller-owned status cache key of `batchId` (default: the known batch). */
  statusKey(batchId?: string | null): ManagedBatchStatusKey | null

  /**
   * Announce the effective upload policy this lane must validate against.
   *
   * The host performs the capability read (it owns the transport and its
   * cache) and announces the outcome here: `ready` with the validated policy,
   * `unavailable` with the classified failure, or `loading` while it retries.
   * The policy is never defaulted: a lane whose last announcement is not
   * `ready` refuses every draft change and every Start with
   * `capability_unavailable`, and keeps the draft it already holds.
   */
  applyCapability(announcement: ManagedBatchCapabilityAnnouncement): void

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
  /** The effective upload policy the last capability announcement carried. */
  capability: ManagedBatchCapabilityView
  /** The overlap evidence resolved from the published status (018). */
  overlap: BatchOverlapView | null
  /**
   * The overlap-report digests the user dismissed locally this session. The
   * dismissal hides a Level 3 warning but sends no request and is never
   * persisted, so a reload re-reads the server's still-pending confirmation.
   */
  dismissedDigests: ReadonlySet<string>
  /**
   * The `YYYY-MM-DD` days this lane's own accepted members indexed while it was
   * preparing them. It is the only date evidence this client owns (018); it is
   * never derived from a server report and never persisted.
   */
  indexedDates: readonly IndexedBatchDate[]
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
  /**
   * The elapsed window this run froze from the first healthy read: an accepted
   * advertised value, or the legacy budget. `null` before the first poll opens.
   * Never rebuilt from a later read.
   */
  windowMs: number | null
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
 * dispatch; the advertised-duration window is measured from there. An ambiguity
 * is recorded the moment a dispatched write's outcome is unknown, so a later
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
  /**
   * The local window this attempt may use, captured from the policy in force
   * when the admission opened. A later announcement never extends or shortens a
   * running admission: an accepted batch keeps the policy it was admitted under.
   */
  budgetMs: number | null
  /**
   * The producer's own deadline, anchored ONCE on the monotonic clock from the
   * first accepted `(server_time, admission_deadline)` pair. A later read never
   * rebases it, so a stale or delayed answer cannot extend the window.
   */
  anchored: { at: number } | null
  /** The stage whose outcome is unknown, or `null` when nothing is ambiguous. */
  ambiguous: BatchWriteStage | null
  /** Whether the known batch id could not be persisted after an accepted create. */
  intentsFrozen: boolean
  /**
   * The warning tuple this lane already decided on and how, by
   * `"<generation>:<warningRevision>"`. A decision is per tuple, so a repeated
   * warning (a NEW generation) is a fresh decision and owes a fresh Load.
   */
  loadDecisions: ReadonlyMap<string, ManagedBatchLoadDecision>
  /**
   * Every clear confirmation token this lane already honoured (019). A token is
   * spent by the first accepted command, so a repeated or double confirmation
   * can never send a second `DELETE /data`.
   */
  spentClearTokens: ReadonlySet<string>
}

/** The key of one warning decision. */
function loadDecisionKey(tuple: { generation: number; warningRevision: number }): string {
  return `${tuple.generation}:${tuple.warningRevision}`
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

/**
 * The member states only the worker produces.
 *
 * `uploaded` is the client's own PUT path and `declared` is the create, so
 * neither explains what happened to a finalize whose answer was lost.
 */
const WORKER_MEMBER_STATES: readonly string[] = Object.freeze([
  IngestionMemberStatus.PREPARING,
  IngestionMemberStatus.PREPARED,
  IngestionMemberStatus.COMPLETED,
])

/** The batch states that exist only after the worker claimed the batch. */
const WORKER_BATCH_STATES: readonly string[] = Object.freeze([
  IngestionBatchStatus.PREPARING,
  IngestionBatchStatus.AWAITING_CONFIRMATION,
  IngestionBatchStatus.PUBLISHING,
  IngestionBatchStatus.COMPLETED,
])

/**
 * Whether an accepted status proves the worker processed THIS batch.
 *
 * The wire DTO carries no timestamp or execution token, so the proof has to be
 * state the worker alone can produce. `queued`/`admitting` do not qualify: the
 * client's own finalize produces them, so they say nothing about the worker.
 * `cancelled`/`expired` do not qualify either: a bare terminal outcome is not
 * evidence about one particular lost write.
 *
 * Terminal `failed` needs its own rule, because the batch status alone is NOT
 * proof. Three different writers reach `failed`:
 * - the worker's own fail path requires its execution token and always writes a
 *   BatchFailure (an AppException code, else `PROCESSING_FAILED`, which also
 *   covers an abort);
 * - `revoke_and_redeliver` retires a batch at the attempt limit with NO error
 *   (a reaper outcome);
 * - the reconciliation service writes `INVALID_TRANSITION` for a delivery
 *   identity mismatch.
 * The worker can also write `INVALID_TRANSITION` itself through
 * `require_transition`, so `failed` + `INVALID_TRANSITION` is held
 * conservatively rather than settled. That makes
 * `failed && error !== null && error.code !== INVALID_TRANSITION` a sound
 * inclusive discriminator, with a safe false-negative class: a worker abort or
 * transition failure stays unresolved (the warning remains) instead of being
 * settled on weaker evidence. Preparation evidence settles regardless.
 */
function provesWorkerProcessing(batch: BatchStatus): boolean {
  if (WORKER_BATCH_STATES.includes(batch.status)) return true
  if (batch.prepared_members > 0) return true
  if (batch.result !== null) return true
  if (batch.members.some((member) => WORKER_MEMBER_STATES.includes(member.status))) return true
  return batch.status === IngestionBatchStatus.FAILED && isWorkerFailure(batch.error)
}

/**
 * Whether a terminal failure carries a processing error code.
 *
 * An absent error is the reaper's shape; `INVALID_TRANSITION` is written both by
 * the reconciliation service and by the worker's own `require_transition`, so
 * neither is discriminating.
 */
function isWorkerFailure(failure: BatchStatus['error']): boolean {
  if (failure === null) return false
  return failure.code !== ErrorCode.INVALID_TRANSITION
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
  const clock = ports.clock
  const monotonic = ports.monotonic ??
    (() => (typeof performance === 'undefined' ? Date.now() : performance.now()))
  const commandTimeouts = ports.timeouts ?? COMMAND_TIMEOUTS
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
    capability: Object.freeze({ status: 'unset' as const, policy: null, failure: null }),
    overlap: null,
    dismissedDigests: new Set<string>(),
    indexedDates: Object.freeze([]),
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
    windowMs: null,
    stop: null,
    foreground: null,
    uncertain: null,
  }

  const admission: AdmissionState = {
    startedAt: null,
    budgetMs: null,
    anchored: null,
    ambiguous: null,
    intentsFrozen: false,
    loadDecisions: new Map<string, ManagedBatchLoadDecision>(),
    spentClearTokens: new Set<string>(),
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

  /**
   * Whether one read-only reconciliation read is admissible right now.
   *
   * Mirrors {@link readAdmission} for the `refresh` caller as a pure predicate
   * instead of calling it: a write holding the busy slot blocks the read, a read
   * already in flight does not. Only a PRESENT terminal view is refused — a
   * known batch that was never observed is still readable.
   */
  function isReadReconciliationAvailable(): boolean {
    if (state.disposed) return false
    if (state.revoked) return false
    if (!isAuthorityCurrent()) return false
    if (state.inFlight && !isReadInFlight()) return false
    if (state.batchId === null) return false
    if (!observation.visible) return false
    const current = state.view
    if (current?.ok === true && current.terminal) return false
    return uncertainRemaining() > 0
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
      readReconciliationAvailable: isReadReconciliationAvailable(),
      capability: state.capability,
      overlap: state.overlap,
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

  /**
   * The attempt-lifetime boundary: retire a settled attempt for a new one.
   *
   * A lane outlives its attempts — the mounted dashboard reuses the same
   * controller across dialog open/close — so the finished batch id, its
   * projected view, its overlap/date evidence and every per-attempt budget must
   * be released before a genuinely new admission begins. Without this, the new
   * create's id is refused as "another batch" and the old outcome keeps
   * rendering over the new draft.
   *
   * Only a definitively terminal, settled attempt under current authority can be
   * retired, with nothing in flight and no dispatched write unresolved. When any
   * term fails this returns `false` without touching state, so the existing
   * refusal path stays exactly as it is — no new refusal kind or message.
   *
   * `admission.intentsFrozen` is permanent (set once, never cleared), so a lane
   * whose intent persistence broke can never retire an attempt. That is a
   * truthful refusal, not a silent no-op: the same lane cannot persist the new
   * attempt's intent either, and `start` refuses for the same reason.
   *
   * Monotonic fences are never reset: `epoch`, `operationId` and
   * `observation.sequence` keep advancing, and `observation.visible`, the clear
   * tokens and the admission window belong to the lane, not to the attempt.
   *
   * Publishes nothing by itself; the caller publishes its own change.
   *
   * @returns whether an attempt was retired.
   */
  function retireSettledAttempt(): boolean {
    const view = state.view
    if (state.disposed || state.revoked) return false
    if (!isAuthorityCurrent()) return false
    if (state.inFlight !== null) return false
    if (observation.readOperationId !== null) return false
    if (admission.ambiguous !== null) return false
    if (admission.intentsFrozen) return false
    if (view === null || view.ok !== true) return false
    if (!isBatchTerminal(view.status)) return false
    if (state.phase !== 'idle' && state.phase !== 'draft') return false

    // Zero the live token and drop the retired attempt's timer/read FIRST, so no
    // response or callback that settles afterwards can match a live run.
    endObservation()
    state.batchId = null
    state.view = null
    state.fault = null
    state.overlap = null
    state.indexedDates = Object.freeze([])
    state.progress = Object.freeze({})
    state.transfer = Object.freeze([])
    // The decision key is "<generation>:<warningRevision>", and a new batch
    // restarts at generation 1: a retained decision would let the new attempt
    // skip the mandatory Load confirmation.
    admission.loadDecisions = new Map<string, ManagedBatchLoadDecision>()
    observation.pollArmed = false
    observation.reads = 0
    observation.startedAt = null
    observation.windowMs = null
    observation.retries = 0
    observation.stop = null
    observation.signal = null
    // The retired attempt's window and its anchored producer deadline belong to
    // that attempt: the next admission derives both from its own policy and its
    // own first accepted answer.
    admission.startedAt = null
    admission.budgetMs = null
    admission.anchored = null
    // `uncertain` is cleared only because the attempt is retired: after
    // `batchId → null` every read refuses `zero_owner` and no ambiguity can feed
    // the next overlap computation. It is never cleared as a way to unlock.
    observation.uncertain = null
    return true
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

  // -- Effective upload policy ---------------------------------------------

  /**
   * Announce the state of the capability read to the lane.
   *
   * The host owns the transport and its cache; this records the outcome and
   * publishes it. A `ready` policy replaces the previous one immediately, which
   * is what makes a LOWERED policy visible over an open draft: the draft stays
   * exactly as it is, and Start is withheld until it fits. A running admission
   * is unaffected — its window was captured when it opened.
   *
   * Nothing here invents a policy: a disposed or revoked lane ignores the
   * announcement, and `unavailable` keeps the policy `null`.
   */
  function applyCapability(announcement: ManagedBatchCapabilityAnnouncement): void {
    if (state.disposed || state.revoked) return
    if (announcement.status === 'ready') {
      state.capability = Object.freeze({
        status: 'ready' as const,
        policy: announcement.policy,
        failure: null,
      })
    } else if (announcement.status === 'loading') {
      state.capability = Object.freeze({ status: 'loading' as const, policy: null, failure: null })
    } else {
      state.capability = Object.freeze({
        status: 'unavailable' as const,
        policy: null,
        failure: announcement.failure,
      })
    }
    publish()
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

  /**
   * The lane's own per-member byte ledger, aggregated for the transfer channel.
   *
   * This is the only transfer evidence this client owns: each member's last
   * reported byte percentage, spread over the whole declared inventory so a
   * member that has not started still contributes zero. It is never derived from
   * the producer's `progress`; when the ledger is empty (after a reload) the
   * caller passes nothing and the view keeps the server channel alone.
   */
  function transferEvidence(): { percent: number } | undefined {
    if (state.transfer.length === 0) return undefined
    const total = state.transfer.reduce((sum, entry) => sum + (entry.percent ?? 0), 0)
    return { percent: total / state.transfer.length }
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
    // The server's typed overlap report is the authority; this lane only adds
    // the digests the user dismissed locally, which can hide a warning but never
    // make the server owe less.
    const overlap = resolveOverlapReport({
      batch,
      dismissedDigests: state.dismissedDigests,
      uncertain: loadAmbiguity(),
    })
    state.overlap = overlap
    // The view's Load affordance is fenced by the same evidence: only a report
    // the server says requires confirmation enables a Load.
    const view = resolveBatchView({
      dashboardId: identity.dashboardId,
      batch,
      now: clock,
      overlap,
      transfer: transferEvidence(),
    })
    // The producer's deadline is read from this same accepted answer, once.
    anchorAdmissionDeadline(batch)
    state.batchId = batch.id
    state.fault = null
    state.view = view
    state.phase = restPhase(batch)
    publish()
    return null
  }

  /**
   * Freeze the producer's admission deadline on the monotonic clock, once.
   *
   * The pair `(server_time, admission_deadline)` shares the producer's own clock
   * basis, so subtracting the two yields the remaining window without any host
   * skew. It is recorded only the first time an accepted status carries a usable
   * pair; every later answer is ignored, so a delayed or stale read can never
   * rebase, extend or reopen the window. A batch admitted before the pair
   * existed keeps the advertised-duration budget alone.
   */
  function anchorAdmissionDeadline(batch: BatchStatus): void {
    if (admission.anchored !== null) return
    if (admission.startedAt === null) return
    const anchored = anchoredAdmissionDeadline({
      serverTime: batch.server_time,
      admissionDeadline: batch.admission_deadline,
      observedAt: monotonic(),
    })
    if (anchored !== null) admission.anchored = { at: anchored }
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

  /**
   * Settle an uncertain FINALIZE once an accepted status proves the worker ran.
   *
   * An accepted read is authoritative about the batch, but it is not by itself
   * an acknowledgment of the finalize: this lands only when the ambiguous stage
   * is exactly `finalize`, a batch id is known, and the status carries worker
   * evidence (see {@link provesWorkerProcessing}). An unknown create, an
   * unresolved PUT and a batch still awaiting finalize never settle here.
   *
   * The persisted clear happens FIRST and is the one write; the in-memory
   * uncertainty is released only after it succeeded. A storage failure leaves
   * BOTH holds in place, which is the conservative state the sentinel exists
   * for. Nothing is dispatched, so the no-replay guarantee is untouched.
   */
  function settleProvenFinalize(batch: BatchStatus): void {
    if (admission.ambiguous !== 'finalize') return
    if (state.batchId === null) return
    if (!provesWorkerProcessing(batch)) return
    try {
      intentStore.clearBatchWriteIntent(ports.storage, writeIdentity())
    } catch {
      // Both holds are preserved: an uncertain write is never forgotten.
      return
    }
    admission.ambiguous = null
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
    // A new draft is never the previous attempt's success: a settled attempt is
    // retired before its members replace the draft, so its batch id, view and
    // read budget cannot outlive the draft that produced them.
    if (members.length > 0) retireSettledAttempt()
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
    // The effective policy is the only inventory authority. Without one the
    // files are admitted by name and published input kind, and Start stays
    // unavailable until a capability arrives; nothing falls back to a default.
    const admitted = draftMembersFromFiles(identity.dashboardId, files, { now: clock }, state.capability.policy)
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

  /**
   * Whether the local admission window is spent.
   *
   * Two independent arms, whichever comes first: the window captured from the
   * advertised duration when the admission opened, and the producer's own
   * deadline anchored on the monotonic clock. Neither arm is rebased by a later
   * answer, and the anchored arm is ignored unless a local window is open, so a
   * deadline observed outside an admission can never refuse a new Start.
   */
  function isBudgetSpent(): boolean {
    const opened = admission.startedAt
    if (opened === null) return false
    const localSpent = clock() - opened.at >= (admission.budgetMs ?? 0)
    const anchored = admission.anchored
    return localSpent || (anchored !== null && monotonic() >= anchored.at)
  }

  /** The leading-freeze every command honours while a write is ambiguous. */
  function ambiguityRefusal(): ManagedBatchCommandResult | null {
    return hasAmbiguousWrite() ? refusal('uncertain') : null
  }

  function start(revision: number): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    if (state.inFlight) return Promise.resolve(refusal('busy'))
    // No policy means no admission: the effective limits are the producer's,
    // and this lane has not received them.
    const policy = state.capability.policy
    if (policy === null) return Promise.resolve(refusal('capability_unavailable'))
    if (!isDraftReadyToStart(state.draft, policy)) return Promise.resolve(refusal('stale_draft'))
    // A dispatched write whose outcome is unknown is reconciled, never replayed.
    const ambiguous = ambiguityRefusal()
    if (ambiguous) return Promise.resolve(ambiguous)
    // The budget is checked BEFORE the first dispatch: nothing is sent, and
    // nothing is persisted, when the admission window is already spent.
    if (isBudgetSpent()) return Promise.resolve(refusal('budget'))

    // An explicit new admission retires a settled prior attempt even when the
    // draft is unchanged, so a caller outside React starts a genuinely new
    // attempt instead of being refused against the finished one.
    retireSettledAttempt()

    const { operationId } = beginOperation('starting')
    // The window opens at the create dispatch, with one clock read. Its local
    // length is captured from the advertised duration NOW, so a later policy
    // announcement can neither shorten nor extend a running admission.
    admission.startedAt = { at: clock() }
    admission.budgetMs = admissionBudgetMs(policy.admissionTimeoutMs)
    // The producer's own deadline is anchored once, from the first accepted
    // response of THIS attempt.
    admission.anchored = null
    state.transfer = seedLedger(state.draft)
    // Date evidence belongs to THIS attempt: what an earlier draft indexed can
    // never explain a report about the inventory now being sent.
    state.indexedDates = Object.freeze([])
    state.overlap = null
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
   * The members this lane sent to the producer, in draft order.
   *
   * The ledger is the only truthful record of what left the client: an entry is
   * counted once its PUT was dispatched (`uploading`, `transferred` or
   * `uncertain`). A `not_sent` member was never sent, and a `failed` one was
   * refused, so neither explains a server report.
   */
  function sentMembers(): readonly ManagedBatchMemberTransfer[] {
    return state.transfer.filter((entry) =>
      entry.state === 'uploading' || entry.state === 'transferred' || entry.state === 'uncertain')
  }

  /** Whether this lane's Load attempt is the unresolved write. */
  function loadAmbiguity(): boolean {
    return observation.uncertain !== null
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

  /**
   * A Load (018) was dispatched without a proven outcome.
   *
   * It arms the same finite reconciliation window 016 owns, so a later read can
   * account for the attempt; it never authorizes a second Load.
   */
  function markLoadUncertain(operationId: number): void {
    // A lost Load is an unknown write like any other: the snapshot must say so,
    // every later command refuses `uncertain`, and nothing is ever replayed.
    admission.ambiguous ??= 'load'
    if (observation.uncertain === null) observation.uncertain = { readsAt: [] }
    // The overlap view is the surface that renders the warning: it must say the
    // confirmation is now unresolved, never offer a second Load.
    if (state.overlap !== null) {
      state.overlap = Object.freeze({ ...state.overlap, uncertain: state.overlap.loadOwed })
    }
    if (state.operationId === operationId) publish()
  }

  /**
   * A Cancel (018) was dispatched without a proven outcome.
   *
   * A server Cancel is not tied to a status read, so the persisted `cancel`
   * sentinel is the one evidence a reconciler gets; the finite budget is opened
   * as well so a later read may spend it on the outcome.
   */
  function markCancelUncertain(operationId: number): void {
    admission.ambiguous ??= 'cancel'
    if (observation.uncertain === null) observation.uncertain = { readsAt: [] }
    if (state.operationId === operationId) publish()
  }

  /** The admission body, kept separate so `start` can own the busy flag. */
  async function runAdmission(operationId: number): Promise<ManagedBatchCommandResult> {
    // This attempt's ledger and date evidence are read once, here: `state` is
    // replaced wholesale by every later patch, so a captured reference would
    // silently ignore all of them.
    const draft = state.draft
    const ledger = state.transfer
    // 1. The unknown-create sentinel is written and verified BEFORE dispatch.
    const intentFailure = recordIntent()
    if (intentFailure) return failOperation(operationId, intentFailure)
    if (!isOperationCurrent(operationId)) return refusal(state.disposed ? 'disposed' : 'stale_session')

    // 2. Exactly one create for the frozen draft. The operation's own signal is
    // captured so a later command that replaces `state.abort` cannot hijack it.
    const signal = state.abortSignal ?? undefined
    const inputs: BatchInput[] = draft.map(({ filename, extension }) => ({ filename, extension }))
    const created = await dispatch(operationId, () =>
      api.create(identity.dashboardId, inputs, { sessionRevision: identity.sessionRevision, signal }))
    if (!created.ok) return settleWriteFailure(operationId, 'create', created.failure)
    if (state.batchId !== null && state.batchId !== created.value.id) {
      return failOperation(operationId, contractFailure('The create response names another batch.', created.value))
    }
    const inventory = resolveBatchInventory(draft, created.value)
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
    state.transfer = Object.freeze(ledger.map((entry) => Object.freeze({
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
      recordIndexedDates(draft[slot.ordinal]?.id ?? null, uploaded.value)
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
    // The write owner is released: a queued (non-terminal) answer hands the
    // lane to the bounded observer, which sends GET only. A terminal answer is
    // refused by the same admission and arms nothing.
    handOffToObservation()
    return Object.freeze({
      ok: true as const,
      batchId: finalized.value.id,
      status: finalized.value,
    })
  }

  /**
   * Remember the days one acknowledged member index brought into the producer's
   * prepared data, under the draft identity that owns it.
   *
   * The running upload response is the producer's own statement about the shape
   * of what it indexed, so it is the only date evidence this client may later
   * compare with a server overlap report. A malformed day is dropped, never
   * guessed; a member with no draft identity records nothing.
   */
  function recordIndexedDates(draftId: string | null, batch: BatchStatus): void {
    if (draftId === null || batch.incoming_dates.length === 0) return
    const days = batch.incoming_dates.filter((day) => /^\d{4}-\d{2}-\d{2}$/.test(day))
    if (days.length === 0) return
    state.indexedDates = Object.freeze([
      ...state.indexedDates,
      ...days.map((date) => Object.freeze({ draftId, date })),
    ])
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
   * End the admission because the local window is spent.
   *
   * Nothing further is dispatched — not the next PUT, not the finalize — and the
   * caller sees the typed `budget` refusal, so the known id and every accepted
   * member are preserved for observation or a new explicit attempt. The window
   * is whichever came first: the duration the producer advertised or its own
   * anchored deadline.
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
   * A reviewed server refusal (an answer arrived with a 4xx status, or the
   * documented retryable queue-pressure 503) is a definite outcome: the
   * admission stops, that exact member is marked failed and the draft is
   * retained. Anything else — no answer, a timeout, a client abort after
   * dispatch, an unexpected 5xx — is an UNCERTAIN write: it is never replayed,
   * the sentinel is kept and the reconciliation budget is armed. The queue 503
   * is additive on purpose: the producer promises no durable transition, so
   * treating it as uncertain would strand a lane whose only recovery is to
   * retry after the advertised interval.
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
    if (isRetryableQueueRefusal(failure)) return true
    return failure.status !== null && failure.status >= 400 && failure.status < 500
  }

  /**
   * Whether the failure is the documented retryable queue-pressure refusal.
   *
   * It is definite for the write fence (nothing was committed) yet retryable:
   * the same identity may be replayed after the queue drains.
   */
  function isRetryableQueueRefusal(failure: ManagedBatchFailure): boolean {
    return failure.kind === 'queue_unavailable'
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
    // An AUTOMATIC read re-checks the budget at dispatch, before it is counted
    // and before the GET: a callback that runs late, a coalesced foreground read,
    // or a re-arm after a stall must not read past the frozen window. A user
    // admitted foreground read (`token === null`) is not subject to the run
    // budget — that action stays available after exhaustion.
    if (token !== null && observation.pollArmed && observationBudgetSpent()) {
      stopObservation('budget')
      publish()
      return refusal('budget')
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
      // A transient retry is polling too, so the same finite budget must hold
      // before it is armed: a rung that would fire past the run's frozen
      // deadline (or beyond its read cap) stops the run at the deadline instead
      // of reading again.
      if (observation.pollArmed && observationBudgetSpent()) {
        stopObservation('budget')
        publish()
        return rejection(read.failure.kind, { failure: read.failure })
      }
      // A transient gap may heal on its own, so the status is re-read on the
      // backoff ladder; the dispatched answer itself is never replayed. The rung
      // is bounded exactly like a healthy cadence, so a retry may not land past
      // the frozen window.
      observation.signal = 'transient'
      observation.retries += 1
      if (observation.pollArmed) observation.stop = null
      if (!scheduleBoundedRead(token, delay)) {
        return rejection(read.failure.kind, { failure: read.failure })
      }
      publish()
      return rejection(read.failure.kind, { failure: read.failure })
    }

    const published = publishResponse(operationId, read.value)
    if (published) return failOperation(operationId, published)
    // The accepted read may be the only acknowledgment a lost finalize gets;
    // it settles the intent before the guard below publishes a terminal view.
    settleProvenFinalize(read.value)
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
      if (!observation.pollArmed) armFirstPoll(token, read.value)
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

  /**
   * Arm the poll loop after the first settled healthy foreground read.
   *
   * This is where a run's elapsed budget opens, so it is also where the
   * producer's advertised window is frozen: a valid `observation_window_seconds`
   * replaces the legacy budget for the whole run, and every later hint is
   * ignored. Freezing here (not at run start) keeps a write that triggered the
   * handoff out of the decision — only a healthy read is evidence.
   */
  function armFirstPoll(token: number | null, read: BatchStatus): void {
    observation.pollArmed = true
    observation.startedAt = clock()
    observation.windowMs = advertisedWindowMs(read)
    observation.stop = null
    if (token === null) return
    armTimer(token)
  }

  /**
   * Whether this run's finite budget is spent.
   *
   * The elapsed arm uses the run's own frozen window and the read arm is the
   * shared hard cap; neither is ever rebased on a response. Before the first
   * poll has opened the budget (`windowMs === null`) the legacy window applies,
   * exactly as it did before a window could be advertised.
   */
  function observationBudgetSpent(): boolean {
    const startedAt = observation.startedAt
    return boundedReadBudgetSpent({
      reads: observation.reads,
      elapsedMs: startedAt === null ? 0 : clock() - startedAt,
      windowMs: observation.windowMs ?? OBSERVATION_LIMITS.pollBudgetMs,
    })
  }

  /** The frozen window still left, in milliseconds; `0` once it has passed. */
  function remainingWindowMs(): number {
    const startedAt = observation.startedAt
    const window = observation.windowMs ?? OBSERVATION_LIMITS.pollBudgetMs
    return Math.max(0, window - (startedAt === null ? 0 : clock() - startedAt))
  }

  /**
   * Schedule one automatic read, bounded by the frozen window.
   *
   * A cadence or backoff rung is a desire, never a permission to read after the
   * window: the delay is clamped to what is left, and a window with nothing left
   * stops the run on its budget instead of arming a timer that would land past
   * it. The dispatch itself re-checks the budget too, so a late callback is
   * still safe.
   *
   * Returns whether a timer was armed.
   */
  function scheduleBoundedRead(token: number, wantedDelayMs: number): boolean {
    if (observation.token !== token) return false
    const remaining = remainingWindowMs()
    if (remaining <= 0 || observation.reads >= OBSERVATION_LIMITS.maxPollReads) {
      stopObservation('budget')
      publish()
      return false
    }
    if (observation.timer !== null) cancelTimeout(observation.timer)
    observation.timer = scheduleTimeout(() => {
      if (observation.token !== token) return
      observation.timer = null
      void observeRead(token)
    }, withinWindowDelay(wantedDelayMs, remaining))
    return true
  }

  /**
   * Arm one poll only while the finite budget holds, and only while visible.
   *
   * The budget is checked on every arm: the shared 300-read cap and the run's
   * frozen elapsed window (the legacy 15-minute one when the producer advertised
   * nothing usable). The cadence is 2 s for the run's first minute and 15 s
   * afterwards, clipped to whatever is left of the window. Exhausting the
   * budget pauses, never fails.
   */
  function armTimer(token: number): void {
    if (observation.token !== token) return
    if (observationBudgetSpent()) {
      stopObservation('budget')
      publish()
      return
    }
    if (!observation.visible) {
      observation.stop = 'hidden'
      publish()
      return
    }
    const startedAt = observation.startedAt
    const cadence = healthyCadenceMs(startedAt === null ? 0 : clock() - startedAt)
    scheduleBoundedRead(token, cadence)
    publish()
  }

  /** The poll timer fired: one read, then re-arm or stop. */
  async function observeRead(token: number): Promise<void> {
    if (!observation.visible || observation.token !== token || state.disposed || state.revoked) return
    // Re-checked at dispatch, not only when the timer was armed: a callback that
    // executes after a stall must not read past the frozen window.
    if (observation.pollArmed && observationBudgetSpent()) {
      stopObservation('budget')
      publish()
      return
    }
    await readOnce(token)
  }

  // -- Public observation commands ------------------------------------------

  /**
   * Hand a just-released write owner to the bounded observer.
   *
   * A 202-queued finalize or Load answers before the producer has finished, so
   * the released slot is followed by the controller's own read-only run; without
   * this handoff the lane settles into `observing` with nothing armed and the
   * surface never learns the outcome until a human Refresh.
   *
   * Called AFTER `finishOperation` (which nulls `state.inFlight`) and inside the
   * admitting body, before the caller's outer `.finally` re-nulls it: earlier the
   * observer's own `readAdmission` would refuse `busy`. Every rule is the
   * existing one — `observeKnownBatch` re-checks authority, visibility, ownership
   * and the terminal budget, sends GET only, and never replays a write. A
   * terminal view therefore arms nothing, and a hidden or revoked lane sends
   * nothing.
   */
  function handOffToObservation(): void {
    void observeKnownBatch(identity.sessionRevision)
  }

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
    // A fresh run freezes its window again from its own first healthy read.
    observation.windowMs = null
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

  // -- Load and Stop (018) --------------------------------------------------

  /** Whether a dispatch must wait for the value or settle as unknown. */
  const WAITED = Symbol('waited')

  /**
   * Await one promise for at most `ms`, without ever cancelling it.
   *
   * The request keeps its own lifetime; this only bounds how long a Stop
   * decision waits for an answer. A promise that settles later is still handled
   * by its own `.finally` bookkeeping.
   */
  function within<T>(promise: Promise<T>, ms: number): Promise<T | typeof WAITED> {
    return new Promise((resolve) => {
      const handle = scheduleTimeout(() => resolve(WAITED), ms)
      promise.then(
        (value) => { cancelTimeout(handle); resolve(value) },
        () => { cancelTimeout(handle); resolve(WAITED) },
      )
    })
  }

  /**
   * One server-admissible Cancel, sent at most once per Stop decision.
   *
   * A definite refusal is reported as that refusal (nothing was cancelled and
   * nothing may be resent); a lost answer keeps the persisted sentinel and the
   * unknown state.
   */
  async function sendCancel(
    operationId: number,
    batchId: string,
  ): Promise<{ ok: true; status: BatchStatus } | { ok: false; failure: ManagedBatchFailure }> {
    // A Cancel is a dispatched write like any other, so its sentinel is recorded
    // (and verified) before the request leaves. A batch that is only awaiting
    // confirmation still has a known id and inventory, so the record can name
    // exactly what was cancelled if the answer is lost.
    if (draftMemberIds().length > 0) {
      const failure = recordCancelIntent(batchId)
      if (failure) {
        failOperation(operationId, failure)
        return { ok: false, failure }
      }
    }
    if (!isOperationCurrent(operationId)) {
      return { ok: false, failure: contractFailure('The lane stopped owning this Stop before it dispatched.', null) }
    }
    const signal = state.abortSignal ?? undefined
    const sent = await dispatch(operationId, () =>
      api.cancel(identity.dashboardId, batchId, { sessionRevision: identity.sessionRevision, signal }))
    if (!sent.ok) {
      if (isDefiniteRefusal(sent.failure)) resolveIntent()
      else markCancelUncertain(operationId)
      failOperation(operationId, sent.failure)
      return { ok: false, failure: sent.failure }
    }
    const status = sent.value
    const published = publishResponse(operationId, status)
    if (published) {
      failOperation(operationId, published)
      return { ok: false, failure: published }
    }
    resolveIntent()
    return { ok: true, status }
  }

  /**
   * Persist the Cancel attempt for the known batch BEFORE the dispatch.
   *
   * The record keeps whatever Load tuple an earlier stage retained and adds the
   * `cancel` sentinel, so a lost Cancel is reconcilable and is never replayed.
   */
  function recordCancelIntent(batchId: string): ManagedBatchFailure | null {
    try {
      const read = intentStore.readBatchWriteIntent(ports.storage, writeIdentity())
      const retained = read.kind === 'current' ? read.record : null
      recordBatchWriteIntent(ports.storage, {
        identity: writeIdentity(),
        dashboardId: identity.dashboardId,
        memberIds: retained?.known.memberIds ?? draftMemberIds(),
        known: { batchId, load: retained?.known.load ?? null },
        stages: { ...(retained?.stages ?? {}), cancel: 'sent' },
      })
      return null
    } catch (error) {
      if (error instanceof BatchWriteIntentStorageError) return storageFailure(error)
      throw error
    }
  }

  /**
   * End the running transfer locally, then send at most one server Cancel.
   *
   * Nothing is sent while the transfer is still running: the abort signal stops
   * the PUT in flight and every later member stays `not_sent`. The members the
   * producer already acknowledged are kept exactly as they are.
   */
  async function stopTransfer(
    operationId: number,
    running: Promise<ManagedBatchCommandResult> | null,
  ): Promise<ManagedBatchCommandResult> {
    // The caller already aborted the transfer's own controller; nothing here may
    // touch `state.abort`, which belongs to this Stop.
    if (running !== null) {
      const settled = await within(running, commandTimeouts.transferSettleMs)
      if (settled === WAITED) {
        // The transfer controller did not settle in the bound: its own state is
        // unknown, so the lane keeps it open instead of guessing.
        markCancelUncertain(operationId)
        return rejection('uncertain')
      }
    }
    if (state.disposed) return refusal('disposed')
    if (state.revoked || !isAuthorityCurrent()) return refusal('stale_session')

    const transferred = state.transfer
      .filter((entry) => entry.state === 'transferred')
      .map((entry) => entry.ordinal)
    const inFlight = state.transfer
      .filter((entry) => entry.state === 'uploading')
      .map((entry) => entry.ordinal)
    const notSent = state.transfer
      .filter((entry) => entry.state === 'not_sent')
      .map((entry) => entry.ordinal)
    // An aborted PUT reached the producer without an answer, so it is neither
    // resent nor called transferred: the ledger says exactly that.
    for (const ordinal of inFlight) {
      state.transfer = Object.freeze(state.transfer.map((entry) =>
        entry.ordinal === ordinal ? Object.freeze({ ...entry, state: 'uncertain' as const }) : entry))
    }
    state.progress = Object.freeze({})
    state.phase = idledPhase()
    publish()

    // A batch id this lane never observed cannot be cancelled: the outcome of
    // its create is unknown, and Stop leaves that to reconciliation.
    const batchId = inventoryBatchId()
    if (batchId === null) {
      if (sentMembers().length > 0) markCancelUncertain(operationId)
      return stopped(transferred, inFlight, notSent, null)
    }

    // Fresh server state first: a Cancel is only sent for a batch the producer
    // still says it may cancel.
    const read = await dispatch(operationId, () =>
      api.getStatus(identity.dashboardId, batchId, {
        sessionRevision: identity.sessionRevision,
        signal: state.abortSignal ?? undefined,
      }))
    if (!read.ok) {
      if (!isDefiniteRefusal(read.failure) && !(state.disposed || state.revoked)) {
        markCancelUncertain(operationId)
      }
      failOperation(operationId, read.failure)
      return stopped(transferred, inFlight, notSent, null)
    }
    const current = read.value
    if (current.dashboard_id !== identity.dashboardId || current.id !== batchId) {
      failOperation(operationId, contractFailure('The response names another batch.', current))
      return stopped(transferred, inFlight, notSent, null)
    }
    const published = publishResponse(operationId, current)
    if (published) {
      failOperation(operationId, published)
      return stopped(transferred, inFlight, notSent, current)
    }
    if (!isStopEnabled(current)) {
      // Already terminal, publishing, or past its deadline: no Cancel may be
      // sent, and nothing else is.
      return stopped(transferred, inFlight, notSent, current)
    }
    const cancelled = await sendCancel(operationId, batchId)
    // A refused or lost Cancel is reported as such; the stopped ledger above
    // still describes exactly what left this client.
    if (!cancelled.ok) {
      finishOperation(operationId, idledPhase())
      publish()
      return rejection(cancelled.failure.kind, { failure: cancelled.failure })
    }
    finishOperation(operationId, state.phase)
    publish()
    return stopped(transferred, inFlight, notSent, cancelled.status)
  }

  /** The stopped outcome, always with the ledger the caller renders. */
  function stopped(
    transferred: readonly number[],
    abortedMembers: readonly number[],
    notSent: readonly number[],
    status: BatchStatus | null,
  ): ManagedBatchStoppedCommand {
    return Object.freeze({
      ok: true as const,
      stop: Object.freeze({
        kind: 'stopped' as const,
        transferred: Object.freeze([...transferred]),
        abortedMembers: Object.freeze([...abortedMembers]),
        notSent: Object.freeze([...notSent]),
      }),
      status,
    })
  }

  /** The batch id the lane binds its transfer to, when it is a real inventory. */
  function inventoryBatchId(): string | null {
    if (state.batchId === null) return null
    if (sentMembers().length === 0) return null
    return state.batchId
  }

  function cancel(revision: number): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    // A write whose outcome is already unknown is reconciled, never overlapped
    // by another decision.
    const ambiguous = ambiguityRefusal()
    if (ambiguous) return Promise.resolve(ambiguous)
    if (isTransferPhase(state.phase) && state.inFlight !== null) {
      // The transfer this Stop ends must be captured BEFORE the stop owns the
      // busy slot, and its abort controller BEFORE `beginOperation` replaces it,
      // or the wait below would await the stop itself and abort nothing.
      const running = state.inFlight
      const transferAbort = state.abort
      const { operationId } = beginOperation(state.phase)
      transferAbort?.abort()
      return stopTransfer(operationId, running)
    }
    if (state.inFlight) return Promise.resolve(refusal('busy'))
    if (state.batchId === null) return Promise.resolve(refusal('zero_owner'))

    const { operationId } = beginOperation('observing')
    const command = runStop(operationId)
    state.inFlight = command
    return command.finally(() => {
      if (state.inFlight === command) state.inFlight = null
    })
  }

  /** A Stop with no local transfer running: fresh state, then one Cancel. */
  async function runStop(operationId: number): Promise<ManagedBatchCommandResult> {
    const batchId = state.batchId
    if (batchId === null) return refusal('zero_owner')
    const read = await dispatch(operationId, () =>
      api.getStatus(identity.dashboardId, batchId, {
        sessionRevision: identity.sessionRevision,
        signal: state.abortSignal ?? undefined,
      }))
    if (!read.ok) return failOperation(operationId, read.failure)
    const current = read.value
    if (current.dashboard_id !== identity.dashboardId || current.id !== batchId) {
      return failOperation(operationId, contractFailure('The response names another batch.', current))
    }
    const published = publishResponse(operationId, current)
    if (published) return failOperation(operationId, published)
    if (!isStopEnabled(current)) {
      // Nothing is owed: the producer reports a state it will not cancel.
      finishOperation(operationId, restPhase(current))
      publish()
      return stopped([], [], [], current)
    }
    const cancelled = await sendCancel(operationId, batchId)
    if (!cancelled.ok) return rejection(cancelled.failure.kind, { failure: cancelled.failure })
    finishOperation(operationId, state.phase)
    publish()
    return stopped([], [], [], cancelled.status ?? current)
  }

  /**
   * Dismiss the current Level 3 overlap warning locally.
   *
   * It hides the warning for this session by keying the report digest, and
   * issues NO request: the batch stays `AWAITING_CONFIRMATION` and loadable, so
   * a later `Append anyway` (or a reload, which re-reads the still-pending
   * server confirmation) can still complete it. It never routes through the
   * server `cancel`, which stops a transfer and moves the batch to terminal
   * `CANCELLED`.
   */
  function dismissOverlapWarning(revision: number): void {
    if (admit(revision) !== null) return
    const overlap = state.overlap
    if (overlap === null || overlap.loadOwed !== true) return
    const dismissed = new Set(state.dismissedDigests)
    dismissed.add(overlap.digest)
    state.dismissedDigests = dismissed
    state.overlap = Object.freeze({
      ...overlap,
      loadOwed: false,
      dismissed: true,
      tuple: null,
      uncertain: false,
    })
    // The view is a pure projection of the overlap; re-derive the fields the
    // dismissal changes without a server read.
    const view = state.view
    if (view !== null && view.ok === true) {
      state.view = Object.freeze({
        ...view,
        loadEnabled: false,
        load: null,
        notices: view.notices.filter((entry) => entry.kind !== 'overlap_warning'),
      })
    }
    publish()
  }

  function loadObservedWarning(
    revision: number,
    options: ManagedBatchLoadOptions = {},
  ): Promise<ManagedBatchCommandResult> {
    const denied = admit(revision)
    if (denied) return Promise.resolve(denied)
    const ambiguous = ambiguityRefusal()
    if (ambiguous) return Promise.resolve(ambiguous)
    // A Load already sent without a proven outcome is never sent again.
    if (observation.uncertain !== null) return Promise.resolve(refusal('uncertain'))
    if (state.inFlight) return Promise.resolve(refusal('busy'))
    const batchId = state.batchId
    if (batchId === null) return Promise.resolve(refusal('zero_owner'))
    const overlap = state.overlap
    if (overlap === null) {
      return Promise.resolve(refusal('stale_warning'))
    }
    // The warning the producer currently reports, whether or not this client
    // still owes it. Nothing else may be confirmed.
    const observed = overlap.warning
    if (observed === null) {
      // No current warning at all (or the batch already completed): nothing a
      // Load could confirm.
      return Promise.resolve(refusal('stale_warning'))
    }
    const claimed = options.tuple ?? observed
    if (claimed.generation !== observed.generation ||
      claimed.warningRevision !== observed.warningRevision) {
      return Promise.resolve(refusal('stale_warning'))
    }
    if (overlap.loadOwed !== true) {
      // The server's report no longer requires confirmation (a Level 2 notice, a
      // local dismissal, or a completed batch), so the producer owes none.
      settleLoad(observed, 'unexplained')
      return Promise.resolve(refusal('no_confirmation_owed'))
    }
    // One decision per warning tuple. A refused Load is settled: asking again
    // sends nothing, while a repeated warning (a new generation) is a fresh key
    // and owes a fresh Load.
    const decided = admission.loadDecisions.get(loadDecisionKey(observed))
    if (decided !== undefined) {
      // A refused Load stays refused: the producer answered, and the same
      // decision is never sent a second time.
      return Promise.resolve(rejection('conflict'))
    }

    const { operationId } = beginOperation('observing')
    const command = runLoad(operationId, batchId, observed, overlap.digest)
    state.inFlight = command
    return command.finally(() => {
      if (state.inFlight === command) state.inFlight = null
    })
  }

  /** Record the decision this lane made for one warning tuple. */
  function settleLoad(
    tuple: { generation: number; warningRevision: number },
    decision: ManagedBatchLoadDecision,
  ): void {
    const decisions = new Map(admission.loadDecisions)
    decisions.set(loadDecisionKey(tuple), decision)
    admission.loadDecisions = decisions
  }

  /** The persisted attempt, then exactly one Load with the observed tuple. */
  async function runLoad(
    operationId: number,
    batchId: string,
    tuple: { generation: number; warningRevision: number },
    reportDigest: string,
  ): Promise<ManagedBatchCommandResult> {
    const intentFailure = recordLoadIntent(batchId, tuple)
    if (intentFailure) return failOperation(operationId, intentFailure)
    if (!isOperationCurrent(operationId)) return refusal(state.disposed ? 'disposed' : 'stale_session')

    const signal = state.abortSignal ?? undefined
    const sent = await dispatch(operationId, () =>
      api.load(
        identity.dashboardId,
        batchId,
        {
          generation: tuple.generation,
          warning_revision: tuple.warningRevision,
          report_digest: reportDigest,
        },
        { sessionRevision: identity.sessionRevision, signal },
      ))
    if (!sent.ok) {
      if (isRetryableQueueRefusal(sent.failure)) {
        // A queue-pressure refusal is a definite answer (nothing was confirmed)
        // that the caller may retry after the advertised interval. The tuple is
        // deliberately NOT settled as refused and the persisted intent is kept,
        // so the retry replays exactly this (generation, warning_revision)
        // tuple rather than being stranded as uncertain.
        return failOperation(operationId, sent.failure)
      }
      if (isDefiniteRefusal(sent.failure)) {
        // A definite refusal proves nothing was confirmed, and it settles this
        // tuple: a repeat sends nothing.
        settleLoad(tuple, 'refused')
        resolveIntent()
      } else {
        markLoadUncertain(operationId)
      }
      return failOperation(operationId, sent.failure)
    }
    settleLoad(tuple, 'sent')
    if (sent.value.dashboard_id !== identity.dashboardId || sent.value.id !== batchId) {
      markLoadUncertain(operationId)
      return failOperation(operationId, contractFailure('The response names another batch.', sent.value))
    }
    const published = publishResponse(operationId, sent.value)
    if (published) {
      markLoadUncertain(operationId)
      return failOperation(operationId, published)
    }
    resolveIntent()
    finishOperation(operationId, restPhase(sent.value))
    settleTerminal(sent.value)
    publish()
    // A Load the producer accepted that answers a queued batch continues into
    // the same bounded observation, exactly like a queued finalize does.
    handOffToObservation()
    return Object.freeze({
      ok: true as const,
      batchId,
      status: sent.value,
      tuple: Object.freeze({ generation: tuple.generation, warningRevision: tuple.warningRevision }),
    })
  }

  /** Persist the Load attempt and its exact tuple BEFORE the dispatch. */
  function recordLoadIntent(
    batchId: string,
    tuple: { generation: number; warningRevision: number },
  ): ManagedBatchFailure | null {
    try {
      // Amend the existing record when one is still persisted (a transfer that
      // stopped early); otherwise write a fresh intent that carries only the
      // known batch, its inventory and the Load tuple. Both paths are verified
      // by 014 before this returns.
      recordBatchWriteIntent(ports.storage, {
        identity: writeIdentity(),
        dashboardId: identity.dashboardId,
        memberIds: loadInventoryIds(),
        known: {
          batchId,
          load: { generation: tuple.generation, warningRevision: tuple.warningRevision },
        },
        stages: { load: 'sent' },
      })
      return null
    } catch (error) {
      if (error instanceof BatchWriteIntentStorageError) return storageFailure(error)
      throw error
    }
  }

  /**
   * The member identities a Load's intent carries.
   *
   * The persisted inventory wins when it exists; otherwise the draft is used.
   * A lane that no longer holds either cannot describe the batch it is
   * confirming, and the intent then refuses rather than inventing one.
   */
  function loadInventoryIds(): string[] {
    const read = intentStore.readBatchWriteIntent(ports.storage, writeIdentity())
    if (read.kind === 'current') return [...read.record.known.memberIds]
    return draftMemberIds()
  }

  // -- Clear data (019) -----------------------------------------------------

  /**
   * Whether a clear may dispatch at all right now, and why not otherwise.
   *
   * The lane must own its authority, no other command may hold the busy slot,
   * and no dispatched write may be unresolved. A `clear` sentinel already in
   * the record is exactly such an unresolved write: it is reconciled read-only,
   * never re-sent.
   */
  function clearAdmission(confirmation: ManagedBatchClearConfirmation): ManagedBatchCommandResult | null {
    if (state.disposed) return refusal('disposed')
    if (state.revoked) return refusal('revoked')
    if (!isAuthorityCurrent()) return refusal('stale_session')
    // The confirmation is bound to the scope it was shown for: any mismatch,
    // an empty token, a token already spent or a repeated one is refused before
    // anything is persisted or sent.
    if (confirmation.actorId !== identity.actorId ||
      confirmation.dashboardId !== identity.dashboardId ||
      confirmation.sessionRevision !== identity.sessionRevision ||
      confirmation.token.trim().length === 0 ||
      admission.spentClearTokens.has(confirmation.token)) {
      return refusal('stale_confirmation')
    }
    // A second confirmation arriving while the first DELETE is in flight is the
    // double-send this command exists to prevent: it is refused, never queued.
    if (state.inFlight) return refusal('stale_confirmation')
    const ambiguous = ambiguityRefusal()
    if (ambiguous) return ambiguous
    if (clearedDataPending()) return refusal('uncertain')
    return null
  }

  /**
   * Whether the persisted record still carries a `clear` that may have reached
   * the producer. The reconciler of 021/022 reads the same sentinel.
   */
  function clearedDataPending(): boolean {
    const read = intentStore.readBatchWriteIntent(ports.storage, writeIdentity())
    return read.kind === 'current' && read.record.stages?.clear != null
  }

  /**
   * Persist the `clear` sentinel BEFORE the dispatch.
   *
   * The record for this scope is amended when one is retained, so an inventory
   * or Load already known is carried over; a fresh record is written only when
   * none exists. The 014 write is verified by an exact readback, and any
   * failure prevents the dispatch entirely.
   */
  function recordClearIntent(): ManagedBatchFailure | null {
    try {
      const read = intentStore.readBatchWriteIntent(ports.storage, writeIdentity())
      if (read.kind === 'malformed') {
        throw new BatchWriteIntentStorageError('The stored batch write intent cannot be read back.')
      }
      const retained = read.kind === 'current' ? read.record : null
      const memberIds = retained === null ? draftMemberIds() : [...retained.known.memberIds]
      recordBatchWriteIntent(ports.storage, {
        identity: writeIdentity(),
        dashboardId: identity.dashboardId,
        // A clear writes no batch, so it needs no inventory unless one is
        // already retained: a bare draft id list is what an empty clear uses.
        memberIds: memberIds.length > 0 ? memberIds : [identity.dashboardId],
        known: retained === null
          ? null
          : { batchId: retained.known.batchId, load: retained.known.load },
        stages: { ...(retained?.stages ?? {}), clear: 'sent' },
      })
      return null
    } catch (error) {
      if (error instanceof BatchWriteIntentStorageError) return storageFailure(error)
      throw error
    }
  }

  /**
   * The accepted reset, validated against the lane's own scope.
   *
   * The producer must answer for this dashboard and report an EMPTY data state;
   * anything else is a contract failure. The accepted answer is final even when
   * a later metadata read fails, so the host is told as soon as it is verified.
   */
  function settledClear(value: BatchClearResult): ManagedBatchClearedCommand | ManagedBatchFailure {
    if (value.dashboard_id !== identity.dashboardId) {
      return contractFailure('The clear response names another dashboard.', value)
    }
    if (value.data_state.status !== PackageDataStatus.EMPTY) {
      return contractFailure('The clear response does not report an empty data state.', value)
    }
    return Object.freeze({
      ok: true as const,
      clear: Object.freeze({
        dashboardId: value.dashboard_id,
        dataState: value.data_state,
      }),
    })
  }

  function clearEvent(status: 'refused' | 'uncertain', failure: ManagedBatchFailure): ManagedBatchClearEvent {
    return Object.freeze({ status, dashboardId: identity.dashboardId, failure })
  }

  /**
   * Send exactly one `DELETE /data` for the confirmed scope.
   *
   * Every path that refuses before dispatch notifies no host callback: the
   * caller already holds that refusal. Only a dispatched command produces one
   * event — `cleared` for an accepted EMPTY answer, `refused` for a definite
   * 4xx/contract failure, `uncertain` for an unobserved answer whose sentinel is
   * retained and whose finite reconciliation budget is armed.
   */
  function clearData(request: ManagedBatchClearRequest): Promise<ManagedBatchCommandResult> {
    const denied = admit(request.sessionRevision)
    if (denied) return Promise.resolve(denied)
    const refused = clearAdmission(request.confirmation)
    if (refused) return Promise.resolve(refused)

    const { operationId } = beginOperation('observing')
    // The token is spent the moment the command owns the lane, so a concurrent
    // or later repeat of the same confirmation can never reach the network.
    const spent = new Set(admission.spentClearTokens)
    spent.add(request.confirmation.token)
    admission.spentClearTokens = spent
    const command = runClear(operationId)
    state.inFlight = command
    return command.finally(() => {
      if (state.inFlight === command) state.inFlight = null
    })
  }

  /** The body of one confirmed reset; see {@link clearData}. */
  async function runClear(operationId: number): Promise<ManagedBatchCommandResult> {
    // 1. The sentinel is persisted and verified BEFORE dispatch. A failure here
    // sends nothing at all: an unmarked destructive write must never leave.
    const markerFailure = recordClearIntent()
    if (markerFailure) {
      finishOperation(operationId, idledPhase())
      publish()
      const result = rejection(markerFailure.kind, { failure: markerFailure })
      notifyClearFailed(clearEvent('refused', markerFailure))
      return result
    }
    if (!isOperationCurrent(operationId)) {
      resolveIntent()
      return refusal(state.disposed ? 'disposed' : 'stale_session')
    }

    // 2. Exactly one DELETE. The operation's own signal is captured so a later
    // command cannot hijack it.
    const signal = state.abortSignal ?? undefined
    const sent = await dispatch(operationId, () =>
      api.clearData(identity.dashboardId, { sessionRevision: identity.sessionRevision, signal }))
    if (!sent.ok) {
      if (isDefiniteRefusal(sent.failure)) {
        // The producer answered: nothing is unknown, so the sentinel resolves.
        resolveIntent()
        finishOperation(operationId, idledPhase())
        publish()
        notifyClearFailed(clearEvent('refused', sent.failure))
        return rejection(sent.failure.kind, { failure: sent.failure })
      }
      // No answer: the DELETE may have been accepted. The sentinel is retained,
      // the unknown state is published and the finite read budget is armed.
      markClearUncertain(operationId)
      finishOperation(operationId, idledPhase())
      publish()
      notifyClearFailed(clearEvent('uncertain', sent.failure))
      return rejection(sent.failure.kind, { failure: sent.failure })
    }

    const settled = settledClear(sent.value)
    if ('kind' in settled) {
      // The answer arrived but is not the accepted reset: the producer did
      // answer, and the EMPTY state cannot be trusted.
      markClearUncertain(operationId)
      finishOperation(operationId, idledPhase())
      publish()
      notifyClearFailed(clearEvent('uncertain', settled))
      return rejection(settled.kind, { failure: settled })
    }
    resolveIntent()
    finishOperation(operationId, idledPhase())
    publish()
    notifyCleared(settled)
    return settled
  }

  /** Publish the unknown clear and arm the finite reconciliation budget. */
  function markClearUncertain(operationId: number): void {
    admission.ambiguous ??= 'clear'
    if (observation.uncertain === null) observation.uncertain = { readsAt: [] }
    if (state.operationId === operationId) publish()
  }

  /**
   * Call a host callback without letting a host exception escape the lane.
   *
   * The event is already published; a host that throws must not turn an
   * accepted reset into a rejected command.
   */
  function notifyHost(callback: ((event: ManagedBatchClearEvent) => void) | undefined, event: ManagedBatchClearEvent): void {
    if (callback === undefined) return
    try {
      callback(event)
    } catch {
      // The host owns its own error handling; the lane's outcome is final.
    }
  }

  function notifyCleared(settled: ManagedBatchClearedCommand): void {
    notifyHost(ports.onCleared, Object.freeze({
      status: 'cleared' as const,
      dashboardId: settled.clear.dashboardId,
      dataState: settled.clear.dataState,
    }))
  }

  function notifyClearFailed(event: ManagedBatchClearEvent): void {
    notifyHost(ports.onClearFailed, event)
  }

  // -- The public object ---------------------------------------------------

  const controller: ManagedBatchController = {
    statusKey(batchId?: string | null): ManagedBatchStatusKey | null {
      const known = batchId === undefined ? state.batchId : batchId
      if (known === null) return null
      return managedBatchStatusKey(identity.actorId, identity.dashboardId, known, identity.sessionRevision)
    },
    applyCapability,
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
    loadObservedWarning,
    cancel,
    dismissOverlapWarning,
    clearData,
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
