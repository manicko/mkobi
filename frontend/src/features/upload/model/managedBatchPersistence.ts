/**
 * Durable write intent for the managed batch lane.
 *
 * The single record that must survive an uncertain dispatch: before any batch
 * write leaves the client, the controller (015-019) persists the minimal
 * identity it would need to reconcile an unanswered request on a later visit —
 * who acted, under which session revision and dashboard, which draft members
 * were declared, and a sentinel for every dispatch stage that was actually
 * sent. Nothing else belongs here.
 *
 * Hard constraints (plan 26 "shared batch timing", task 014 / B06-A):
 *
 * - Storage is INJECTED as a minimal key/value port. This module never touches
 *   `window.sessionStorage` itself; production wiring passes the browser's
 *   session storage, so one storage authority remains and every behavior is
 *   testable without a browser.
 * - Every write is synchronous and verified by an immediate readback. A record
 *   that cannot be written, or that does not read back exactly as written, is a
 *   {@link BatchWriteIntentStorageError} — never a silent success — so the
 *   caller can refuse to dispatch.
 * - Keys are namespaced under `AUTHENTICATED_SESSION_STORAGE_PREFIX`, so the
 *   existing logout helper (`clearAuthenticatedSessionStorage`) clears them.
 * - Wrong-scope records (another actor, session revision or dashboard) and
 *   malformed records are reported as observation-only and are never deleted
 *   by the reader; the owner cleans them up.
 * - The record excludes files, filenames, byte sizes, tokens, results, hashes
 *   and any inferred server epoch. It stores only member identities and, for a
 *   Load that was sent, the exact observed `(generation, warning_revision)`
 *   tuple the user acknowledged.
 */

import { AUTHENTICATED_SESSION_STORAGE_PREFIX } from '../../../shared/auth/sessionStorage'

/** The only record version this module reads or writes. */
export const BATCH_WRITE_INTENT_VERSION = 1

/**
 * The minimal key/value port the record is stored in.
 *
 * `Storage` (session storage) already satisfies it, so production wiring passes
 * the real object; tests pass any faithful implementation.
 */
export interface BatchWriteIntentStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

/** The owner scope of one record. */
export interface BatchWriteIntentIdentity {
  /** The authenticated actor the record belongs to. */
  actorId: string
  /** The authority revision (A0) captured before dispatch. */
  sessionRevision: number
  dashboardId: string
}

/** Every dispatch stage that gets its own sentinel. */
export type BatchWriteStage = 'create' | 'upload' | 'finalize' | 'load' | 'cancel' | 'clear'

/** The stages, in dispatch order. */
export const BATCH_WRITE_STAGES: readonly BatchWriteStage[] = Object.freeze([
  'create', 'upload', 'finalize', 'load', 'cancel', 'clear',
])

/**
 * What a recorded stage means:
 * - `sent`: the request was dispatched and its outcome was not observed.
 * - `superseded`: the request was abandoned before dispatch by a newer
 *   operation, so it may still have reached the producer and is not resolved.
 */
export type BatchWriteStageStatus = 'sent' | 'superseded'

export type BatchWriteStages = Readonly<Record<BatchWriteStage, BatchWriteStageStatus | null>>

/** The exact Load tuple the user acknowledged, when a Load was sent. */
export interface BatchWriteLoadTuple {
  generation: number
  warningRevision: number
}

/**
 * The known-batch discriminator.
 *
 * `batchId === null` is an UNKNOWN CREATE: the create request was sent but no
 * admitted batch was ever observed, so the identifier does not exist. A known
 * `batchId` means the batch was observed and every later stage refers to it.
 */
export interface BatchWriteKnownBatch {
  batchId: string | null
  memberIds: readonly string[]
  load: BatchWriteLoadTuple | null
}

/** The persisted record. */
export interface BatchWriteIntentRecord {
  version: typeof BATCH_WRITE_INTENT_VERSION
  actorId: string
  sessionRevision: number
  dashboardId: string
  known: BatchWriteKnownBatch
  /** `null` until the first stage is recorded. */
  stages: BatchWriteStages | null
}

/** What a caller supplies to write a record. */
export interface BatchWriteIntentInput {
  identity: BatchWriteIntentIdentity
  /** The dashboard the record is written for; must equal the identity's. */
  dashboardId: string
  /** The declared draft member identities, in draft order. */
  memberIds: readonly string[]
  /** The observed batch, when one is already known. */
  known?: {
    batchId?: string | null
    load?: BatchWriteLoadTuple | null
  } | null
  /** Stage sentinels to write alongside the record. */
  stages?: Partial<Record<BatchWriteStage, BatchWriteStageStatus | null>> | null
}

/** The actions an unresolved record still owes to the producer. */
export interface BatchWriteUncertain {
  /** An unanswered create: the batch id is unknown (`null`) or exactly known. */
  create: { batchId: string | null; memberIds: readonly string[] } | null
  /** A Load was sent and must be re-observed against its tuple. */
  load: { batchId: string; generation: number; warningRevision: number } | null
  /** A clear was sent and the data state must be re-read. */
  clear: { dashboardId: string } | null
  upload: boolean
  finalize: boolean
  cancel: boolean
}

/** The read result. Only `current` carries actionable state. */
export type BatchWriteIntentRead =
  | { kind: 'absent'; identity: BatchWriteIntentIdentity }
  | { kind: 'malformed'; identity: BatchWriteIntentIdentity }
  | { kind: 'current'; record: BatchWriteIntentRecord }

/** The resolved record: the read result, with `uncertain` on `current`. */
export type BatchWriteIntentResolution =
  | { kind: 'absent'; identity: BatchWriteIntentIdentity }
  | { kind: 'malformed'; identity: BatchWriteIntentIdentity }
  | {
    kind: 'current'
    record: BatchWriteIntentRecord
    /** Every stage that is still unresolved, in dispatch order. */
    pending: readonly BatchWriteStage[]
    uncertain: BatchWriteUncertain
  }

/** A storage operation could not be completed or verified. */
export class BatchWriteIntentStorageError extends Error {
  constructor(message: string, options?: { cause?: unknown }) {
    super(message, options)
    this.name = 'BatchWriteIntentStorageError'
  }
}

/** A caller supplied a record that can never be dispatched or reconciled. */
export class BatchWriteIntentValidationError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'BatchWriteIntentValidationError'
  }
}

const SEPARATOR = ':'
const SCOPED_KEY_PREFIX = `${AUTHENTICATED_SESSION_STORAGE_PREFIX}ingestion-batch-write-intent${SEPARATOR}`

/** Encode one scope segment so the separator can never be forged. */
function encodeSegment(value: string): string {
  return encodeURIComponent(value)
}

/** The storage key of one record. Always under the authenticated session prefix. */
export function batchWriteIntentStorageKey(identity: BatchWriteIntentIdentity): string {
  return [
    SCOPED_KEY_PREFIX,
    encodeSegment(identity.actorId),
    SEPARATOR,
    String(identity.sessionRevision),
    SEPARATOR,
    encodeSegment(identity.dashboardId),
  ].join('')
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function hasExactKeys(value: Record<string, unknown>, expected: readonly string[]): boolean {
  const actual = Object.keys(value)
  return actual.length === expected.length && expected.every((key) => actual.includes(key))
}

function isStageStatus(value: unknown): value is BatchWriteStageStatus {
  return value === 'sent' || value === 'superseded'
}

/** Validate a member inventory: non-empty, unique, trimmed identities. */
function isMemberIds(value: unknown): value is string[] {
  if (!Array.isArray(value) || value.length < 1) return false
  if (!value.every(isNonEmptyString)) return false
  return new Set(value).size === value.length
}

function isLoadTuple(value: unknown): value is BatchWriteLoadTuple {
  return isRecord(value) &&
    hasExactKeys(value, ['generation', 'warningRevision']) &&
    isNonNegativeInteger(value.generation) &&
    isNonNegativeInteger(value.warningRevision)
}

function isKnownBatch(value: unknown): value is {
  batchId: string | null
  memberIds: string[]
  load: BatchWriteLoadTuple | null
} {
  if (!isRecord(value) || !hasExactKeys(value, ['batchId', 'memberIds', 'load'])) return false
  const { batchId, memberIds, load } = value
  if (!(batchId === null || isNonEmptyString(batchId))) return false
  if (!isMemberIds(memberIds)) return false
  if (!(load === null || isLoadTuple(load))) return false
  // A Load tuple only exists for a known batch.
  return !(load !== null && batchId === null)
}

function isStages(value: unknown): value is Record<string, BatchWriteStageStatus | null> {
  if (!isRecord(value)) return false
  return Object.entries(value).every(([stage, status]) =>
    (BATCH_WRITE_STAGES as readonly string[]).includes(stage) &&
    (status === null || isStageStatus(status)))
}

/** The parsed body's own scope, or `null` when it has none worth reading. */
interface RecordScope {
  actorId: unknown
  sessionRevision: unknown
  dashboardId: unknown
}

function readScope(value: unknown): RecordScope | null {
  if (!isRecord(value)) return null
  return { actorId: value.actorId, sessionRevision: value.sessionRevision, dashboardId: value.dashboardId }
}

/** Whether a parsed body is well-formed JSON but belongs to a different scope. */
function isForeignScope(value: unknown, identity: BatchWriteIntentIdentity): boolean {
  const scope = readScope(value)
  if (scope === null) return false
  return scope.actorId !== identity.actorId ||
    scope.sessionRevision !== identity.sessionRevision ||
    scope.dashboardId !== identity.dashboardId
}

/** Validate a complete, in-scope record body. */
function parseRecord(value: unknown): BatchWriteIntentRecord | null {
  if (!isRecord(value)) return null
  if (!hasExactKeys(value, ['version', 'actorId', 'sessionRevision', 'dashboardId', 'known', 'stages'])) {
    return null
  }
  if (value.version !== BATCH_WRITE_INTENT_VERSION) return null
  if (!isNonEmptyString(value.actorId)) return null
  if (!isNonNegativeInteger(value.sessionRevision)) return null
  if (!isNonEmptyString(value.dashboardId)) return null
  if (!isKnownBatch(value.known)) return null
  if (!(value.stages === null || isStages(value.stages))) return null
  const { batchId, memberIds, load } = value.known
  const stages: BatchWriteStages | null = value.stages === null ? null : normalizeStages(value.stages)
  return Object.freeze({
    version: BATCH_WRITE_INTENT_VERSION,
    actorId: value.actorId,
    sessionRevision: value.sessionRevision,
    dashboardId: value.dashboardId,
    known: Object.freeze({
      batchId,
      memberIds: Object.freeze([...memberIds]),
      load: load === null ? null : Object.freeze({ ...load }),
    }),
    stages: stages === null ? null : Object.freeze(stages),
  })
}

/** Fill every stage explicitly, so equality and serialization are stable. */
function normalizeStages(
  stages: Partial<Record<BatchWriteStage, BatchWriteStageStatus | null>>,
): BatchWriteStages {
  const normalized: Record<BatchWriteStage, BatchWriteStageStatus | null> = {
    create: null, upload: null, finalize: null, load: null, cancel: null, clear: null,
  }
  for (const stage of BATCH_WRITE_STAGES) {
    normalized[stage] = stages[stage] ?? null
  }
  return Object.freeze(normalized)
}

/** Serialize exactly the fields the record declares, in a stable order. */
function serialize(record: BatchWriteIntentRecord): string {
  return JSON.stringify({
    version: record.version,
    actorId: record.actorId,
    sessionRevision: record.sessionRevision,
    dashboardId: record.dashboardId,
    known: {
      batchId: record.known.batchId,
      memberIds: [...record.known.memberIds],
      load: record.known.load === null
        ? null
        : { generation: record.known.load.generation, warningRevision: record.known.load.warningRevision },
    },
    stages: record.stages === null
      ? null
      : Object.fromEntries(
        BATCH_WRITE_STAGES.map((stage) => [stage, record.stages?.[stage] ?? null]),
      ),
  })
}

function buildRecord(input: BatchWriteIntentInput, stages: BatchWriteStages | null): BatchWriteIntentRecord {
  if (input.dashboardId !== input.identity.dashboardId) {
    throw new BatchWriteIntentValidationError(
      'The write intent dashboard must equal the identity dashboard.',
    )
  }
  if (!isMemberIds([...input.memberIds])) {
    throw new BatchWriteIntentValidationError(
      'The write intent inventory must be a non-empty list of unique member identities.',
    )
  }
  const batchId = input.known?.batchId ?? null
  if (batchId !== null && !isNonEmptyString(batchId)) {
    throw new BatchWriteIntentValidationError('A known batch id must be a non-empty string.')
  }
  const load = input.known?.load ?? null
  if (load !== null) {
    if (batchId === null) {
      throw new BatchWriteIntentValidationError('A Load tuple requires a known batch id.')
    }
    if (!isLoadTuple(load)) {
      throw new BatchWriteIntentValidationError('A Load tuple is a non-negative generation and warning revision.')
    }
  }
  return Object.freeze({
    version: BATCH_WRITE_INTENT_VERSION,
    actorId: input.identity.actorId,
    sessionRevision: input.identity.sessionRevision,
    dashboardId: input.dashboardId,
    known: Object.freeze({
      batchId,
      memberIds: Object.freeze([...input.memberIds]),
      load: load === null ? null : Object.freeze({ generation: load.generation, warningRevision: load.warningRevision }),
    }),
    stages,
  })
}

// ---------------------------------------------------------------------------
// Storage access
// ---------------------------------------------------------------------------

function readRaw(storage: BatchWriteIntentStorage, key: string): string | null {
  try {
    return storage.getItem(key)
  } catch (cause) {
    throw new BatchWriteIntentStorageError('The batch write intent could not be read.', { cause })
  }
}

/**
 * Write the record and prove it by an exact immediate readback.
 *
 * `observed` is the raw value the readback must see. It defaults to the
 * serialized record; a caller that needs an exact equality check against its
 * own serialization passes that string so the comparison is byte-exact.
 */
function writeVerified(
  storage: BatchWriteIntentStorage,
  identity: BatchWriteIntentIdentity,
  record: BatchWriteIntentRecord,
): void {
  const key = batchWriteIntentStorageKey(identity)
  const expected = serialize(record)
  try {
    storage.setItem(key, expected)
  } catch (cause) {
    throw new BatchWriteIntentStorageError('The batch write intent could not be saved.', { cause })
  }
  const observed = readRaw(storage, key)
  if (observed !== expected) {
    throw new BatchWriteIntentStorageError('The batch write intent readback does not match what was written.')
  }
}

// ---------------------------------------------------------------------------
// Public operations
// ---------------------------------------------------------------------------

/**
 * Persist a fresh write intent and verify it before returning.
 *
 * Call this BEFORE the first network dispatch of the lane. It throws
 * {@link BatchWriteIntentStorageError} when the record cannot be stored or
 * does not read back exactly; the caller must then refuse to dispatch.
 */
/**
 * Persist a fresh write intent and verify it before returning.
 *
 * Call this BEFORE the first network dispatch of the lane. It throws
 * {@link BatchWriteIntentStorageError} when the record cannot be stored or
 * does not read back exactly; the caller must then refuse to dispatch.
 *
 * It also refuses to replace an existing in-scope body that cannot be read
 * back as a record: guessing over an unreadable prior intent would destroy the
 * only evidence of an earlier uncertain dispatch. An absent record and a
 * foreign-scope record (another owner's, left for that owner) are both
 * overwritable; the foreign body is not, because it lives under a different key.
 */
export function recordBatchWriteIntent(
  storage: BatchWriteIntentStorage,
  input: BatchWriteIntentInput,
): BatchWriteIntentRecord {
  const record = buildRecord(input, input.stages == null ? null : normalizeStages(input.stages))
  const existing = readBatchWriteIntent(storage, input.identity)
  if (existing.kind === 'malformed') {
    throw new BatchWriteIntentStorageError(
      'A stored batch write intent for this scope exists but cannot be read back as a record.',
    )
  }
  writeVerified(storage, input.identity, record)
  return record
}

/**
 * The read result for one scope. Never mutates the stored value.
 *
 * A body that is JSON but belongs to another actor, session revision or
 * dashboard is reported as `absent`: it is not this owner's intent and is
 * observation-only until its owner cleans it up. Anything else that is not a
 * complete, in-scope record is `malformed`, also left in place.
 */
export function readBatchWriteIntent(
  storage: BatchWriteIntentStorage,
  identity: BatchWriteIntentIdentity,
): BatchWriteIntentRead {
  const key = batchWriteIntentStorageKey(identity)
  const raw = readRaw(storage, key)
  if (raw === null) return Object.freeze({ kind: 'absent' as const, identity })
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    return Object.freeze({ kind: 'malformed' as const, identity })
  }
  if (isForeignScope(parsed, identity)) return Object.freeze({ kind: 'absent' as const, identity })
  const record = parseRecord(parsed)
  if (record === null) return Object.freeze({ kind: 'malformed' as const, identity })
  return Object.freeze({ kind: 'current' as const, record })
}

/**
 * Record one dispatch stage sentinel on the current record.
 *
 * The record must already exist for this scope: a stage without an intent is a
 * programming error, so this throws rather than inventing a record. Every
 * retained field (identity, inventory, known batch and Load tuple) is preserved
 * and the inventory is never widened by the update. The result is verified by
 * an exact readback before returning.
 */
export function recordBatchWriteStage(
  storage: BatchWriteIntentStorage,
  input: BatchWriteIntentInput,
  stage: BatchWriteStage,
  status: BatchWriteStageStatus = 'sent',
): BatchWriteIntentRecord {
  if (!(BATCH_WRITE_STAGES as readonly string[]).includes(stage)) {
    throw new BatchWriteIntentValidationError(`Unknown batch write stage: ${String(stage)}.`)
  }
  if (!isStageStatus(status)) {
    throw new BatchWriteIntentValidationError(`Unknown batch write stage status: ${String(status)}.`)
  }
  const current = readBatchWriteIntent(storage, input.identity)
  if (current.kind !== 'current') {
    throw new BatchWriteIntentStorageError(
      `The batch write intent is ${current.kind}, so stage "${stage}" has nothing to update.`,
    )
  }
  const existing = current.record
  const record = Object.freeze({
    ...existing,
    // Retained fields win over the input: an update never rewrites identity,
    // inventory or the known batch, and never widens the member list.
    stages: Object.freeze({ ...normalizeStages(existing.stages ?? {}), [stage]: status }),
  })
  writeVerified(storage, input.identity, record)
  return record
}

/** The dispatch stages that were sent, in dispatch order. */
export function pendingWriteStages(record: BatchWriteIntentRecord): BatchWriteStage[] {
  if (record.stages === null) return []
  return BATCH_WRITE_STAGES.filter((stage) => record.stages?.[stage] != null)
}

/**
 * Resolve the read into the exact actions the producer may still owe.
 *
 * Unknown create and clear stay strictly separate. An unresolved create is
 * reported only when the create was sent AND no batch was ever observed
 * (`batchId === null`): once a batch id is known the create was observed, so
 * there is no unknown write left to reconcile. A body that claims a sent
 * create without ever having recorded one is reported by
 * {@link pendingWriteStages} but never invents an uncertain create here.
 */
export function resolveBatchWriteIntent(
  storage: BatchWriteIntentStorage,
  identity: BatchWriteIntentIdentity,
): BatchWriteIntentResolution {
  const read = readBatchWriteIntent(storage, identity)
  if (read.kind !== 'current') return read
  const { record } = read
  const pending = pendingWriteStages(record)
  const sent = (stage: BatchWriteStage): boolean => pending.includes(stage)
  const batchId = record.known.batchId
  const load = record.known.load

  const uncertain: BatchWriteUncertain = Object.freeze({
    create: sent('create') && batchId === null
      ? Object.freeze({ batchId, memberIds: record.known.memberIds })
      : null,
    load: sent('load') && load !== null && batchId !== null
      ? Object.freeze({ batchId, generation: load.generation, warningRevision: load.warningRevision })
      : null,
    clear: sent('clear') ? Object.freeze({ dashboardId: record.dashboardId }) : null,
    upload: sent('upload'),
    finalize: sent('finalize'),
    cancel: sent('cancel'),
  })
  return Object.freeze({
    kind: 'current' as const,
    record,
    pending: Object.freeze(pending),
    uncertain,
  })
}

/**
 * Remove the record of one scope.
 *
 * Idempotent for an absent record. A failed removal is a
 * {@link BatchWriteIntentStorageError}, and the record is left in place: it is
 * conservative, so an uncertain dispatch is never forgotten by accident.
 */
export function clearBatchWriteIntent(
  storage: BatchWriteIntentStorage,
  identity: BatchWriteIntentIdentity,
): void {
  const key = batchWriteIntentStorageKey(identity)
  try {
    storage.removeItem(key)
  } catch (cause) {
    throw new BatchWriteIntentStorageError('The batch write intent could not be removed.', { cause })
  }
  // A removal that did not happen must not be reported as one.
  if (readRaw(storage, key) !== null) {
    throw new BatchWriteIntentStorageError('The batch write intent is still stored after removal.')
  }
}
